from __future__ import annotations

import argparse
import csv
import json
import os
import random
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, cast
from urllib.parse import urlparse

import mongomock
from pymongo import MongoClient  # TEMP
import psycopg

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
SQLITE_PATH = DATA_DIR / "benchmark_sqlite.db"
SQL_DSN = os.getenv("SQL_DSN")
MONGODB_URI = os.getenv("MONGODB_URI", "mongodb://localhost:27017")
MONGODB_DATABASE = "benchmark_db"
MONGODB_COLLECTION = "records"
POSTGRES_TABLE = "records"
RESULTS_JSON_PATH = DATA_DIR / "benchmark_results.json"
RESULTS_CSV_PATH = DATA_DIR / "benchmark_results.csv"


@dataclass(frozen=True)
class Row:
    id: int
    name: str
    email: str
    city: str
    score: float
    created_at: str

    def as_sql_params(self) -> tuple[object, ...]:
        return (self.id, self.name, self.email, self.city, self.score, self.created_at)

    def as_mongodb_doc(self) -> dict[str, object]:
        return {
            "id": self.id,
            "name": self.name,
            "email": self.email,
            "city": self.city,
            "score": self.score,
            "created_at": self.created_at,
        }


def build_rows(start_id: int, count: int) -> list[Row]:
    cities = ["London", "Berlin", "Prague", "Warsaw", "Madrid", "Rome", "Vienna", "Lisbon"]
    rows: list[Row] = []
    for offset in range(count):
        row_id = start_id + offset
        rows.append(
            Row(
                id=row_id,
                name=f"User {row_id}",
                email=f"user{row_id}@example.com",
                city=cities[row_id % len(cities)],
                score=round((row_id * 7.13) % 100, 2),
                created_at=f"2026-01-{(row_id % 28) + 1:02d}T12:00:00",
            )
        )
    return rows


def ensure_data_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def is_valid_postgres_dsn(dsn: str | None) -> bool:
    if dsn is None:
        return False
    dsn = dsn.strip()
    if dsn == "":
        return False

    parsed = urlparse(dsn)
    if parsed.scheme not in ("postgresql", "postgres"):
        return False
    if parsed.hostname is None:
        return False
    if parsed.hostname.lower() == "host":
        return False
    if parsed.username == "user" and parsed.password == "pass":
        return False
    if parsed.path in ("/dbname", "/db", "/"):
        return False
    return True


def using_postgres() -> bool:
    return is_valid_postgres_dsn(SQL_DSN)


def get_sql_dsn() -> str:
    if SQL_DSN is None or SQL_DSN.strip() == "":
        raise RuntimeError("SQL_DSN must be set when using PostgreSQL")
    return SQL_DSN


def setup_sql(rows: Iterable[Row]) -> None:
    if using_postgres():
        with psycopg.connect(get_sql_dsn()) as conn:
            with conn.cursor() as cursor:
                cursor.execute(f"DROP TABLE IF EXISTS {POSTGRES_TABLE}")
                cursor.execute(
                    f"""
                    CREATE TABLE {POSTGRES_TABLE} (
                        id INTEGER PRIMARY KEY,
                        name TEXT NOT NULL,
                        email TEXT NOT NULL,
                        city TEXT NOT NULL,
                        score REAL NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                cursor.executemany(
                    f"INSERT INTO {POSTGRES_TABLE} (id, name, email, city, score, created_at) VALUES (%s, %s, %s, %s, %s, %s)",
                    (row.as_sql_params() for row in rows),
                )
            conn.commit()
        return

    with sqlite3.connect(SQLITE_PATH) as conn:
        conn.execute("DROP TABLE IF EXISTS records")
        conn.execute(
            """
            CREATE TABLE records (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL,
                city TEXT NOT NULL,
                score REAL NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.executemany(
            "INSERT INTO records (id, name, email, city, score, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (row.as_sql_params() for row in rows),
        )
        conn.commit()


def benchmark_sql_find_fixed(lookup_id: int, repetitions: int) -> float:
    start = time.perf_counter()
    if using_postgres():
        with psycopg.connect(get_sql_dsn()) as conn:
            with conn.cursor() as cursor:
                for _ in range(repetitions):
                    cursor.execute(
                        f"SELECT id, name, email, city, score, created_at FROM {POSTGRES_TABLE} WHERE id = %s",
                        (lookup_id,),
                    )
                    cursor.fetchone()
        return time.perf_counter() - start

    with sqlite3.connect(SQLITE_PATH) as conn:
        cursor = conn.cursor()
        for _ in range(repetitions):
            cursor.execute(
                "SELECT id, name, email, city, score, created_at FROM records WHERE id = ?",
                (lookup_id,),
            )
            cursor.fetchone()
    return time.perf_counter() - start




def benchmark_sql_insert(rows: Iterable[Row]) -> float:
    start = time.perf_counter()
    if using_postgres():
        with psycopg.connect(get_sql_dsn()) as conn:
            with conn.cursor() as cursor:
                cursor.executemany(
                    f"INSERT INTO {POSTGRES_TABLE} (id, name, email, city, score, created_at) VALUES (%s, %s, %s, %s, %s, %s)",
                    (row.as_sql_params() for row in rows),
                )
            conn.commit()
        return time.perf_counter() - start

    with sqlite3.connect(SQLITE_PATH) as conn:
        conn.executemany(
            "INSERT INTO records (id, name, email, city, score, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (row.as_sql_params() for row in rows),
        )
        conn.commit()
    return time.perf_counter() - start


def chunked(values: list[int], chunk_size: int) -> Iterable[list[int]]:
    for start in range(0, len(values), chunk_size):
        yield values[start : start + chunk_size]


def benchmark_sql_delete(delete_ids: list[int]) -> float:
    start = time.perf_counter()
    if using_postgres():
        with psycopg.connect(get_sql_dsn()) as conn:
            with conn.cursor() as cursor:
                for batch in chunked(delete_ids, 1000):
                    placeholders = ", ".join("%s" for _ in batch)
                    cursor.execute(
                        f"DELETE FROM {POSTGRES_TABLE} WHERE id IN ({placeholders})",
                        batch,
                    )
            conn.commit()
        return time.perf_counter() - start

    with sqlite3.connect(SQLITE_PATH) as conn:
        for batch in chunked(delete_ids, 500):
            placeholders = ", ".join("?" for _ in batch)
            conn.execute(f"DELETE FROM records WHERE id IN ({placeholders})", batch)
        conn.commit()
    return time.perf_counter() - start


def create_mongo_client(require_real_mongodb: bool) -> tuple[Any, str]:
    try:
        client = MongoClient(MONGODB_URI, serverSelectionTimeoutMS=2000)
        client.admin.command("ping")
        return client, "mongodb"
    except Exception:
        if require_real_mongodb:
            raise RuntimeError(
                "MongoDB is not available at mongodb://localhost:27017. "
                "Start a real MongoDB server or run without --require-mongodb."
            )
        return mongomock.MongoClient(), "mongomock"


def setup_mongodb(client: Any, rows: Iterable[Row]) -> None:
    collection = client[MONGODB_DATABASE][MONGODB_COLLECTION]
    collection.drop()
    collection.create_index("id", unique=True)
    documents = [row.as_mongodb_doc() for row in rows]
    if documents:
        collection.insert_many(documents)


def prepare_databases(rows: Iterable[Row], mongo_client: Any) -> None:
    setup_sql(rows)
    setup_mongodb(mongo_client, rows)


def benchmark_mongodb_find_fixed(client: Any, lookup_id: int, repetitions: int) -> float:
    start = time.perf_counter()
    collection = client[MONGODB_DATABASE][MONGODB_COLLECTION]
    for _ in range(repetitions):
        collection.find_one({"id": lookup_id})
    return time.perf_counter() - start


def benchmark_mongodb_insert(client: Any, rows: Iterable[Row]) -> float:
    start = time.perf_counter()
    collection = client[MONGODB_DATABASE][MONGODB_COLLECTION]
    collection.insert_many([row.as_mongodb_doc() for row in rows])
    return time.perf_counter() - start


def benchmark_mongodb_delete(client: Any, delete_ids: list[int]) -> float:
    start = time.perf_counter()
    collection = client[MONGODB_DATABASE][MONGODB_COLLECTION]
    collection.delete_many({"id": {"$in": delete_ids}})
    return time.perf_counter() - start


def summarize(sql_seconds: float, mongodb_seconds: float) -> dict[str, object]:
    faster = "sql" if sql_seconds < mongodb_seconds else "mongodb"
    slower = "mongodb" if faster == "sql" else "sql"
    difference_ms = abs(sql_seconds - mongodb_seconds) * 1000
    return {
        "sql_ms": round(sql_seconds * 1000, 3),
        "mongodb_ms": round(mongodb_seconds * 1000, 3),
        "difference_ms": round(difference_ms, 3),
        "faster": faster,
        "slower": slower,
    }


def build_lookup_id(row_count: int, seed: int) -> int:
    rng = random.Random(seed)
    return rng.randint(1, row_count)


def build_delete_ids(row_count: int, delete_count: int) -> list[int]:
    if delete_count > row_count:
        raise ValueError("--ops cannot be greater than the seeded row count for delete operations")
    start_id = max(1, (row_count - delete_count) // 2)
    end_id = start_id + delete_count
    return list(range(start_id, end_id))


def write_results(results: dict[str, object]) -> None:
    with RESULTS_JSON_PATH.open("w", encoding="utf-8") as json_file:
        json.dump(results, json_file, indent=2)

    with RESULTS_CSV_PATH.open("w", encoding="utf-8", newline="") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(["benchmark", "sql_ms", "mongodb_ms", "difference_ms", "faster"])
        for name in ("find", "insert", "delete"):
            payload = cast(dict[str, object], results[name])
            writer.writerow(
                [
                    name,
                    payload["sql_ms"],
                    payload["mongodb_ms"],
                    payload["difference_ms"],
                    payload["faster"],
                ]
            )


def run_benchmark(
    row_count: int,
    lookup_count: int,
    insert_count: int,
    seed: int,
    require_real_mongodb: bool,
) -> dict[str, object]:
    seed_rows = build_rows(1, row_count)
    ensure_data_dir()

    mongo_client, mongo_backend = create_mongo_client(require_real_mongodb)
    lookup_id = build_lookup_id(row_count, seed)
    insert_rows = build_rows(row_count + 1, insert_count)
    delete_ids = build_delete_ids(row_count, insert_count)

    try:
        prepare_databases(seed_rows, mongo_client)
        sql_find_seconds = benchmark_sql_find_fixed(lookup_id, lookup_count)
        mongodb_find_seconds = benchmark_mongodb_find_fixed(mongo_client, lookup_id, lookup_count)

        prepare_databases(seed_rows, mongo_client)
        sql_insert_seconds = benchmark_sql_insert(insert_rows)
        prepare_databases(seed_rows, mongo_client)
        mongodb_insert_seconds = benchmark_mongodb_insert(mongo_client, insert_rows)

        prepare_databases(seed_rows, mongo_client)
        sql_delete_seconds = benchmark_sql_delete(delete_ids)
        prepare_databases(seed_rows, mongo_client)
        mongodb_delete_seconds = benchmark_mongodb_delete(mongo_client, delete_ids)

        results: dict[str, object] = {
            "metadata": {
                "row_count": row_count,
                "ops": lookup_count,
                "seed": seed,
                "find_mode": f"same indexed id repeated {lookup_count} times",
                "insert_mode": "one batch insert per database",
                "delete_mode": f"delete {insert_count} fixed ids from the seeded dataset",
                "sql_mode": "postgres",
                "sql_dsn": SQL_DSN,
                "mongodb_uri": MONGODB_URI,
                "mongodb_database": MONGODB_DATABASE,
                "mongodb_collection": MONGODB_COLLECTION,
                "mongodb_backend": mongo_backend,
                "indexed_lookup": True,
                "real_mongodb_required": require_real_mongodb,
            },
            "find": summarize(sql_find_seconds, mongodb_find_seconds),
            "insert": summarize(sql_insert_seconds, mongodb_insert_seconds),
            "delete": summarize(sql_delete_seconds, mongodb_delete_seconds),
        }
        write_results(results)
        return results
    finally:
        prepare_databases(seed_rows, mongo_client)
        mongo_client.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Benchmark SQL against MongoDB using the same dataset.")
    parser.add_argument("--rows", type=int, default=1_000_000, help="Initial number of rows to seed into both databases.")
    parser.add_argument(
        "--ops",
        type=int,
        default=int(os.getenv("BENCHMARK_OPS", "1000")),
        help="Number of repeated lookups, inserted rows, and deleted rows to benchmark.",
    )
    parser.add_argument("--seed", type=int, default=42, help="Random seed used to build lookup order.")
    parser.add_argument(
        "--sql-dsn",
        type=str,
        default=None,
        help="PostgreSQL DSN to use for SQL benchmarking. If omitted, SQL_DSN env var is used.",
    )
    parser.add_argument(
        "--require-mongodb",
        action="store_true",
        help="Fail if a real MongoDB server is not available locally instead of falling back to mongomock.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print setup details in addition to the timing results.",
    )
    return parser.parse_args()


def format_line(label: str, payload: dict[str, object]) -> str:
    return (
        f"{label}: SQL {payload['sql_ms']} ms | MongoDB {payload['mongodb_ms']} ms | "
        f"difference {payload['difference_ms']} ms | faster: {payload['faster']}"
    )


def main() -> None:
    args = parse_args()
    if args.ops <= 0:
        raise ValueError("--ops must be greater than 0")
    if args.ops > args.rows:
        raise ValueError("--ops cannot be greater than --rows")
    global SQL_DSN
    if args.sql_dsn is not None and args.sql_dsn.strip() != "":
        SQL_DSN = args.sql_dsn
    results = run_benchmark(args.rows, args.ops, args.ops, args.seed, args.require_mongodb)
    metadata = cast(dict[str, object], results["metadata"])

    if args.verbose:
        print(f"Seeded {args.rows} rows in each database.")
    print(format_line("find", cast(dict[str, object], results["find"])))
    print(format_line("insert", cast(dict[str, object], results["insert"])))
    print(format_line("delete", cast(dict[str, object], results["delete"])))
    if args.verbose:
        print(f"MongoDB backend: {metadata['mongodb_backend']}")
        print(f"Results written to {RESULTS_JSON_PATH}")
        print(f"CSV summary written to {RESULTS_CSV_PATH}")


if __name__ == "__main__":
    main()

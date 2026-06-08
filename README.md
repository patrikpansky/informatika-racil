# SQL vs NoSQL benchmark

This project benchmarks SQL against MongoDB (NoSQL) with the same seeded dataset.

The benchmark can run locally or in Docker. In Docker, PostgreSQL runs as the SQL side and MongoDB runs as the NoSQL side, so both databases are real server processes.

## What it does

- Creates 1,000 rows in each database by default
- Measures point lookups with the same indexed `id` access pattern on both databases
- Measures batch insert speed for additional rows
- Runs one direct comparison for each operation
- Writes the results to `data/benchmark_results.json` and `data/benchmark_results.csv`

## Run it

Paste this into PowerShell to run the benchmark and see the output in the terminal:

```powershell
C:/Users/patri/AppData/Local/Programs/Python/Python313/python.exe "c:\Users\patri\Documents\rac vol.2\benchmark_databases.py"
```

Optional arguments:

```powershell
C:/Users/patri/AppData/Local/Programs/Python/Python313/python.exe "c:\Users\patri\Documents\rac vol.2\benchmark_databases.py" --ops 1000
C:/Users/patri/AppData/Local/Programs/Python/Python313/python.exe "c:\Users\patri\Documents\rac vol.2\benchmark_databases.py" --ops 10000
```

You can choose only `1000` or `10000` for `--ops`.

The script prints the find and insert timings in the terminal and restores both databases back to the original seeded 1,000 rows when it finishes.

If MongoDB is running locally at `mongodb://localhost:27017`, the script uses it. If not, it falls back to an in-memory MongoDB-compatible client so the benchmark still runs.

If `SQL_DSN` is set, the SQL side uses PostgreSQL instead of SQLite.

The benchmark reads these environment variables when they are set:

- `MONGODB_URI`
- `SQL_DSN`
- `BENCHMARK_OPS`
- `LOOKUP_BATCH_SIZE`

`LOOKUP_BATCH_SIZE` is how many ids get grouped into one indexed lookup query. Bigger batches mean fewer round trips, so the benchmark runs faster; smaller batches mean more query calls. A value around `200` to `1000` is a good practical range.

For the most realistic comparison, run with a real MongoDB server:

```powershell
C:/Users/patri/AppData/Local/Programs/Python/Python313/python.exe "c:\Users\patri\Documents\rac vol.2\benchmark_databases.py" --require-mongodb
```

That mode fails fast if MongoDB is not available locally.

## Run in Docker

To run MongoDB in Docker and keep the benchmark runner in the same containerized environment:

```powershell
docker compose up --build benchmark
```

To change the workload, pass environment variables:

```powershell
docker compose run --rm -e BENCHMARK_OPS=100000 -e LOOKUP_BATCH_SIZE=1000 benchmark
```

The compose setup uses real PostgreSQL and MongoDB containers and sets `SQL_DSN` and `MONGODB_URI` automatically.

If you want Docker to stay quiet and only show the benchmark results, use the wrapper script in this folder:

```powershell
.\run_benchmark_docker.ps1 -Ops 100000 -LookupBatchSize 1000
```

## Output files

- `data/benchmark_sqlite.db`
- `data/benchmark_results.json`
- `data/benchmark_results.csv`

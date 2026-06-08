param(
    [int]$Ops = 1000,
    [int]$LookupBatchSize = 500
)

$env:BENCHMARK_OPS = $Ops
$env:LOOKUP_BATCH_SIZE = $LookupBatchSize

docker compose build benchmark *> $null
$output = docker compose run --rm -e BENCHMARK_OPS=$Ops -e LOOKUP_BATCH_SIZE=$LookupBatchSize benchmark 2>&1
$output | Where-Object { $_ -match '^(find:|insert:)' }
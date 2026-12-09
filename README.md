# Aeroplus

Aeroplus is an end-to-end airline operations data engineering pipeline that ingests raw flight CSV files, cleans and validates operational records, publishes partitioned Parquet datasets, and enables analytical SQL querying via DuckDB.

## Development environment

On Windows, all development commands run inside a Linux Docker container defined by `Dockerfile.dev` and `docker-compose.dev.yml` so compiled dependencies (`pandas`, `pyarrow`, `duckdb`, `black`) run without triggering host Application Control restrictions. Use `.\scripts\tasks.ps1` (`setup`, `test`, `lint`, `format`, `shell`) or run `docker compose -f docker-compose.dev.yml` directly.


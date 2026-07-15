"""Console-script entrypoints."""
from __future__ import annotations

import argparse

from rich.console import Console

from .config import settings
from .ingest import CONNECTORS
from .store import load_rows

console = Console()


def ingest_main() -> None:
    parser = argparse.ArgumentParser(description="Ingest a public dataset into DuckDB.")
    parser.add_argument("dataset", choices=list(CONNECTORS), help="dataset name")
    parser.add_argument("--region", default="11680", help="LAWD_CD region code")
    parser.add_argument("--ym", default="202406", help="deal year-month YYYYMM")
    args = parser.parse_args()

    connector = CONNECTORS[args.dataset]
    mode = "API" if settings.data_go_kr_key else "MOCK (no PUBDATA_DATA_GO_KR_KEY set)"
    console.print(f"[bold]Ingesting[/bold] {args.dataset} region={args.region} ym={args.ym} [{mode}]")

    rows = connector.fetch(region_code=args.region, deal_ym=args.ym)
    count = load_rows(connector.dataset, rows)
    console.print(f"[green]Loaded {count} rows into '{connector.dataset.name}' at {settings.duckdb_path}[/green]")


if __name__ == "__main__":
    ingest_main()

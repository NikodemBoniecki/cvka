"""One-time copy of the SQLite database into the PostgreSQL target set by DATABASE_URL.

Refuses to write into a target that already has rows, so it is safe to rerun.
Only active resume, job, queue, and application data is copied. The source is
read as one snapshot, but anything written to it after that is not copied: stop
the web app and MCP server before running, and until you switch over.

Run with ``uv run python -m app.scripts.copy_sqlite_to_postgres [--source path]``.
"""

import argparse
import asyncio
import logging
from pathlib import Path

from sqlalchemy import func, insert, select, text

from app.config import settings
from app.database import Database
from app.db_url import redact
from app.models import Base

logger = logging.getLogger(__name__)


class TargetNotEmptyError(RuntimeError):
    """The target already holds data; copying would mix two databases."""


async def copy_rows(source: Database, target: Database) -> dict[str, int]:
    """Copy every table from source to target in one locked target transaction.

    All source reads share one SQLite read transaction (a single snapshot), so a
    concurrent writer cannot make the tables disagree with each other.
    """
    source._ensure_initialized()
    target._ensure_initialized()
    if source.backend != "sqlite":
        raise ValueError("copy_rows requires a SQLite source database.")
    if source._async_engine is None or target._async_engine is None:
        raise ValueError("copy_rows needs initialized source and target databases.")
    tables = Base.metadata.sorted_tables
    counts: dict[str, int] = {}
    async with source._session() as src:
        # Pin every table read to one source snapshot. A single transaction is
        # essential because a SQLite writer may commit while this copy runs.
        await src.begin()
        await src.execute(text("BEGIN"))
        async with target._write_session() as dst:
            for table in tables:
                result = await dst.execute(select(func.count()).select_from(table))
                if result.scalar_one():
                    raise TargetNotEmptyError(
                        f"Target table {table.name} is not empty."
                    )
            for table in tables:
                result = await src.execute(select(table))
                rows = [dict(row) for row in result.mappings()]
                if rows:
                    await dst.execute(insert(table), rows)
                counts[table.name] = len(rows)
            await dst.commit()
    return counts


async def _close(*databases: Database) -> None:
    for database in databases:
        await database.close()


async def _run_copy(source_path: Path) -> dict[str, int]:
    if not settings.database_url:
        raise SystemExit("Set DATABASE_URL to the PostgreSQL target first.")
    if not source_path.is_file():
        raise SystemExit(f"SQLite database not found: {source_path}")
    source = Database(db_path=source_path)
    target = Database(url=settings.database_url, schema=settings.database_schema)
    try:
        return await copy_rows(source, target)
    finally:
        await _close(source, target)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", type=Path, default=settings.sqlite_path)
    args = parser.parse_args()
    if not settings.database_url:
        raise SystemExit("Set DATABASE_URL to the PostgreSQL target first.")
    try:
        counts = asyncio.run(_run_copy(args.source))
    except TargetNotEmptyError as e:
        raise SystemExit(str(e)) from e
    logger.info("Copied %s into %s", counts, redact(settings.database_url))


if __name__ == "__main__":
    main()

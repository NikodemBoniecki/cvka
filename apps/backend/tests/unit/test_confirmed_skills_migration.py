"""Existing resumes retain their contents when candidate attestations are added."""

from pathlib import Path

from app.db_engine import init_models_sync, make_sync_engine


def test_confirmed_skills_migration_is_idempotent(tmp_path: Path) -> None:
    engine = make_sync_engine(tmp_path / "legacy.db")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE resumes ("
                "resume_id TEXT PRIMARY KEY, content TEXT, is_master BOOLEAN, "
                "is_default_master BOOLEAN NOT NULL DEFAULT 0, "
                "created_at TEXT, updated_at TEXT)"
            )
            connection.exec_driver_sql(
                "INSERT INTO resumes (resume_id, content, is_master) "
                "VALUES ('master', 'original CV', 1)"
            )

        init_models_sync(engine)
        init_models_sync(engine)

        with engine.begin() as connection:
            names = [
                column["name"]
                for column in connection.exec_driver_sql(
                    "PRAGMA table_info(resumes)"
                ).mappings()
            ]
            row = connection.exec_driver_sql(
                "SELECT content, confirmed_skills FROM resumes WHERE resume_id = 'master'"
            ).one()
        assert names.count("confirmed_skills") == 1
        assert row == ("original CV", None)
    finally:
        engine.dispose()

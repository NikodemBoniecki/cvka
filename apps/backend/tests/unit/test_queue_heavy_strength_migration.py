"""Queued Heavy jobs from older databases retain their safe default."""

from pathlib import Path

from app.db_engine import init_models_sync, make_sync_engine


def test_queue_heavy_strength_migration_is_idempotent(tmp_path: Path) -> None:
    engine = make_sync_engine(tmp_path / "legacy.db")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE queue_items ("
                "item_id TEXT PRIMARY KEY, resume_id TEXT, job_description TEXT, "
                "status TEXT, prompt_id TEXT)"
            )
            connection.exec_driver_sql(
                "INSERT INTO queue_items (item_id, resume_id, job_description, "
                "status, prompt_id) VALUES ('old', 'resume', 'offer', 'pending', 'heavy')"
            )

        init_models_sync(engine)
        init_models_sync(engine)

        with engine.begin() as connection:
            columns = (
                connection.exec_driver_sql("PRAGMA table_info(queue_items)")
                .mappings()
                .all()
            )
            strength = connection.exec_driver_sql(
                "SELECT heavy_strength FROM queue_items WHERE item_id = 'old'"
            ).scalar_one()
            answers = connection.exec_driver_sql(
                "SELECT heavy_answers FROM queue_items WHERE item_id = 'old'"
            ).scalar_one()
        assert [column["name"] for column in columns].count("heavy_strength") == 1
        assert [column["name"] for column in columns].count("heavy_answers") == 1
        assert strength == "safe"
        assert answers is None
    finally:
        engine.dispose()

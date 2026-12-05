"""Account ownership stays inside the tenant active at the database seam."""

import pytest

from app.database import Database
from app.tenancy import reset_tenant_id, set_tenant_id


@pytest.mark.asyncio
async def test_resume_and_job_reads_are_isolated_by_owner(tmp_path) -> None:
    database = Database(db_path=tmp_path / "tenant.db")
    try:
        owner_a = set_tenant_id("account-a")
        resume_a = await database.create_resume("private resume A", is_master=True)
        job_a = await database.create_job("private job A", resume_a["resume_id"])
        reset_tenant_id(owner_a)

        owner_b = set_tenant_id("account-b")
        assert await database.get_resume(resume_a["resume_id"]) is None
        assert await database.get_job(job_a["job_id"]) is None
        assert await database.list_resumes() == []
        resume_b = await database.create_resume("private resume B", is_master=True)
        assert resume_b["resume_id"] != resume_a["resume_id"]
        assert await database.get_master_resume() == resume_b
        reset_tenant_id(owner_b)

        legacy = await database.list_resumes()
        assert legacy == []
    finally:
        await database.close()

"""Schemas for importing job offers from supported public pages."""

from pydantic import BaseModel, Field


class JobUrlImportRequest(BaseModel):
    """A public job-offer URL to import into the tailoring queue."""

    url: str = Field(min_length=1, max_length=2048)


class JobUrlImportResponse(BaseModel):
    """Extracted job data ready to review and add to the queue."""

    source_url: str
    job_description: str
    role: str = ""
    company: str = ""
    job_req_id: str = ""

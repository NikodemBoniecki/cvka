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


class JobSearchImportRequest(BaseModel):
    """A filtered search URL from Pracuj.pl or OLX Praca."""

    url: str = Field(min_length=1, max_length=2048)


class JobSearchOffer(BaseModel):
    """One offer found on a supported portal search page."""

    source_url: str
    role: str
    company: str = ""
    location: str = ""
    summary: str = ""
    already_in_cvka: bool = False
    cvka_status: str | None = None


class JobSearchImportResponse(BaseModel):
    """Offers and availability details from a filtered portal search."""

    offers: list[JobSearchOffer]
    total_count: int
    partial: bool = False
    warning: str | None = None
    blocked_page: int | None = None
    http_status: int | None = None


class SavedJobOfferRequest(BaseModel):
    """An offer selected from search results for later tailoring."""

    source_url: str = Field(min_length=1, max_length=2048)
    summary: str = Field(default="", max_length=500)


class SavedJobOfferResponse(BaseModel):
    """A persisted offer waiting to be prepared for tailoring."""

    job_id: str
    source_url: str
    job_description: str
    role: str = ""
    company: str = ""
    job_req_id: str = ""
    summary: str = ""
    created_at: str

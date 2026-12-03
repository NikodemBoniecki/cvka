"""Deterministic checks before rendering a resume PDF."""

from __future__ import annotations

import copy
import re
from typing import Any

_HR_SUFFIX = re.compile(r"\s*\((?:m\s*/\s*w|k\s*/\s*m|f\s*/\s*m)[^)]*\)", re.I)
_BAD_PROFILE_DOMAIN = re.compile(r"(?:github\.com|linkedin\.com)(?![/\s?#:]|$)", re.I)


def prepare_pdf_resume(data: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Clean a headline and identify links that need user correction."""
    result = copy.deepcopy(data)
    issues: list[str] = []
    info = result.get("personalInfo")
    if isinstance(info, dict):
        title = info.get("title")
        if isinstance(title, str):
            info["title"] = _HR_SUFFIX.sub("", title).strip()
        for field in ("github", "linkedin", "website"):
            value = info.get(field)
            if isinstance(value, str) and _BAD_PROFILE_DOMAIN.search(value):
                issues.append(field)
    for project in result.get("personalProjects", []):
        if not isinstance(project, dict):
            continue
        for field in ("github", "website"):
            value = project.get(field)
            if isinstance(value, str) and _BAD_PROFILE_DOMAIN.search(value):
                issues.append(f"project {project.get('name', '')}: {field}")
    return result, issues

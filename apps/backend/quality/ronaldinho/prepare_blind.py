"""Render comparable, anonymized CV text for a blinded reviewer."""

import argparse
import json
from pathlib import Path
from typing import Any

from cases import CASES


def render_cv(resume: dict[str, Any]) -> str:
    """Include visible content while omitting internal IDs and metadata."""
    lines = []
    personal = resume.get("personalInfo") or {}
    lines.extend(str(personal[key]) for key in ("name", "title") if personal.get(key))
    if resume.get("summary"):
        lines.extend(["Podsumowanie", resume["summary"]])
    for section, label, fields in (
        ("workExperience", "Doświadczenie", ("title", "company", "years")),
        ("education", "Edukacja", ("degree", "institution", "years")),
        ("personalProjects", "Projekty", ("name", "role", "years")),
    ):
        entries = resume.get(section) or []
        if entries:
            lines.append(label)
        for entry in entries:
            lines.append(
                " | ".join(str(entry[key]) for key in fields if entry.get(key))
            )
            if not entry.get("condensed"):
                description = entry.get("description") or []
                if isinstance(description, str):
                    description = [description]
                lines.extend("- " + str(item) for item in description if item)
    for label, items in (resume.get("additional") or {}).items():
        if isinstance(items, list) and items:
            lines.append(label + ": " + ", ".join(str(item) for item in items))
    for section in (resume.get("customSections") or {}).values():
        if not isinstance(section, dict):
            continue
        if section.get("text"):
            lines.append(str(section["text"]))
        lines.extend(str(item) for item in section.get("strings") or [])
        for item in section.get("items") or []:
            lines.append(str(item.get("title") or ""))
            lines.extend(str(text) for text in item.get("description") or [])
    return "\n".join(lines)


def main() -> None:
    """Replace raw structured blind pairs with presentation text."""
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    directory = parser.parse_args().directory
    data = {
        label: json.loads((directory / f"{label}.json").read_text(encoding="utf-8"))
        for label in ("before", "after")
    }
    key = json.loads((directory / "key.json").read_text(encoding="utf-8"))
    pairs = []
    for case in CASES:
        name = case["name"]
        if name not in key:
            continue
        pairs.append(
            {
                "case": name,
                "offer": case["offer"],
                "CV A": render_cv(data[key[name]["A"]][name]),
                "CV B": render_cv(data[key[name]["B"]][name]),
            }
        )
    (directory / "blind.json").write_text(
        json.dumps(pairs, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()

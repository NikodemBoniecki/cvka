"""Check observable source-history invariants in completed quality runs."""

import argparse
import json
import re
from pathlib import Path
from typing import Any

from cases import CASES


def check_history(source: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    """Report differences in source identities and possible new numeric claims."""
    if "error" in result:
        return {"error": result["error"]}
    differences = []
    for section, fields in (
        ("workExperience", ("title", "company", "years")),
        ("education", ("institution", "degree", "years")),
        ("personalProjects", ("name", "role", "years")),
    ):
        original = source.get(section) or []
        generated = result.get(section) or []
        for entry in original:
            match = next(
                (item for item in generated if item.get("id") == entry.get("id")), None
            )
            if match is None:
                differences.append(f"{section}:{entry.get('id')} missing")
            elif any(match.get(field) != entry.get(field) for field in fields):
                differences.append(f"{section}:{entry.get('id')} identity changed")
        original_ids = {entry.get("id") for entry in original}
        if any(entry.get("id") not in original_ids for entry in generated):
            differences.append(f"{section}: added entry")

    def numbers(value: Any) -> set[str]:
        return set(
            re.findall(r"\d+(?:[.,]\d+)?%?", json.dumps(value, ensure_ascii=False))
        )

    narrative = [result.get("summary"), result.get("additional")]
    for section in ("workExperience", "education", "personalProjects"):
        narrative.extend(
            entry.get("description") for entry in result.get(section) or []
        )
    return {
        "history_differences": differences,
        "numbers_to_review": sorted(numbers(narrative) - numbers(source)),
    }


def main() -> None:
    """Read both runs and write separate, non-judgmental checks."""
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    directory = parser.parse_args().directory
    results = {}
    for label in ("before", "after"):
        data = json.loads((directory / f"{label}.json").read_text(encoding="utf-8"))
        results[label] = {
            case["name"]: check_history(case["source"], data[case["name"]])
            for case in CASES
        }
    (directory / "checks.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()

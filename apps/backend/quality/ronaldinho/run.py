"""Compare two CVKA writers using the same Codex CLI model and synthetic inputs.

Run from the changed backend with:
    python quality/ronaldinho/run.py --baseline BACKEND_PATH --output OUTPUT_PATH
The CLI must already be signed in. No candidate data from the application is read.
"""

import argparse
import asyncio
import copy
import json
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from cases import CASES


def write_json(path: Path, value: Any) -> None:
    """Write UTF-8 JSON for reproducible inspection."""
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def codex_json(prompt: str, system_prompt: str) -> dict[str, Any]:
    """Use the same signed-in CLI model for every completion."""
    executable = shutil.which("codex")
    if not executable:
        raise RuntimeError("Codex CLI is required")
    with tempfile.TemporaryDirectory(prefix="cvka-quality-") as directory:
        output = Path(directory) / "answer.json"
        request = (
            "Do not use tools. Return only the requested JSON object, without markdown.\n"
            + system_prompt
            + "\n\n"
            + prompt
        )
        command = [
            executable,
            "exec",
            "--ephemeral",
            "--sandbox",
            "read-only",
            "--skip-git-repo-check",
            "-C",
            directory,
            "-c",
            'model_reasoning_effort="medium"',
            "-o",
            str(output),
            "-",
        ]
        completed = subprocess.run(
            command,
            input=request,
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=240,
            check=False,
        )
        if completed.returncode or not output.exists():
            raise RuntimeError("Codex completion failed: " + completed.stderr[-1500:])
        response = json.loads(output.read_text(encoding="utf-8"))
        if not isinstance(response, dict):
            raise ValueError("Completion must be a JSON object")
        return response


async def worker(output: Path, selected: str | None = None) -> None:
    """Run the actual writer from the backend in the current directory."""
    sys.path.insert(0, str(Path.cwd()))
    from app.schemas.models import ResumeData
    from app.services import heavy_plus_rewrite

    limiter = asyncio.Semaphore(3)

    async def completion(**kwargs: Any) -> dict[str, Any]:
        async with limiter:
            response = await asyncio.to_thread(
                codex_json, kwargs["prompt"], kwargs.get("system_prompt", "")
            )
        validator = kwargs.get("response_validator")
        return validator(response) if validator else response

    heavy_plus_rewrite.complete_json = completion
    try:
        from app.services import ronaldinho_audit
    except ImportError:
        pass
    else:
        ronaldinho_audit.complete_json = completion

    async def run_case(case: dict[str, Any]) -> tuple[str, Any]:
        source = ResumeData.model_validate(copy.deepcopy(case["source"])).model_dump()
        analysis = {
            "hard_must_have": [case["offer"]],
            "responsibilities_and_business_goal": [case["offer"]],
        }
        try:
            result = await heavy_plus_rewrite.rewrite_ronaldinho(
                source, case["offer"], analysis, case["answers"], case["language"], None
            )
            print("Completed", case["name"], flush=True)
            return case["name"], result
        except Exception as error:
            print("Failed", case["name"], type(error).__name__, flush=True)
            return case["name"], {"error": str(error)}

    cases = [case for case in CASES if selected is None or case["name"] == selected]
    results = dict(await asyncio.gather(*(run_case(case) for case in cases)))
    write_json(output, results)


def compare(baseline: Path, output: Path) -> None:
    """Run both versions and prepare randomly ordered pairs for an independent judge."""
    output.mkdir(parents=True, exist_ok=True)
    script = Path(__file__).resolve()
    current = Path.cwd()
    for label, root in (("before", baseline.resolve()), ("after", current)):
        subprocess.run(
            [
                sys.executable,
                str(script),
                "--worker",
                "--output",
                str(output / f"{label}.json"),
            ],
            cwd=root,
            check=True,
        )
    assemble(output)


def assemble(output: Path) -> None:
    """Prepare a fresh blind key after a run or a single-case retry."""
    before = json.loads((output / "before.json").read_text(encoding="utf-8"))
    after = json.loads((output / "after.json").read_text(encoding="utf-8"))
    randomizer = random.Random(20261215)
    blind, key = [], {}
    for case in CASES:
        name = case["name"]
        if "error" in before[name] or "error" in after[name]:
            continue
        versions = [("before", before[name]), ("after", after[name])]
        randomizer.shuffle(versions)
        key[name] = {
            letter: version for letter, (version, _) in zip(("A", "B"), versions)
        }
        blind.append(
            {
                "case": name,
                "offer": case["offer"],
                "CV A": versions[0][1],
                "CV B": versions[1][1],
            }
        )
    write_json(output / "blind.json", blind)
    write_json(output / "key.json", key)


def main() -> None:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--assemble", action="store_true")
    parser.add_argument("--case", choices=[case["name"] for case in CASES])
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.assemble:
        assemble(args.output.resolve())
    elif args.worker:
        asyncio.run(worker(args.output.resolve(), args.case))
    elif args.baseline:
        compare(args.baseline, args.output.resolve())
    else:
        parser.error("--baseline is required")


if __name__ == "__main__":
    main()

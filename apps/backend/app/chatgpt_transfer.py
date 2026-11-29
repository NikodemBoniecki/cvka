"""Move one ChatGPT plan session to a self-hosted CVKA VM over SSH.

The local export is streamed to stdout and should be piped directly to SSH;
the VM imports it into its own Fernet-encrypted credential store. The VM's
``ext_agent_host_id`` is retained (or created) rather than copied from the
local machine.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from typing import Any, TextIO

from app import chatgpt_auth

_TRANSFER_FIELDS = (
    "issuer",
    "subject",
    "email",
    "client_id",
    "id_token",
    "access_token",
    "refresh_token",
    "token_type",
    "expires_in",
    "scopes",
    "saved_at",
)
_MAX_TRANSFER_BYTES = 128_000


class TransferError(Exception):
    """A credential transfer could not be safely completed."""


async def export_record(stdout: TextIO) -> None:
    """Write a connected session to a pipe without writing a credential file."""
    if stdout.isatty():
        raise TransferError(
            "Refusing to print ChatGPT credentials to a terminal; pipe this "
            "command directly to SSH."
        )
    async with chatgpt_auth.credentials_lock():
        record = chatgpt_auth.load_record()
        if not chatgpt_auth.is_connected():
            raise TransferError(
                "This CVKA is not connected to a ChatGPT plan. Sign in locally first."
            )
    payload = {field: record.get(field) for field in _TRANSFER_FIELDS}
    payload = {key: value for key, value in payload.items() if value is not None}
    stdout.write(json.dumps(payload, separators=(",", ":")))


def _validated_transfer_record(stdin: TextIO) -> dict[str, Any]:
    raw = stdin.read(_MAX_TRANSFER_BYTES + 1)
    if len(raw) > _MAX_TRANSFER_BYTES:
        raise TransferError("Credential transfer input is too large.")
    try:
        imported = json.loads(raw)
    except json.JSONDecodeError as error:
        raise TransferError("Credential transfer input is not valid JSON.") from error
    if not isinstance(imported, dict):
        raise TransferError("Credential transfer input must be a JSON object.")

    required_text = ("subject", "client_id", "access_token", "refresh_token")
    if any(
        not isinstance(imported.get(field), str) or not imported[field]
        for field in required_text
    ):
        raise TransferError(
            "Credential transfer is missing required ChatGPT session fields."
        )
    scopes = imported.get("scopes")
    if not isinstance(scopes, list) or chatgpt_auth.PLAN_SCOPE not in scopes:
        raise TransferError(
            "Credential transfer does not include ChatGPT plan permission."
        )
    if not isinstance(imported.get("saved_at"), (int, float)):
        raise TransferError("Credential transfer has no valid token timestamp.")
    return {field: imported[field] for field in _TRANSFER_FIELDS if field in imported}


async def import_record(stdin: TextIO, stdout: TextIO) -> None:
    """Import one account, keeping the VM's own stable host ID."""
    imported = _validated_transfer_record(stdin)
    async with chatgpt_auth.credentials_lock():
        current = chatgpt_auth.load_record()
        if (
            chatgpt_auth.is_connected()
            and current.get("subject")
            and current["subject"] != imported["subject"]
        ):
            raise TransferError(
                "This CVKA already has a different connected ChatGPT account. "
                "Disconnect it before importing another account."
            )

        host_id = current.get("ext_agent_host_id")
        if not isinstance(host_id, str) or not host_id:
            host_id = f"urn:uuid:{uuid.uuid4()}"
        for field in _TRANSFER_FIELDS:
            current.pop(field, None)
        current.update(imported)
        current["ext_agent_host_id"] = host_id
        current.pop("plan_declined", None)
        chatgpt_auth.save_record(current)
    stdout.write("ChatGPT plan credentials imported and encrypted on this CVKA VM.\n")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cvka-chatgpt-transfer",
        description=(
            "Transfer a single ChatGPT plan session to a self-hosted CVKA VM."
        ),
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser(
        "export",
        help="stream the local connected session to stdout for an SSH pipe",
    )
    commands.add_parser(
        "import",
        help="read a session from stdin and encrypt it in this CVKA installation",
    )
    return parser


async def _run(command: str) -> None:
    if command == "export":
        await export_record(sys.stdout)
    else:
        await import_record(sys.stdin, sys.stdout)


def main() -> int:
    """Run the transfer subcommand."""
    args = _build_parser().parse_args()
    try:
        asyncio.run(_run(args.command))
    except TransferError as error:
        print(f"cvka-chatgpt-transfer: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

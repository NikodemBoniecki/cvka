"""Google administrator access comes only from the server allowlist."""

import pytest

from app.routers.auth import is_allowlisted_google_identity


def test_admin_google_emails_is_loaded_from_server_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.config import Settings

    monkeypatch.setenv(
        "ADMIN_GOOGLE_EMAILS", "nikodemboniecki1@gmail.com,second@example.com"
    )

    assert (
        Settings(_env_file=None).admin_google_emails
        == "nikodemboniecki1@gmail.com,second@example.com"
    )


@pytest.mark.parametrize(
    ("provider", "email", "expected"),
    [
        ("google", "nikodemboniecki1@gmail.com", True),
        ("google", "NIKODEMBONIECKI1@GMAIL.COM", True),
        ("linkedin", "nikodemboniecki1@gmail.com", False),
        ("google", "someone-else@gmail.com", False),
        (None, "nikodemboniecki1@gmail.com", False),
        ("google", None, False),
    ],
)
def test_admin_allowlist_requires_matching_google_identity(
    monkeypatch: pytest.MonkeyPatch,
    provider: str | None,
    email: str | None,
    expected: bool,
) -> None:
    from app.config import settings

    monkeypatch.setattr(settings, "admin_google_emails", "nikodemboniecki1@gmail.com")

    assert is_allowlisted_google_identity(provider, email) is expected

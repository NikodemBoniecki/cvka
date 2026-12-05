"""Request-scoped ownership for every user document in the shared database."""

from contextvars import ContextVar, Token

from sqlalchemy import String, event
from sqlalchemy.orm import Mapped, Session, mapped_column, with_loader_criteria


class TenantOwned:
    """Mixin for rows whose contents belong to one account."""

    user_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)


_tenant_id: ContextVar[str | None] = ContextVar("cvka_tenant_id", default=None)
_session_cookie: ContextVar[str | None] = ContextVar(
    "cvka_session_cookie", default=None
)
_UNSCOPED = "__cvka_internal_unscoped__"


def current_tenant_id() -> str | None:
    """Return the active owner; ``None`` addresses pre-auth local data."""
    return _tenant_id.get()


def set_tenant_id(user_id: str | None) -> Token[str | None]:
    """Set the owner for a request or background operation."""
    return _tenant_id.set(user_id)


def reset_tenant_id(token: Token[str | None]) -> None:
    """Restore the previous owner after an operation."""
    _tenant_id.reset(token)


def current_session_cookie() -> str | None:
    """Return the browser session token associated with the active request."""
    return _session_cookie.get()


def set_session_cookie(value: str | None) -> Token[str | None]:
    """Set the browser session token while processing an authenticated request."""
    return _session_cookie.set(value)


def reset_session_cookie(token: Token[str | None]) -> None:
    """Restore the previous browser session token after a request."""
    _session_cookie.reset(token)


def unscoped_tenant_id() -> str:
    """Internal worker scope used only to claim the next tenant queue item."""
    return _UNSCOPED


@event.listens_for(Session, "do_orm_execute")
def _scope_tenant_rows(execute_state: object) -> None:
    """Add owner predicates to ORM reads and bulk writes at the session seam."""
    if not getattr(execute_state, "is_orm_statement", False):
        return
    tenant_id = current_tenant_id()
    if tenant_id == _UNSCOPED:
        return
    criterion = with_loader_criteria(
        TenantOwned,
        lambda row: row.user_id.is_(None),
        include_aliases=True,
        track_closure_variables=True,
    )
    if tenant_id is not None:
        criterion = with_loader_criteria(
            TenantOwned,
            lambda row: row.user_id == tenant_id,
            include_aliases=True,
            track_closure_variables=True,
        )
    execute_state.statement = execute_state.statement.options(criterion)  # type: ignore[attr-defined]


@event.listens_for(Session, "before_flush")
def _assign_tenant_id(
    session: Session, _flush_context: object, _instances: object
) -> None:
    """Stamp newly created owned rows with the active tenant."""
    tenant_id = current_tenant_id()
    if tenant_id in (None, _UNSCOPED):
        return
    for row in session.new:
        if isinstance(row, TenantOwned):
            row.user_id = tenant_id

"""Request dependencies: context, database session, signed-in user and role checks."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..context import AppContext
from ..models import Role, User
from ..security import COOKIE_NAME, read_token


def get_ctx(request: Request) -> AppContext:
    return request.app.state.ctx


def get_session(ctx: AppContext = Depends(get_ctx)) -> Iterator[Session]:
    """One transaction per request. Routes take it with scope="function", so it is committed
    before the response leaves: with the default scope the commit runs after the response is
    sent, and the browser's next request (refreshing what it just changed) could read the old
    state."""
    with ctx.db.session() as s:
        yield s


# Shared by every route: one transaction per request, committed before the response is sent.
SESSION = Depends(get_session, scope="function")


def current_user(request: Request, ctx: AppContext = Depends(get_ctx),
                 s: Session = SESSION) -> User:
    token = request.cookies.get(COOKIE_NAME)
    user_id = read_token(token, ctx.settings.session_secret.get_secret_value()) if token else None
    user = s.get(User, user_id) if user_id else None
    if user is None or not user.active:
        raise HTTPException(401, "Please sign in.")
    return user


def manager(user: User = Depends(current_user)) -> User:
    """Only managers may change templates and delete data. Enforced here, on the server."""
    if user.role != Role.manager:
        raise HTTPException(403, "Only a manager can do this.")
    return user

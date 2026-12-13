"""Authentication and strict workspace/user isolation."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from fastapi import Depends, Header, HTTPException, Query, status

from .config import Settings, get_settings
from .db import PharmaNexDB
from .models import UserContext


DEMO_USERS: dict[str, UserContext] = {
    "demo-researcher": UserContext(
        user_id="demo-researcher",
        workspace_id="ws-pharmanex-alpha",
        display_name="Dr. Maya Lin (Formulation)",
        role="researcher",
    ),
    "demo-analyst": UserContext(
        user_id="demo-analyst",
        workspace_id="ws-pharmanex-beta",
        display_name="Alex Rivera (Market & Patent)",
        role="analyst",
    ),
}


def create_signed_token(user: UserContext, secret: str) -> str:
    payload = json.dumps(user.model_dump(), separators=(",", ":")).encode("utf-8")
    b64 = base64.urlsafe_b64encode(payload).decode("ascii")
    sig = hmac.new(secret.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def verify_signed_token(token: str, secret: str) -> UserContext | None:
    try:
        b64, sig = token.split(".", 1)
        expected = hmac.new(secret.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        raw = base64.urlsafe_b64decode(b64.encode("ascii"))
        return UserContext.model_validate(json.loads(raw))
    except Exception:
        return None


def resolve_user_context(
    authorization: str | None = Header(default=None),
    x_demo_user: str | None = Header(default=None),
    demo_user: str | None = Query(default=None),
    token: str | None = Query(default=None),
    settings: Settings = Depends(get_settings),
) -> UserContext:
    """
    Resolve the authenticated caller from bearer token or controlled demo header/query.
    Never trusts user_id inside request bodies (PRD Section 11.4).
    """
    bearer = None
    if authorization and authorization.lower().startswith("bearer "):
        bearer = authorization[7:].strip()
    raw_token = bearer or token
    if raw_token:
        ctx = verify_signed_token(raw_token, settings.auth_secret)
        if ctx is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired workspace token.",
            )
        return ctx

    if settings.demo_mode:
        chosen = x_demo_user or demo_user or "demo-researcher"
        if chosen in DEMO_USERS:
            return DEMO_USERS[chosen]
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Unknown demo account '{chosen}'.",
        )

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required for private workspaces.",
    )


def ensure_user_seeded(db: PharmaNexDB, user: UserContext) -> UserContext:
    db.ensure_user_workspace(
        user_id=user.user_id,
        workspace_id=user.workspace_id,
        display_name=user.display_name,
        role=user.role,
    )
    return user

"""Signed access tokens (JWT, HS256): subject, roles, issue and expiry times, a unique id.

Roles are inside the token so every request is authorised without a database read; a token expires after
`token_ttl_minutes`. The signing secret comes from AEGISOPS_AUTH_SECRET (never from code).
"""

import secrets
from datetime import UTC, datetime, timedelta

import jwt

from aegisops.domain.enums import Role
from aegisops.domain.models import Actor

ALGORITHM = "HS256"
ISSUER = "aegisops"


class TokenError(Exception):
    pass


def issue(user: str, roles: list[Role], secret: str, ttl_minutes: int) -> tuple[str, datetime]:
    now = datetime.now(UTC)
    expires = now + timedelta(minutes=ttl_minutes)
    claims = {
        "sub": user,
        "roles": [r.value for r in roles],
        "iat": now,
        "exp": expires,
        "iss": ISSUER,
        "jti": secrets.token_hex(8),
    }
    return jwt.encode(claims, secret, algorithm=ALGORITHM), expires


def verify(token: str, secret: str) -> Actor:
    try:
        claims = jwt.decode(
            token, secret, algorithms=[ALGORITHM], issuer=ISSUER, options={"require": ["exp", "sub", "iss"]}
        )
    except jwt.ExpiredSignatureError:
        raise TokenError("Your session has expired; sign in again") from None
    except jwt.PyJWTError:
        raise TokenError("Invalid token") from None
    try:
        roles = [Role(r) for r in claims.get("roles", [])]
    except ValueError:
        raise TokenError("Invalid token") from None
    return Actor(id=str(claims["sub"]), kind="user", roles=roles or [Role.VIEWER])

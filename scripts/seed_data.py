"""Creates the user accounts (and roles) AegisOps needs to start.

Passwords come from the environment (AEGISOPS_SEED_<USER>_PASSWORD) or are generated. Generated passwords
are written once to data/initial-passwords.txt (readable by you only); they are never printed or logged.

    uv run python scripts/seed_data.py
"""

import asyncio
import os
import secrets
from pathlib import Path

from aegisops.core.config import get_settings
from aegisops.database.session import make_engine, make_sessions
from aegisops.domain.enums import Role
from aegisops.security.users import PgUsers

USERS = [
    ("admin", "Administrator", [Role.ADMIN]),
    ("ops.amina", "Amina (operator)", [Role.OPERATOR]),
    ("lead.omar", "Omar (approver)", [Role.APPROVER]),
    ("guest", "Guest (viewer)", [Role.VIEWER]),
    ("evaluator.approver", "Evaluation approver", [Role.APPROVER]),
]
OUT = Path(__file__).resolve().parents[1] / "data" / "initial-passwords.txt"


async def main() -> None:
    settings = get_settings()
    if settings.database_url is None:
        raise SystemExit("Set AEGISOPS_DATABASE_URL (make start) before seeding")
    engine = make_engine(settings.database_url.get_secret_value())
    users = PgUsers(make_sessions(engine))
    generated = []
    try:
        for name, display, roles in USERS:
            env = f"AEGISOPS_SEED_{name.upper().replace('.', '_')}_PASSWORD"
            existing = await users.get(name)
            password = os.environ.get(env)
            if existing and not password:
                continue  # keep the password the person already has
            if not password:
                password = secrets.token_urlsafe(18)
                generated.append(f"{name}\t{password}")
            await users.upsert(name, display, roles, password)
    finally:
        await engine.dispose()
    if generated:
        OUT.parent.mkdir(exist_ok=True)
        OUT.write_text("username\tpassword (change after first sign-in)\n" + "\n".join(generated) + "\n")
        OUT.chmod(0o600)
        print(f"{len(generated)} account(s) created; passwords written to {OUT} (owner-only)")
    else:
        print("Accounts already exist; nothing changed")


if __name__ == "__main__":
    asyncio.run(main())

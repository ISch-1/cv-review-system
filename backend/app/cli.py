"""Administration: `python -m app.cli create-user EMAIL NAME ROLE` (asks for the password)."""

from __future__ import annotations

import argparse
import getpass

from sqlalchemy import select

from .config import get_settings
from .db import Database
from .models import Role, User
from .security import hash_password


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create-user", help="create a user or reset their password")
    create.add_argument("email")
    create.add_argument("name")
    create.add_argument("role", choices=[r.value for r in Role])
    args = parser.parse_args()

    password = getpass.getpass("Password: ")
    if len(password) < 12:
        raise SystemExit("Use at least 12 characters.")
    db = Database(get_settings().database_url)
    db.create_all()
    with db.session() as s:
        email = args.email.strip().lower()
        user = s.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email, name=args.name, role=Role(args.role), password_hash="")
            s.add(user)
        user.name, user.role = args.name, Role(args.role)
        user.password_hash = hash_password(password)
    print(f"User {email} saved as {args.role}.")


if __name__ == "__main__":
    main()

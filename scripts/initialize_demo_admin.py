"""One-time interactive initialization of an existing demo admin password."""

from __future__ import annotations

import argparse
import getpass

from backend.auth import hash_password
from backend.database import SessionLocal
from backend.models import User


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--user-id", type=int, required=True)
    args = parser.parse_args()

    password = getpass.getpass("New admin password: ")
    confirmation = getpass.getpass("Confirm new admin password: ")
    if len(password) < 8:
        raise SystemExit("Password must be at least 8 characters.")
    if password != confirmation:
        raise SystemExit("Passwords did not match.")

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.user_id == args.user_id).first()
        if user is None:
            raise SystemExit("Designated user was not found.")
        if user.role != "admin":
            raise SystemExit("Designated user is not an admin.")

        user.password_hash = hash_password(password)
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()

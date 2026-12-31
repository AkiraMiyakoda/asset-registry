import getpass
import sys
import warnings
from uuid import uuid4

from sqlalchemy import Engine, text

from app.auth.security import HASH, normalize_email, normalize_name, validate_password
from app.auth.service import audit
from app.persistence.database import DatabaseSettings, MigrationTimeouts, create_database_engine

BOOTSTRAP_LOCK = 414802118


def create_admin(engine: Engine, email: str, name: str, password_hash: str) -> bool:
    with engine.begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": BOOTSTRAP_LOCK})
        if conn.scalar(text("SELECT EXISTS (SELECT 1 FROM asset_registry.users)")):
            return False
        user_id = uuid4()
        token = uuid4()
        conn.execute(
            text("""
            INSERT INTO asset_registry.users
            (edit_token,id,email,display_name,role,password_hash,is_active,created_at,updated_at)
            VALUES (:token,:id,:email,:name,'ADMIN',:hash,true,clock_timestamp(),clock_timestamp())
        """),
            {"id": user_id, "token": token, "email": email, "name": name, "hash": password_hash},
        )
        audit(
            conn,
            "bootstrap_admin",
            uuid4(),
            target=user_id,
            details={"edit_token_after": str(token)},
        )
        return True


def main() -> int:
    if len(sys.argv) != 1 or not sys.stdin.isatty() or not sys.stderr.isatty():
        print("Initial administrator setup requires an interactive terminal.", file=sys.stderr)
        return 1
    try:
        settings = DatabaseSettings.from_environment()
        if settings is None:
            raise ValueError
        email = normalize_email(input("Email: "))
        name = normalize_name(input("Display name: "))
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = validate_password(getpass.getpass("Password: "))
            if password != getpass.getpass("Confirm password: "):
                raise ValueError
        password_hash = HASH.hash(password)
        del password
        engine = create_database_engine(settings, migration_timeouts=MigrationTimeouts())
        try:
            if not create_admin(engine, email, name, password_hash):
                print("Initial administrator setup requires an empty user store.", file=sys.stderr)
                return 1
        finally:
            engine.dispose()
    except Exception:
        print("Initial administrator setup failed.", file=sys.stderr)
        return 1
    print("Initial administrator created.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

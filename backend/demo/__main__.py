"""
Build a demo database (run from backend/):

    python -m demo --names ~/directory.json

The target is `demo_database` on the server of DATABASE_URL, or `--url`. It is created if missing, migrated, and filled
through the application services. A database that already holds data is REFUSED: there is no force or wipe option.
The password of every demo account is asked for (or read from DEMO_PASSWORD).
"""
import argparse
import asyncio
import getpass
import os
import random
import sys
from pathlib import Path

import asyncpg
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.errors import DomainError
from app.services.auth_service import PasswordPolicyError
from demo.people import load_people, synthetic_people
from demo.seed import seed

DEFAULT_NAME = "demo_database"
_GUARDED = ("users", "groups", "equipment", "reports")  # a row in any of them = not ours to fill


def target_url(given: str | None, configured: str) -> URL:
    url = make_url(given) if given else make_url(configured).set(database=DEFAULT_NAME)
    url = url.set(drivername="postgresql+asyncpg")
    if "sslmode" in url.query:  # hosted providers write libpq's name; asyncpg calls it `ssl`
        url = url.difference_update_query(["sslmode"]).update_query_dict({"ssl": url.query["sslmode"]})
    return url


async def ensure_database(url: URL) -> None:
    server = url.set(drivername="postgresql").render_as_string(hide_password=False)
    try:
        await (await asyncpg.connect(server.replace("?ssl=", "?sslmode=").replace("&ssl=", "&sslmode="))).close()
        return
    except asyncpg.InvalidCatalogNameError:
        pass
    admin = make_url(server).set(database="postgres").render_as_string(hide_password=False)
    conn = await asyncpg.connect(admin)
    try:
        await conn.execute(f'CREATE DATABASE "{url.database.replace(chr(34), chr(34) * 2)}"')
    finally:
        await conn.close()


async def refuse_if_filled(url: URL) -> None:
    """BEFORE the migration, so a real database is not even upgraded by mistake."""
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            for table in _GUARDED:
                if (await conn.execute(text("SELECT to_regclass(:t)"), {"t": f"public.{table}"})).scalar() is None:
                    continue
                if (await conn.execute(text(f'SELECT 1 FROM "{table}" LIMIT 1'))).first():
                    sys.exit(f"Refused: database {url.database!r} already has rows in {table!r}. "
                             "Demo data goes into an empty database only (drop it and run again).")
    finally:
        await engine.dispose()


def migrate(url: URL) -> None:
    backend = Path(__file__).resolve().parents[1]
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    config.set_main_option("sqlalchemy.url", url.render_as_string(hide_password=False).replace("%", "%%"))
    command.upgrade(config, "head")


async def fill(url: URL, people: list, password: str, days: int, rng: random.Random) -> dict:
    engine = create_async_engine(url)
    try:
        async with async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False, autoflush=False)() as db:
            return await seed(db, people=people, password=password, days=days, rng=rng)
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m demo")
    parser.add_argument("--url", help=f"target database (default: {DEFAULT_NAME} beside DATABASE_URL)")
    parser.add_argument("--names", type=Path, help="local directory.json with people and groups; NEVER commit it")
    parser.add_argument("--days", type=int, default=180, help="days of history, up to yesterday (default 180)")
    parser.add_argument("--seed", type=int, default=1, help="other history; same seed, day and input = same data")
    args = parser.parse_args()
    if not 7 <= args.days <= 730:
        parser.error("--days must be between 7 and 730")
    url = target_url(args.url, get_settings().database_url)
    rng = random.Random(args.seed)
    fixed = random.Random(0)  # people, codes and so usernames do not change with --seed
    people = load_people(args.names, fixed) if args.names else synthetic_people(fixed)
    print(f"Target: {url.render_as_string(hide_password=True)}")
    password = os.environ.get("DEMO_PASSWORD") or getpass.getpass("Password for all demo accounts: ")
    asyncio.run(ensure_database(url))
    asyncio.run(refuse_if_filled(url))
    migrate(url)
    try:
        summary = asyncio.run(fill(url, people, password, args.days, rng))
    except PasswordPolicyError as exc:
        sys.exit(f"Password rejected (10+ characters with upper, lower, digit, symbol): {', '.join(exc.errors)}")
    except DomainError as exc:
        sys.exit(f"Seeding failed: {exc.code}. Drop the database before running again.")
    for username, role, groups, name in summary.pop("accounts"):
        print(f"{username:10} {role:10} {groups:28} {name}")
    print(", ".join(f"{k}={v}" for k, v in summary.items()))


if __name__ == "__main__":
    main()

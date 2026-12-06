"""Account database configuration, independent of the public Supabase database."""

import os
from dataclasses import dataclass, field

from sqlalchemy.engine import URL, make_url

_INVALID_URL = (
    "DATABASE_URL must be a valid PostgreSQL URL with host, user, and database."
)

# These options go to PostgreSQL through asyncpg's server_settings.
_SERVER_SETTINGS = {"application_name"}
_CERTIFICATE_OPTIONS = {"sslrootcert", "sslcert", "sslkey", "sslcrl"}


@dataclass(frozen=True)
class AccountDatabaseConfig:
    url: URL
    connect_args: dict[str, dict[str, str]] = field(default_factory=dict)


def _from_database_url(configured: str) -> AccountDatabaseConfig:
    # Parse errors can include the password from the URL.
    try:
        url = make_url(configured)
    except Exception:
        raise ValueError(_INVALID_URL) from None
    if url.drivername not in {"postgres", "postgresql", "postgresql+asyncpg"}:
        raise ValueError(_INVALID_URL)
    if not url.host or not url.database or not url.username:
        raise ValueError(_INVALID_URL)

    query = {name: values[-1] for name, values in url.normalized_query.items()}

    unsupported_certs = sorted(_CERTIFICATE_OPTIONS.intersection(query))
    if unsupported_certs:
        raise ValueError(
            "DATABASE_URL certificate options are not supported by asyncpg: "
            + ", ".join(unsupported_certs)
            + ". Remove them; custom certificates require an SSL context in connect_args."
        )

    # libpq spells it sslmode, asyncpg spells it ssl.
    sslmode = query.pop("sslmode", None)
    ssl = query.pop("ssl", sslmode)

    server_settings = {
        name: query.pop(name) for name in sorted(_SERVER_SETTINGS) if name in query
    }

    if query:
        raise ValueError(
            "DATABASE_URL has unsupported query options: "
            + ", ".join(sorted(query))
            + ". Supported: ssl/sslmode, "
            + ", ".join(sorted(_SERVER_SETTINGS))
            + "."
        )

    url = url.set(drivername="postgresql+asyncpg", query={"ssl": ssl} if ssl else {})
    connect_args = {"server_settings": server_settings} if server_settings else {}
    return AccountDatabaseConfig(url=url, connect_args=connect_args)


def account_database_config() -> AccountDatabaseConfig:
    configured = os.getenv("DATABASE_URL")
    if configured:
        return _from_database_url(configured)

    password = os.getenv("DB_PASSWORD")
    if not password:
        raise ValueError("Set DATABASE_URL or DB_PASSWORD for the account database.")
    try:
        port = int(os.getenv("DB_PORT", "5432"))
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        raise ValueError("DB_PORT must be between 1 and 65535.") from None
    return AccountDatabaseConfig(
        url=URL.create(
            "postgresql+asyncpg",
            username=os.getenv("DB_USER", "postgres"),
            password=password,
            host=os.getenv("DB_HOST", "localhost"),
            port=port,
            database=os.getenv("DB_NAME", "postgres"),
        )
    )

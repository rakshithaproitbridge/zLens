from datetime import UTC, datetime

from sqlalchemy import BigInteger, Integer
from sqlalchemy.orm import DeclarativeBase

# BIGSERIAL on PostgreSQL; plain INTEGER on SQLite (tests) so autoincrement works there.
BigIntPK = BigInteger().with_variant(Integer, "sqlite")


def utcnow() -> datetime:
    """All timestamps are stored in UTC."""
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass

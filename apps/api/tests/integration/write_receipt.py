"""Non-consuming evidence from psycopg's existing buffered PostgreSQL result."""

import re
from datetime import datetime
from uuid import UUID

from tests.integration.transaction_probe import require

COLUMNS = (
    "id",
    "asset_code",
    "name",
    "category",
    "manufacturer",
    "model",
    "serial_number",
    "status",
    "notes",
    "version",
    "created_at",
    "updated_at",
)
STATE = ("id", "status", "version", "updated_at")


def instant(value):
    require(isinstance(value, str))
    parsed = re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.([0-9]+))?(?:[Zz]|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])",
        value,
    )
    require(parsed and not (parsed[1] or "")[6:].strip("0"))
    return datetime.fromisoformat(value.replace("z", "Z"))


def returning(cursor):
    result = cursor.pgresult
    require(result and result.ntuples == 1)
    fields = tuple(result.fname(i).decode() for i in range(result.nfields))
    require(fields in (COLUMNS, STATE))
    record = {}
    for i, name in enumerate(fields):
        require(result.fformat(i) == 0)
        raw = result.get_value(0, i)
        value = raw.decode() if raw is not None else None
        if name in ("created_at", "updated_at"):
            value = datetime.fromisoformat(str(value))
            require(value.tzinfo is not None)
        elif name == "version":
            value = int(str(value))
        elif name == "id":
            value = str(UUID(value))
        record[name] = value
    return record

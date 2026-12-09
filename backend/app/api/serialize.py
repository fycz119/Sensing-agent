"""Serialization helpers."""
from __future__ import annotations

import uuid
from datetime import datetime


def to_jsonable(value):
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, dict):
        return {k: to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(v) for v in value]
    return value


def row_dict(obj, fields: list[str]) -> dict:
    return {f: to_jsonable(getattr(obj, f)) for f in fields}
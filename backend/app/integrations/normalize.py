"""Canonical model names, so one model reads as one model across snapshots.

Providers report dated snapshots ("gpt-4o-2024-08-06", "claude-3-5-sonnet-20241022").
Cairn groups them under the model family name and keeps the exact snapshot in the raw record.
"""

import re

_DATE_SUFFIX = re.compile(r"-(\d{4}-\d{2}-\d{2}|\d{8})$")


def canonical_model(raw: str | None) -> str | None:
    if raw is None:
        return None
    name = raw.strip()
    if not name:
        return None
    return _DATE_SUFFIX.sub("", name)

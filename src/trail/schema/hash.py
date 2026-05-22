from __future__ import annotations

import hashlib
import json

from .jsonschema import export


def schema_hash(schema_cls: type) -> str:
    """Return a deterministic sha256 hex digest of the schema's JSON Schema.

    Hashes the canonical JSON encoding (sorted keys, no extraneous whitespace)
    so that two structurally identical schemas produce the same hash and
    reordering fields produces a different hash (Pydantic preserves declaration
    order in ``properties``, and ``sort_keys=True`` does not reorder array
    elements like the ``required`` list).
    """
    payload = export(schema_cls)
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

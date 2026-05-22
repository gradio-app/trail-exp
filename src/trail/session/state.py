from __future__ import annotations

from typing import Any


def normalize_seed(schema_cls: type, seed: Any) -> dict[str, Any]:
    """Coerce seed input to a JSON-native dict.

    Accepts ``None`` (→ empty state), a plain dict (passed through), or an
    instance of ``schema_cls`` (serialized via ``model_dump(mode="json")``).
    Any other type is rejected at construction so seed mismatches at resume
    time only need to compare dicts to dicts.
    """
    if seed is None:
        return {}
    if isinstance(seed, dict):
        return dict(seed)
    if isinstance(seed, schema_cls):
        return seed.model_dump(mode="json")
    raise TypeError(
        f"seed must be None, a dict, or a {schema_cls.__name__} instance; "
        f"got {type(seed).__name__}"
    )

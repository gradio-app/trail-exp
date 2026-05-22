from __future__ import annotations

from typing import Any

from pydantic import GetCoreSchemaHandler
from pydantic_core import CoreSchema, core_schema


class Marker:
    """Base class for v1 schema markers.

    A marker is attached to a field via ``Annotated[T, MarkerInstance]``. It can
    (a) select a non-default component for the field, (b) add metadata to the
    JSON Schema export, and (c) participate in Pydantic validation by
    implementing ``__get_pydantic_core_schema__``.
    """

    applies_to: tuple[type, ...] | None = None
    component_id: str | None = None

    def accepts(self, py_type: type) -> bool:
        if self.applies_to is None:
            return True
        return py_type in self.applies_to

    def extend_json_schema(self, field_schema: dict[str, Any]) -> None:
        del field_schema
        return None

    def __get_pydantic_core_schema__(
        self, source_type: Any, handler: GetCoreSchemaHandler
    ) -> CoreSchema:
        return handler(source_type)


class Markdown(Marker):
    applies_to = (str,)
    component_id = "markdown"


class Label(Marker):
    applies_to = None
    component_id = None

    def __init__(self, text: str) -> None:
        self.text = text

    def extend_json_schema(self, field_schema: dict[str, Any]) -> None:
        field_schema.setdefault("x-trail", {})["label"] = self.text


class Trajectory(Marker):
    """Selects the trajectory-viewer component for a ``list[<step-sub-schema>]``.

    The sub-schema is expected to carry the canonical fields recognized by
    [[trajectory-viewer]] (``role``, ``content``, ``tool_calls``, ``observation``);
    unknown fields render generically. Field shape enforcement is the
    component's responsibility, not the marker's.
    """

    applies_to = (list,)
    component_id = "trajectory-viewer"


class Queue(Marker):
    """Selects the annotation-queue component for a ``list[<sub-schema>]``.

    The queue paginates a list of items, each rendered with the same sub-schema.
    See [[annotation-queue]] for the full contract.
    """

    applies_to = (list,)
    component_id = "annotation-queue"


class Slider(Marker):
    applies_to = (int, float)
    component_id = "slider"

    def __init__(self, min: float, max: float, step: float = 1) -> None:
        if min >= max:
            raise ValueError("Slider min must be strictly less than max")
        self.min = min
        self.max = max
        self.step = step

    def extend_json_schema(self, field_schema: dict[str, Any]) -> None:
        meta = field_schema.setdefault("x-trail", {})
        meta["slider"] = {"min": self.min, "max": self.max, "step": self.step}

    def __get_pydantic_core_schema__(
        self, source_type: Any, handler: GetCoreSchemaHandler
    ) -> CoreSchema:
        schema = handler(source_type)
        lo, hi = self.min, self.max

        def check(value: Any) -> Any:
            if value < lo or value > hi:
                raise ValueError(f"must be between {lo} and {hi}")
            return value

        return core_schema.no_info_after_validator_function(check, schema)

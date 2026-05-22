from __future__ import annotations

from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict

from .introspection import FieldDescriptor, introspect


class Schema(BaseModel):
    """Base class for trail schemas.

    Subclass with typed fields. The trail framework introspects the subclass
    when it is defined and caches the field descriptors on the class. Schema
    construction errors (unknown types, marker/type mismatches, cyclic
    references) surface at class-definition time, never mid-session.
    """

    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=False,
        arbitrary_types_allowed=True,
    )

    __trail_schema__: ClassVar[bool] = True
    __trail_fields__: ClassVar[list[FieldDescriptor]] = []

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        super().__pydantic_init_subclass__(**kwargs)
        cls.__trail_fields__ = introspect(cls)

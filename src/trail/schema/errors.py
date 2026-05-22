from __future__ import annotations


class SchemaConstructionError(Exception):
    def __init__(self, message: str, path: tuple[str, ...] = ()) -> None:
        self.path = path
        location = ".".join(path) if path else "<root>"
        super().__init__(f"{location}: {message}")


class UnknownFieldType(SchemaConstructionError):
    pass


class MarkerTypeMismatch(SchemaConstructionError):
    pass


class CyclicSchema(SchemaConstructionError):
    pass

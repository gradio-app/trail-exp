from __future__ import annotations

from .manifest import COMPLETED, Manifest


def render_readme(schema_cls: type, manifest: Manifest) -> str:
    title = schema_cls.__name__
    status_label = "Completed" if manifest.completion_status == COMPLETED else "In progress"

    lines = [
        f"# {title}",
        "",
        f"- **Status:** {status_label}",
        f"- **Session ID:** `{manifest.session_id}`",
        f"- **Schema hash:** `{manifest.schema_hash}`",
        f"- **Created:** {manifest.created_at}",
        f"- **Updated:** {manifest.updated_at}",
    ]
    if manifest.completed_at:
        lines.append(f"- **Completed:** {manifest.completed_at}")
    if manifest.author:
        lines.append(f"- **Author:** {manifest.author}")

    fields = getattr(schema_cls, "__trail_fields__", [])
    if fields:
        lines += ["", "## Fields", ""]
        for f in fields:
            required = "required" if f.required else "optional"
            lines.append(f"- `{f.name}` ({required})")

    lines += [
        "",
        "## Files",
        "",
        "- `schema.json` — JSON Schema export of the session schema.",
        "- `state.json` — denormalized snapshot of current state.",
        "- `events.jsonl` — append-only log of state transitions (source of truth).",
        "- `manifest.toml` — identity and provenance metadata.",
        "",
    ]
    return "\n".join(lines)

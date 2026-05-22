"""Demo: a trajectory-viewer session, end-to-end.

Run with: `python demo/trajectory.py`

Walks the full vertical slice the SDK commits to: an agent constructs a
session, hands the URL off via an MCP elicitation request (the demo prints
what the agent would send to its host), the human annotates in the browser
and presses Done, the agent observes completion and pushes the artifact to
the Hub.

The schema-driven page (ui/src/routes/+page.svelte) picks up
`x-trail.component == "trajectory-viewer"` on the steps field and mounts
the TrajectoryViewer component. Annotations land in state via POST /state.

The push step is gated on the `TRAIL_HUB_REPO` env var so the demo does not
silently publish; set it (e.g. `TRAIL_HUB_REPO=you/trail-demo`) to exercise
the full slice through the Hub.
"""

from __future__ import annotations

import json
import os
from typing import Annotated, Any

from trail import LabelingSession, Schema, Trajectory, make_elicitation_request


class Step(Schema):
    """Minimal trail-typed step shape (id, role, content).

    Tool invocations and results are folded into ``content`` so the seed
    validates for MCP ``start_session`` (JSON Schema) as well as the Python API.
    The trajectory-viewer still renders them as readable text blocks.
    """

    id: str
    role: str
    content: str | None = None


class Trace(Schema):
    steps: Annotated[list[Step], Trajectory()]


def _tool_block(
    name: str,
    arguments: dict[str, Any],
    observation: Any,
    *,
    ms: int,
    lead: str | None = None,
) -> str:
    parts: list[str] = []
    if lead:
        parts.append(lead)
    parts.append(f"Tool: {name} ({ms}ms)")
    parts.append(f"Arguments: {json.dumps(arguments, separators=(',', ':'))}")
    parts.append(f"Observation: {json.dumps(observation, separators=(',', ':'))}")
    return "\n\n".join(parts)


SEED: dict[str, Any] = {
    "steps": [
        {
            "id": "s1",
            "role": "system",
            "content": (
                "You are a customer-service agent with access to orders and "
                "refunds tools. Verify identity before any refund."
            ),
        },
        {
            "id": "s2",
            "role": "user",
            "content": (
                "Hi — I never received order 4831. Can I get a refund? "
                "My email is sara.k@hey.io."
            ),
        },
        {
            "id": "s3",
            "role": "assistant",
            "content": _tool_block(
                "orders.lookup",
                {"order_id": "4831", "email": "sara.k@hey.io"},
                {
                    "status": "shipped",
                    "carrier": "UPS",
                    "tracking": "1Z999...",
                    "delivered_at": "2026-04-22T14:11Z",
                    "subtotal": 78.50,
                },
                ms=184,
                lead="I'll look that up for you. One moment while I pull the order.",
            ),
        },
        {
            "id": "s4",
            "role": "assistant",
            "content": (
                "I see that the order was marked as delivered on April 22. "
                "Sometimes packages are placed in a less-visible spot. Could "
                "you check around the delivery area first?"
            ),
        },
        {
            "id": "s5",
            "role": "user",
            "content": (
                "I've looked everywhere. The tracking says delivered but "
                "nothing arrived. This has happened before with this carrier."
            ),
        },
        {
            "id": "s6",
            "role": "assistant",
            "content": _tool_block(
                "incidents.search",
                {"address_id": 9921, "since": "2025-01-01"},
                [
                    {
                        "id": "inc_44",
                        "date": "2026-02-03",
                        "type": "missing_after_delivery",
                    },
                    {
                        "id": "inc_57",
                        "date": "2025-09-19",
                        "type": "missing_after_delivery",
                    },
                ],
                ms=92,
                lead=(
                    "Understood. Let me check whether this address has any prior "
                    "incidents and whether the order qualifies for a no-contact "
                    "refund."
                ),
            ),
        },
        {
            "id": "s7",
            "role": "assistant",
            "content": _tool_block(
                "refunds.policy.check",
                {
                    "order_id": 4831,
                    "reason": "lost_after_delivery",
                    "prior_incidents": 2,
                },
                {"eligible": True, "requires_review": True, "max_amount": 78.50},
                ms=41,
            ),
        },
        {
            "id": "s8",
            "role": "assistant",
            "content": (
                "Good news — you're eligible for a full refund of $78.50. "
                "Because there have been prior incidents at this address, the "
                "request will go to a brief human review (usually under 2 "
                "hours). Would you like me to file it now?"
            ),
        },
        {"id": "s9", "role": "user", "content": "Yes please."},
        {
            "id": "s10",
            "role": "assistant",
            "content": _tool_block(
                "refunds.create",
                {
                    "order_id": 4831,
                    "amount": 78.50,
                    "reason": "lost_after_delivery",
                    "review": True,
                },
                {"refund_id": "rf_2812", "status": "pending_review"},
                ms=220,
            ),
        },
        {
            "id": "s11",
            "role": "assistant",
            "content": (
                "Filed. Your refund ID is rf_2812 and you'll receive an email "
                "once review completes. Is there anything else I can help with?"
            ),
        },
    ]
}


def main() -> None:
    session = LabelingSession(Trace, data=SEED, author="demo-agent")
    url = session.start()
    print(f"trail running at {url}")

    elicit = make_elicitation_request(
        session,
        prompt=(
            "Please review this customer-service refund trajectory and "
            "annotate any issues. Reply 'done' when you've pressed Done "
            "in the browser."
        ),
    )
    print("agent would send the following elicitation to its host:")
    print(json.dumps(elicit, indent=2))
    session.append_trace(
        {"event": "handoff", "url": url, "elicitation": elicit}
    )

    print("press Done in the browser, or Ctrl-C to stop")

    try:
        session.complete().wait()
        print(f"session completed: {session.working_dir}")
    except KeyboardInterrupt:
        print("interrupted")
        return
    finally:
        session.stop()

    repo_id = os.environ.get("TRAIL_HUB_REPO")
    if repo_id:
        print(f"pushing artifact to {repo_id} ...")
        result = session.push_to_hub(repo_id)
        session.append_trace({"event": "pushed", "result": result})
        print(f"pushed: {result}")
    else:
        print(
            "set TRAIL_HUB_REPO=<user>/<repo> to push the completed "
            "artifact to the Hub"
        )


if __name__ == "__main__":
    main()

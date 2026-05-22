"""Demo: a queue of trajectories.

Run with: `python demo/queue.py`

Defines a Batch schema that holds multiple traces, each marked with the
`Trajectory` marker. The outer field is marked with `Queue` so the UI shows a
left-rail queue listing the items and the trajectory viewer for the active
one. Use the queue rows or the Prev/Next buttons in the top bar to switch
between items.

Annotations made in the UI are local-only — persistence to /state via POST is a
follow-up.
"""

from __future__ import annotations

from typing import Annotated, Any

from trail import LabelingSession, Queue, Schema, Trajectory


class Step(Schema):
    """Minimal trail-typed step shape; extras (tool_calls, observation) ride
    through as pass-through fields per the trajectory-viewer wiring."""

    id: str
    role: str
    content: str | None = None


class Trace(Schema):
    title: str
    steps: Annotated[list[Step], Trajectory()]


class Batch(Schema):
    traces: Annotated[list[Trace], Queue()]


SEED: dict[str, Any] = {
    "traces": [
        {
            "title": "Refund eligibility — order #4831",
            "steps": [
                {
                    "id": "s1",
                    "role": "system",
                    "content": (
                        "You are a customer-service agent with access to orders "
                        "and refunds tools. Verify identity before any refund."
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
                    "content": "I'll look that up for you. One moment while I pull the order.",
                    "tool_calls": [
                        {
                            "name": "orders.lookup",
                            "arguments": {"order_id": "4831", "email": "sara.k@hey.io"},
                            "ms": 184,
                        }
                    ],
                    "observation": {
                        "status": "shipped",
                        "carrier": "UPS",
                        "tracking": "1Z999...",
                        "delivered_at": "2026-04-22T14:11Z",
                        "subtotal": 78.50,
                    },
                },
                {
                    "id": "s4",
                    "role": "assistant",
                    "content": (
                        "I see that the order was marked as delivered on April 22. "
                        "Sometimes packages are placed in a less-visible spot. "
                        "Could you check around the delivery area first?"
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
                    "content": (
                        "Understood. Let me check whether this address has any "
                        "prior incidents and whether the order qualifies for a "
                        "no-contact refund."
                    ),
                    "tool_calls": [
                        {
                            "name": "incidents.search",
                            "arguments": {"address_id": 9921, "since": "2025-01-01"},
                            "ms": 92,
                        }
                    ],
                    "observation": [
                        {"id": "inc_44", "date": "2026-02-03", "type": "missing_after_delivery"},
                        {"id": "inc_57", "date": "2025-09-19", "type": "missing_after_delivery"},
                    ],
                },
                {
                    "id": "s7",
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "name": "refunds.policy.check",
                            "arguments": {
                                "order_id": 4831,
                                "reason": "lost_after_delivery",
                                "prior_incidents": 2,
                            },
                            "ms": 41,
                        }
                    ],
                    "observation": {
                        "eligible": True,
                        "requires_review": True,
                        "max_amount": 78.50,
                    },
                },
                {
                    "id": "s8",
                    "role": "assistant",
                    "content": (
                        "Good news — you're eligible for a full refund of $78.50. "
                        "Because there have been prior incidents at this address, "
                        "the request will go to a brief human review (usually "
                        "under 2 hours). Would you like me to file it now?"
                    ),
                },
                {"id": "s9", "role": "user", "content": "Yes please."},
                {
                    "id": "s10",
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "name": "refunds.create",
                            "arguments": {
                                "order_id": 4831,
                                "amount": 78.50,
                                "reason": "lost_after_delivery",
                                "review": True,
                            },
                            "ms": 220,
                        }
                    ],
                    "observation": {"refund_id": "rf_2812", "status": "pending_review"},
                },
                {
                    "id": "s11",
                    "role": "assistant",
                    "content": (
                        "Filed. Your refund ID is rf_2812 and you'll receive an "
                        "email once review completes. Is there anything else I "
                        "can help with?"
                    ),
                },
            ],
        },
        {
            "title": "Calendar conflict resolution",
            "steps": [
                {
                    "id": "s1",
                    "role": "system",
                    "content": (
                        "You manage the user's calendar. Resolve conflicts by "
                        "moving lower-priority events; never delete without "
                        "confirmation."
                    ),
                },
                {
                    "id": "s2",
                    "role": "user",
                    "content": (
                        "Can you put a 30-min sync with Priya on Thursday at 3pm? "
                        "She's in London."
                    ),
                },
                {
                    "id": "s3",
                    "role": "assistant",
                    "content": "Checking your Thursday afternoon for conflicts.",
                    "tool_calls": [
                        {
                            "name": "calendar.list",
                            "arguments": {"date": "2026-05-14", "between": ["14:00", "16:00"]},
                            "ms": 64,
                        }
                    ],
                    "observation": [
                        {"id": "evt_a", "title": "Eng standup", "start": "14:30", "end": "15:00"},
                        {"id": "evt_b", "title": "Focus block", "start": "15:00", "end": "16:00"},
                    ],
                },
                {
                    "id": "s4",
                    "role": "assistant",
                    "content": (
                        "You have a focus block from 3–4. I can move the focus "
                        "block to 4–5pm and put Priya at 3pm. Confirm?"
                    ),
                },
                {"id": "s5", "role": "user", "content": "Yes, do it."},
                {
                    "id": "s6",
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "name": "calendar.move",
                            "arguments": {"event_id": "evt_b", "new_start": "16:00"},
                            "ms": 88,
                        },
                        {
                            "name": "calendar.create",
                            "arguments": {
                                "title": "Sync with Priya",
                                "start": "2026-05-14T15:00",
                                "end": "2026-05-14T15:30",
                                "attendees": ["priya@example.com"],
                                "location": "London/Brighton — Meet",
                            },
                            "ms": 142,
                        },
                    ],
                    "observation": {"created": "evt_c", "moved": "evt_b"},
                },
                {
                    "id": "s7",
                    "role": "assistant",
                    "content": (
                        "Done — moved the focus block to 4pm and booked Priya at "
                        "3pm. Invitation sent."
                    ),
                },
            ],
        },
        {
            "title": "Receipt parsing — bad OCR",
            "steps": [
                {
                    "id": "s1",
                    "role": "system",
                    "content": (
                        "Extract structured fields from receipts. If OCR confidence "
                        "is low, flag the field rather than guess."
                    ),
                },
                {
                    "id": "s2",
                    "role": "user",
                    "content": "Here's a receipt image: receipt_3812.jpg. Get me the total and date.",
                },
                {
                    "id": "s3",
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "name": "ocr.extract",
                            "arguments": {"image": "receipt_3812.jpg"},
                            "ms": 412,
                        }
                    ],
                    "observation": {
                        "lines": [
                            {"text": "BLUEB1RD CAFE", "conf": 0.91},
                            {"text": "T0TAL  $1Z.4O", "conf": 0.42},
                            {"text": "2026-05-O8", "conf": 0.55},
                        ]
                    },
                },
                {
                    "id": "s4",
                    "role": "assistant",
                    "content": (
                        "The OCR confidence is low on both fields. I read the total "
                        "as $12.40 and the date as 2026-05-08, but the digits look "
                        "garbled — should I flag these as low-confidence rather "
                        "than commit?"
                    ),
                },
                {
                    "id": "s5",
                    "role": "user",
                    "content": "Flag them. Don't store guesses.",
                },
                {
                    "id": "s6",
                    "role": "assistant",
                    "content": "Flagged. Both fields recorded as low-confidence in the record.",
                },
            ],
        },
    ]
}


def main() -> None:
    session = LabelingSession(Batch, data=SEED)
    url = session.start()
    print(f"trail running at {url}")
    print("press Done in the browser, or Ctrl-C to stop")

    try:
        session.complete().wait()
        print(f"session completed: {session.working_dir}")
    except KeyboardInterrupt:
        print("interrupted")
    finally:
        session.stop()


if __name__ == "__main__":
    main()

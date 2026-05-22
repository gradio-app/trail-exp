from __future__ import annotations

import asyncio
import threading
from typing import Any


class CompletionHandle:
    """Awaitable and waitable handle for a session's completion event.

    The same handle is returned by every call to ``LabelingSession.complete()``
    on a given session, so any number of callers (sync or async) can wait on
    the same underlying event. ``set()`` releases every waiter.
    """

    def __init__(self) -> None:
        self._event = threading.Event()
        self._result: Any = None

    def set(self, result: Any = None) -> None:
        self._result = result
        self._event.set()

    def is_set(self) -> bool:
        return self._event.is_set()

    def wait(self, timeout: float | None = None) -> Any:
        triggered = self._event.wait(timeout)
        if not triggered:
            raise TimeoutError("session did not complete before the timeout")
        return self._result

    def __await__(self):
        loop = asyncio.get_running_loop()
        future = loop.run_in_executor(None, self._event.wait)
        yield from future.__await__()
        return self._result

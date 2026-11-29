"""One call at a time for the same key (#458).

When ten requests miss the cache for the same search or the same title at the same moment, only
the first one calls IGDB or TMDB. The others wait for it and get its result, or its error. A call
that starts after the first one ended is not joined: by then the result is in the cache.

It counts in this process only. Two backend processes can still send one call each.
"""
import threading
from typing import Callable, Generic, Optional, TypeVar

T = TypeVar("T")


class _Call:
    def __init__(self) -> None:
        self.done = threading.Event()
        self.result: object = None
        self.error: Optional[BaseException] = None
        self.waiting = 0


class Group(Generic[T]):
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._calls: dict[str, _Call] = {}

    def do(self, key: str, fn: Callable[[], T]) -> T:
        """Run fn() once for all callers with this key that come while it runs."""
        with self._lock:
            call = self._calls.get(key)
            leader = call is None
            if leader:
                call = self._calls[key] = _Call()
            else:
                call.waiting += 1

        if not leader:
            call.done.wait()
            with self._lock:
                call.waiting -= 1
            if call.error is not None:
                raise call.error
            return call.result  # type: ignore[return-value]

        try:
            call.result = fn()
        except BaseException as exc:
            call.error = exc
            raise
        finally:
            with self._lock:
                self._calls.pop(key, None)
            call.done.set()
        return call.result  # type: ignore[return-value]

    def waiting(self) -> int:
        """How many callers wait for another call right now. Used by the tests."""
        with self._lock:
            return sum(call.waiting for call in self._calls.values())

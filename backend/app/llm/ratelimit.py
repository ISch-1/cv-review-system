"""Client-side token budget: keeps the calls to the model under its tokens per minute.

A service answers HTTP 429 beyond its limit. Waiting before the call is cheaper than being
refused, so the budget:

* reserves a request's estimate (capped at the quota) before sending it, so a large
  request waits until the window is clear instead of being sent into a 429;
* records the tokens the request really used once it has finished, so the requests that
  follow wait for the right amount of time;
* pauses every caller when the service answers 429, for the time the service asks.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable


class TokenBudget:
    def __init__(
        self,
        tokens_per_minute: int,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.capacity = tokens_per_minute
        self.window = 60.0
        self._clock = clock
        self._sleep = sleep
        self._spent: deque[list] = deque()  # [time, tokens]
        self._paused_until = 0.0
        self._lock = threading.Lock()

    def _used(self, now: float) -> int:
        while self._spent and now - self._spent[0][0] >= self.window:
            self._spent.popleft()
        return sum(t for _, t in self._spent)

    def acquire(self, tokens: int) -> list:
        """Block until `tokens` (capped at the quota) fit in the window.

        Returns a reservation to pass to `settle` with the real usage.
        """
        tokens = min(tokens, self.capacity)
        while True:
            with self._lock:
                now = self._clock()
                pause = self._paused_until - now
                if pause <= 0:
                    if self._used(now) + tokens <= self.capacity:
                        entry = [now, tokens]
                        self._spent.append(entry)
                        return entry
                    pause = max(self._spent[0][0] + self.window - now, 0.05)
            self._sleep(pause)

    def settle(self, reservation: list, actual_tokens: int) -> None:
        with self._lock:
            reservation[0] = self._clock()  # usage is counted from when the answer ended
            reservation[1] = actual_tokens

    def pause_for(self, seconds: float) -> None:
        with self._lock:
            self._paused_until = max(self._paused_until, self._clock() + seconds)

"""Rate limits for the public website (Phase 5 Step 4).

Counts requests per key (a visitor's IP address, a customer, or everyone) in memory, like the
chats: that works because the API runs as one worker. A restart forgets the counts, which is
fine for a demo; the OpenAI spending cap is the hard stop behind it.

Example: Limits().allow(("chat-ip", "1.2.3.4"), [(10, MINUTE), (150, DAY)]) is True for the
first 10 messages in a minute (and 150 in a day) from that address, then False until time passes.
"""
import time
from collections import defaultdict, deque

MINUTE, HOUR, DAY = 60, 60 * 60, 24 * 60 * 60


class Limits:
    def __init__(self, clock=time.monotonic):
        self.clock = clock  # tests pass a fake clock to "wait" without sleeping
        self.hits = defaultdict(deque)  # (key, seconds) -> times of the allowed requests

    def allow(self, key: tuple, rules: list[tuple[int, int]]) -> bool:
        """True and counted if every rule (at most `limit` requests in `seconds`) still has room.
        A refused request isn't counted, so waiting always helps."""
        now = self.clock()
        windows = []
        for limit, seconds in rules:
            hits = self.hits[(key, seconds)]
            while hits and hits[0] <= now - seconds:
                hits.popleft()  # forget requests older than the window
            if len(hits) >= limit:
                return False
            windows.append(hits)
        for hits in windows:
            hits.append(now)
        return True

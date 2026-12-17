"""아주 작은 인메모리 슬라이딩 윈도 제한기 (단일 프로세스 전제, 시계 주입 가능)."""
import threading
from collections import OrderedDict, deque
from typing import Callable


class SlidingLimiter:
    def __init__(self, clock: Callable[[], int], limit: int, window_ms: int, max_keys: int = 10_000) -> None:
        self._clock, self.limit, self.window_ms, self.max_keys = clock, limit, window_ms, max_keys
        self._hits: "OrderedDict[str, deque[int]]" = OrderedDict()
        self._lock = threading.RLock()

    def _prune(self, key: str, now: int) -> "deque[int]":
        d = self._hits.get(key)
        if d is None:
            return deque()
        while d and d[0] <= now - self.window_ms:
            d.popleft()
        if not d:
            self._hits.pop(key, None)
        return d

    def retry_after(self, key: str) -> int:
        """0 = 허용, 아니면 다시 시도해도 되는 때까지 초."""
        with self._lock:
            return self._retry_after(key)

    def _retry_after(self, key: str) -> int:
        now = self._clock()
        d = self._prune(key, now)
        if len(d) < self.limit:
            return 0
        return max(1, -(-(d[0] + self.window_ms - now) // 1000))

    def acquire(self, key: str) -> int:
        """확인과 기록을 한 번에(원자적). 0 = 통과(기록함), 아니면 거절(기록 안 함)하고 대기 초."""
        with self._lock:
            wait = self._retry_after(key)
            if not wait:
                self._record(key)
            return wait

    def record(self, key: str) -> None:
        with self._lock:
            self._record(key)

    def _record(self, key: str) -> None:
        now = self._clock()
        d = self._prune(key, now)
        d.append(now)
        self._hits[key] = d
        self._hits.move_to_end(key)
        while len(self._hits) > self.max_keys:
            self._hits.popitem(last=False)

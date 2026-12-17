"""인메모리 스로틀 (단일 프로세스 전제). 좌석/방 전체 잠금은 없다: 키는 항상 IP 를 포함한다."""
from collections import OrderedDict, deque
from typing import Callable

WINDOW_MS = 10 * 60 * 1000
IP_LIMIT = 30              # 윈도우당 허용 실패 횟수 (초과 시 차단)
BACKOFF_AFTER = 5
BACKOFF_BASE_MS = 30_000
BACKOFF_MAX_MS = 10 * 60 * 1000
MAX_KEYS = 10_000
IDLE_EVICT_MS = 60 * 60 * 1000


def _secs(ms: int) -> int:
    return max(1, -(-ms // 1000))


class Throttle:
    def __init__(self, clock: Callable[[], int]) -> None:
        self._clock = clock
        # (room, seat, ip) -> [consecutive_failures, blocked_until_ms, last_ms]
        self._keys: "OrderedDict[tuple, list[int]]" = OrderedDict()
        self._ip_fail: "OrderedDict[str, deque[int]]" = OrderedDict()
        self._ip_miss: "OrderedDict[str, deque[int]]" = OrderedDict()

    # --- 내부 ---
    def _prune_deque(self, d: "deque[int]", now: int) -> None:
        while d and d[0] <= now - WINDOW_MS:
            d.popleft()

    def _bounded(self, table: OrderedDict, now: int) -> None:
        while len(table) > MAX_KEYS:
            table.popitem(last=False)

    def _gc(self, now: int) -> None:
        # 오래된 항목 일부를 정리 (앞쪽이 가장 오래 갱신되지 않은 것)
        for _ in range(8):
            if not self._keys:
                break
            k = next(iter(self._keys))
            v = self._keys[k]
            if now - v[2] > IDLE_EVICT_MS and v[1] <= now:
                del self._keys[k]
            else:
                break
        for table in (self._ip_fail, self._ip_miss):
            for _ in range(8):
                if not table:
                    break
                k = next(iter(table))
                d = table[k]
                self._prune_deque(d, now)
                if not d:
                    del table[k]
                else:
                    break

    def _ip_retry(self, table: "OrderedDict[str, deque[int]]", ip: str, now: int) -> int:
        d = table.get(ip)
        if not d:
            return 0
        self._prune_deque(d, now)
        if not d:
            del table[ip]
            return 0
        if len(d) <= IP_LIMIT:
            return 0
        # 가장 오래된 항목들이 만료되어 개수가 한도 이하가 될 때까지
        oldest_to_expire = d[len(d) - IP_LIMIT - 1]
        return _secs(oldest_to_expire + WINDOW_MS - now)

    def _ip_add(self, table: "OrderedDict[str, deque[int]]", ip: str, now: int) -> None:
        d = table.get(ip)
        if d is None:
            d = deque(maxlen=IP_LIMIT + 8)
            table[ip] = d
        else:
            table.move_to_end(ip)
        self._prune_deque(d, now)
        d.append(now)
        self._bounded(table, now)

    # --- 복구 ---
    def check_recover(self, room_id: str, seat_no: int, ip: str) -> int:
        now = self._clock()
        wait = self._ip_retry(self._ip_fail, ip, now)
        v = self._keys.get((room_id, seat_no, ip))
        if v is not None and v[1] > now:
            wait = max(wait, _secs(v[1] - now))
        return wait

    def record_recover_failure(self, room_id: str, seat_no: int, ip: str) -> None:
        now = self._clock()
        self._gc(now)
        key = (room_id, seat_no, ip)
        v = self._keys.get(key)
        if v is None:
            v = [0, 0, now]
            self._keys[key] = v
        else:
            self._keys.move_to_end(key)
        v[0] += 1
        v[2] = now
        if v[0] >= BACKOFF_AFTER:
            delay = min(BACKOFF_BASE_MS * (2 ** min(v[0] - BACKOFF_AFTER, 20)), BACKOFF_MAX_MS)
            v[1] = now + delay
        self._bounded(self._keys, now)
        self._ip_add(self._ip_fail, ip, now)

    def record_recover_success(self, room_id: str, seat_no: int, ip: str) -> None:
        self._keys.pop((room_id, seat_no, ip), None)

    # --- 존재하지 않는 방 코드 추측 ---
    def check_lookup(self, ip: str) -> int:
        return self._ip_retry(self._ip_miss, ip, self._clock())

    def record_lookup_miss(self, ip: str) -> None:
        now = self._clock()
        self._gc(now)
        self._ip_add(self._ip_miss, ip, now)

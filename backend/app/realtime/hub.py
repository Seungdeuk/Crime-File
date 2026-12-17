"""WebSocket Hub (계약 §8). 단일 프로세스 전제.

자원 제한(Security F6): 인증 전 소켓은 IP 당 동시 `MAX_PENDING_PER_IP` 개, IP 당 전체 `MAX_PER_IP` 개를 넘으면
accept 전에 거절(HTTP 403)한다. 인증 후에는 플레이어당 `MAX_PER_PLAYER`, 방당 `MAX_PER_ROOM` 을 넘는 **새** 소켓을
state 를 만들기 전에 4429 로 거절한다 (기존 소켓은 유지). 인증 기한 5초. 수신 프레임은 `MAX_MESSAGE_BYTES`(1 KiB)
초과 시 파싱 없이 1009 로 닫는다. 서버 프로세스는 `uvicorn --ws-max-size 4096` 으로도 실행해야 한다
(ASGI 서버가 거대한 프레임을 메모리에 올리기 전에 끊도록).
재접속(플레이어당 일시적 중복 연결): 새 소켓이 한도(플레이어당/방당)에 걸리면, 그 플레이어의 소켓 중 `STALE_SEC` 이상
아무것도 보내지 않은(= pong 을 놓친, 반쯤 죽은) 가장 오래된 소켓을 4410 으로 닫고 새 소켓을 받는다. 살아 있는 소켓은 절대 밀어내지
않으므로(탭 여러 개가 서로를 끊는 순환이 없다) 한도 남용은 여전히 4429 로 거절된다.
방장 이양(§5.2): LOBBY/RUNNING/RESULT 에서 방장에게 소켓이 없는 채 `host_grace_sec` 가 지나면 가장 먼저 입장한 접속자에게 이양한다.
방장이 한 번도 접속하지 않은 방(서버 재시작 직후)은 방에 첫 소켓이 들어올 때 유예를 시작한다.
push 는 연결당 하나의 dirty 플래그로 합쳐진다: 짧은 시간의 notify N 번 → 연결당 재빌드 1~2 회 (`COALESCE_SEC`).

- 방별 연결 레지스트리, 연결마다 sender 태스크 하나(상태 push·ping 직렬화), reader 태스크 하나.
- notify/revoke 는 동기·스레드 안전: 연결이 속한 이벤트 루프로 call_soon_threadsafe.
- 각 연결의 push 는 그 플레이어 기준으로 SQLite 에서 새로 읽는다 (페이로드 공유 없음).
- 토큰·페이로드는 로그에 남기지 않는다.
"""
import asyncio
import json
import logging
import threading
import time
from contextlib import closing
from dataclasses import dataclass, field

from ..api.deps import client_ip
from ..auth import authenticate, normalize_code
from ..context import AppContext
from ..services import rooms as rooms_svc
from ..views.state import build_state

log = logging.getLogger("crimefile.realtime")

AUTH_TIMEOUT_SEC = 5.0
PING_INTERVAL_SEC = 25.0
IDLE_TIMEOUT_SEC = 60.0
SEND_TIMEOUT_SEC = 5.0
MAX_MESSAGE_BYTES = 1024
MAX_PER_PLAYER = 5
MAX_PER_ROOM = 12
# 같은 공인 IP(가정·카페·학교 NAT)의 여러 방이 함께 쓸 수 있어야 한다. 6인 방 하나가 재접속으로 소켓이 일시적으로 두 배(12)가 되고,
# NAT 뒤 3개 방(18명)이 한꺼번에 재접속하면 36 이므로 예전 값(30/10)은 정당한 사용을 막았다. 방당 12·플레이어당 5 는 그대로라
# IP 하나가 잡아 둘 수 있는 자원은 여전히 작다 (인증 전 소켓은 5초 안에 정리된다).
MAX_PER_IP = 60  # IP 당 전체 소켓: 6인 방 5개 동시 재접속(60) / 정상 상태 10개 방
MAX_PENDING_PER_IP = 20  # IP 당 인증 전 소켓: 서버 재시작 직후 같은 NAT 의 18명이 동시에 다시 붙어도 거절하지 않는다
COALESCE_SEC = 0.02
RATE_BURST = 20.0
RATE_PER_SEC = 5.0
HOST_POLL_SEC = 5.0
BUILD_RETRY_SEC = (0.5, 1.0, 2.0)  # 상태 빌드가 일시적으로 실패하면(DB 잠금 등) 다시 시도한다. 다 쓰면 다음 변경 때 다시 보낸다
STALE_SEC = 40.0  # 서버 ping(25s)에 대한 pong 을 한 번 놓친 소켓은 반쯤 죽은 것으로 본다 (IDLE_TIMEOUT 60s 보다 짧다)
HOST_ACTIVE_STATUSES = ("LOBBY", "RUNNING", "RESULT")

CLOSE_AUTH = 4401
CLOSE_REVOKED = 4001
CLOSE_TOO_BIG = 1009
CLOSE_IDLE = 4408
CLOSE_RATE = 4429
CLOSE_LIMIT = 4429
CLOSE_REPLACED = 4410  # 같은 플레이어의 새 소켓에 자리를 내주고 닫힌 오래된(반쯤 죽은) 소켓


@dataclass(eq=False)
class Conn:
    ws: object
    loop: asyncio.AbstractEventLoop
    room_id: str
    room_code: str
    player_id: str
    token: str
    token_version: int
    dirty: asyncio.Event = field(default_factory=asyncio.Event)
    revoked: bool = False
    queued: bool = False  # 이미 wake 가 예약되어 있으면 notify 가 다시 예약하지 않는다
    evicted: bool = False  # 새 소켓에 밀려 닫히는 중
    first_in_room: bool = False  # 등록 시 방에 다른 소켓이 하나도 없었음
    last_recv: float = field(default_factory=time.monotonic)  # 마지막 수신 시각 (pong 포함)

    def wake(self) -> None:  # 이벤트 루프 스레드에서 호출
        self.dirty.set()


class Hub:
    def __init__(self, ctx: AppContext) -> None:
        self.ctx = ctx
        self._lock = threading.Lock()
        self._conns: dict[str, set[Conn]] = {}
        # room_id -> (host_player_id, disconnected_at_ms)
        self._host_pending: dict[str, tuple[str, int]] = {}
        self._host_timers: dict[str, asyncio.Task] = {}
        self._bg: set[asyncio.Task] = set()
        self.max_per_player = MAX_PER_PLAYER
        self.max_per_room = MAX_PER_ROOM
        self.max_per_ip = MAX_PER_IP
        self.max_pending_per_ip = MAX_PENDING_PER_IP
        self.stale_sec = STALE_SEC
        self._ip_total: dict[str, int] = {}
        self._ip_pending: dict[str, int] = {}

    # ───────── Notifier 인터페이스 (동기, 스레드 안전) ─────────

    def presence(self, room_id: str) -> set[str]:
        with self._lock:
            return {c.player_id for c in self._conns.get(room_id, ())}

    def notify(self, room_id: str) -> None:
        with self._lock:
            targets = list(self._conns.get(room_id, ()))
        for c in targets:
            if c.queued:
                continue
            c.queued = True
            self._call(c, c.wake)

    def revoke(self, player_id: str) -> None:
        with self._lock:
            targets = [c for cs in self._conns.values() for c in cs if c.player_id == player_id]
        for c in targets:
            c.revoked = True
            self._call(c, c.wake)

    @staticmethod
    def _call(c: Conn, fn) -> None:
        try:
            c.loop.call_soon_threadsafe(fn)
        except RuntimeError:  # 루프가 이미 닫힘
            pass

    # ───────── 등록 ─────────

    def _register(self, c: Conn) -> bool:
        """한도 검사와 등록을 한 번에 (경쟁 없이). 한도를 넘으면 등록하지 않고 False.

        한도에 걸렸을 때 같은 플레이어의 반쯤 죽은 소켓(`stale_sec` 이상 무수신)이 있으면 가장 오래된 것을 내보내고 등록한다.
        """
        now = time.monotonic()
        victim: Conn | None = None
        with self._lock:
            s = self._conns.setdefault(c.room_id, set())
            mine = [x for x in s if x.player_id == c.player_id]
            first = not s
            if len(mine) >= self.max_per_player or len(s) >= self.max_per_room:
                stale = [x for x in mine if now - x.last_recv >= self.stale_sec]
                if stale and len(mine) - 1 < self.max_per_player and len(s) - 1 < self.max_per_room:
                    victim = min(stale, key=lambda x: x.last_recv)
                if victim is None:
                    if not s:
                        del self._conns[c.room_id]
                    return False
                s.discard(victim)
                victim.evicted = True
            c.first_in_room = first
            s.add(c)
        if victim is not None:
            self._call(victim, victim.wake)
        return True

    def _ip_enter(self, ip: str) -> bool:
        with self._lock:
            if self._ip_pending.get(ip, 0) >= self.max_pending_per_ip or self._ip_total.get(ip, 0) >= self.max_per_ip:
                return False
            self._ip_pending[ip] = self._ip_pending.get(ip, 0) + 1
            self._ip_total[ip] = self._ip_total.get(ip, 0) + 1
            return True

    def _ip_authed(self, ip: str) -> None:
        with self._lock:
            self._dec(self._ip_pending, ip)

    def _ip_leave(self, ip: str, pending: bool) -> None:
        with self._lock:
            if pending:
                self._dec(self._ip_pending, ip)
            self._dec(self._ip_total, ip)

    @staticmethod
    def _dec(d: dict[str, int], k: str) -> None:
        n = d.get(k, 0) - 1
        if n > 0:
            d[k] = n
        else:
            d.pop(k, None)

    def _unregister(self, c: Conn) -> bool:
        """등록 해제. 그 플레이어의 마지막 소켓이었으면 True."""
        with self._lock:
            s = self._conns.get(c.room_id)
            if s is not None:
                s.discard(c)
                if not s:
                    del self._conns[c.room_id]
            return not any(x.player_id == c.player_id for x in (s or ()))

    # ───────── 방장 자동 이양 ─────────

    def host_disconnected(self, room_id: str, player_id: str, now_ms: int) -> bool:
        """방장의 마지막 소켓이 끊겼을 때 기록(LOBBY/RUNNING/RESULT). 기록했으면 True."""
        with closing(self.ctx.connect()) as conn:
            row = conn.execute("SELECT status, host_player_id FROM rooms WHERE id = ?", (room_id,)).fetchone()
        if row is None or row["status"] not in HOST_ACTIVE_STATUSES or row["host_player_id"] != player_id:
            return False
        self._host_pending[room_id] = (player_id, now_ms)
        return True

    def arm_host_grace(self, room_id: str, now_ms: int, first_in_room: bool = False) -> bool:
        """누군가 접속했을 때 방장이 접속 중이 아니면 유예를 시작한다(서버 재시작 직후 방장이 한 번도 접속하지 않은 방 포함).

        이미 같은 방장의 유예가 진행 중이면 시작 시각을 유지한다. 방이 비어 있다가 첫 소켓이 들어온 경우(서버 재시작·전원 끊김 후
        복귀)는 모두가 함께 돌아올 시간을 주기 위해 지금부터 다시 센다. 유예가 진행 중이면 True.
        """
        with closing(self.ctx.connect()) as conn:
            row = conn.execute("SELECT status, host_player_id FROM rooms WHERE id = ?", (room_id,)).fetchone()
        if row is None or row["status"] not in HOST_ACTIVE_STATUSES or row["host_player_id"] is None:
            self._host_pending.pop(room_id, None)
            return False
        host_id = row["host_player_id"]
        if host_id in self.presence(room_id):
            self._host_pending.pop(room_id, None)
            return False
        cur = self._host_pending.get(room_id)
        if cur is None or cur[0] != host_id or first_in_room:
            self._host_pending[room_id] = (host_id, now_ms)
        return True

    def host_changed(self, room_id: str) -> None:
        """방장이 수동 이양·퇴장으로 바뀐 뒤(스레드에서 호출 가능): 새 방장이 접속 중이 아니면 유예를 시작한다."""
        with self._lock:
            c = next(iter(self._conns.get(room_id, ())), None)
        if c is None:
            return  # 접속자가 없으면 다음 첫 접속(arm_host_grace)에서 처리된다
        self._call(c, lambda: self._spawn(self._arm_and_schedule(room_id)))

    def _spawn(self, coro) -> None:
        t = asyncio.get_running_loop().create_task(coro)
        self._bg.add(t)
        t.add_done_callback(self._bg.discard)

    async def _arm_and_schedule(self, room_id: str) -> None:
        try:
            if await asyncio.to_thread(self.arm_host_grace, room_id, self.ctx.clock.now_ms(), False):
                self._schedule_host_timer(room_id)
        except Exception as e:
            log.error("host grace arming failed: %s", type(e).__name__)

    def host_reconnected(self, room_id: str, player_id: str) -> None:
        p = self._host_pending.get(room_id)
        if p is not None and p[0] == player_id:
            self._host_pending.pop(room_id, None)
            t = self._host_timers.pop(room_id, None)
            if t is not None:
                try:
                    t.get_loop().call_soon_threadsafe(t.cancel)
                except RuntimeError:
                    pass

    def evaluate_host_grace(self, room_id: str, now_ms: int) -> str | None:
        """유예 조건 평가(동기, 시계 무관). 이양이 일어나면 새 방장 id, 아니면 None."""
        p = self._host_pending.get(room_id)
        if p is None:
            return None
        host_id, since = p
        if host_id in self.presence(room_id):
            self._host_pending.pop(room_id, None)
            return None
        if now_ms - since < self.ctx.settings.host_grace_sec * 1000:
            return None
        with closing(self.ctx.connect()) as conn:
            row = conn.execute("SELECT status, host_player_id FROM rooms WHERE id = ?", (room_id,)).fetchone()
            if row is None or row["status"] not in HOST_ACTIVE_STATUSES or row["host_player_id"] != host_id:
                self._host_pending.pop(room_id, None)
                return None
            new_host = rooms_svc.auto_transfer_host(conn, room_id, now_ms, ctx=self.ctx,
                                                    connected=self.presence(room_id))
        if new_host is not None:
            self._host_pending.pop(room_id, None)
        return new_host

    def _schedule_host_timer(self, room_id: str) -> None:
        old = self._host_timers.pop(room_id, None)
        if old is not None:
            old.cancel()
        self._host_timers[room_id] = asyncio.get_running_loop().create_task(self._host_timer(room_id))

    async def _host_timer(self, room_id: str) -> None:
        try:
            polled = False
            while True:
                p = self._host_pending.get(room_id)
                if p is None:
                    return
                remaining = p[1] + self.ctx.settings.host_grace_sec * 1000 - self.ctx.clock.now_ms()
                if remaining > 0:
                    delay = remaining / 1000.0
                else:  # 유예는 지났지만 후보가 없었다: 천천히 다시 본다
                    delay = HOST_POLL_SEC if polled else 0.0
                polled = True
                await asyncio.sleep(delay)
                if room_id not in self._host_pending:
                    return
                new_host = await asyncio.to_thread(self.evaluate_host_grace, room_id, self.ctx.clock.now_ms())
                if new_host is not None:
                    return
                if not self.presence(room_id):
                    return  # 아무도 없으면 폴링하지 않는다 (유예 기록은 남고 다음 첫 접속에서 다시 시작)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # 타이머 실패가 서버를 죽이지 않게
            log.error("host timer failed: %s", type(e).__name__)
        finally:
            if self._host_timers.get(room_id) is asyncio.current_task():
                self._host_timers.pop(room_id, None)

    # ───────── 상태 빌드 (스레드에서 실행) ─────────

    def _build_frame(self, c: Conn) -> str | None:
        """이 연결 플레이어 기준 state 프레임. 인증이 더 이상 유효하지 않으면 None."""
        with closing(self.ctx.connect()) as conn:
            who = authenticate(conn, c.room_code, c.token)
            if who is None or who.token_version != c.token_version or who.player_id != c.player_id:
                return None
            try:
                state = build_state(conn, self.ctx, c.room_id, c.player_id, connected=self.presence(c.room_id))
            except LookupError:
                return None
        return json.dumps({"type": "state", "payload": state.model_dump(mode="json")}, ensure_ascii=False)

    def _auth(self, code: str, token: str):
        with closing(self.ctx.connect()) as conn:
            return authenticate(conn, code, token)

    # ───────── 소켓 처리 ─────────

    async def serve(self, ws, code: str) -> None:
        ip = client_ip(ws, self.ctx)
        if not self._ip_enter(ip):  # 비싼 일(accept·DB) 전에 거절
            await _safe_close(ws, CLOSE_LIMIT)
            return
        pending = True
        try:
            await ws.accept()
            loop = asyncio.get_running_loop()
            who = await self._handshake(ws, code)
            pending = False
            self._ip_authed(ip)
            if who is None:
                await _safe_close(ws, CLOSE_AUTH)
                return
            auth, token = who
            c = Conn(ws, loop, auth.room_id, normalize_code(code), auth.player_id, token, auth.token_version)
            if not self._register(c):
                await _safe_close(ws, CLOSE_LIMIT)
                return
            await self._run(c)
        finally:
            self._ip_leave(ip, pending)

    async def _run(self, c: Conn) -> None:
        ws, loop = c.ws, c.loop
        self.host_reconnected(c.room_id, c.player_id)
        self.notify(c.room_id)  # 접속 상태 변경 + 이 연결의 첫 state (dirty 가 선세팅)
        c.dirty.set()
        code_out: int | None = None
        sender = loop.create_task(self._sender(c))
        reader = loop.create_task(self._reader(c))
        try:
            try:  # 방장이 접속 중이 아니면 유예 시작 (서버 재시작 직후 포함)
                if await asyncio.to_thread(self.arm_host_grace, c.room_id, self.ctx.clock.now_ms(), c.first_in_room):
                    self._schedule_host_timer(c.room_id)
            except Exception as e:
                log.error("host grace arming failed: %s", type(e).__name__)
            done, _ = await asyncio.wait({sender, reader}, return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                if not t.cancelled() and t.exception() is None:
                    code_out = t.result()
        finally:
            # 정리는 await 없이 동기로만 한다 (취소 중에도 안전)
            for t in (sender, reader):
                t.cancel()
                t.add_done_callback(_swallow)
            last = self._unregister(c)
            if last:
                self.notify(c.room_id)
                try:
                    if self.host_disconnected(c.room_id, c.player_id, self.ctx.clock.now_ms()):
                        self._schedule_host_timer(c.room_id)
                except Exception as e:
                    log.error("host disconnect handling failed: %s", type(e).__name__)
        if code_out is not None:
            await _safe_close(ws, code_out)

    async def _handshake(self, ws, code: str):
        try:
            msg = await asyncio.wait_for(ws.receive(), AUTH_TIMEOUT_SEC)
        except (asyncio.TimeoutError, Exception):
            return None
        text = msg.get("text") if msg.get("type") == "websocket.receive" else None
        if not isinstance(text, str) or len(text) > MAX_MESSAGE_BYTES:
            return None
        try:
            data = json.loads(text)
        except ValueError:
            return None
        if not isinstance(data, dict) or data.get("type") != "auth" or not isinstance(data.get("token"), str):
            return None
        token = data["token"]
        try:
            auth = await asyncio.to_thread(self._auth, code, token)
        except Exception:
            return None
        return None if auth is None else (auth, token)

    async def _reader(self, c: Conn) -> int | None:
        """수신 루프. 종료 시 보낼 닫기 코드(없으면 None)."""
        tokens = RATE_BURST
        last = time.monotonic()
        while True:
            try:
                msg = await asyncio.wait_for(c.ws.receive(), IDLE_TIMEOUT_SEC)
            except asyncio.TimeoutError:
                return CLOSE_IDLE
            except Exception:
                return None
            if msg.get("type") == "websocket.disconnect":
                return None
            now = time.monotonic()
            c.last_recv = now
            tokens = min(RATE_BURST, tokens + (now - last) * RATE_PER_SEC)
            last = now
            if tokens < 1:
                return CLOSE_RATE
            tokens -= 1
            payload = msg.get("text")
            if payload is None:
                payload = msg.get("bytes") or b""
            if len(payload) > MAX_MESSAGE_BYTES:
                return CLOSE_TOO_BIG
            # pong 포함 모든 메시지는 침묵 타이머만 갱신한다. 알 수 없는 메시지는 무시.

    async def _send(self, c: Conn, text: str) -> bool:
        try:
            await asyncio.wait_for(c.ws.send_text(text), SEND_TIMEOUT_SEC)
            return True
        except Exception:
            return False

    async def _sender(self, c: Conn) -> int | None:
        next_ping = time.monotonic() + PING_INTERVAL_SEC
        failures = 0
        while True:
            try:
                await asyncio.wait_for(c.dirty.wait(), max(0.0, next_ping - time.monotonic()))
            except asyncio.TimeoutError:
                pass
            if c.revoked:
                return CLOSE_REVOKED
            if c.evicted:
                return CLOSE_REPLACED
            if c.dirty.is_set():
                await asyncio.sleep(COALESCE_SEC)  # 연속 notify 를 한 번의 빌드로 합친다
                c.queued = False
                c.dirty.clear()
                try:
                    frame = await asyncio.to_thread(self._build_frame, c)
                except Exception as e:
                    log.error("state build failed: %s", type(e).__name__)
                    if failures < len(BUILD_RETRY_SEC):
                        await asyncio.sleep(BUILD_RETRY_SEC[failures])
                        failures += 1
                        c.dirty.set()
                    continue
                failures = 0
                if c.evicted:
                    return CLOSE_REPLACED
                if frame is None or c.revoked:
                    return CLOSE_REVOKED
                if not await self._send(c, frame):
                    return None  # 느리거나 깨진 소켓은 버린다
            if time.monotonic() >= next_ping:
                next_ping = time.monotonic() + PING_INTERVAL_SEC
                if not await self._send(c, '{"type":"ping"}'):
                    return None


def _swallow(t: asyncio.Task) -> None:
    if not t.cancelled():
        t.exception()  # "never retrieved" 경고 방지


async def _safe_close(ws, code: int) -> None:
    try:
        await asyncio.wait_for(ws.close(code), SEND_TIMEOUT_SEC)
    except Exception:
        pass

"""유휴·방 1/5/10개(6인) 동시 플레이에서 서버(uvicorn)·프록시(Caddy)의 CPU·메모리, 응답 지연, DB 크기, 이미지 전송량 측정.

사용법 (backend/.venv 의 파이썬):
    python tools/ops/measure_resources.py --caddy <caddy.exe> --work <임시 폴더> [--out reports/phase5/resources.json]

합성 시나리오(tools/synthetic/generate.py)를 임시 폴더에 만들어 쓴다: syn-bulk(증거 많음·장문), syn-hires(고해상도 이미지).
모든 트래픽은 Caddy(HTTPS/WSS)를 지난다. 부하 생성기도 같은 PC 에서 돌아 CPU 를 나눠 쓴다. 로컬 PC 측정이며 서버 성능 보증이 아니다.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import random
import shutil
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_stack import REPO, Stack, auth, listening_pid, make_room, rid, ws_login  # noqa: E402

DURATIONS = {"r-read": 15, "r-brief": 10, "r-intro": 8, "r-inv1": 20, "r-talk1": 10, "r-inv2": 20, "r-talk2": 10,
             "r-defense": 8, "r-vote": 25}


# ───────────────────────── 프로세스 자원 ─────────────────────────

if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    class _PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
            (n, ctypes.c_size_t) for n in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                                           "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
                                           "PagefileUsage", "PeakPagefileUsage", "PrivateUsage")]

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.OpenProcess.restype = wintypes.HANDLE
    _k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _k32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    _k32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PMC), wintypes.DWORD]
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]

    def proc_stats(pid: int) -> tuple[float, int, int]:
        """(CPU 초, 작업 집합 바이트, 전용 바이트)"""
        h = _k32.OpenProcess(0x1000 | 0x0010, False, pid)
        if not h:
            raise OSError("OpenProcess failed")
        try:
            t = [wintypes.FILETIME() for _ in range(4)]
            _k32.GetProcessTimes(h, *[ctypes.byref(x) for x in t])
            cpu = sum((x.dwHighDateTime << 32 | x.dwLowDateTime) for x in t[2:]) / 1e7
            m = _PMC()
            m.cb = ctypes.sizeof(m)
            _k32.K32GetProcessMemoryInfo(h, ctypes.byref(m), m.cb)
            return cpu, m.WorkingSetSize, m.PrivateUsage
        finally:
            _k32.CloseHandle(h)
else:
    def proc_stats(pid: int) -> tuple[float, int, int]:
        f = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        cpu = (int(f[11]) + int(f[12])) / os.sysconf("SC_CLK_TCK")
        rss = int(f[21]) * os.sysconf("SC_PAGE_SIZE")
        return cpu, rss, rss


class Sampler(threading.Thread):
    def __init__(self, pids: dict[str, int]) -> None:
        super().__init__(daemon=True)
        self.pids, self.stop_ev = pids, threading.Event()
        self.samples: dict[str, list] = {k: [] for k in pids}

    def sample(self) -> None:
        for k, pid in self.pids.items():
            try:
                self.samples[k].append((time.monotonic(), *proc_stats(pid)))
            except OSError:
                pass

    def run(self) -> None:
        while True:
            self.sample()
            if self.stop_ev.wait(1.0):
                return

    def finish(self) -> dict:
        self.stop_ev.set()
        self.join()
        self.sample()  # 마지막 표본: 짧은 구간에서도 두 개 이상
        out = {}
        for k, s in self.samples.items():
            if not s:
                continue
            wall = max(s[-1][0] - s[0][0], 1e-3)
            # 마지막의 아주 짧은 구간은 타이머 해상도 때문에 값이 튀므로 최대값에서 뺀다
            windows = [(b[1] - a[1]) / (b[0] - a[0]) * 100 for a, b in zip(s, s[1:]) if b[0] - a[0] >= 0.5]
            out[k] = {"cpu_seconds": round(s[-1][1] - s[0][1], 2),
                      "cpu_pct_one_core_avg": round((s[-1][1] - s[0][1]) / wall * 100, 1),
                      "cpu_pct_one_core_peak_1s": round(max(windows, default=0.0), 1),
                      "rss_mb_avg": round(sum(x[2] for x in s) / len(s) / 2**20, 1),
                      "rss_mb_peak": round(max(x[2] for x in s) / 2**20, 1),
                      "private_mb_peak": round(max(x[3] for x in s) / 2**20, 1)}
        return out


# ───────────────────────── 부하 ─────────────────────────


class Metrics:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.lat: dict[str, list[float]] = {}
        self.status: dict[str, int] = {}
        self.error_codes: dict[str, int] = {}  # "분류 상태 오류코드" -> 건수 (원인 확인용. 본문·토큰은 남기지 않는다)
        self.image_bytes = 0
        self.json_bytes = 0
        self.ws_frames = 0
        self.ws_bytes = 0
        self.ws_closed_early = 0
        self.errors: list[str] = []

    def req(self, cat: str, fn) -> httpx.Response:
        t = time.perf_counter()
        r = fn()
        ms = (time.perf_counter() - t) * 1000
        with self.lock:
            self.lat.setdefault(cat, []).append(ms)
            self.status[str(r.status_code)] = self.status.get(str(r.status_code), 0) + 1
            if r.status_code >= 400:
                try:
                    code = r.json()["error"]["code"]
                except Exception:  # noqa: BLE001 - 프록시 오류처럼 JSON 이 아닌 응답
                    code = "?"
                key = f"{cat} {r.status_code} {code}"
                self.error_codes[key] = self.error_codes.get(key, 0) + 1
            if r.headers.get("content-type", "").startswith("image/"):
                self.image_bytes += len(r.content)
            else:
                self.json_bytes += len(r.content)
        return r

    def summary(self) -> dict:
        def pct(v, p):
            return round(v[min(len(v) - 1, int(len(v) * p))], 1)
        lat = {}
        for k, v in sorted(self.lat.items()):
            v = sorted(v)
            lat[k] = {"n": len(v), "p50_ms": pct(v, 0.5), "p95_ms": pct(v, 0.95), "p99_ms": pct(v, 0.99), "max_ms": round(v[-1], 1)}
        return lat


def urls(node):
    if isinstance(node, dict):
        if isinstance(node.get("url"), str) and node["url"].startswith("/api/"):
            yield node["url"]
        for v in node.values():
            yield from urls(v)
    elif isinstance(node, list):
        for v in node:
            yield from urls(v)


class Player(threading.Thread):
    """프런트처럼: WS 로 상태를 받고, 단계가 바뀌면 행동하고, 새 이미지 URL 은 한 번씩 받는다."""

    def __init__(self, stack: Stack, code: str, info: dict, ip: str, m: Metrics, deadline: float) -> None:
        super().__init__(daemon=True)
        self.stack, self.code, self.info, self.ip, self.m, self.deadline = stack, code, info, ip, m, deadline
        self.http = stack.client(ip, timeout=60)
        self.state: dict | None = None
        self.finished = False
        self.seen: set[str] = set()
        self.ws = None

    def get(self, cat: str, tail: str) -> httpx.Response:
        return self.m.req(cat, lambda: self.http.get(f"/api/rooms/{self.code}/{tail}", headers=auth(self.info)))

    def post(self, cat: str, tail: str, body: dict | None = None) -> httpx.Response:
        return self.m.req(cat, lambda: self.http.post(f"/api/rooms/{self.code}/{tail}",
                                                      json={"requestId": rid(), **(body or {})}, headers=auth(self.info)))

    def images(self, payload) -> None:
        for u in urls(payload):
            if u not in self.seen:
                self.seen.add(u)
                self.m.req("image", lambda: self.http.get(u, headers=auth(self.info)))

    def connect(self) -> None:
        self.ws = ws_login(self.stack, self.code, self.info, source_ip=self.ip)
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self) -> None:
        try:
            for raw in self.ws:
                d = json.loads(raw)
                if d["type"] == "ping":
                    self.ws.send('{"type":"pong"}')
                    continue
                with self.m.lock:
                    self.m.ws_frames += 1
                    self.m.ws_bytes += len(raw.encode())
                self.state = d["payload"]
        except Exception:  # noqa: BLE001
            if not self.finished:
                with self.m.lock:
                    self.m.ws_closed_early += 1

    def run(self) -> None:
        done_rounds: set[str] = set()
        next_poll = time.monotonic() + random.uniform(0, 5)
        try:
            while time.monotonic() < self.deadline:
                s = self.state
                if s is None:
                    time.sleep(0.1)
                    continue
                if s["room"]["status"] in ("RESULT", "FINISHED"):
                    self.images(s)
                    if s["room"]["status"] == "FINISHED":
                        self.finished = True
                        return
                ph = s.get("phase")
                if ph and ph["roundId"] not in done_rounds and s["room"]["status"] == "RUNNING":
                    done_rounds.add(ph["roundId"])
                    time.sleep(random.uniform(0.3, 2.0))
                    self.act()
                if time.monotonic() >= next_poll:  # 폴링 대비 지연 표본
                    next_poll = time.monotonic() + 5
                    self.get("state", "state")
                time.sleep(0.2)
        except Exception as e:  # noqa: BLE001
            with self.m.lock:
                self.m.errors.append(type(e).__name__)
        finally:
            self.finished = True

    def act(self) -> None:
        s = self.get("state", "state").json()
        ph = s["phase"]
        self.images(s)
        self.images(self.get("role", "me/role").json())
        inv = s.get("investigation")
        if inv:
            locs = random.sample(inv["locations"], len(inv["locations"]))
            if inv["mode"] == "location":
                picks = [{"locationId": loc["id"]} for loc in locs[:inv["chargesLeft"]]]
            else:
                cards = [c for loc in locs for c in (loc.get("cards") or []) if not c["opened"]]
                picks = [{"evidenceRef": c["ref"]} for c in random.sample(cards, min(len(cards), inv["chargesLeft"]))]
            for body in picks:
                r = self.post("write", "investigate", {"roundIndex": ph["roundIndex"], **body})
                if r.status_code == 200:
                    self.images(r.json()["state"])
                time.sleep(random.uniform(0.3, 1.0))
            mine = self.get("state", "state").json()["evidence"]["mine"]
            for card in mine[:2]:
                if not card["shared"]:
                    self.post("write", "evidence/share", {"evidenceRef": card["ref"]})
            board = self.get("board", "me/board").json()
            self.post("write", "me/notes", {"text": "측정용 메모 " * 40, "baseRev": board["noteRev"]})
        elif ph["type"] == "vote":
            cands = sorted(s["vote"]["candidates"])
            self.post("write", "vote", {"target": cands[0]})
        if ph["advanceMode"] == "all_ready":
            self.post("write", "round/ready", {"roundIndex": ph["roundIndex"]})


def db_size(stack: Stack) -> dict:
    return {suffix or "db": (stack.db.with_name(stack.db.name + suffix).stat().st_size
                            if stack.db.with_name(stack.db.name + suffix).exists() else 0) for suffix in ("", "-wal")}


def run_case(a, scen_root: Path, name: str, scenario: str, rooms: int, idle_sec: int = 0, lobby: bool = False) -> dict:
    work = a.work / name
    shutil.rmtree(work, ignore_errors=True)
    stack = Stack(work, a.caddy, backend_port=a.backend_port, https_port=a.https_port, scenario_dir=str(scen_root))
    stack.start()
    try:
        pids = {"app": listening_pid(a.backend_port) or stack.backend.pid, "caddy": stack.caddy.pid, "load_generator": os.getpid()}
        m = Metrics()
        time.sleep(3)
        players: list[Player] = []
        sampler = Sampler(pids)
        sampler.start()
        t0 = time.monotonic()
        for i in range(rooms):
            ip = f"127.0.0.{50 + i}"  # 방마다 다른 접속 주소 (서로 다른 가정)
            with stack.client(ip) as c:
                code, infos = make_room(c, scenario, 6)
            group = [Player(stack, code, info, ip, m, time.monotonic() + a.game_timeout) for info in infos]
            for p in group:
                p.connect()
            players += group
        if idle_sec:
            time.sleep(idle_sec)
        if rooms and not lobby:
            for i in range(0, len(players), 6):
                group = players[i:i + 6]
                for p in group:
                    assert p.post("setup", "ready", {"ready": True}).status_code == 200
                assert group[0].post("setup", "start").status_code == 200
            for p in players:
                p.start()
            for p in players:
                p.join(max(1.0, p.deadline - time.monotonic()) + 60)
        wall = time.monotonic() - t0
        res = sampler.finish()
        finished = sum(1 for p in players if p.state and p.state["room"]["status"] == "FINISHED")
        out = {"case": name, "scenario": scenario if rooms else None, "rooms": rooms, "players": rooms * 6,
               "wall_sec": round(wall, 1), "processes": res, "db_bytes": db_size(stack)}
        if rooms and not lobby:
            sent = m.image_bytes
            out.update({"players_reached_finished": finished, "latency": m.summary(), "http_status": m.status, "http_error_codes": m.error_codes,
                        "image_mb_total": round(sent / 2**20, 1), "image_mb_per_player": round(sent / 2**20 / len(players), 1),
                        "json_kb_per_player": round(m.json_bytes / 1024 / len(players), 1),
                        "ws_frames_total": m.ws_frames, "ws_kb_per_player": round(m.ws_bytes / 1024 / len(players), 1),
                        "ws_closed_early": m.ws_closed_early, "client_errors": m.errors[:10]})
        for p in players:
            p.finished = True
            if p.ws:
                p.ws.close()
            p.http.close()
        print(json.dumps(out, ensure_ascii=False), flush=True)
        return out
    finally:
        stack.stop()


def build_scenarios(root: Path) -> dict:
    shutil.rmtree(root, ignore_errors=True)
    subprocess.run([sys.executable, str(REPO / "tools" / "synthetic" / "generate.py"), str(root), "--timer", "normal",
                    "--only", "syn-bulk", "syn-hires"], check=True, capture_output=True)
    info = {}
    for d in sorted(p for p in root.iterdir() if (p / "scenario.json").is_file()):
        sj = json.loads((d / "scenario.json").read_text(encoding="utf-8"))
        for r in sj["rounds"]:
            r["durationSec"] = DURATIONS.get(r["id"], 10)
        sj.setdefault("options", {})["revealStepSec"] = 2
        (d / "scenario.json").write_text(json.dumps(sj, ensure_ascii=False, indent=1), encoding="utf-8")
        files = [p for p in (d / "assets").rglob("*") if p.is_file()] if (d / "assets").is_dir() else []
        info[d.name] = {"image_files": len(files), "image_mb": round(sum(p.stat().st_size for p in files) / 2**20, 1)}
    return info


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--caddy", required=True, type=Path)
    ap.add_argument("--work", required=True, type=Path)
    ap.add_argument("--out", type=Path, default=REPO / "reports" / "phase5" / "resources.json")
    ap.add_argument("--rooms", type=int, nargs="+", default=[1, 5, 10])
    ap.add_argument("--idle-sec", type=int, default=60)
    ap.add_argument("--game-timeout", type=int, default=300)
    ap.add_argument("--backend-port", type=int, default=8250)
    ap.add_argument("--https-port", type=int, default=8441)
    a = ap.parse_args()
    a.work.mkdir(parents=True, exist_ok=True)
    scen = a.work / "scenarios"
    scenarios = build_scenarios(scen)
    cases = []
    try:
        cases.append(run_case(a, scen, "idle", "syn-bulk", 0, idle_sec=a.idle_sec))
        cases.append(run_case(a, scen, "idle-lobby-10-rooms", "syn-bulk", 10, idle_sec=a.idle_sec, lobby=True))
        for sc in ("syn-bulk", "syn-hires"):
            for n in a.rooms:
                cases.append(run_case(a, scen, f"play-{sc}-{n}", sc, n))
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return 1
    finally:
        doc = {
            "measured_on": time.strftime("%Y-%m-%d"),
            "environment": {"where": "local development PC (loopback), not a server", "os": platform.system() + " " + platform.release(),
                            "logical_cpus": os.cpu_count(), "python": platform.python_version()},
            "method": {"path": "client -> Caddy (HTTPS/WSS, internal CA) -> uvicorn single process",
                       "cpu": "percent of ONE core; load generator runs on the same PC",
                       "images": "each player downloads every image URL it sees once (re-views would add traffic: no-store)",
                       "round_durations_sec": DURATIONS},
            "scenarios": scenarios,
            "cases": cases,
        }
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
        shutil.rmtree(scen, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

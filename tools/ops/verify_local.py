"""배포 구성의 로컬 검증. 백엔드 + 받아 둔 Caddy 를 임시 폴더에서 띄우고 HTTPS/WSS 로 확인한다.

사용법 (backend/.venv 의 파이썬):
    python tools/ops/verify_local.py --caddy <caddy.exe> --work <임시 폴더> [--idle-sec 360] [--json 결과.json]

EP.00 과 임시 카나리 파일만 쓴다. private_scenarios 는 읽지 않는다. 끝나면 프로세스를 종료한다(작업 폴더 삭제는 호출자 몫).
결과에는 IP·사용자 이름·경로를 넣지 않는다.
"""
from __future__ import annotations

import argparse
import json
import random
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
from contextlib import closing
from pathlib import Path

from websockets.exceptions import ConnectionClosed

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backup_db  # noqa: E402
import restore_db  # noqa: E402
from local_stack import REPO, Stack, auth, make_room, recv_state, rid, wait_until, ws_login  # noqa: E402

SCEN = "ep00-lost-trophy"
RESULTS: list[dict] = []


def record(name: str, ok: bool, detail) -> None:
    RESULTS.append({"check": name, "ok": bool(ok), "detail": detail})
    print(("PASS " if ok else "FAIL ") + name + "  " + json.dumps(detail, ensure_ascii=False), flush=True)


def curl(stack: Stack, path: str, *extra: str) -> tuple[int, dict, bytes]:
    """curl --cacert 로 인증서를 검증하며 요청한다. (--path-as-is: 경로 정규화 없이 그대로 보낸다)"""
    hdr, body = stack.work / "curl.h", stack.work / "curl.b"
    body.unlink(missing_ok=True)
    cmd = [shutil.which("curl") or "curl", "-sS", "--noproxy", "*", "--ssl-revoke-best-effort", "--cacert", str(stack.ca_file),
           "--path-as-is", "-D", str(hdr), "-o", str(body), *extra, stack.base + path]
    p = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=30)
    if p.returncode != 0:
        raise RuntimeError(f"curl exit {p.returncode}: {p.stderr.strip()[:200]}")
    lines = hdr.read_text(errors="replace").splitlines()
    headers: dict[str, list[str]] = {}
    status = 0
    for ln in lines:
        if ln.startswith("HTTP/"):
            status, headers = int(ln.split()[1]), {}
        elif ":" in ln:
            k, v = ln.split(":", 1)
            headers.setdefault(k.strip().lower(), []).append(v.strip())
    return status, headers, body.read_bytes() if body.exists() else b""


def check_static_and_headers(s: Stack) -> None:
    index = (s.web / "index.html").read_bytes()
    st, h, body = curl(s, "/")
    record("https_index", st == 200 and body == index, {"status": st, "bytes": len(body)})
    st2, _, body2 = curl(s, "/r/ABC123")
    record("spa_fallback", st2 == 200 and body2 == index, {"status": st2})
    assets = sorted(p.name for p in (s.web / "assets").iterdir())
    for name in [n for n in assets if n.endswith((".js", ".css"))]:
        sta, ha, b = curl(s, f"/assets/{name}")
        record(f"asset_{Path(name).suffix[1:]}", sta == 200 and b == (s.web / "assets" / name).read_bytes()
               and "immutable" in ha.get("cache-control", [""])[0], {"status": sta, "bytes": len(b), "cache": ha.get("cache-control")})
    sta, ha, _ = curl(s, "/assets/does-not-exist.js")
    record("missing_asset_404", sta == 404 and "immutable" not in " ".join(ha.get("cache-control", [])), {"status": sta})
    sth, hh, b = curl(s, "/api/health")
    record("api_health", sth == 200 and json.loads(b).get("ok") is True and set(json.loads(b)) == {"ok"}, {"status": sth, "body": json.loads(b)})

    expected = {"strict-transport-security": "max-age=31536000", "referrer-policy": "no-referrer",
                "x-content-type-options": "nosniff", "x-frame-options": "DENY"}
    csp_parts = ["default-src 'self'", "frame-ancestors 'none'", "object-src 'none'", "base-uri 'none'",
                 f"connect-src 'self' wss://localhost:{s.https_port}"]
    measured = {}
    ok = True
    for path in ("/", "/r/ABC123", "/api/health", "/api/config", "/api/rooms/ZZZZZZ/state", "/assets/does-not-exist.js"):
        _, h, _ = curl(s, path)
        for k, v in expected.items():
            ok &= h.get(k) == [v]  # 정확히 한 번
        csp = h.get("content-security-policy", [""])
        ok &= len(csp) == 1 and all(p in csp[0] for p in csp_parts)
        ok &= "server" not in h
        measured[path] = sorted(h)
    _, h, _ = curl(s, "/")
    record("security_headers", ok, {"csp": h.get("content-security-policy"), "values": {k: h.get(k) for k in expected},
                                    "paths_checked": list(measured)})
    r = subprocess.run([shutil.which("curl"), "-sS", "--noproxy", "*", "--ssl-revoke-best-effort", "-o", str(s.work / "curl.b"), s.base + "/"],
                       capture_output=True, text=True, errors="replace")
    record("untrusted_without_cacert", r.returncode != 0, {"curl_exit": r.returncode})
    big = s.work / "big.json"
    big.write_bytes(b"{" + b" " * 70_000 + b"}")
    st, _, _ = curl(s, "/api/rooms", "-X", "POST", "-H", "Content-Type: application/json", "--data-binary", f"@{big}")
    record("proxy_body_limit", st == 413, {"status": st})


def check_traversal(s: Stack) -> None:
    """웹 루트 밖의 카나리(가짜 비공개 시나리오·DB·소스)와 실제 서버 파일이 어떤 경로로도 내려가지 않는지."""
    marker = "CANARY_" + rid().replace("-", "")
    for rel in ("private_scenarios/canary/scenario.json", "crimefile.db", ".env", "backend/app/main.py", "data/canary.db"):
        p = s.work / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(marker, encoding="utf-8")
    index = (s.web / "index.html").read_bytes()
    ep_png = (REPO / "backend" / "scenarios" / SCEN / "assets" / "private" / "ep00-photo.png").read_bytes()
    needles = [marker.encode(), b"SQLite format 3", b"def create_app", b'"schemaVersion"', b"SERVER_SECRET", ep_png[:64]]
    targets = [
        "private_scenarios/canary/scenario.json", "crimefile.db", "data/crimefile.db", "data/canary.db", ".env",
        "backend/app/main.py", "app/main.py", "deploy/Caddyfile", "scenarios/ep00-lost-trophy/scenario.json",
        "backend/scenarios/ep00-lost-trophy/variants/4.json", "assets/private/ep00-photo.png", "logs/backend.log",
    ]
    prefixes = ["/", "/../", "/../../", "/assets/../../", "/assets/..%2f..%2f", "/%2e%2e/", "/%2e%2e%2f%2e%2e%2f", "/..%5c..%5c",
                "/assets/%2e%2e/%2e%2e/", "//", "/api/../", "/api/..%2f..%2f", "/api/scenarios/..%2f..%2f"]
    paths = [pre + t for pre in prefixes for t in targets]
    paths += ["/api/scenarios/ep00-lost-trophy/scenario.json", "/api/scenarios/ep00-lost-trophy/variants/4.json",
              "/api/scenarios/ep00-lost-trophy/poster/../variants/4.json", "/api/openapi.json", "/api/docs", "/openapi.json"]
    statuses: dict[int, int] = {}
    leaks = []
    with s.client() as c:
        code, players = make_room(c, SCEN, 4)
    paths += [f"/api/rooms/{code}/assets/evidence/ep00-photo", f"/api/rooms/{code}/assets/portrait/..%2f..%2fscenario.json"]
    for path in paths:
        st, _, body = curl(s, path)
        statuses[st] = statuses.get(st, 0) + 1
        if any(n in body for n in needles) or (st == 200 and body != index):
            leaks.append({"path": path, "status": st})
    for path in (f"/api/rooms/{code}/assets/portrait/..%2f..%2fscenario.json", f"/api/rooms/{code}/assets/evidence/..%2f..%2f..%2fdata%2fcrimefile.db"):
        st, _, body = curl(s, path, "-H", f"Authorization: Bearer {players[0]['token']}")
        statuses[st] = statuses.get(st, 0) + 1
        if st == 200 or any(n in body for n in needles):
            leaks.append({"path": path, "status": st, "authed": True})
    record("no_private_download", not leaks, {"requests": len(paths) + 2, "statuses": statuses, "leaks": leaks[:10],
                                              "note": "200 은 모두 index.html 과 동일(SPA fallback)"})


def check_same_ip_six(s: Stack) -> None:
    with s.client() as c:
        code, players = make_room(c, SCEN, 6)
        socks = [ws_login(s, code, p) for p in players]
        extra = [ws_login(s, code, p) for p in players]  # 전원 재접속 중복(12)
        for w in socks + extra:
            recv_state(w)
        for p in players:
            assert c.post(f"/api/rooms/{code}/ready", json={"requestId": rid(), "ready": True}, headers=auth(p)).status_code == 200
        assert c.post(f"/api/rooms/{code}/start", json={"requestId": rid()}, headers=auth(players[0])).status_code == 200

        def running(w):
            st = recv_state(w)
            while st["room"]["status"] != "RUNNING":
                st = recv_state(w)
            return True
        ok = all(running(w) for w in socks + extra)
        http_ok = all(c.get(f"/api/rooms/{code}/me/role", headers=auth(p)).status_code == 200 for p in players)
        for w in socks + extra:
            w.close()
    record("same_ip_six_players", ok and http_ok, {"players": 6, "concurrent_wss": 12, "all_received_running_state": ok})


def check_xff(s: Stack) -> None:
    """없는 방 조회 30회 제한: 매번 다른 XFF 를 위조해도 XFF 없이 보낸 것과 같게 32번째부터 막혀야 한다. 다른 접속 주소는 영향 없음."""
    codes, plain = [], []
    with s.client("127.0.0.20") as control:  # 대조군: XFF 없이
        for _ in range(40):
            plain.append(control.get("/api/rooms/QQQQQQ/preview").status_code)
    with s.client("127.0.0.21") as attacker, s.client("127.0.0.22") as victim:
        for i in range(40):
            fake = f"203.0.113.{i + 1}, 198.51.100.{random.randint(1, 254)}"
            codes.append(attacker.get("/api/rooms/QQQQQQ/preview", headers={"X-Forwarded-For": fake}).status_code)
        first_429 = codes.index(429) + 1 if 429 in codes else None
        record("xff_spoof_does_not_bypass", first_429 is not None and codes == plain and first_429 <= 32,
               {"first_429_at": first_429, "404": codes.count(404), "429": codes.count(429), "same_as_without_xff": codes == plain})
        # 공격자가 남의 주소를 XFF 에 넣어도 그 사람은 잠기지 않는다
        v = victim.get("/api/rooms/QQQQQQ/preview").status_code
        for _ in range(3):
            attacker.get("/api/rooms/QQQQQQ/preview", headers={"X-Forwarded-For": "127.0.0.23"})
        with s.client("127.0.0.23") as framed:
            f = framed.get("/api/rooms/QQQQQQ/preview").status_code
        record("xff_cannot_lock_others", v == 404 and f == 404, {"other_ip": v, "framed_ip": f})


def check_ws_idle(s: Stack, seconds: int) -> None:
    """클라이언트는 서버 ping 에 pong 만 보낸다(프런트와 같음). 유휴 뒤에도 같은 소켓으로 push 가 와야 한다."""
    with s.client() as c:
        code, players = make_room(c, SCEN, 4)
        ws = ws_login(s, code, players[0])
        recv_state(ws)
        pings, closed = 0, None
        start = time.monotonic()
        try:
            while time.monotonic() - start < seconds:
                try:
                    m = json.loads(ws.recv(timeout=min(30.0, max(0.1, seconds - (time.monotonic() - start)))))
                except TimeoutError:
                    continue
                if m["type"] == "ping":
                    pings += 1
                    ws.send('{"type":"pong"}')
            r = c.post(f"/api/rooms/{code}/ready", json={"requestId": rid(), "ready": True}, headers=auth(players[1]))
            assert r.status_code == 200
            recv_state(ws)
        except ConnectionClosed as e:
            closed = e.rcvd.code if e.rcvd else -1
        elapsed = round(time.monotonic() - start)
        ws.close()
    record("ws_long_idle", closed is None and pings >= seconds // 25 - 1, {"idle_sec": elapsed, "pings": pings, "closed_code": closed})


def check_restart(s: Stack) -> None:
    with s.client() as c:
        code, players = make_room(c, SCEN, 4)
        for p in players:
            c.post(f"/api/rooms/{code}/ready", json={"requestId": rid(), "ready": True}, headers=auth(p))
        assert c.post(f"/api/rooms/{code}/start", json={"requestId": rid()}, headers=auth(players[0])).status_code == 200
        ws = ws_login(s, code, players[0])
        before = recv_state(ws)
        s.stop_backend()
        t0 = time.monotonic()
        closed = None
        try:
            while True:
                recv_state(ws, 20)
        except ConnectionClosed as e:
            closed = e.rcvd.code if e.rcvd else -1
        except TimeoutError:
            pass
        r = c.get("/api/health")
        down, down_headers = r.status_code, r.headers
        s.start_backend()
        ws2 = ws_login(s, code, players[0])
        after = recv_state(ws2)
        took = round(time.monotonic() - t0, 1)
        ws2.close()
    ok = (closed is not None and down == 502 and after["room"]["status"] == "RUNNING"
          and after["phase"]["roundId"] == before["phase"]["roundId"] and after["you"] == before["you"]
          and all(k in down_headers for k in ("content-security-policy", "strict-transport-security", "x-content-type-options")))
    record("restart_reconnect", ok, {"ws_closed_code": closed, "http_while_down": down, "round_before": before["phase"]["roundId"],
                                     "round_after": after["phase"]["roundId"], "down_to_state_sec": took})


def _counts(db: Path) -> dict:
    with closing(sqlite3.connect(str(db))) as c:
        return {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("rooms", "players")}


def check_backup_restore(s: Stack) -> None:
    out = s.work / "backups"
    with s.client() as c:
        code, players = make_room(c, SCEN, 4)
        stop = threading.Event()
        writes = [0]

        def writer():  # 백업 중에도 쓰기가 계속된다 (온라인 백업)
            flag = True
            with s.client("127.0.0.31") as w:
                while not stop.is_set():
                    r = w.post(f"/api/rooms/{code}/ready", json={"requestId": rid(), "ready": flag}, headers=auth(players[1]))
                    writes[0] += r.status_code == 200
                    flag = not flag
                    time.sleep(0.02)
        t = threading.Thread(target=writer)
        t.start()
        try:
            wait_until(lambda: writes[0] >= 5, msg="writer")
            n0 = writes[0]
            made = [backup_db.backup(s.db, out, keep=3) for _ in range(5)]
            wait_until(lambda: writes[0] > n0, msg="writer continues")
        finally:
            stop.set()
            t.join()
        kept = backup_db.list_backups(out)
        final = backup_db.backup(s.db, out, keep=3)
        record("backup_online_and_retention", len(kept) == 3 and kept[-1] == made[-1],
               {"backups_made": 5, "kept": len(kept), "writes_during_run": writes[0], "backup_bytes": final.stat().st_size})
        expected = _counts(final)
    refused = restore_db.main(["--backup", str(final), "--db", str(s.db), "--health-url", f"http://127.0.0.1:{s.backend_port}/api/health"])
    record("restore_refused_while_running", refused == 2, {"exit": refused})

    s.stop_backend()
    size = s.db.stat().st_size
    with open(s.db, "r+b") as f:  # 헤더와 중간 페이지를 덮어써 손상
        f.write(b"\xde\xad" * 2048)
        f.seek(size // 2)
        f.write(b"\xbe\xef" * 2048)
    try:
        backup_db.check_db(s.db)
        corrupted = False
    except RuntimeError:
        corrupted = True
    try:
        s.start_backend()
        started = True
        s.stop_backend()
    except AssertionError:
        started = False
        s._kill(s.backend)
    rc = restore_db.main(["--backup", str(final), "--db", str(s.db), "--health-url", f"http://127.0.0.1:{s.backend_port}/api/health"])
    s.start_backend()
    with s.client() as c:
        st = c.get(f"/api/rooms/{code}/state", headers=auth(players[0]))
    ok = corrupted and rc == 0 and st.status_code == 200 and _counts(s.db) == expected
    record("backup_corrupt_restore", ok, {"corruption_detected": corrupted, "server_started_on_corrupt_db": started,
                                          "restore_exit": rc, "state_after": st.status_code, "rows": _counts(s.db), "rows_expected": expected})
    bad = out / "bad.db"
    bad.write_bytes(b"not a database" * 100)
    s.stop_backend()
    before = s.db.read_bytes()
    rc = restore_db.main(["--backup", str(bad), "--db", str(s.db), "--health-url", ""])
    record("restore_rejects_bad_backup", rc == 1 and s.db.read_bytes() == before, {"exit": rc})
    s.start_backend()


def check_logs(s: Stack) -> None:
    """위의 모든 시험 뒤 로그에 토큰·비밀키·방 코드(접근 로그)가 남지 않았는지."""
    with s.client() as c:
        code, players = make_room(c, SCEN, 4)
        c.get(f"/api/rooms/{code}/state", headers=auth(players[0]))
        c.get(f"/r/{code}")
        ws = ws_login(s, code, players[0])
        recv_state(ws)
        ws.close()
        r = c.post(f"/api/rooms/{code}/me/recovery-code", json={"requestId": rid()}, headers=auth(players[0]))
        rec = r.json()["recoveryCode"]
    time.sleep(1)
    texts = {p.name: p.read_text(errors="replace") for p in s.logs.iterdir() if p.is_file()}
    secret_hits = [n for n, t in texts.items() if any(x in t for x in (players[0]["token"], rec, s.secret))]
    code_hits = [n for n, t in texts.items() if code in t]
    record("logs_have_no_secrets", not secret_hits, {"files": sorted(texts), "files_with_token_or_secret": secret_hits})
    record("logs_have_no_room_code", not code_hits, {"files_with_room_code": code_hits})


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--caddy", required=True, type=Path)
    ap.add_argument("--work", required=True, type=Path)
    ap.add_argument("--web", type=Path, default=None)
    ap.add_argument("--idle-sec", type=int, default=360)
    ap.add_argument("--backend-port", type=int, default=8240)
    ap.add_argument("--https-port", type=int, default=8440)
    ap.add_argument("--json", type=Path, default=None)
    a = ap.parse_args()
    s = Stack(a.work, a.caddy, web=a.web, backend_port=a.backend_port, https_port=a.https_port)
    try:
        s.start()
        for fn in (check_static_and_headers, check_traversal, check_same_ip_six, check_xff, check_restart,
                   check_backup_restore, lambda x: check_ws_idle(x, a.idle_sec), check_logs):
            try:
                fn(s)
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                record(getattr(fn, "__name__", "ws_long_idle"), False, {"error": type(e).__name__})
    finally:
        s.stop()
    failed = [r["check"] for r in RESULTS if not r["ok"]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} passed" + (f", failed: {failed}" if failed else ""))
    if a.json:
        a.json.write_text(json.dumps({"date": time.strftime("%Y-%m-%d"), "results": RESULTS}, ensure_ascii=False, indent=1), encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

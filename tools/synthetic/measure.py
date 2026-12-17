"""실서버(uvicorn 1프로세스)에 합성 시나리오 6인 게임을 한 판 돌리고 이미지·상태 응답의 크기와 시간을 잰다.

    backend/.venv/Scripts/python tools/synthetic/measure.py <generate.py 출력폴더> [--scenario syn-hires] [--port 8230] [--json 파일]

`--timer short` 로 만든 출력 폴더를 써야 한다 (라운드가 실제 시간으로 흐른다). 서버와 임시 DB 는 끝나면 정리한다.
측정값은 같은 PC 의 루프백 기준이며 무선망·휴대폰 성능이 아니다.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import images  # noqa: E402

BACKEND = Path(__file__).resolve().parents[2] / "backend"


def rid() -> str:
    return str(uuid.uuid4())


def walk_urls(node):
    if isinstance(node, dict):
        if isinstance(node.get("url"), str) and node["url"].startswith("/api/"):
            yield node["url"]
        for v in node.values():
            yield from walk_urls(v)
    elif isinstance(node, list):
        for v in node:
            yield from walk_urls(v)


class Game:
    def __init__(self, http: httpx.Client, scenario: str, size: int) -> None:
        self.http = http
        r = http.post("/api/rooms", json={"requestId": rid(), "scenarioId": scenario, "players": size, "nickname": "p1"})
        r.raise_for_status()
        self.code = r.json()["roomCode"]
        self.tokens = [r.json()["token"]]
        for i in range(1, size):
            r = http.post(f"/api/rooms/{self.code}/join", json={"requestId": rid(), "nickname": f"p{i + 1}"})
            r.raise_for_status()
            self.tokens.append(r.json()["token"])

    def h(self, i: int) -> dict:
        return {"Authorization": f"Bearer {self.tokens[i]}"}

    def get(self, i: int, tail: str) -> httpx.Response:
        r = self.http.get(f"/api/rooms/{self.code}/{tail}", headers=self.h(i))
        r.raise_for_status()
        return r

    def post(self, i: int, tail: str, **body) -> httpx.Response:
        return self.http.post(f"/api/rooms/{self.code}/{tail}", json={"requestId": rid(), **body}, headers=self.h(i))

    def play(self) -> None:
        n = len(self.tokens)
        for i in range(n):
            self.post(i, "ready", ready=True).raise_for_status()
        self.post(0, "start").raise_for_status()
        chars = [self.get(i, "state").json()["you"]["characterId"] for i in range(n)]
        done: set[str] = set()
        end = time.monotonic() + 240
        while time.monotonic() < end:
            s = self.get(0, "state").json()
            status, phase = s["room"]["status"], s.get("phase") or {}
            if status == "FINISHED":
                return
            key = f"{phase.get('roundId')}/{phase.get('stage')}"
            if status == "RUNNING" and key not in done:
                done.add(key)
                if phase["type"] == "investigation":
                    for i in range(n):
                        inv = self.get(i, "state").json()["investigation"]
                        locs = inv["locations"]
                        if inv["mode"] == "location":
                            for k in range(inv["chargesTotal"]):
                                self.post(i, "investigate", roundIndex=phase["roundIndex"], locationId=locs[(i + k) % len(locs)]["id"])
                        else:
                            refs = [c["ref"] for loc in locs for c in loc["cards"] if not c["opened"]]
                            for ref in refs[i * 3 % max(1, len(refs)):][:inv["chargesTotal"]]:
                                self.post(i, "investigate", roundIndex=phase["roundIndex"], evidenceRef=ref)
                    for i in range(n):
                        for card in self.get(i, "state").json()["evidence"]["mine"]:
                            if not card["shared"]:
                                self.post(i, "evidence/share", evidenceRef=card["ref"])
                elif phase["type"] == "vote" and phase["stage"] != "revote_discussion":
                    cands = [self.get(i, "state").json()["vote"]["candidates"] for i in range(n)]
                    for i in range(n):
                        target = chars[0] if chars[0] in cands[i] else cands[i][0]
                        self.post(i, "vote", target=target)
                elif phase.get("advanceMode") == "all_ready":
                    for i in range(n):
                        self.post(i, "round/ready", roundIndex=phase["roundIndex"])
            time.sleep(0.2)
        raise RuntimeError("게임이 제한 시간 안에 끝나지 않았습니다")


def timed(http: httpx.Client, url: str, headers: dict) -> tuple[float, httpx.Response]:
    t0 = time.perf_counter()
    r = http.get(url, headers=headers)
    ms = (time.perf_counter() - t0) * 1000
    r.raise_for_status()
    return ms, r


def measure(base: str, scenario: str, size: int, repeat: int) -> dict:
    with httpx.Client(base_url=base, timeout=60) as http:
        game = Game(http, scenario, size)
        game.play()
        urls: dict[str, int] = {}
        per_player: list[set[str]] = []
        json_sizes = {}
        for i in range(size):
            mine = set()
            for tail in ("state", "me/role"):
                samples = [timed(http, f"/api/rooms/{game.code}/{tail}", game.h(i)) for _ in range(repeat)]
                mine |= set(walk_urls(samples[0][1].json()))
                cur = json_sizes.get(tail, {"bytes": 0, "medianMs": 0.0})
                json_sizes[tail] = {"bytes": max(cur["bytes"], len(samples[0][1].content)),
                                    "medianMs": round(max(cur["medianMs"], statistics.median(s[0] for s in samples)), 1)}
            per_player.append(mine)
            for u in mine:
                urls.setdefault(u, i)
        rows = []
        for url, i in sorted(urls.items()):
            samples = [timed(http, url, game.h(i)) for _ in range(repeat)]
            data = samples[0][1].content
            info = images.read_info(data)
            rows.append({"asset": url.split("/assets/")[1].split("/")[0], "format": info[0] if info else None,
                         "width": info[1] if info else None, "height": info[2] if info else None, "bytes": len(data),
                         "medianMs": round(statistics.median(s[0] for s in samples), 1),
                         "maxMs": round(max(s[0] for s in samples), 1),
                         "cacheControl": samples[0][1].headers.get("cache-control")})
        size_of = {url: row["bytes"] for url, row in zip(sorted(urls), rows)}
        out = {"scenario": scenario, "players": size, "json": json_sizes, "images": rows}
        if rows:
            largest = max(size_of, key=size_of.get)
            i = urls[largest]

            def one(_):
                with httpx.Client(base_url=base, timeout=60) as c:
                    return timed(c, largest, game.h(i))[0]

            with cf.ThreadPoolExecutor(size) as ex:
                times = list(ex.map(one, range(size)))
            out["concurrent"] = {"clients": size, "bytesEach": size_of[largest], "slowestMs": round(max(times), 1)}
            sizes = sorted(size_of.values())
            out["summary"] = {
                "count": len(rows), "totalBytes": sum(sizes), "minBytes": sizes[0], "medianBytes": int(statistics.median(sizes)),
                "maxBytes": sizes[-1], "medianOfMedianMs": round(statistics.median(r["medianMs"] for r in rows), 1),
                "maxMedianMs": max(r["medianMs"] for r in rows),
                "maxPerPlayerBytes": max(sum(size_of[u] for u in mine) for mine in per_player),
            }
        return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="합성 시나리오 응답 크기·시간 측정 (로컬 루프백)")
    ap.add_argument("root", help="generate.py --timer short 의 출력 폴더")
    ap.add_argument("--scenario", default="syn-hires")
    ap.add_argument("--players", type=int, default=6, choices=(4, 5, 6))
    ap.add_argument("--port", type=int, default=8230)
    ap.add_argument("--repeat", type=int, default=5)
    ap.add_argument("--json", dest="out", help="결과 JSON 저장 경로")
    args = ap.parse_args(argv)
    base = f"http://127.0.0.1:{args.port}"
    try:
        httpx.get(base + "/api/health", timeout=1)
        print(f"포트 {args.port} 를 이미 다른 서버가 쓰고 있습니다.", file=sys.stderr)
        return 2
    except httpx.HTTPError:
        pass
    tmp = tempfile.mkdtemp(prefix="cf-measure-")
    try:
        env = {**os.environ, "CRIMEFILE_DEV": "1", "SERVER_SECRET": "measure-" + uuid.uuid4().hex + uuid.uuid4().hex,
               "DB_PATH": str(Path(tmp) / "m.db"), "SCENARIO_DIR": str(Path(args.root).resolve()), "PUBLIC_BASE_URL": base,
               "TICKER_INTERVAL_MS": "200"}
        with open(Path(tmp) / "server.log", "wb") as log:
            proc = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "app.main:create_app", "--factory", "--host", "127.0.0.1", "--port",
                 str(args.port), "--no-proxy-headers", "--log-level", "warning"],
                cwd=str(BACKEND), env=env, stdout=log, stderr=subprocess.STDOUT)
            try:
                end = time.monotonic() + 30
                while True:
                    try:
                        if httpx.get(base + "/api/health", timeout=1).status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    if proc.poll() is not None or time.monotonic() > end:
                        raise RuntimeError("서버가 시작되지 않았습니다")
                    time.sleep(0.2)
                result = measure(base, args.scenario, args.players, args.repeat)
            finally:
                proc.kill()
                proc.wait(10)
    finally:
        for _ in range(25):  # Windows 는 프로세스 종료 직후 로그·DB 파일이 잠시 잠겨 있을 수 있다
            shutil.rmtree(tmp, ignore_errors=True)
            if not os.path.exists(tmp):
                break
            time.sleep(0.2)
        else:
            print(f"임시 폴더를 지우지 못했습니다: {tmp}", file=sys.stderr)
    if args.out:
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

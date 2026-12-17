"""브라우저 E2E 용 파이썬 봇(HTTP API). 사용자(브라우저)가 만든 방에 N명이 들어와 /ready 하고, 게임이 시작되면 정책대로 플레이한다.
python bot.py CODE --n 3 [--base http://127.0.0.1:8000] [--consent always|never|after:SEC] [--vote culprit|split|<charId>|never]
              [--invest all|none|first] [--no-ready] [--log bot.log]
- consent: 라운드 전원 동의 버튼을 누르는 정책 (never 면 타이머 만료까지 기다리게 한다)
- vote: culprit 은 합성 시나리오의 범인(4인 charlie / 5인 echo / 6인 foxtrot)에게, split 은 서로 다른 후보에게 분산(동률 유도)
봇 로그는 stdout, 최종 상태 요약을 마지막에 출력한다. 합성 시나리오 전용."""
import argparse
import sys
import threading
import time
import uuid

import httpx

CULPRITS = {4: "charlie", 5: "echo", 6: "foxtrot"}


class Bot:
    def __init__(self, base: str, code: str, nick: str, log):
        self.h = httpx.Client(base_url=base, timeout=15)
        self.code, self.nick, self.log = code, nick, log
        self.token = self.pid = ""
        self.stop = False
        self.consent = "always"
        self.vote_policy = "culprit"
        self.invest = "all"
        self.joined_at = 0.0
        self.votes: dict = {}

    ctl_path = ""

    def reload_ctl(self):
        """--ctl JSON 파일({consent,vote,invest,paused_bots})을 매 루프 읽어 정책을 바꾼다 (실행 중 제어)."""
        if not self.ctl_path:
            return
        try:
            import json, os
            if os.path.exists(self.ctl_path):
                d = json.load(open(self.ctl_path, encoding="utf-8"))
                self.consent = d.get("consent", self.consent)
                self.vote_policy = d.get("vote", self.vote_policy)
                self.invest = d.get("invest", self.invest)
                self.votes = d.get("votes", {})  # {닉네임 또는 닉네임@투표차수: 대상 캐릭터ID}
        except Exception:  # noqa: BLE001
            pass

    def hdr(self):
        return {"Authorization": f"Bearer {self.token}"}

    def join(self):
        r = self.h.post(f"/api/rooms/{self.code}/join", json={"requestId": str(uuid.uuid4()), "nickname": self.nick})
        r.raise_for_status()
        j = r.json()
        self.token, self.pid, self.seat = j["token"], j["playerId"], j["seatNo"]
        return j

    def post(self, tail, body=None):
        b = dict(body or {})
        b.setdefault("requestId", str(uuid.uuid4()))
        r = self.h.post(f"/api/rooms/{self.code}/{tail}", json=b, headers=self.hdr())
        if r.status_code >= 400:
            self.log(f"[{self.nick}] POST {tail} -> {r.status_code} {r.text[:120]}")
        return r

    def state(self):
        r = self.h.get(f"/api/rooms/{self.code}/state", headers=self.hdr())
        r.raise_for_status()
        return r.json()

    def ready(self):
        return self.post("ready", {"ready": True})

    def loop(self):
        seen = set()
        first_seen: dict = {}
        while not self.stop:
            self.reload_ctl()
            try:
                s = self.state()
            except Exception as e:  # noqa: BLE001
                self.log(f"[{self.nick}] state error {e!r}")
                time.sleep(1)
                continue
            st = s["room"]["status"]
            if st in ("FINISHED", "ABORTED"):
                self.log(f"[{self.nick}] room {st}")
                return
            ph = s.get("phase")
            if st == "RUNNING" and ph and not ph.get("paused"):
                key = (ph["roundIndex"], ph.get("stage"))
                first_seen.setdefault(key, time.time())
                rr = s.get("roundReady")
                # 조사
                inv = s.get("investigation")
                if inv and ph["type"] == "investigation" and inv["chargesLeft"] > 0 and self.invest != "none":
                    if inv["mode"] == "location":
                        for loc in inv["locations"]:
                            if not loc["visited"]:
                                r = self.post("investigate", {"roundIndex": ph["roundIndex"], "locationId": loc["id"]})
                                self.log(f"[{self.nick}] investigate {loc['id']} -> {r.status_code}")
                                break
                    else:
                        for loc in inv["locations"]:
                            for c in loc.get("cards") or []:
                                if not c["opened"]:
                                    self.post("investigate", {"roundIndex": ph["roundIndex"], "evidenceRef": c["ref"]})
                                    break
                # 전원 동의
                if rr and not rr["you"] and self.consent != "never":
                    delay = 0.0
                    if self.consent.startswith("after:"):
                        delay = float(self.consent.split(":")[1])
                    if time.time() - first_seen[key] >= delay:
                        r = self.post("round/ready", {"roundIndex": ph["roundIndex"]})
                        self.log(f"[{self.nick}] consent r{ph['roundIndex']} -> {r.status_code}")
            v = s.get("vote")
            if v and not v["youVoted"] and self.vote_policy != "never" and not (ph or {}).get("paused"):
                cand = v["candidates"]
                me = s["you"].get("characterId")
                cul = CULPRITS.get(s["room"]["targetPlayers"])
                fixed = self.votes.get(f"{self.nick}@{v['voteRound']}") or self.votes.get(self.nick)
                if fixed:
                    t = fixed if fixed in cand else cand[0]
                elif self.vote_policy == "culprit":
                    t = cul if cul in cand else cand[0]
                elif self.vote_policy == "split":
                    others = [c for c in cand if c != me]
                    t = others[int(self.seat) % len(others)]
                else:
                    t = self.vote_policy if self.vote_policy in cand else cand[0]
                r = self.post("vote", {"target": t})
                self.log(f"[{self.nick}] vote {t} (round {v['voteRound']}) -> {r.status_code}")
            time.sleep(0.4)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("code")
    ap.add_argument("--n", type=int, default=3)
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--consent", default="always")
    ap.add_argument("--vote", default="culprit")
    ap.add_argument("--invest", default="all")
    ap.add_argument("--no-ready", action="store_true")
    ap.add_argument("--log", default="")
    ap.add_argument("--prefix", default="봇")
    ap.add_argument("--ctl", default="")
    a = ap.parse_args()
    lf = open(a.log, "a", encoding="utf-8") if a.log else None
    lock = threading.Lock()

    def log(m):
        with lock:
            line = time.strftime("%H:%M:%S ") + m
            print(line, flush=True)
            if lf:
                lf.write(line + "\n")
                lf.flush()

    bots = []
    for i in range(a.n):
        b = Bot(a.base, a.code, f"{a.prefix}{i + 1}", log)
        b.consent, b.vote_policy, b.invest = a.consent, a.vote, a.invest
        b.ctl_path = a.ctl
        b.join()
        if not a.no_ready:
            b.ready()
        log(f"[{b.nick}] joined seat {b.seat}")
        bots.append(b)
    ths = [threading.Thread(target=b.loop, daemon=True) for b in bots]
    for t in ths:
        t.start()
    try:
        for t in ths:
            while t.is_alive():
                t.join(0.5)
    except KeyboardInterrupt:
        pass
    log("bots done")


if __name__ == "__main__":
    main()

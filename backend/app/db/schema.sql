-- CRIME FILE SQLite 스키마 (Phase 1).
-- 방 상태 복구에 필요한 모든 정보가 여기에 있다 (메모리 전용 상태 없음).
-- 시각은 모두 epoch 밀리초(INTEGER). 비밀(토큰·복구 코드)은 해시만 저장한다.
-- 이 파일은 시나리오 본문(정답·비밀)을 담지 않는다. 방은 scenario_id + scenario_hash 로만 시나리오를 가리킨다.

CREATE TABLE IF NOT EXISTS rooms (
    id                    TEXT PRIMARY KEY,
    code                  TEXT NOT NULL UNIQUE,                 -- 참가용 6자리 코드
    scenario_id           TEXT NOT NULL,
    scenario_hash         TEXT NOT NULL,                        -- ResolvedVariant 해시 (게임 중 파일 변경 감지)
    variant               INTEGER NOT NULL CHECK (variant IN (4, 5, 6)),
    status                TEXT NOT NULL DEFAULT 'LOBBY'
                          CHECK (status IN ('LOBBY', 'RUNNING', 'RESULT', 'FINISHED', 'ABORTED')),
    round_index           INTEGER NOT NULL DEFAULT -1,
    sub                   TEXT NOT NULL DEFAULT 'main'
                          CHECK (sub IN ('main', 'revote_discussion', 'revote')),
    ends_at               INTEGER,                              -- 서버 기준 절대 종료 시각 (일시정지 중 NULL)
    paused_remaining_ms   INTEGER,                              -- 일시정지 중 남은 시간
    paused_at             INTEGER,                              -- 일시정지 시작 시각 (최대 시간 초과 시 자동 재개)
    pause_count           INTEGER NOT NULL DEFAULT 0,           -- 게임당 일시정지 횟수 (남용 방지)
    phase_seq             INTEGER NOT NULL DEFAULT 0,           -- 상태 전이 CAS 용 (중복 전이 방지)
    version               INTEGER NOT NULL DEFAULT 0,           -- 클라이언트에 보이는 상태가 바뀔 때마다 +1 (REST·WS·폴링 일관성 비교용)
    vote_round            INTEGER NOT NULL DEFAULT 0 CHECK (vote_round IN (0, 1, 2)),
    revote_candidates     TEXT NOT NULL DEFAULT '[]',           -- JSON 배열(캐릭터 ID)
    reveal_step           INTEGER NOT NULL DEFAULT 0 CHECK (reveal_step BETWEEN 0 AND 4),
    winner                TEXT CHECK (winner IN ('suspects', 'culprit')),
    accused               TEXT,
    briefing_snapshot     TEXT,                                 -- 시작 시점의 publicSynopsis (진행 중 파일이 바뀌어도 고정)
    rules_snapshot        TEXT,                                 -- 시작 시점의 rules (JSON 배열)
    host_player_id        TEXT,                                 -- 순환 참조를 피하려고 FK 를 걸지 않음
    created_at            INTEGER NOT NULL,
    updated_at            INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS players (
    id                    TEXT PRIMARY KEY,
    room_id               TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    token_hash            TEXT NOT NULL,
    token_version         INTEGER NOT NULL DEFAULT 1,           -- 복구 사용 시 증가 → 기존 토큰/소켓 무효화
    nickname              TEXT NOT NULL,
    seat_no               INTEGER NOT NULL CHECK (seat_no BETWEEN 1 AND 6),
    character_id          TEXT,                                 -- 시작 후 배정
    ready                 INTEGER NOT NULL DEFAULT 0 CHECK (ready IN (0, 1)),
    round_ready_index     INTEGER NOT NULL DEFAULT -1,          -- all_ready 라운드에서 '완료'를 누른 라운드 인덱스
    kicked                INTEGER NOT NULL DEFAULT 0 CHECK (kicked IN (0, 1)),
    last_seen_at          INTEGER,
    joined_at             INTEGER NOT NULL,
    -- 개인 복구 코드 (방장도 열람·발급 불가. 본인 토큰으로만 조회/재발급)
    recovery_code_hash    TEXT,                                 -- HMAC-SHA256(서버 비밀키, 코드)
    recovery_expires_at   INTEGER,                              -- 발급 후 6시간
    recovery_used_hash    TEXT,                                 -- 방금 사용된 코드의 해시 (응답 유실 시 짧은 재시도 창에서만 사용)
    recovery_used_at      INTEGER,
    UNIQUE (room_id, nickname),
    UNIQUE (room_id, seat_no),
    UNIQUE (room_id, character_id)                              -- 같은 역할 중복 배정 방지 (NULL 은 여러 개 허용)
);
CREATE INDEX IF NOT EXISTS idx_players_room ON players(room_id);
CREATE INDEX IF NOT EXISTS idx_players_token ON players(token_hash);

CREATE TABLE IF NOT EXISTS investigations (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    room_id       TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    player_id     TEXT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    evidence_id   TEXT NOT NULL,
    location_id   TEXT NOT NULL,
    round_id      TEXT NOT NULL,
    created_at    INTEGER NOT NULL,
    UNIQUE (player_id, evidence_id)                             -- 중복 차감 방지. 남은 횟수 = 허용 횟수 - 이 라운드 행 수
);
CREATE INDEX IF NOT EXISTS idx_investigations_room ON investigations(room_id, round_id);

-- 장소 모드 조사 기록: 참가자 1명이 한 라운드에 고른 장소. 남은 횟수 = 허용 횟수 - 이 라운드의 행 수.
CREATE TABLE IF NOT EXISTS location_visits (
    room_id       TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    player_id     TEXT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    round_id      TEXT NOT NULL,
    location_id   TEXT NOT NULL,
    created_at    INTEGER NOT NULL,
    PRIMARY KEY (player_id, round_id, location_id)
);
CREATE INDEX IF NOT EXISTS idx_location_visits_room ON location_visits(room_id);

-- 오브젝트 조사 기록(hotspot 모드). 남은 수 = 장소당 허용 수 - 이 라운드·장소의 행 수. 본인만 읽는다.
CREATE TABLE IF NOT EXISTS hotspot_checks (
    room_id       TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    player_id     TEXT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    round_id      TEXT NOT NULL,
    location_id   TEXT NOT NULL,
    hotspot_id    TEXT NOT NULL,                                -- 내부 ID (응답에는 불투명 ref 만)
    created_at    INTEGER NOT NULL,
    PRIMARY KEY (player_id, round_id, location_id, hotspot_id)
);
CREATE INDEX IF NOT EXISTS idx_hotspot_checks_room ON hotspot_checks(room_id);

-- 퍼즐 발견·해결 기록. 본인만 읽는다. 입력한 답은 저장하지 않는다.
CREATE TABLE IF NOT EXISTS puzzle_progress (
    room_id        TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    player_id      TEXT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    puzzle_id      TEXT NOT NULL,                               -- 내부 ID (응답에는 불투명 ref 만)
    discovered_at  INTEGER NOT NULL,
    solved_at      INTEGER,
    hints_used     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (player_id, puzzle_id)
);
CREATE INDEX IF NOT EXISTS idx_puzzle_progress_room ON puzzle_progress(room_id);

CREATE TABLE IF NOT EXISTS shared_evidence (
    room_id               TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    evidence_id           TEXT NOT NULL,
    shared_by_player_id   TEXT REFERENCES players(id) ON DELETE SET NULL,  -- NULL = 필수 증거 자동 공개
    round_id              TEXT NOT NULL,
    created_at            INTEGER NOT NULL,
    PRIMARY KEY (room_id, evidence_id)
);

-- 개인 수사 기록 (공식 증거·진행 상태·정답과 분리). 본인만 읽고 쓴다. 방/플레이어 삭제 시 함께 삭제(CASCADE).
-- 이 테이블의 어떤 값도 rooms.version 을 올리지 않고, 조사 횟수·투표·진행에 영향을 주지 않는다.
CREATE TABLE IF NOT EXISTS player_board (
    player_id             TEXT PRIMARY KEY REFERENCES players(id) ON DELETE CASCADE,
    room_id               TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    note                  TEXT NOT NULL DEFAULT '',
    note_rev              INTEGER NOT NULL DEFAULT 0,           -- 낙관적 동시성(다른 기기 저장과 충돌 감지)
    suspect_character_id  TEXT,                                 -- 개인 임시 지목 (NULL = 판단 보류). 최종 투표와 무관
    updated_at            INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS evidence_stars (
    player_id    TEXT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    room_id      TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    evidence_id  TEXT NOT NULL,                                 -- 내부 ID (응답에는 불투명 ref 만)
    created_at   INTEGER NOT NULL,
    PRIMARY KEY (player_id, evidence_id)
);

CREATE TABLE IF NOT EXISTS evidence_memos (
    player_id    TEXT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    room_id      TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    evidence_id  TEXT NOT NULL,                                 -- 내부 ID (응답에는 불투명 ref 만)
    text         TEXT NOT NULL,                                 -- 본인만 읽는다. 로그에 남기지 않는다
    updated_at   INTEGER NOT NULL,
    PRIMARY KEY (player_id, evidence_id)
);

CREATE TABLE IF NOT EXISTS votes (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    room_id              TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    vote_round           INTEGER NOT NULL CHECK (vote_round IN (1, 2)),
    voter_id             TEXT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    target_character_id  TEXT,                                  -- NULL = 기권
    reason               TEXT,
    created_at           INTEGER NOT NULL,
    UNIQUE (room_id, vote_round, voter_id)                      -- 중복 투표 방지
);

CREATE TABLE IF NOT EXISTS idempotency (
    scope        TEXT NOT NULL,       -- 'new' (방 생성), 'room:<room_id>' (입장), 그 외에는 player_id
    request_id   TEXT NOT NULL,       -- 클라이언트가 만든 UUID
    fingerprint  TEXT NOT NULL,       -- sha256(메서드+경로+정규화한 요청 본문). 본문 자체는 저장하지 않는다
    status_code  INTEGER NOT NULL,    -- 최초 처리 결과(성공만 기록). 응답 본문은 저장하지 않는다
    created_at   INTEGER NOT NULL,
    PRIMARY KEY (scope, request_id)
);
CREATE INDEX IF NOT EXISTS idx_idempotency_created ON idempotency(created_at);

-- 감사·디버깅용. 비공개 내용(역할, 증거 본문, 정답)은 저장하지 않고 ID 만 남긴다.
CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    room_id     TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    seq         INTEGER NOT NULL,
    type        TEXT NOT NULL,
    meta_json   TEXT NOT NULL DEFAULT '{}',
    created_at  INTEGER NOT NULL,
    UNIQUE (room_id, seq)
);
CREATE INDEX IF NOT EXISTS idx_events_room ON events(room_id, seq);

PRAGMA user_version = 3;

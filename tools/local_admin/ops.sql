-- 승인 후 소유자 계정에서 1회 실행. 로그인 역할과 비밀은 별도 공급.
BEGIN;
CREATE ROLE cf_reader NOLOGIN;
CREATE ROLE cf_batch NOLOGIN;
CREATE ROLE cf_dashboard NOLOGIN;
CREATE SCHEMA cf_source;
CREATE SCHEMA cf_stats;
REVOKE ALL ON SCHEMA cf_stats,cf_source FROM PUBLIC;
-- 신뢰된 운영 분류 절차로만 등록. 등록하지 않은 방은 unknown이며 읽지 않는다.
CREATE TABLE cf_source.enrollment(
 room_id text PRIMARY KEY, registered_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 cohort text NOT NULL CHECK(cohort IN ('real','qa','dev','synthetic','unknown')));
-- 활성화 이전의 게임은 등록하더라도 분석 대상에서 제외한다.
CREATE TABLE cf_source.activation(id int PRIMARY KEY CHECK(id=1), since_at timestamptz NOT NULL DEFAULT clock_timestamp());
CREATE VIEW cf_source.rooms WITH (security_barrier=true) AS
 SELECT r.id,scenario_id,scenario_hash,variant,status,round_index,winner='suspects' AS won,
 created_at,cohort FROM public.rooms r JOIN cf_source.enrollment e ON e.room_id=r.id
 WHERE created_at >= (SELECT extract(epoch from since_at)*1000 FROM cf_source.activation WHERE id=1) AND cohort IN ('real','qa','dev','synthetic') AND created_at >= extract(epoch from now()-interval '30 days')*1000;
-- 철회/재분류 시 원천이 남아 있는 방만 식별. 게임방 자연 삭제와 구분.
CREATE VIEW cf_source.withdrawn AS SELECT room_id FROM cf_source.enrollment WHERE cohort='unknown';
CREATE VIEW cf_source.events WITH (security_barrier=true) AS
 SELECT room_id,seq,type,e.created_at,json_build_object('roundIndex',meta_json::json->'roundIndex')::text AS meta_json
 FROM public.events e JOIN cf_source.rooms r ON r.id=e.room_id;
CREATE VIEW cf_source.investigations AS SELECT room_id,evidence_id,x.created_at FROM public.investigations x JOIN cf_source.rooms r ON r.id=x.room_id;
CREATE VIEW cf_source.shared_evidence AS SELECT room_id,evidence_id,CASE WHEN shared_by_player_id IS NOT NULL THEN 1 END AS manual,x.created_at FROM public.shared_evidence x JOIN cf_source.rooms r ON r.id=x.room_id;
CREATE VIEW cf_source.puzzle_progress AS SELECT room_id,puzzle_id,solved_at,hints_used FROM public.puzzle_progress x JOIN cf_source.rooms r ON r.id=x.room_id;
CREATE VIEW cf_source.location_visits AS SELECT DISTINCT room_id,location_id FROM public.location_visits x JOIN cf_source.rooms r ON r.id=x.room_id;
CREATE VIEW cf_source.hotspot_checks AS SELECT room_id FROM public.hotspot_checks x JOIN cf_source.rooms r ON r.id=x.room_id;
GRANT USAGE ON SCHEMA cf_source TO cf_reader;
GRANT SELECT ON cf_source.withdrawn,cf_source.rooms,cf_source.events,cf_source.investigations,cf_source.shared_evidence,cf_source.puzzle_progress,cf_source.location_visits,cf_source.hotspot_checks TO cf_reader;
CREATE TABLE cf_stats.facts(room text PRIMARY KEY, born bigint NOT NULL, seq bigint NOT NULL, cohort text NOT NULL, payload jsonb NOT NULL);
CREATE TABLE cf_stats.daily(day date PRIMARY KEY, stamp bigint NOT NULL, summaries jsonb NOT NULL);
CREATE TABLE cf_stats.health(id int PRIMARY KEY CHECK(id=1), enabled boolean DEFAULT false, failed boolean DEFAULT false,
 last_ok bigint, failures int DEFAULT 0, gaps int DEFAULT 0, key_check text);
INSERT INTO cf_stats.health(id) VALUES (1);
CREATE VIEW cf_stats.latest AS SELECT enabled,failed,last_ok,gaps,failures,
 (SELECT summaries FROM cf_stats.daily ORDER BY day DESC LIMIT 1) AS summaries FROM cf_stats.health;
GRANT USAGE ON SCHEMA cf_stats TO cf_batch,cf_dashboard;
GRANT SELECT,INSERT,UPDATE,DELETE ON cf_stats.facts,cf_stats.daily TO cf_batch;
GRANT SELECT,UPDATE(failed,last_ok,failures,gaps,key_check) ON cf_stats.health TO cf_batch;
GRANT SELECT ON cf_stats.latest TO cf_dashboard;
COMMIT;

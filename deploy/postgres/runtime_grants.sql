-- 전용 앱 계정 crimefile_app에 적용할 권한. 이전 완료 후 소유자 세션에서 실행한다.
-- 이 파일은 계정·비밀번호·DB를 만들지 않는다. 소유권이나 기존 역할 상속은 별도로 점검한다.
GRANT USAGE ON SCHEMA public TO crimefile_app;
GRANT SELECT ON public.crimefile_schema TO crimefile_app;
GRANT SELECT, INSERT ON public.rooms, public.players, public.investigations, public.location_visits,
    public.hotspot_checks, public.puzzle_progress, public.shared_evidence, public.player_board,
    public.evidence_stars, public.evidence_memos, public.votes, public.idempotency, public.events
    TO crimefile_app;
GRANT UPDATE ON public.rooms, public.players, public.puzzle_progress,
    public.player_board, public.evidence_memos TO crimefile_app;
GRANT DELETE ON public.rooms, public.players, public.evidence_stars,
    public.evidence_memos, public.idempotency TO crimefile_app;

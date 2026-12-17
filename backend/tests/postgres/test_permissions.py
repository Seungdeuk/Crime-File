"""전용 앱 권한으로 합성 4인 게임을 끝내고 DDL과 마이그레이션 권한은 거부한다."""
from contextlib import closing
from pathlib import Path
from urllib.parse import urlencode
from uuid import uuid4

import pytest

from tests.e2e.harness import Env, SYN_ROOT
from tests.e2e.test_restart import to_investigation_with_board

GRANTS = Path(__file__).resolve().parents[3] / "deploy/postgres/runtime_grants.sql"


def test_limited_app_permissions(pg_url, tmp_path):
    from app.db.postgres import initialize
    import psycopg
    from psycopg import sql
    initialize(pg_url)
    role = "cf_test_" + uuid4().hex
    role_id = sql.Identifier(role)
    with psycopg.connect(pg_url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(role_id))
        try:
            grants = GRANTS.read_text("utf-8").replace("crimefile_app", "{}")
            admin.execute(sql.SQL(grants).format(*([role_id] * grants.count("{}"))))
            limited = pg_url + "?" + urlencode({"options": "-crole=" + role})
            with psycopg.connect(limited, autocommit=True) as app:
                assert app.execute("SELECT current_user").fetchone() == (role,)
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    app.execute("CREATE TABLE public.forbidden (id int)")
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    app.execute("UPDATE public.crimefile_schema SET version = 2")
            with closing(Env(tmp_path, SYN_ROOT, database_url=limited, db_auto_init=False)) as env:
                game, _ = to_investigation_with_board(env, 4)
                assert game.walk_to_finished()["result"]["final"]
        finally:
            # 이 테스트의 일회용 DB와 방금 생성한 NOLOGIN 역할에만 적용한다.
            admin.execute(sql.SQL("DROP OWNED BY {}").format(role_id))
            admin.execute(sql.SQL("DROP ROLE {}").format(role_id))

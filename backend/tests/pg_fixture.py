"""명시적으로 지정한 로컬 Docker 관리자 연결에서만 일회용 DB를 만든다."""
import os
import uuid
from urllib.parse import urlsplit

import pytest


@pytest.fixture
def pg_url():
    raw = os.environ.get("PG_TEST_URL")
    if raw is None:
        pytest.skip("로컬 Docker PG_TEST_URL 미지정")
    url = urlsplit(raw)
    if (url.scheme != "postgresql" or url.hostname != "127.0.0.1" or not url.port
            or url.path != "/postgres" or url.query or url.fragment or url.username != "postgres"):
        pytest.fail("격리된 로컬 PostgreSQL 테스트 주소만 허용")
    import psycopg
    from psycopg import sql
    name = "cf_test_" + uuid.uuid4().hex
    with psycopg.connect(raw, autocommit=True, connect_timeout=5) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            yield url._replace(path="/" + name).geturl()
        finally:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))

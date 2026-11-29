import os
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

# 配置必须在导入应用模块前就位。
os.environ.setdefault("DATABASE_URL", "postgresql://placeholder")
os.environ["REDIS_URL"] = "redis://localhost:6379/0"
os.environ["PROJECT_ID"] = "hexin-test"
os.environ["JWT_SECRET"] = "test-jwt-secret-at-least-32-characters-long"
os.environ["SEED_DEMO"] = "false"

_PGDATA = Path("/tmp/hexin-pgdata")


@pytest.fixture(scope="session")
def pg_server():
    from embedded_postgres import PostgresServer

    _PGDATA.mkdir(parents=True, exist_ok=True)
    server = PostgresServer(_PGDATA, cleanup_mode=None)
    import psycopg

    admin_url = server.get_uri()
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute("DROP DATABASE IF EXISTS hexin_test")
        conn.execute("CREATE DATABASE hexin_test")
    # 嵌入式实例走 unix socket；补一个 TCP 风格 URL 供应用配置使用。
    info = server.get_postmaster_info()
    socket_url = f"postgresql://postgres@/{'hexin_test'}?host={info.socket_dir}"
    yield socket_url
    # 会话结束保留数据目录，加速下次启动。


@pytest.fixture()
def conn(pg_server):
    import psycopg
    from psycopg.rows import dict_row

    from core import config
    from core.bootstrap import migrate

    config.DATABASE_URL = pg_server
    import core.db as db_module

    db_module.DATABASE_URL = pg_server
    with psycopg.connect(pg_server, row_factory=dict_row) as connection:
        rows = connection.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname='public'"
        ).fetchall()
        existing = {r["tablename"] for r in rows}
        for table in existing:
            connection.execute(f"DROP TABLE {table} CASCADE")
        connection.commit()
    migrate()
    with psycopg.connect(pg_server, row_factory=dict_row) as connection:
        yield connection


@pytest.fixture()
def seeded(conn):
    """灌入演示挂位与历史观察，返回可复用的建单工具。"""
    from domain.fixtures import BAYS, observed_durations
    from domain.seed import seed

    seed(conn)
    conn.commit()
    return {"bays": BAYS, "observations": list(observed_durations())}

"""并发测试：撤挂与验干同时到达时，行锁保证先入账者生效。"""
import threading
from datetime import timedelta

import psycopg
import pytest

from domain.handling import inspect
from domain.slip_store import fetch_slip
from domain.unhang import unhang
from tests.helpers import T0, hang_slip, make_bay, request_slip


@pytest.fixture()
def second_conn(pg_server):
    with psycopg.connect(pg_server, row_factory=psycopg.rows.dict_row) as connection:
        yield connection


def test_concurrent_unhang_and_check_only_one_wins(conn, second_conn):
    make_bay(conn)
    request_slip(conn, "BAY-T01", "SLIP-CON-1")
    hang_slip(conn, "SLIP-CON-1")
    conn.commit()

    barrier = threading.Barrier(2)
    outcomes = {}

    def do_unhang():
        barrier.wait()
        try:
            result = unhang(second_conn, "SLIP-CON-1", T0 + timedelta(minutes=30))
            second_conn.commit()
            outcomes["unhang"] = ("ok", result["state"])
        except Exception as exc:  # noqa: BLE001
            second_conn.rollback()
            outcomes["unhang"] = ("rejected", str(exc))

    def do_check():
        barrier.wait()
        try:
            check = inspect(conn, "SLIP-CON-1", T0 + timedelta(minutes=30), 10, "tester")
            conn.commit()
            outcomes["check"] = ("ok", check["outcome"])
        except Exception as exc:  # noqa: BLE001
            conn.rollback()
            outcomes["check"] = ("rejected", str(exc))

    t1 = threading.Thread(target=do_unhang)
    t2 = threading.Thread(target=do_check)
    t1.start()
    t2.start()
    t1.join(timeout=15)
    t2.join(timeout=15)

    assert set(outcomes) == {"unhang", "check"}
    statuses = {key: value[0] for key, value in outcomes.items()}
    # 恰好一个成功，另一个被状态/锁拒绝——先入账的为准
    assert sorted(statuses.values()) == ["ok", "rejected"]

    conn.rollback()
    final = fetch_slip(conn, "SLIP-CON-1")
    if statuses["unhang"] == "ok":
        assert final["state"] == "unhung"
    else:
        assert final["state"] == "ready"

    # 挂位上只留下一条终态事件，没有双写
    check_count = conn.execute(
        "SELECT count(*) AS n FROM dryness_checks WHERE slip_code='SLIP-CON-1'"
    ).fetchone()["n"]
    unhang_count = conn.execute(
        "SELECT count(*) AS n FROM unhang_events WHERE slip_code='SLIP-CON-1'"
    ).fetchone()["n"]
    assert check_count + unhang_count == 1


def test_concurrent_unhang_replays_do_not_double_promote(conn, second_conn):
    """两个撤挂请求并发重试：唯一约束保证只产生一条事件、一次递补。"""
    make_bay(conn)
    request_slip(conn, "BAY-T01", "SLIP-CON-2")
    hang_slip(conn, "SLIP-CON-2")
    request_slip(conn, "BAY-T01", "SLIP-CON-3", intake_at=T0 + timedelta(minutes=5))
    conn.commit()

    results = []
    errors = []
    barrier = threading.Barrier(2)

    def worker(connection):
        barrier.wait()
        try:
            results.append(unhang(connection, "SLIP-CON-2", T0 + timedelta(minutes=30)))
            connection.commit()
        except Exception as exc:  # noqa: BLE001
            connection.rollback()
            errors.append(exc)

    t1 = threading.Thread(target=worker, args=(conn,))
    t2 = threading.Thread(target=worker, args=(second_conn,))
    t1.start()
    t2.start()
    t1.join(timeout=15)
    t2.join(timeout=15)

    # 行锁串行化后，两者都应成功：一条首次撤挂 + 一条幂等重放
    assert not errors
    assert len(results) == 2
    promoted = [r.get("promoted_slip") for r in results]
    assert sorted(p for p in promoted if p) == ["SLIP-CON-3"]
    assert any(r.get("idempotent_replay") for r in results)

    conn.rollback()
    assert conn.execute(
        "SELECT count(*) AS n FROM unhang_events WHERE slip_code='SLIP-CON-2'"
    ).fetchone()["n"] == 1
    assert conn.execute(
        "SELECT count(*) AS n FROM drying_observations WHERE source_slip='SLIP-CON-2'"
    ).fetchone()["n"] == 1
    # 候补只叫过一次号
    ticket = conn.execute(
        "SELECT state FROM waiting_tickets WHERE slip_code='SLIP-CON-3'"
    ).fetchone()
    assert ticket["state"] == "promoted"

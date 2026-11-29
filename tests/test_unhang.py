from datetime import timedelta

import pytest

from core.errors import DomainError
from domain.handling import hand_over, hang, inspect
from domain.history_store import compatible_history
from domain.slip_store import active_placement, fetch_slip
from domain.unhang import unhang
from domain.waiting_line import waiting_order, withdraw_slip
from domain.window_projection import bay_schedule
from tests.helpers import T0, dry_check, hang_slip, make_bay, request_slip, wet_check


def test_unhang_basic_frees_bay_and_records_lower_bound(conn):
    """撤挂：按撤挂时刻腾位，实挂→末次湿检时长记为删失下限，候补按号递补。"""
    make_bay(conn)
    first = request_slip(conn, "BAY-T01", "SLIP-001")
    hang_slip(conn, "SLIP-001")
    # 08:45 湿检未干
    wet_check(conn, "SLIP-001", T0 + timedelta(minutes=45), reading=28)
    # 两户候补
    request_slip(conn, "BAY-T01", "SLIP-002", intake_at=T0 + timedelta(minutes=5))
    request_slip(conn, "BAY-T01", "SLIP-003", intake_at=T0 + timedelta(minutes=6))

    unhang_at = T0 + timedelta(minutes=60)
    result = unhang(conn, "SLIP-001", unhang_at)

    assert result["state"] == "unhung"
    assert result["unhung_at"] == unhang_at
    # 下限 = 实挂 08:00 → 末次湿检 08:45 = 45 分钟
    assert result["lower_bound_minutes"] == 45
    # 最早候补按号接管挂位
    assert result["promoted_slip"] == "SLIP-002"

    slip = fetch_slip(conn, "SLIP-001")
    assert slip["state"] == "unhung"
    assert slip["ended_at"] == unhang_at
    assert active_placement(conn, "BAY-T01")["slip_code"] == "SLIP-002"

    event = conn.execute(
        "SELECT * FROM unhang_events WHERE slip_code='SLIP-001'"
    ).fetchone()
    assert event["lower_bound_minutes"] == 45

    obs = conn.execute(
        "SELECT * FROM drying_observations WHERE source_slip='SLIP-001'"
    ).fetchone()
    assert obs["is_censored"] is True
    assert obs["source_event"] == "unhang"
    assert obs["duration_minutes"] == 45


def test_unhang_without_any_check_still_releases_with_zero_bound(conn):
    """从未湿检过照样放位，下限记 0；不产生伪晾干时长。"""
    make_bay(conn)
    request_slip(conn, "BAY-T01", "SLIP-010")
    hang_slip(conn, "SLIP-010")
    request_slip(conn, "BAY-T01", "SLIP-011", intake_at=T0 + timedelta(minutes=5))

    result = unhang(conn, "SLIP-010", T0 + timedelta(minutes=20))

    assert result["lower_bound_minutes"] == 0
    assert result["promoted_slip"] == "SLIP-011"
    obs = conn.execute(
        "SELECT * FROM drying_observations WHERE source_slip='SLIP-010'"
    ).fetchone()
    assert obs["is_censored"] is True
    assert obs["duration_minutes"] == 0
    # KDE 历史只取已知晾干，删失样本不进估计池
    assert compatible_history(conn, "crosswind", "cotton") == []


def test_unhang_cannot_precede_hanging_or_latest_check(conn):
    """撤挂时刻不得早于实挂，也不得早于最后一次湿检。"""
    make_bay(conn)
    request_slip(conn, "BAY-T01", "SLIP-020")
    hang_slip(conn, "SLIP-020", at=T0)
    wet_check(conn, "SLIP-020", T0 + timedelta(minutes=45))

    with pytest.raises(DomainError, match="latest moisture check"):
        unhang(conn, "SLIP-020", T0 + timedelta(minutes=30))
    with pytest.raises(DomainError, match="hanging"):
        unhang(conn, "SLIP-020", T0 - timedelta(minutes=1))

    # 单子仍是挂着的，没有被撤
    assert fetch_slip(conn, "SLIP-020")["state"] == "hanging"


def test_unhang_replay_is_idempotent_no_double_promotion(conn):
    """撤挂重试：返回同一事件，不重复叫号、不重复记样本。"""
    make_bay(conn)
    request_slip(conn, "BAY-T01", "SLIP-030")
    hang_slip(conn, "SLIP-030")
    request_slip(conn, "BAY-T01", "SLIP-031", intake_at=T0 + timedelta(minutes=5))
    request_slip(conn, "BAY-T01", "SLIP-032", intake_at=T0 + timedelta(minutes=6))

    first = unhang(conn, "SLIP-030", T0 + timedelta(minutes=30))
    assert first["promoted_slip"] == "SLIP-031"

    replay = unhang(conn, "SLIP-030", T0 + timedelta(minutes=30))
    assert replay["idempotent_replay"] is True
    assert replay["promoted_slip"] is None
    assert replay["lower_bound_minutes"] == first["lower_bound_minutes"]

    # 事件与观察各只有一条，候补只叫过一次号
    assert conn.execute(
        "SELECT count(*) AS n FROM unhang_events WHERE slip_code='SLIP-030'"
    ).fetchone()["n"] == 1
    assert conn.execute(
        "SELECT count(*) AS n FROM drying_observations WHERE source_slip='SLIP-030'"
    ).fetchone()["n"] == 1
    tickets = waiting_order(conn, "BAY-T01")
    assert [t["slip_code"] for t in tickets] == ["SLIP-032"]


def test_unhang_and_handover_are_mutually_exclusive_first_wins(conn):
    """撤挂与验干/取件互斥：先入账的事件决定终态。"""
    make_bay(conn)
    request_slip(conn, "BAY-T01", "SLIP-040")
    hang_slip(conn, "SLIP-040")

    # 先撤挂成功
    unhang(conn, "SLIP-040", T0 + timedelta(minutes=30))

    # 再验干必须被拒：挂位上已无此单
    with pytest.raises(DomainError, match="only actively hanging"):
        inspect(conn, "SLIP-040", T0 + timedelta(minutes=35), 10, "tester")

    # 再取件同样被拒
    with pytest.raises(DomainError, match="passing dryness check"):
        hand_over(conn, "SLIP-040", "TAG-SLIP-040", T0 + timedelta(minutes=40))

    assert fetch_slip(conn, "SLIP-040")["state"] == "unhung"


def test_handover_first_blocks_later_unhang(conn):
    """反向：先验干交接完成，撤挂必须被拒。"""
    make_bay(conn)
    request_slip(conn, "BAY-T01", "SLIP-050")
    hang_slip(conn, "SLIP-050")
    dry_check(conn, "SLIP-050", T0 + timedelta(minutes=30), reading=10)
    hand_over(conn, "SLIP-050", "TAG-SLIP-050", T0 + timedelta(minutes=32))

    with pytest.raises(DomainError, match="still hanging"):
        unhang(conn, "SLIP-050", T0 + timedelta(minutes=40))

    # 正常交接记录的是已知晾干时长，不是删失
    obs = conn.execute(
        "SELECT * FROM drying_observations WHERE source_slip='SLIP-050'"
    ).fetchone()
    assert obs["is_censored"] is False
    assert obs["source_event"] == "handover"
    assert obs["duration_minutes"] == 30


def test_unhang_blocked_after_passing_check_first_wins(conn):
    """已通过验干（ready）后不能再撤挂：验干先入账，取件只能走验牌交接。"""
    make_bay(conn)
    request_slip(conn, "BAY-T01", "SLIP-060")
    hang_slip(conn, "SLIP-060")
    wet_check(conn, "SLIP-060", T0 + timedelta(minutes=20), reading=28)
    dry_check(conn, "SLIP-060", T0 + timedelta(minutes=40), reading=10)
    assert fetch_slip(conn, "SLIP-060")["state"] == "ready"

    with pytest.raises(DomainError, match="still hanging"):
        unhang(conn, "SLIP-060", T0 + timedelta(minutes=50))
    assert fetch_slip(conn, "SLIP-060")["state"] == "ready"
    # 没有产生撤挂事件或删失观察
    assert conn.execute(
        "SELECT count(*) AS n FROM unhang_events WHERE slip_code='SLIP-060'"
    ).fetchone()["n"] == 0


def test_lower_bound_uses_last_wet_check_among_multiple(conn):
    """多次湿检时，下限取最后一次测出未干的时刻（仍在挂、未通过验干）。"""
    make_bay(conn)
    request_slip(conn, "BAY-T01", "SLIP-061")
    hang_slip(conn, "SLIP-061")
    wet_check(conn, "SLIP-061", T0 + timedelta(minutes=20), reading=28)
    wet_check(conn, "SLIP-061", T0 + timedelta(minutes=35), reading=22)

    result = unhang(conn, "SLIP-061", T0 + timedelta(minutes=50))
    assert result["lower_bound_minutes"] == 35


def test_unhang_rejects_waiting_and_booked_slips(conn):
    """没实挂的单走 withdraw，不能走 unhang。"""
    make_bay(conn)
    request_slip(conn, "BAY-T01", "SLIP-070")
    with pytest.raises(DomainError, match="still hanging"):
        unhang(conn, "SLIP-070", T0 + timedelta(minutes=10))

    # 候补取消仍然有效，不受新状态影响
    withdraw_slip(conn, "SLIP-070", T0 + timedelta(minutes=10))
    assert fetch_slip(conn, "SLIP-070")["state"] == "withdrawn"


def test_schedule_after_unhang_shows_new_occupant(conn):
    """撤挂递补后，挂位排程显示新占用人，窗口从撤挂时刻起算。"""
    make_bay(conn)
    request_slip(conn, "BAY-T01", "SLIP-080")
    hang_slip(conn, "SLIP-080")
    request_slip(conn, "BAY-T01", "SLIP-081", intake_at=T0 + timedelta(minutes=5))

    unhang_at = T0 + timedelta(minutes=30)
    unhang(conn, "SLIP-080", unhang_at)

    schedule = bay_schedule(conn, "BAY-T01")
    assert schedule["placement"]["slip_code"] == "SLIP-081"
    assert schedule["placement"]["window_start"] == unhang_at

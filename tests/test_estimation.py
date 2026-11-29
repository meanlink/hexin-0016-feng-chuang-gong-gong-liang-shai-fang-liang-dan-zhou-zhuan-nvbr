from datetime import timedelta

import pytest

from core.errors import DomainError
from domain.handling import hang, inspect
from domain.history_store import compatible_history, coverage
from domain.kde import estimate_window
from domain.slip_store import fetch_slip
from domain.tasks import ESTIMATE_AND_ADMIT, run
from domain.unhang import unhang
from tests.helpers import T0, make_bay, request_slip


def _observation(code, exposure, textile, duration, *, censored=False,
                 weight_g=2250, humidity_pct=55, source_slip=None, event="handover"):
    # 测试观察不绑定真实晾单时，source_slip 留空（表允许，唯一部分索引也只约束非空值）。
    return (
        code, source_slip, exposure, textile, weight_g, humidity_pct,
        duration, T0.date(), censored, event,
    )


def _insert_observations(conn, rows):
    with conn.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO drying_observations
               (observation_code, source_slip, exposure, textile, weight_g, humidity_pct,
                duration_minutes, observed_on, is_censored, source_event)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            rows,
        )


def test_kde_ignores_censored_lower_bounds(conn):
    """删失下限不参与 KDE；同材质同通风的完单才进估计池。"""
    make_bay(conn, exposure="crosswind")
    known = [
        _observation(f"OBS-K-{i:03d}", "crosswind", "cotton", 60 + i,
                     weight_g=2250 + 25 * i, humidity_pct=55)
        for i in range(24)
    ]
    censored = [
        _observation(f"OBS-C-{i:03d}", "crosswind", "cotton", 5,
                     censored=True, event="unhang")
        for i in range(24)
    ]
    _insert_observations(conn, known + censored)

    pool = compatible_history(conn, "crosswind", "cotton")
    assert len(pool) == 24
    assert all(row["observation_code"].startswith("OBS-K") for row in pool)

    estimate = estimate_window(pool, 2250, 55)
    assert estimate["p50_minutes"] >= 5
    assert estimate["p90_minutes"] >= estimate["p50_minutes"]
    assert estimate["history_rows"] == 24


def test_estimation_groups_by_textile_and_exposure(conn):
    """不同材质或通风条件的历史不混入同一估计组。"""
    make_bay(conn, code="BAY-CW", exposure="crosswind")
    make_bay(conn, code="BAY-SH", exposure="sheltered")
    rows = []
    for i in range(24):
        rows.append(_observation(f"OBS-CW-{i:03d}", "crosswind", "cotton", 70 + i,
                                 weight_g=2250, humidity_pct=55))
        rows.append(_observation(f"OBS-DN-{i:03d}", "crosswind", "denim", 150 + i,
                                 weight_g=3000, humidity_pct=60))
        rows.append(_observation(f"OBS-SH-{i:03d}", "sheltered", "cotton", 200 + i,
                                 weight_g=2250, humidity_pct=55))
    _insert_observations(conn, rows)

    cw_cotton = compatible_history(conn, "crosswind", "cotton")
    assert {r["observation_code"] for r in cw_cotton} == {f"OBS-CW-{i:03d}" for i in range(24)}
    assert len(compatible_history(conn, "crosswind", "denim")) == 24
    assert len(compatible_history(conn, "sheltered", "cotton")) == 24
    # wool 完全没有历史
    assert compatible_history(conn, "crosswind", "wool") == []


def test_task_failure_occupies_nothing_and_states_reason(conn):
    """P90 估不出：任务整体失败，不建晾单、不占挂位、不发候补号，原因可读。"""
    make_bay(conn)
    payload = {
        "bay_code": "BAY-T01",
        "request": {
            "slip_code": "SLIP-EST-1",
            "household_label": "缺历史住户",
            "claim_tag": "TAG-EST-1",
            "textile": "wool",
            "weight_g": 2000,
            "humidity_pct": 55,
            "intake_at": T0,
        },
    }
    with pytest.raises(DomainError) as exc:
        run(conn, ESTIMATE_AND_ADMIT, payload)
    assert "history" in exc.value.detail.lower() or "observations" in exc.value.detail.lower()

    # 没有任何晾单、候补票据或挂位占用
    assert conn.execute("SELECT count(*) AS n FROM drying_slips").fetchone()["n"] == 0
    assert conn.execute("SELECT count(*) AS n FROM waiting_tickets").fetchone()["n"] == 0
    assert conn.execute(
        "SELECT count(*) AS n FROM drying_observations"
    ).fetchone()["n"] == 0


def test_worker_records_failed_job_with_reason(conn):
    """worker 口径：估不出的任务落为 failed 并带原因，不占位不排号。"""
    from psycopg.types.json import Jsonb

    make_bay(conn)
    request = {
        "slip_code": "SLIP-EST-2", "household_label": "缺历史住户",
        "claim_tag": "TAG-EST-2", "textile": "wool",
        "weight_g": 2000, "humidity_pct": 55, "intake_at": T0.isoformat(),
    }
    job = conn.execute(
        "INSERT INTO jobs (kind, payload) VALUES (%s,%s) RETURNING id",
        (ESTIMATE_AND_ADMIT, Jsonb({"bay_code": "BAY-T01", "request": request})),
    ).fetchone()

    # 复刻 queue_worker.perform_one：领域错误转 failed + 原因。
    from core.errors import DomainError as _DomainError
    from domain import tasks

    try:
        tasks.run(conn, ESTIMATE_AND_ADMIT, {"bay_code": "BAY-T01", "request": request})
    except _DomainError as exc:
        conn.execute(
            "UPDATE jobs SET status='failed', error=%s, completed_at=now() WHERE id=%s",
            (exc.detail, job["id"]),
        )
    conn.commit()

    stored = conn.execute("SELECT status, error FROM jobs WHERE id=%s", (job["id"],)).fetchone()
    assert stored["status"] == "failed"
    assert stored["error"]
    # 失败任务没有留下任何业务痕迹
    assert conn.execute("SELECT count(*) AS n FROM drying_slips").fetchone()["n"] == 0
    assert conn.execute("SELECT count(*) AS n FROM waiting_tickets").fetchone()["n"] == 0


def test_far_away_input_fails_even_with_enough_rows(conn):
    """合格历史够多但输入离测次过远时，同样估不出并给出原因。"""
    make_bay(conn)
    rows = [
        _observation(f"OBS-F-{i:03d}", "crosswind", "cotton", 80 + (i % 10),
                     weight_g=1000, humidity_pct=40)
        for i in range(24)
    ]
    _insert_observations(conn, rows)
    pool = compatible_history(conn, "crosswind", "cotton")
    # 9000 克 + 98% 湿度远离 1000 克 / 40% 的历史簇
    with pytest.raises(DomainError) as exc:
        estimate_window(pool, 9000, 98)
    assert "comparable observations" in exc.value.detail


def test_unhang_lower_bound_then_new_request_still_estimates(conn):
    """撤挂写入下限后，后续新单估计仍只用完单，行为不被删失样本扭曲。"""
    make_bay(conn)
    known = [
        _observation(f"OBS-N-{i:03d}", "crosswind", "cotton", 65 + i,
                     weight_g=2250 + 20 * i, humidity_pct=55)
        for i in range(24)
    ]
    _insert_observations(conn, known)

    # 走完一张真实晾单并撤挂，落一条删失下限
    slip = request_slip(conn, "BAY-T01", "SLIP-LB-1", weight_g=2250, humidity_pct=55)
    hang(conn, "SLIP-LB-1", T0)
    inspect(conn, "SLIP-LB-1", T0 + timedelta(minutes=15), 28, "tester")
    unhang(conn, "SLIP-LB-1", T0 + timedelta(minutes=18))

    pool = compatible_history(conn, "crosswind", "cotton")
    assert len(pool) == 24  # 仍是 24 条完单，不含撤挂那条
    estimate = estimate_window(pool, 2250, 55)
    assert estimate["effective_rows"] >= 12

    summary = coverage(conn)[0]
    assert summary["known_drying"] == 24
    assert summary["lower_bounds"] == 1
    assert summary["observations"] == 25

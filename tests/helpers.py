"""领域测试辅助：直接用连接走业务函数，避免 HTTP/Redis 依赖。"""
from datetime import datetime, timedelta, timezone

from core.errors import DomainError
from domain.bay_rules import register_bay
from domain.kde import estimate_window
from domain.slip_store import create_slip
from domain.waiting_line import admit_or_wait

T0 = datetime(2026, 11, 29, 8, 0, tzinfo=timezone.utc)


def make_bay(conn, code="BAY-T01", exposure="crosswind", max_weight_g=9000, has_mesh=True):
    return register_bay(conn, {
        "bay_code": code,
        "location": f"测试挂位 {code}",
        "exposure": exposure,
        "max_weight_g": max_weight_g,
        "has_mesh": has_mesh,
    })


def request_slip(conn, bay_code, code, *, textile="cotton", weight_g=2250,
                 humidity_pct=55, intake_at=None, evidence=None):
    if evidence is None:
        evidence = {
            "algorithm": "conditional_gaussian_kde_log_minutes",
            "p50_minutes": 40, "p90_minutes": 70,
            "history_rows": 72, "effective_rows": 30.0,
            "bandwidth_log_minutes": 0.1, "observation_digest": "test",
        }
    request = {
        "slip_code": code,
        "household_label": f"住户 {code}",
        "claim_tag": f"TAG-{code}",
        "textile": textile,
        "weight_g": weight_g,
        "humidity_pct": humidity_pct,
        "intake_at": intake_at or T0,
    }
    slip = create_slip(conn, bay_code, request, evidence)
    return admit_or_wait(conn, slip)


def hang_slip(conn, code, at=None):
    from domain.handling import hang

    return hang(conn, code, at or T0)


def wet_check(conn, code, at, reading=28):
    from domain.handling import inspect

    return inspect(conn, code, at, reading, "tester")


def dry_check(conn, code, at, reading=11):
    from domain.handling import inspect

    return inspect(conn, code, at, reading, "tester")


def estimate_or_none(rows, weight_g, humidity_pct):
    try:
        return estimate_window(rows, weight_g, humidity_pct)
    except DomainError as exc:
        return {"failed": True, "reason": exc.detail}

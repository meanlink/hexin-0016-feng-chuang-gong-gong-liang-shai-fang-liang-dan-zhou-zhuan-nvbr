from math import ceil

from core.errors import DomainError
from domain.handling import newest_check
from domain.history_store import record_lower_bound
from domain.slip_store import fetch_slip, lock_placement
from domain.vocabulary import SlipState
from domain.waiting_line import promote_oldest


def _latest_wet_check(conn, slip_code):
    return conn.execute(
        """SELECT * FROM dryness_checks
           WHERE slip_code = %s AND outcome = 'wet'
           ORDER BY checked_at DESC LIMIT 1""",
        (slip_code,),
    ).fetchone()


def get_unhang(conn, slip_code):
    fetch_slip(conn, slip_code)
    event = conn.execute(
        "SELECT * FROM unhang_events WHERE slip_code = %s", (slip_code,)
    ).fetchone()
    if event is None:
        raise DomainError(404, "no unhang event for this drying slip")
    return event


def unhang(conn, slip_code, at):
    """住户提前取走仍在挂位上的衣物，按撤挂时刻腾出挂位并递补候补。

    撤挂不得早于实挂时刻或最后一次湿检时刻；撤挂与验干/取件互斥，
    以先入账的事件为准。撤挂重试返回同一条记录，不重复叫号或记样本。
    """
    bay, slip = lock_placement(conn, slip_code)

    existing = conn.execute(
        "SELECT * FROM unhang_events WHERE slip_code = %s", (slip_code,)
    ).fetchone()
    if existing is not None:
        return {
            "slip_code": slip_code,
            "state": SlipState.UNHUNG,
            "unhung_at": existing["unhung_at"],
            "lower_bound_minutes": existing["lower_bound_minutes"],
            "promoted_slip": None,
            "idempotent_replay": True,
        }

    if slip["state"] != SlipState.HANGING:
        # 已通过验干（ready）的单子只能验牌交接取走；撤挂只面向仍在挂、尚未验干的衣物。
        # 这样验干与撤挂谁先入账，后到者都会被状态门槛拒绝，落实“先入账为准”。
        raise DomainError(409, "only a load still hanging without a passing check can be unhung")

    not_before = slip["hung_at"]
    last_wet = _latest_wet_check(conn, slip_code)
    last_check = newest_check(conn, slip_code)
    if last_check is not None:
        # 撤挂不得早于实挂，也不得早于任意一次湿检（含通过与未通过）的时刻。
        not_before = max(not_before, last_check["checked_at"])
    if at < not_before:
        raise DomainError(
            409, "unhanging cannot precede the actual hanging or the latest moisture check"
        )

    if last_wet is not None:
        # 实挂到最后一次测出未干的时长，就是晾干时长的已知下限。
        lower_bound = ceil((last_wet["checked_at"] - slip["hung_at"]).total_seconds() / 60)
    else:
        # 从未测过湿：没有任何已观察到的干燥时长，下限记 0，挂位照样释放。
        lower_bound = 0

    conn.execute(
        "UPDATE drying_slips SET state = 'unhung', ended_at = %s WHERE slip_code = %s",
        (at, slip_code),
    )
    event = conn.execute(
        """INSERT INTO unhang_events (slip_code, unhung_at, lower_bound_minutes)
           VALUES (%s,%s,%s) RETURNING *""",
        (slip_code, at, lower_bound),
    ).fetchone()
    observation_recorded = record_lower_bound(conn, bay, slip, lower_bound, at)

    return {
        "slip_code": slip_code,
        "state": SlipState.UNHUNG,
        "unhung_at": at,
        "lower_bound_minutes": lower_bound,
        "observation_recorded": observation_recorded,
        "promoted_slip": promote_oldest(conn, slip["bay_code"], at),
        "unhang_event_id": event["id"],
    }

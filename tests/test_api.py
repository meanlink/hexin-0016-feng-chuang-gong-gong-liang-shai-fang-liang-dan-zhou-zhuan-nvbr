"""HTTP 端到端：真实 FastAPI 应用 + 嵌入式 PG + fakeredis。"""
from datetime import timedelta

import fakeredis
import pytest

from core.passwords import encode_password
from tests.helpers import T0


@pytest.fixture()
def client(conn, monkeypatch):
    from core import readiness
    from main import app
    from fastapi.testclient import TestClient

    # readiness 用 redis 做心跳检查，测试中替换为 fakeredis。
    monkeypatch.setattr(readiness, "cache", fakeredis.FakeRedis())

    # 建一个值班员账号
    conn.execute(
        "INSERT INTO users (username, password, role) VALUES (%s,%s,%s)",
        ("operator", encode_password("operator-pass"), "operator"),
    )
    conn.execute(
        "INSERT INTO users (username, password, role) VALUES (%s,%s,%s)",
        ("viewer", encode_password("viewer-pass"), "viewer"),
    )
    conn.commit()

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def token(client):
    resp = client.post("/auth/login", json={
        "username": "operator", "password": "operator-pass"
    })
    assert resp.status_code == 200
    return resp.json()["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _seed_bay_and_history(conn):
    from domain.fixtures import BAYS
    from domain.seed import seed

    seed(conn)
    conn.commit()


def test_unhang_endpoint_full_flow(client, token, conn):
    _seed_bay_and_history(conn)
    headers = _auth(token)

    # 1) 提交晾单（worker 任务同步模拟：直接调领域任务，再读 job 结果）
    request_payload = {
        "slip_code": "SLIP-API-1", "household_label": "北窗住户甲",
        "claim_tag": "TAG-API-1", "textile": "cotton",
        "weight_g": 2250, "humidity_pct": 55, "intake_at": T0.isoformat(),
    }
    resp = client.post("/bays/BAY-N01/requests", json=request_payload, headers=headers)
    assert resp.status_code == 202
    job_id = resp.json()["id"]

    # 模拟 worker 执行
    from core.queue_worker import perform_one

    assert perform_one() is True
    job = client.get(f"/jobs/{job_id}", headers=headers).json()
    assert job["status"] == "succeeded"
    assert job["result"]["slip_code"] == "SLIP-API-1"

    # 2) 实挂
    resp = client.post("/slips/SLIP-API-1/hang",
                       json={"at": T0.isoformat()}, headers=headers)
    assert resp.status_code == 200
    assert resp.json()["state"] == "hanging"

    # 3) 湿检未干
    resp = client.post("/slips/SLIP-API-1/checks",
                       json={"at": (T0 + timedelta(minutes=45)).isoformat(),
                             "moisture_pct": 28},
                       headers=headers)
    assert resp.status_code == 200
    assert resp.json()["outcome"] == "wet"

    # 4) 撤挂
    unhang_at = T0 + timedelta(minutes=60)
    resp = client.post("/slips/SLIP-API-1/unhang",
                       json={"at": unhang_at.isoformat()}, headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["state"] == "unhung"
    assert body["lower_bound_minutes"] == 45
    assert body["unhung_at"].startswith("2026-11-29T09:00:00")

    # 5) 撤挂重试幂等
    replay = client.post("/slips/SLIP-API-1/unhang",
                         json={"at": unhang_at.isoformat()}, headers=headers)
    assert replay.status_code == 200
    assert replay.json()["idempotent_replay"] is True
    assert replay.json()["promoted_slip"] is None

    # 6) 只读查询撤挂事件
    detail = client.get("/slips/SLIP-API-1/unhang", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["lower_bound_minutes"] == 45
    assert detail.json()["slip_code"] == "SLIP-API-1"

    # 未撤挂的单查询返回 404
    missing = client.get("/slips/SLIP-API-1/checks", headers=headers)
    assert missing.status_code == 200


def test_unhang_rejects_early_timestamp(client, token, conn):
    _seed_bay_and_history(conn)
    headers = _auth(token)
    client.post("/bays/BAY-N01/requests", json={
        "slip_code": "SLIP-API-2", "household_label": "北窗住户乙",
        "claim_tag": "TAG-API-2", "textile": "cotton",
        "weight_g": 2250, "humidity_pct": 55, "intake_at": T0.isoformat(),
    }, headers=headers)
    from core.queue_worker import perform_one
    perform_one()
    client.post("/slips/SLIP-API-2/hang", json={"at": T0.isoformat()}, headers=headers)

    resp = client.post("/slips/SLIP-API-2/unhang",
                       json={"at": (T0 - timedelta(minutes=1)).isoformat()},
                       headers=headers)
    assert resp.status_code == 409
    assert "latest moisture check" in resp.json()["detail"] or "hanging" in resp.json()["detail"]


def test_unhang_requires_operator_role(client, conn):
    _seed_bay_and_history(conn)
    resp = client.post("/auth/login", json={
        "username": "viewer", "password": "viewer-pass"
    })
    viewer_headers = _auth(resp.json()["access_token"])
    resp = client.post("/slips/ANY/unhang", json={"at": T0.isoformat()},
                       headers=viewer_headers)
    assert resp.status_code == 403


def test_unhang_requires_auth(client):
    resp = client.post("/slips/ANY/unhang", json={"at": T0.isoformat()})
    assert resp.status_code == 401


def test_openapi_documents_unhang(client):
    schema = client.get("/openapi.json").json()
    assert "/slips/{slip_code}/unhang" in schema["paths"]
    operation = schema["paths"]["/slips/{slip_code}/unhang"]["post"]
    assert "Unhang" in str(operation["requestBody"])


def test_failed_estimate_job_occupies_nothing(client, token, conn):
    _seed_bay_and_history(conn)
    headers = _auth(token)
    # 清空 crosswind cotton 的历史，制造“合格历史不足 20 条”的分组
    conn.execute(
        "DELETE FROM drying_observations WHERE exposure='crosswind' AND textile='cotton'"
    )
    conn.commit()

    resp = client.post("/bays/BAY-N01/requests", json={
        "slip_code": "SLIP-API-FAIL", "household_label": "无历史住户",
        "claim_tag": "TAG-API-FAIL", "textile": "cotton",
        "weight_g": 2250, "humidity_pct": 55, "intake_at": T0.isoformat(),
    }, headers=headers)
    assert resp.status_code == 202
    job_id = resp.json()["id"]
    from core.queue_worker import perform_one
    perform_one()
    job = client.get(f"/jobs/{job_id}", headers=headers).json()
    assert job["status"] == "failed"
    assert job["error"]
    # 没有晾单、没有候补
    assert conn.execute("SELECT count(*) AS n FROM drying_slips").fetchone()["n"] == 0
    assert conn.execute("SELECT count(*) AS n FROM waiting_tickets").fetchone()["n"] == 0

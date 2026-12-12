"""Stage-C agent planning, replay, pages and BYOK tests."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from return_triage.domain.engine import confirm_review, run_agent_review
from return_triage.domain.facts import build_facts
from return_triage.domain.model import ModelConfig
from return_triage.domain.plan import PlanError
from return_triage.iface.web import app as web_app
from tests.fixture_model import build_output


def plan_decide(facts: dict[str, Any]):
    output = build_output(facts)
    calls: list[str] = []

    def decide(state: dict[str, Any], trace: list[dict[str, Any]]) -> dict[str, Any]:
        if state["step"] == 1:
            calls.append("triage_overview")
            return {
                "action": "tool",
                "tool": "triage_overview",
                "args": {},
                "reason": "先确认急件、待补证与风控数量",
            }
        if state["step"] == 2:
            calls.append("risk_detail")
            return {
                "action": "tool",
                "tool": "risk_detail",
                "args": {},
                "reason": "确认哪些工单不可先承诺退款",
            }
        if state["step"] == 3:
            calls.append("ticket_detail")
            return {
                "action": "tool",
                "tool": "ticket_detail",
                "args": {"ticket_id": "T-001"},
                "reason": "核对首张工单的窗口与金额",
            }
        calls.append("final")
        return {"action": "final", "output": output, "reason": "证据已足够"}

    return decide, calls


def config() -> ModelConfig:
    return ModelConfig(
        base_url="http://127.0.0.1:9/v1", model="synthetic", api_key="", timeout=1
    )


def test_agent_plan_uses_tools_then_final(sample_case: dict[str, Any]) -> None:
    facts = build_facts(sample_case)
    decide, calls = plan_decide(facts)
    review = run_agent_review(sample_case, decide=decide, config=config())
    assert review["status"] == "validated"
    assert review["stage"] == "C"
    assert review["gate"]["passed"] is True
    assert review["plan_summary"]["tool_calls"] == 3
    assert review["plan_summary"]["tools"] == [
        "triage_overview",
        "risk_detail",
        "ticket_detail",
    ]
    assert calls == ["triage_overview", "risk_detail", "ticket_detail", "final"]
    assert review["plan_explanation"].startswith("第 1 步：查 triage_overview")
    confirmed = confirm_review(review)
    assert confirmed["status"] == "confirmed"


def test_final_before_tool_is_rejected(sample_case: dict[str, Any]) -> None:
    facts = build_facts(sample_case)
    output = build_output(facts)

    def decide(state: dict[str, Any], trace: list[dict[str, Any]]) -> dict[str, Any]:
        return {"action": "final", "output": output, "reason": "直接收口"}

    with pytest.raises(PlanError, match="final before any successful tool"):
        run_agent_review(sample_case, decide=decide, config=config())


def test_confirm_replays_tool_observations(sample_case: dict[str, Any]) -> None:
    facts = build_facts(sample_case)
    output = build_output(facts)

    def decide(state: dict[str, Any], trace: list[dict[str, Any]]) -> dict[str, Any]:
        if state["step"] == 1:
            return {
                "action": "tool",
                "tool": "ticket_detail",
                "args": {"ticket_id": "T-001"},
                "reason": "先看首张工单",
            }
        return {"action": "final", "output": output, "reason": "证据已足够"}

    review = run_agent_review(sample_case, decide=decide, config=config())
    tampered = json.loads(json.dumps(review))
    tampered["plan"][0]["observation"]["refund_amount"] = 0.01
    with pytest.raises(PlanError, match="content mismatch"):
        confirm_review(tampered)


def test_agent_web_plans_through_synthetic_http(
    sample_case: dict[str, Any],
    model_server: Any,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    facts = build_facts(sample_case)
    model_server.enqueue(
        [
            {
                "action": "tool",
                "tool": "triage_overview",
                "args": {},
                "reason": "先看急件与待补证",
            },
            {
                "action": "tool",
                "tool": "risk_detail",
                "args": {},
                "reason": "先锁定不可承诺退款的工单",
            },
            {
                "action": "tool",
                "tool": "ticket_detail",
                "args": {"ticket_id": "T-001"},
                "reason": "核对首张工单",
            },
            {"action": "final", "output": build_output(facts), "reason": "证据已足够"},
        ]
    )
    monkeypatch.setenv("LLM_BASE_URL", model_server.base_url)
    monkeypatch.setenv("LLM_MODEL", "synthetic-model")
    monkeypatch.setenv("RETURN_TRIAGE_DB", str(tmp_path / "agent-web.db"))
    client = TestClient(web_app)
    response = client.post("/agent/reviews", json=sample_case)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["plan_summary"]["tool_calls"] == 3
    assert body["plan_summary"]["tools"] == [
        "triage_overview",
        "risk_detail",
        "ticket_detail",
    ]
    assert body["plan_explanation"].startswith("第 1 步：查 triage_overview")
    assert model_server.requests == 4
    detail = client.get(f"/reviews/{body['review_id']}").json()
    assert detail["gate"]["passed"] is True
    evidence_path = os.environ.get("RETURN_TRIAGE_AGENT_EVIDENCE")
    if evidence_path:
        evidence = {
            "artifact_kind": detail["artifact_kind"],
            "final_sha256": detail["final_sha256"],
            "gate_checks": len(detail["gate"]["checks"]),
            "gate_passed": detail["gate"]["passed"],
            "model_http_requests": model_server.requests,
            "plan": {
                "step_count": body["plan_summary"]["step_count"],
                "tool_calls": body["plan_summary"]["tool_calls"],
                "tools": body["plan_summary"]["tools"],
            },
            "review_id": body["review_id"],
            "synthetic": True,
        }
        target = Path(evidence_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )


def test_agent_web_missing_model_is_502(
    sample_case: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.setenv("RETURN_TRIAGE_DB", str(tmp_path / "web.db"))
    client = TestClient(web_app)
    response = client.post("/agent/reviews", json=sample_case)
    assert response.status_code == 502
    assert "模型失败" in response.json()["detail"]


def test_seven_pages_and_byok_masking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RETURN_TRIAGE_DB", str(tmp_path / "settings.db"))
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    client = TestClient(web_app)
    for path in (
        "/",
        "/workbench",
        "/detail/demo",
        "/method",
        "/assistant",
        "/settings",
        "/about",
    ):
        response = client.get(path)
        assert response.status_code == 200, (path, response.status_code)
        assert len(response.text) > 1000, path
    assert client.get("/static/app.css").status_code == 200
    saved = client.post(
        "/api/settings",
        json={"base_url": "https://example.com/v1", "model": "demo", "api_key": "sk-demo-9999"},
    )
    assert saved.status_code == 200
    assert saved.json()["key_masked"] == "••••9999"
    assert "sk-demo" not in str(client.get("/api/settings").json())
    assert client.post("/api/settings/clear-key").status_code == 200

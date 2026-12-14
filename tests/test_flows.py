"""End-to-end flows over the synthetic HTTP model, store, web and CLI."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from return_triage.domain import store
from return_triage.domain.engine import apply_edits, confirm_review, run_review
from return_triage.domain.facts import build_facts
from return_triage.domain.gate import GateRejected
from return_triage.domain.model import ModelNotConfigured
from return_triage.iface.cli import app
from return_triage.iface.web import app as web_app
from tests.fixture_model import build_output

runner = CliRunner()


@pytest.fixture
def configured(monkeypatch: pytest.MonkeyPatch, model_server: Any, tmp_path: Path) -> Any:
    monkeypatch.setenv("LLM_BASE_URL", model_server.base_url)
    monkeypatch.setenv("LLM_MODEL", "synthetic-model")
    monkeypatch.setenv("LLM_API_KEY", "synthetic-key")
    monkeypatch.setenv("RETURN_TRIAGE_DB", str(tmp_path / "reviews.sqlite3"))
    return model_server


def good_review(case: dict[str, Any], server: Any) -> dict[str, Any]:
    server.answer(build_output(build_facts(case)))
    return run_review(case)


def test_run_review_produces_validated_sheet(
    sample_case: dict[str, Any], configured: Any
) -> None:
    review = good_review(sample_case, configured)
    assert review["review_id"].startswith("RT-")
    assert review["status"] == "validated"
    assert review["gate"]["passed"] is True
    assert review["model_meta"]["http_requests"] == 1
    assert "退货分办单与回复草稿" in review["triage_markdown"]
    assert "T-010" in review["triage_markdown"]
    evidence_path = os.environ.get("RETURN_TRIAGE_SYNTHETIC_EVIDENCE")
    if evidence_path:
        evidence = {
            "artifact_kind": review["artifact_kind"],
            "counts": review["hard_facts"]["counts"],
            "final_sha256": review["final_sha256"],
            "gate_checks": len(review["gate"]["checks"]),
            "gate_passed": review["gate"]["passed"],
            "hard_facts_sha256": review["hard_facts_sha256"],
            "http_requests": 1,
            "input_sha256": review["input_sha256"],
            "model_output_sha256": review["model_output_sha256"],
            "model_run_status": review["status"],
            "review_id": review["review_id"],
            "synthetic": True,
            "tickets": len(review["model_output"]["decisions"]),
        }
        target = Path(evidence_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )


def test_run_review_without_model_config_fails(
    sample_case: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    with pytest.raises(ModelNotConfigured):
        run_review(sample_case)


def test_rejected_model_answer_leaves_no_review(
    sample_case: dict[str, Any], configured: Any, tmp_path: Path
) -> None:
    facts = build_facts(sample_case)
    bad = build_output(facts)
    bad["decisions"][0]["queue"] = "极速退款"
    configured.answer(bad)
    with pytest.raises(GateRejected):
        run_review(sample_case)
    conn = store.connect(tmp_path / "reviews.sqlite3")
    try:
        assert store.count_reviews(conn) == 0
    finally:
        conn.close()


def test_store_roundtrip_keeps_latest_version(
    sample_case: dict[str, Any], configured: Any, tmp_path: Path
) -> None:
    review = good_review(sample_case, configured)
    conn = store.connect(tmp_path / "reviews.sqlite3")
    try:
        store.save_review(conn, review)
        loaded = store.get_review(conn, review["review_id"])
        assert loaded is not None
        assert loaded["final_sha256"] == review["final_sha256"]
        edited_replies = [dict(item) for item in review["model_output"]["replies"]]
        edited_replies[0]["text"] += "（改版）"
        edited = apply_edits(review, replies=edited_replies)
        store.save_review(conn, edited)
        assert store.count_reviews(conn) == 1
        assert store.get_review(conn, edited["review_id"])["edited"] is True
        assert store.get_by_input(conn, review["input_sha256"])["review_id"] == edited["review_id"]
    finally:
        conn.close()


def test_apply_edits_only_touches_replies(
    sample_case: dict[str, Any], configured: Any
) -> None:
    review = good_review(sample_case, configured)
    replies = [dict(item) for item in review["model_output"]["replies"]]
    replies[0]["text"] = (
        "您好，T-001 的破损照片已收到，责任在物流方，退款 ¥268.00 将原路退回，"
        "退货运费由我们承担，给您添麻烦了。"
    )
    edited = apply_edits(review, replies=replies)
    assert edited["edited"] is True
    assert edited["review_id"] != review["review_id"]
    assert edited["model_output"]["decisions"] == review["model_output"]["decisions"]
    assert edited["model_output"]["replies"][0]["text"] == replies[0]["text"]
    assert edited["gate"]["passed"] is True


def test_apply_edits_rejects_inconsistent_reply(
    sample_case: dict[str, Any], configured: Any
) -> None:
    review = good_review(sample_case, configured)
    replies = [dict(item) for item in review["model_output"]["replies"]]
    replies[0]["text"] = "您好，已为您退款 ¥999.00，请查收，感谢理解与支持，祝您生活愉快。"
    with pytest.raises(GateRejected):
        apply_edits(review, replies=replies)


def test_confirm_checks_digest(sample_case: dict[str, Any], configured: Any) -> None:
    review = good_review(sample_case, configured)
    confirmed = confirm_review(review)
    assert confirmed["status"] == "confirmed"
    tampered = dict(review)
    tampered["final_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        confirm_review(tampered)


def test_web_flow(sample_case: dict[str, Any], configured: Any) -> None:
    configured.answer(build_output(build_facts(sample_case)))
    client = TestClient(web_app)
    created = client.post("/reviews", json=sample_case)
    assert created.status_code == 200, created.text
    review = created.json()
    card = client.get(f"/reviews/{review['review_id']}/card")
    assert card.status_code == 200
    assert "退货分办单与回复草稿" in card.text
    listed = client.get("/reviews").json()
    assert listed and listed[0]["review_id"] == review["review_id"]
    edited = client.post(
        f"/reviews/{review['review_id']}/edits",
        json={"replies": review["model_output"]["replies"]},
    )
    assert edited.status_code == 200, edited.text
    confirmed = client.post(f"/reviews/{edited.json()['review_id']}/confirm")
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "confirmed"
    assert client.get("/reviews/missing-id").status_code == 404


def test_web_reports_model_failure(
    sample_case: dict[str, Any], configured: Any
) -> None:
    client = TestClient(web_app)
    configured.fail(500)
    response = client.post("/reviews", json=sample_case)
    assert response.status_code == 502


def test_cli_run_show_confirm(
    sample_case: dict[str, Any], configured: Any, tmp_path: Path
) -> None:
    case_path = tmp_path / "case.json"
    case_path.write_text(json.dumps(sample_case, ensure_ascii=False), encoding="utf-8")
    db = tmp_path / "reviews.sqlite3"
    configured.answer(build_output(build_facts(sample_case)))
    result = runner.invoke(app, ["run", "--input", str(case_path), "--db", str(db)])
    assert result.exit_code == 0, result.output
    conn = store.connect(db)
    try:
        review_id = store.list_reviews(conn)[0]["review_id"]
    finally:
        conn.close()
    shown = runner.invoke(app, ["show", "--review", review_id, "--db", str(db)])
    assert shown.exit_code == 0
    assert "退货分办单与回复草稿" in shown.output
    confirmed = runner.invoke(app, ["confirm", "--review", review_id, "--db", str(db)])
    assert confirmed.exit_code == 0, confirmed.output

"""Gate tests: seven families must reject tampering and accept a clean answer."""
from __future__ import annotations

import copy
from typing import Any

from return_triage.domain.facts import build_facts
from return_triage.domain.gate import GateRejected, check_output, require_pass
from tests.fixture_model import build_output


def prepared(sample_case: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    facts = build_facts(sample_case)
    return facts, build_output(facts)


def failing_rules(report: dict[str, Any]) -> set[str]:
    return {item["rule"] for item in report["checks"] if not item["passed"]}


def test_clean_fixture_passes(sample_case: dict[str, Any]) -> None:
    facts, output = prepared(sample_case)
    report = check_output(output, facts)
    assert report["passed"], report["failures"]
    assert len(report["checks"]) == 12


def test_queue_outside_allowed_set_is_rejected(sample_case: dict[str, Any]) -> None:
    facts, output = prepared(sample_case)
    output["decisions"][0]["queue"] = "极速退款"
    report = check_output(output, facts)
    assert "G3" in failing_rules(report)


def test_priority_outside_band_is_rejected(sample_case: dict[str, Any]) -> None:
    facts, output = prepared(sample_case)
    output["decisions"][0]["priority"] = "P2"
    report = check_output(output, facts)
    assert "G3" in failing_rules(report)


def test_refund_amount_mismatch_is_rejected(sample_case: dict[str, Any]) -> None:
    facts, output = prepared(sample_case)
    output["decisions"][0]["refund_amount"] = 0
    report = check_output(output, facts)
    assert "G3" in failing_rules(report)


def test_missing_ticket_decision_is_rejected(sample_case: dict[str, Any]) -> None:
    facts, output = prepared(sample_case)
    output["decisions"] = output["decisions"][:-1]
    report = check_output(output, facts)
    assert "G2" in failing_rules(report)


def test_duplicate_reply_is_rejected(sample_case: dict[str, Any]) -> None:
    facts, output = prepared(sample_case)
    output["replies"][1]["ticket_id"] = output["replies"][0]["ticket_id"]
    report = check_output(output, facts)
    assert "G2" in failing_rules(report)


def test_short_basis_is_rejected(sample_case: dict[str, Any]) -> None:
    facts, output = prepared(sample_case)
    output["decisions"][0]["basis"] = "太短"
    report = check_output(output, facts)
    assert "G1" in failing_rules(report)


def test_cross_ticket_number_is_rejected(sample_case: dict[str, Any]) -> None:
    facts, output = prepared(sample_case)
    output["replies"][0]["text"] = (
        "您好，本单按破损处理，退款 ¥129.00 将原路退回，其余说明与分流结论保持一致。"
    )
    report = check_output(output, facts)
    assert "G4" in failing_rules(report)


def test_unknown_ticket_reference_is_rejected(sample_case: dict[str, Any]) -> None:
    facts, output = prepared(sample_case)
    output["replies"][0]["text"] = output["replies"][0]["text"] + "（另见 T-999 的同类处理）"
    report = check_output(output, facts)
    assert "G6" in failing_rules(report)


def test_forbidden_promise_is_rejected(sample_case: dict[str, Any]) -> None:
    facts, output = prepared(sample_case)
    output["replies"][0]["text"] = output["replies"][0]["text"] + "我们绝对可以百分百给您处理好。"
    report = check_output(output, facts)
    assert "G7" in failing_rules(report)


def test_rejection_reply_must_cite_policy(sample_case: dict[str, Any]) -> None:
    facts, output = prepared(sample_case)
    target = next(item for item in output["replies"] if item["ticket_id"] == "T-007")
    target["text"] = (
        "您好，您的申请已经超过可受理期限，本次无法继续办理退货，"
        "如有其他疑问可以随时联系我们客服同事。"
    )
    report = check_output(output, facts)
    assert "G5" in failing_rules(report)


def test_evidence_reply_must_ask_for_material(sample_case: dict[str, Any]) -> None:
    facts, output = prepared(sample_case)
    target = next(item for item in output["replies"] if item["ticket_id"] == "T-002")
    target["text"] = (
        "您好，您的反馈我们已经记录，会尽快安排同事跟进处理，"
        "处理结果出来后会第一时间联系您，请保持电话畅通。"
    )
    report = check_output(output, facts)
    assert "G5" in failing_rules(report)


def test_require_pass_raises_with_report(sample_case: dict[str, Any]) -> None:
    facts, output = prepared(sample_case)
    broken = copy.deepcopy(output)
    broken["summary"] = "太短"
    try:
        require_pass(check_output(broken, facts))
    except GateRejected as exc:
        assert exc.report["failures"]
    else:
        raise AssertionError("broken answer must raise GateRejected")

"""Hard-fact tests: windows, responsibility, refund amount, queue band, SLA."""
from __future__ import annotations

from typing import Any

from return_triage.domain.facts import build_facts


def ticket(facts: dict[str, Any], ticket_id: str) -> dict[str, Any]:
    return next(item for item in facts["tickets"] if item["ticket_id"] == ticket_id)


def test_counts_and_totals(sample_case: dict[str, Any]) -> None:
    facts = build_facts(sample_case)
    counts = facts["counts"]
    assert counts["tickets"] == 10
    assert counts["urgent"] == 5
    assert counts["evidence_missing"] == 1
    assert counts["risk_review"] == 2
    assert counts["high_value"] == 1
    assert counts["refund_total"] == 1645.0


def test_days_and_window_follow_reason_code(sample_case: dict[str, Any]) -> None:
    facts = build_facts(sample_case)
    damage = ticket(facts, "T-001")
    assert (damage["days_since_delivery"], damage["window_days"]) == (2, 15)
    size = ticket(facts, "T-006")
    assert (size["days_since_delivery"], size["window_days"]) == (4, 7)
    assert size["days_left"] == 3


def test_damage_branches_on_photo(sample_case: dict[str, Any]) -> None:
    facts = build_facts(sample_case)
    with_photo = ticket(facts, "T-001")
    assert (with_photo["responsibility"], with_photo["refund_type"]) == ("物流", "全额退款")
    assert with_photo["allowed_queues"] == ["物流理赔"]
    assert with_photo["allowed_priorities"] == ["P0"]
    assert with_photo["sla_hours"] == 24
    without_photo = ticket(facts, "T-002")
    assert (without_photo["responsibility"], without_photo["refund_type"]) == ("物流", "待补证")
    assert without_photo["allowed_priorities"] == ["P1"]
    assert "缺少破损凭证" in without_photo["risk_flags"]


def test_vip_quality_ticket_offers_express_queue(sample_case: dict[str, Any]) -> None:
    facts = build_facts(sample_case)
    vip = ticket(facts, "T-004")
    assert vip["allowed_queues"] == ["标准退货", "极速退款"]
    assert vip["allowed_priorities"] == ["P1", "P2"]
    assert vip["refund_amount"] == 459.0


def test_repeat_returns_go_to_risk_review(sample_case: dict[str, Any]) -> None:
    facts = build_facts(sample_case)
    repeat = ticket(facts, "T-005")
    assert repeat["allowed_queues"] == ["风控复核"]
    assert repeat["responsibility"] == "待定"
    assert repeat["refund_amount"] == 0.0
    assert repeat["allowed_priorities"] == ["P0"]


def test_out_of_window_is_rejected(sample_case: dict[str, Any]) -> None:
    facts = build_facts(sample_case)
    late = ticket(facts, "T-007")
    assert late["days_since_delivery"] == 10
    assert late["refund_type"] == "拒退"
    assert late["allowed_queues"] == ["拒绝受理"]
    assert any("超出退货窗口" in flag for flag in late["risk_flags"])


def test_late_delivery_compensation(sample_case: dict[str, Any]) -> None:
    facts = build_facts(sample_case)
    late = ticket(facts, "T-008")
    assert late["refund_type"] == "部分退款"
    assert late["refund_amount"] == 20.0
    assert late["freight_payer"] == "物流"


def test_fake_parcel_is_high_value_risk(sample_case: dict[str, Any]) -> None:
    facts = build_facts(sample_case)
    fake = ticket(facts, "T-009")
    assert fake["allowed_queues"] == ["风控复核"]
    assert fake["refund_amount"] == 0.0
    assert "高价值工单" in fake["risk_flags"]


def test_last_day_window_forces_p0(sample_case: dict[str, Any]) -> None:
    facts = build_facts(sample_case)
    edge = ticket(facts, "T-010")
    assert edge["days_left"] == 1
    assert edge["allowed_priorities"] == ["P0"]
    assert edge["refund_amount"] == 699.0


def test_freight_fee_is_exposed_but_not_in_refund(sample_case: dict[str, Any]) -> None:
    facts = build_facts(sample_case)
    size = ticket(facts, "T-006")
    assert size["freight_payer"] == "买家"
    assert size["return_shipping_fee"] == 12.0
    assert size["refund_amount"] == size["paid_amount"]

"""Deterministic triage facts for return-triage.

Return window, responsibility, refund type and amount, freight bearer, queue
candidates, priority band and SLA are all decided here. The model may only
choose inside the allowed sets and write the customer-facing reply.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from return_triage.domain.spec import (
    ABUSE_RETURN_LIMIT,
    EXPRESS_AMOUNT_LIMIT,
    HIGH_VALUE_AMOUNT,
    LATE_COMPENSATION,
    NO_REASON_WINDOW_DAYS,
    QUALITY_CODES,
    QUALITY_WINDOW_DAYS,
    REPEAT_RETURN_LIMIT,
    RETURN_SHIPPING_FEE,
    URGENT_AMOUNT,
    VIP_LEVELS,
)


def _round(value: float) -> float:
    return round(float(value), 2)


def _triage(ticket: dict[str, Any], days: int, window: int, days_left: int) -> dict[str, Any]:
    code = ticket["reason_code"]
    amount = float(ticket["paid_amount"])
    photo = bool(ticket.get("has_photo", False))
    repeat = int(ticket.get("repeat_returns", 0))
    member = str(ticket.get("member_level", "")).strip()

    responsibility = "待定"
    refund_type = "待核实"
    queues = ["风控复核"]
    refund_amount = 0.0
    freight = "待定"
    risks: list[str] = []
    forced_p0 = False

    if code == "QC-FAKE":
        responsibility = "待定"
        refund_type = "待核实"
        queues = ["风控复核"]
        forced_p0 = True
        risks.append("空包或调包需核查")
    elif not 0 <= days <= window:
        responsibility = "买家"
        refund_type = "拒退"
        queues = ["拒绝受理"]
        freight = "买家"
        risks.append(f"超出退货窗口（{days} 天，窗口 {window} 天）")
    elif code == "QC-DAMAGE":
        responsibility = "物流"
        if photo:
            refund_type = "全额退款"
            queues = ["物流理赔"]
            refund_amount = amount
            freight = "物流"
            forced_p0 = True
        else:
            refund_type = "待补证"
            queues = ["待补证"]
            freight = "待定"
            risks.append("缺少破损凭证")
    elif code == "QC-WRONG":
        responsibility = "商家"
        refund_type = "换货"
        queues = ["仓库复核"]
        freight = "商家"
        forced_p0 = True
    elif code == "QC-QUALITY":
        if repeat >= ABUSE_RETURN_LIMIT:
            responsibility = "待定"
            refund_type = "待核实"
            queues = ["风控复核"]
            forced_p0 = True
            risks.append(f"历史退货 {repeat} 次，疑似高频退货")
        elif not photo:
            responsibility = "商家"
            refund_type = "待补证"
            queues = ["待补证"]
            freight = "待定"
            risks.append("缺少质量凭证")
        else:
            responsibility = "商家"
            refund_type = "全额退款"
            queues = ["标准退货"]
            if member in VIP_LEVELS and amount <= EXPRESS_AMOUNT_LIMIT:
                queues.append("极速退款")
            refund_amount = amount
            freight = "商家"
            if repeat >= REPEAT_RETURN_LIMIT:
                risks.append(f"历史退货 {repeat} 次，需关注")
    elif code == "QC-SIZE":
        responsibility = "买家"
        refund_type = "全额退款"
        queues = ["标准退货"]
        refund_amount = amount
        freight = "买家"
    elif code == "QC-NO-NEED":
        responsibility = "买家"
        refund_type = "全额退款"
        queues = ["标准退货"]
        refund_amount = amount
        freight = "买家"
    elif code == "QC-LATE":
        responsibility = "物流"
        refund_type = "部分退款"
        queues = ["物流理赔"]
        refund_amount = LATE_COMPENSATION
        freight = "物流"
        risks.append("物流时效超时")
    else:  # pragma: no cover - validation already restricts reason codes
        risks.append("未知原因码")

    # 超窗工单不再参与时效紧迫判定，否则负数剩余天数会被误判为 P0。
    urgent = days_left >= 0 and (amount >= URGENT_AMOUNT or days_left <= 1)
    if forced_p0 or urgent:
        priorities = ["P0"]
    elif risks:
        priorities = ["P1"]
    else:
        priorities = ["P1", "P2"]
    if amount >= HIGH_VALUE_AMOUNT:
        risks.append("高价值工单")
    if repeat >= REPEAT_RETURN_LIMIT and not any("历史退货" in item for item in risks):
        risks.append(f"历史退货 {repeat} 次")
    return {
        "responsibility": responsibility,
        "responsibility_basis": _basis_text(code, responsibility, days, window, photo, repeat),
        "refund_type": refund_type,
        "refund_amount": _round(refund_amount),
        "freight_payer": freight,
        "return_shipping_fee": RETURN_SHIPPING_FEE,
        "allowed_queues": queues,
        "allowed_priorities": priorities,
        "sla_hours": 24 if priorities == ["P0"] else 48,
        "risk_flags": risks,
    }


def _basis_text(
    code: str, responsibility: str, days: int, window: int, photo: bool, repeat: int
) -> str:
    label = {
        "QC-DAMAGE": "运输破损",
        "QC-WRONG": "发错货",
        "QC-QUALITY": "质量问题",
        "QC-SIZE": "尺码不符",
        "QC-NO-NEED": "七天无理由",
        "QC-FAKE": "空包或调包",
        "QC-LATE": "物流超时",
    }[code]
    parts = [f"原因码 {label}", f"签收后 {days} 天（窗口 {window} 天）"]
    if code == "QC-DAMAGE":
        parts.append("有破损照片" if photo else "无破损照片")
    if code == "QC-QUALITY":
        parts.append(f"历史退货 {repeat} 次")
    parts.append(f"责任归属 {responsibility}")
    return "；".join(parts)


def build_facts(case: dict[str, Any]) -> dict[str, Any]:
    facts = case["facts"]
    tickets: list[dict[str, Any]] = []
    for raw in facts["tickets"]:
        delivery = date.fromisoformat(raw["delivery_date"])
        request = date.fromisoformat(raw["request_date"])
        days = (request - delivery).days
        window = (
            QUALITY_WINDOW_DAYS
            if raw["reason_code"] in QUALITY_CODES
            else NO_REASON_WINDOW_DAYS
        )
        days_left = window - days
        triage = _triage(raw, days, window, days_left)
        tickets.append(
            {
                "ticket_id": raw["ticket_id"].strip(),
                "order_id": raw["order_id"].strip(),
                "sku": raw["sku"].strip(),
                "title": raw["title"].strip(),
                "paid_amount": _round(float(raw["paid_amount"])),
                "delivery_date": raw["delivery_date"],
                "request_date": raw["request_date"],
                "reason_code": raw["reason_code"],
                "reason_label": {
                    "QC-DAMAGE": "运输破损",
                    "QC-WRONG": "发错货",
                    "QC-QUALITY": "质量问题",
                    "QC-SIZE": "尺码不符",
                    "QC-NO-NEED": "七天无理由",
                    "QC-FAKE": "空包或调包",
                    "QC-LATE": "物流超时",
                }[raw["reason_code"]],
                "reason_text": raw.get("reason_text", "").strip(),
                "has_photo": bool(raw.get("has_photo", False)),
                "opened": bool(raw.get("opened", False)),
                "repeat_returns": int(raw.get("repeat_returns", 0)),
                "member_level": str(raw.get("member_level", "")).strip(),
                "days_since_delivery": days,
                "window_days": window,
                "days_left": days_left,
                **triage,
            }
        )

    by_queue: dict[str, int] = {}
    for ticket in tickets:
        queue = ticket["allowed_queues"][0]
        by_queue[queue] = by_queue.get(queue, 0) + 1
    return {
        "schema_version": "0.2",
        "store": {
            "name": facts["store"]["name"].strip(),
            "channel": str(facts["store"].get("channel", "")).strip(),
        },
        "policy": {
            "quality_window_days": QUALITY_WINDOW_DAYS,
            "no_reason_window_days": NO_REASON_WINDOW_DAYS,
            "return_shipping_fee": RETURN_SHIPPING_FEE,
            "late_compensation": LATE_COMPENSATION,
            "urgent_amount": URGENT_AMOUNT,
            "high_value_amount": HIGH_VALUE_AMOUNT,
        },
        "tickets": tickets,
        "counts": {
            "tickets": len(tickets),
            "urgent": sum(1 for item in tickets if item["allowed_priorities"] == ["P0"]),
            "evidence_missing": sum(1 for item in tickets if item["refund_type"] == "待补证"),
            "risk_review": sum(1 for item in tickets if item["allowed_queues"] == ["风控复核"]),
            "high_value": sum(1 for item in tickets if "高价值工单" in item["risk_flags"]),
            "refund_total": _round(sum(item["refund_amount"] for item in tickets)),
            "by_queue": by_queue,
        },
    }

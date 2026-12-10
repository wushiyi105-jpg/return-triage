"""Input specification and policy vocabulary for return-triage."""
from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Any

REQUIRED_FIELDS = ("case_id", "title", "context", "facts", "sources")
ARTIFACT_KIND = "退货分办单与回复草稿"
MODEL_TASK = "结合工单事实选择退货处理队列并生成待确认客服回复"

QUEUES = ("标准退货", "极速退款", "仓库复核", "物流理赔", "风控复核", "待补证", "拒绝受理")
RESPONSIBILITIES = ("商家", "买家", "物流", "待定")
REFUND_TYPES = ("全额退款", "部分退款", "换货", "拒退", "待补证", "待核实")
TONES = ("安抚", "说明", "挽留", "拒绝", "致歉")
PRIORITIES = ("P0", "P1", "P2")

REASON_CODES: dict[str, str] = {
    "QC-DAMAGE": "运输破损",
    "QC-WRONG": "发错货",
    "QC-QUALITY": "质量问题",
    "QC-SIZE": "尺码不符",
    "QC-NO-NEED": "七天无理由",
    "QC-FAKE": "空包或调包",
    "QC-LATE": "物流超时",
}
#: 质量类原因适用 15 天窗口，其余（无理由/尺码等）适用 7 天窗口。
QUALITY_CODES = frozenset({"QC-DAMAGE", "QC-WRONG", "QC-QUALITY"})

QUALITY_WINDOW_DAYS = 15
NO_REASON_WINDOW_DAYS = 7
URGENT_AMOUNT = 500.0
HIGH_VALUE_AMOUNT = 800.0
REPEAT_RETURN_LIMIT = 2
ABUSE_RETURN_LIMIT = 3
RETURN_SHIPPING_FEE = 12.0
LATE_COMPENSATION = 20.0
VIP_LEVELS = ("金卡", "黑卡")
EXPRESS_AMOUNT_LIMIT = 500.0


class CaseValidationError(ValueError):
    """Raised when an input case misses required facts or sources."""


def load_case(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise CaseValidationError("case root must be a JSON object")
    return data


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CaseValidationError(f"{field} must be a non-empty string")
    return value.strip()


def _money(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CaseValidationError(f"{field} must be a number")
    number = float(value)
    if number < 0:
        raise CaseValidationError(f"{field} must be non-negative")
    return number


def _iso_date(value: Any, field: str) -> str:
    text = _text(value, field)
    try:
        date.fromisoformat(text)
    except ValueError as exc:
        raise CaseValidationError(f"{field} must be an ISO date") from exc
    return text


def validate_ticket(index: int, ticket: Any) -> None:
    prefix = f"facts.tickets[{index}]"
    if not isinstance(ticket, dict):
        raise CaseValidationError(f"{prefix} must be an object")
    _text(ticket.get("ticket_id"), f"{prefix}.ticket_id")
    _text(ticket.get("order_id"), f"{prefix}.order_id")
    _text(ticket.get("sku"), f"{prefix}.sku")
    _text(ticket.get("title"), f"{prefix}.title")
    _money(ticket.get("paid_amount"), f"{prefix}.paid_amount")
    _iso_date(ticket.get("delivery_date"), f"{prefix}.delivery_date")
    _iso_date(ticket.get("request_date"), f"{prefix}.request_date")
    code = _text(ticket.get("reason_code"), f"{prefix}.reason_code")
    if code not in REASON_CODES:
        raise CaseValidationError(f"{prefix}.reason_code must be one of {tuple(REASON_CODES)}")
    if not isinstance(ticket.get("reason_text", ""), str):
        raise CaseValidationError(f"{prefix}.reason_text must be a string")
    for flag in ("has_photo", "opened"):
        if flag in ticket and not isinstance(ticket[flag], bool):
            raise CaseValidationError(f"{prefix}.{flag} must be a boolean")
    repeat = ticket.get("repeat_returns", 0)
    if isinstance(repeat, bool) or not isinstance(repeat, int) or repeat < 0:
        raise CaseValidationError(f"{prefix}.repeat_returns must be a non-negative integer")


def validate_case(case: dict[str, Any]) -> None:
    for field in REQUIRED_FIELDS:
        if field not in case:
            raise CaseValidationError(f"missing field: {field}")
    for field in ("case_id", "title", "context"):
        _text(case[field], field)
    facts = case["facts"]
    if not isinstance(facts, dict) or not facts:
        raise CaseValidationError("facts must be a non-empty object")
    store = facts.get("store")
    if not isinstance(store, dict):
        raise CaseValidationError("facts.store must be an object")
    _text(store.get("name"), "facts.store.name")
    tickets = facts.get("tickets")
    if not isinstance(tickets, list) or not tickets:
        raise CaseValidationError("facts.tickets must be a non-empty array")
    seen: set[str] = set()
    for index, ticket in enumerate(tickets):
        validate_ticket(index, ticket)
        ticket_id = ticket["ticket_id"].strip()
        if ticket_id in seen:
            raise CaseValidationError(f"duplicate ticket_id: {ticket_id}")
        seen.add(ticket_id)
    sources = case["sources"]
    if not isinstance(sources, list) or not sources:
        raise CaseValidationError("sources must be a non-empty array")
    for index, source in enumerate(sources):
        if not isinstance(source, dict):
            raise CaseValidationError(f"sources[{index}] must be an object")
        _text(source.get("name"), f"sources[{index}].name")
        _text(source.get("version"), f"sources[{index}].version")


def canonical_digest(case: dict[str, Any]) -> str:
    payload = json.dumps(case, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()

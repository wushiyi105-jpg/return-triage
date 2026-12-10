"""Seven gate families that every model answer must pass for return-triage."""
from __future__ import annotations

import json
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from typing import Any

from return_triage.domain.spec import (
    PRIORITIES,
    QUEUES,
    REFUND_TYPES,
    RESPONSIBILITIES,
    TONES,
)

SUMMARY_MIN, SUMMARY_MAX = 80, 500
DIGITS = re.compile(r"\d+(?:\.\d+)?")
PRIORITY_TOKEN = re.compile(r"\bP[0-2]\b")
TICKET_TOKEN = re.compile(r"T-\d+")
IDENTIFIERS = (PRIORITY_TOKEN, TICKET_TOKEN)


def _scrub_identifiers(text: str) -> str:
    for pattern in IDENTIFIERS:
        text = pattern.sub("", text)
    return text
FORBIDDEN = (
    "百分百",
    "100%",
    "绝对",
    "删评价",
    "删除评价",
    "抹掉差评",
    "返现",
    "私下转账",
    "微信转账",
    "威胁",
    "骚扰",
    "人肉",
    "起诉你",
    "拉黑你",
)


class GateRejected(ValueError):
    """Raised when the model answer violates a gate; carries the full report."""

    def __init__(self, report: dict[str, Any]) -> None:
        super().__init__("; ".join(report["failures"]))
        self.report = report


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _walk_numbers(node: Any, bucket: set[Decimal]) -> None:
    if isinstance(node, bool):
        return
    if isinstance(node, (int, float)):
        bucket.add(Decimal(str(node)).normalize())
    elif isinstance(node, str):
        normalized = _scrub_identifiers(
            unicodedata.normalize("NFKC", node)
        ).replace(",", "")
        for token in DIGITS.findall(normalized):
            try:
                bucket.add(Decimal(token).normalize())
            except InvalidOperation:
                continue
    elif isinstance(node, dict):
        for key, value in node.items():
            _walk_numbers(key, bucket)
            _walk_numbers(value, bucket)
    elif isinstance(node, (list, tuple)):
        for item in node:
            _walk_numbers(item, bucket)


def numbers_in(text: str) -> list[Decimal]:
    normalized = _scrub_identifiers(unicodedata.normalize("NFKC", text)).replace(",", "")
    values: list[Decimal] = []
    for token in DIGITS.findall(normalized):
        try:
            values.append(Decimal(token).normalize())
        except InvalidOperation:
            continue
    return values


def _report(checks: list[dict[str, Any]]) -> dict[str, Any]:
    failures = [
        f"{item['rule']} {item['name']}: {item['detail']}" for item in checks if not item["passed"]
    ]
    return {"passed": not failures, "checks": checks, "failures": failures}


def check_output(output: dict[str, Any], facts: dict[str, Any]) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def record(rule: str, name: str, passed: bool, detail: str) -> None:
        checks.append({"rule": rule, "name": name, "passed": passed, "detail": detail})

    tickets = {item["ticket_id"]: item for item in facts["tickets"]}
    summary = _text(output.get("summary")).strip()
    record(
        "G1",
        "summary 长度",
        SUMMARY_MIN <= len(summary) <= SUMMARY_MAX,
        f"summary 长度 {len(summary)}，要求 {SUMMARY_MIN}-{SUMMARY_MAX}",
    )
    decisions = output.get("decisions")
    replies = output.get("replies")
    record(
        "G1",
        "decisions 为非空数组",
        isinstance(decisions, list) and bool(decisions),
        f"decisions 类型 {type(decisions).__name__}",
    )
    record(
        "G1",
        "replies 为非空数组",
        isinstance(replies, list) and bool(replies),
        f"replies 类型 {type(replies).__name__}",
    )
    if not (isinstance(decisions, list) and isinstance(replies, list)):
        return _report(checks)

    decision_errors: list[str] = []
    for index, item in enumerate(decisions):
        if not isinstance(item, dict):
            decision_errors.append(f"decisions[{index}] 不是对象")
            continue
        expected = {
            "ticket_id",
            "queue",
            "priority",
            "responsibility",
            "refund_type",
            "refund_amount",
            "basis",
        }
        if set(item) != expected:
            decision_errors.append(f"decisions[{index}] 键集不符：{sorted(item)}")
            continue
        if item["queue"] not in QUEUES:
            decision_errors.append(f"{item['ticket_id']} queue 非法：{item['queue']}")
        if item["priority"] not in PRIORITIES:
            decision_errors.append(f"{item['ticket_id']} priority 非法：{item['priority']}")
        if item["responsibility"] not in RESPONSIBILITIES:
            decision_errors.append(f"{item['ticket_id']} responsibility 非法")
        if item["refund_type"] not in REFUND_TYPES:
            decision_errors.append(f"{item['ticket_id']} refund_type 非法")
        if not 40 <= len(_text(item["basis"]).strip()) <= 260:
            decision_errors.append(f"{item['ticket_id']} basis 长度不在 40-260")
    record("G1", "decisions 结构", not decision_errors, "; ".join(decision_errors) or "合规")

    reply_errors: list[str] = []
    for index, item in enumerate(replies):
        if not isinstance(item, dict):
            reply_errors.append(f"replies[{index}] 不是对象")
            continue
        if set(item) != {"ticket_id", "tone", "text"}:
            reply_errors.append(f"replies[{index}] 键集不符：{sorted(item)}")
            continue
        if item["tone"] not in TONES:
            reply_errors.append(f"{item['ticket_id']} tone 非法：{item['tone']}")
        if not 40 <= len(_text(item["text"]).strip()) <= 300:
            reply_errors.append(f"{item['ticket_id']} 回复长度不在 40-300")
    record("G1", "replies 结构", not reply_errors, "; ".join(reply_errors) or "合规")
    if decision_errors or reply_errors:
        return _report(checks)

    seen_decisions = [item["ticket_id"] for item in decisions]
    seen_replies = [item["ticket_id"] for item in replies]
    record(
        "G2",
        "工单覆盖一一对应",
        sorted(seen_decisions) == sorted(tickets)
        and len(set(seen_decisions)) == len(seen_decisions),
        f"决策覆盖 {sorted(seen_decisions)}；工单 {sorted(tickets)}",
    )
    record(
        "G2",
        "回复覆盖一一对应",
        sorted(seen_replies) == sorted(tickets) and len(set(seen_replies)) == len(seen_replies),
        f"回复覆盖 {sorted(seen_replies)}；工单 {sorted(tickets)}",
    )

    decision_map = {item["ticket_id"]: item for item in decisions}
    consistency: list[str] = []
    for ticket_id, ticket in tickets.items():
        item = decision_map.get(ticket_id)
        if item is None:
            continue
        if item["queue"] not in ticket["allowed_queues"]:
            consistency.append(
                f"{ticket_id} 队列 {item['queue']} 不在允许集合 {ticket['allowed_queues']}"
            )
        if item["priority"] not in ticket["allowed_priorities"]:
            consistency.append(
                f"{ticket_id} 优先级 {item['priority']} 不在允许 "
                f"{ticket['allowed_priorities']}"
            )
        if item["responsibility"] != ticket["responsibility"]:
            consistency.append(
                f"{ticket_id} 责任 {item['responsibility']} 与程序 {ticket['responsibility']} 不符"
            )
        if item["refund_type"] != ticket["refund_type"]:
            consistency.append(
                f"{ticket_id} 退款类型 {item['refund_type']} 与程序 {ticket['refund_type']} 不符"
            )
        try:
            amount = Decimal(str(item["refund_amount"])).normalize()
        except (InvalidOperation, ValueError):
            consistency.append(f"{ticket_id} refund_amount 不是数字")
            continue
        expected = Decimal(str(ticket["refund_amount"])).normalize()
        if abs(amount - expected) > Decimal("0.01"):
            consistency.append(f"{ticket_id} 退款金额 {amount} 与程序 {expected} 不符")
    record("G3", "队列/优先级/责任/金额合规", not consistency, "; ".join(consistency) or "全部合规")

    reply_map = {item["ticket_id"]: item for item in replies}
    reply_consistency: list[str] = []
    for ticket_id, ticket in tickets.items():
        item = reply_map.get(ticket_id)
        if item is None:
            continue
        text = normalize_reply(item["text"])
        refund = ticket["refund_type"]
        if refund == "拒退":
            if any(word in text for word in ("全额退款", "立即退款", "马上退款")):
                reply_consistency.append(f"{ticket_id} 拒退却承诺退款")
            if "政策" not in text and "不符合" not in text:
                reply_consistency.append(f"{ticket_id} 拒退未说明政策依据")
        if refund == "待补证" and not any(
            word in text for word in ("照片", "凭证", "图片", "视频")
        ):
            reply_consistency.append(f"{ticket_id} 待补证却未要求补充材料")
        if refund == "待核实" and "全额退款" in text:
            reply_consistency.append(f"{ticket_id} 待核实却承诺全额退款")
        if refund == "换货" and "换货" not in text:
            reply_consistency.append(f"{ticket_id} 换货方案未在回复中说明")
        if refund == "部分退款" and not any(word in text for word in ("补偿", "赔付", "部分")):
            reply_consistency.append(f"{ticket_id} 部分退款未说明补偿方案")
    record(
        "G5",
        "回复与分流结论一致",
        not reply_consistency,
        "; ".join(reply_consistency) or "一致",
    )

    aggregate: set[Decimal] = set()
    _walk_numbers({key: value for key, value in facts.items() if key != "tickets"}, aggregate)
    ticket_numbers = {
        ticket_id: _numbers_of(ticket) for ticket_id, ticket in tickets.items()
    }
    texts: list[tuple[str, str, str | None]] = [("summary", summary, None)]
    for item in decisions:
        texts.append((f"{item['ticket_id']} basis", _text(item["basis"]), item["ticket_id"]))
    for item in replies:
        texts.append((f"{item['ticket_id']} reply", _text(item["text"]), item["ticket_id"]))

    number_errors: list[str] = []
    for label, text, ticket_id in texts:
        allowed = set(aggregate)
        if ticket_id is not None:
            allowed |= ticket_numbers.get(ticket_id, set())
        for number in numbers_in(text):
            if number not in allowed:
                number_errors.append(f"{label} 出现无法回溯的数字 {number}")
                break
    record(
        "G4",
        "数字可回溯且不跨单借用",
        not number_errors,
        "; ".join(number_errors) or "全部可回溯",
    )

    ref_errors: list[str] = []
    for label, text, _ticket in texts:
        for token in TICKET_TOKEN.findall(text):
            if token not in tickets:
                ref_errors.append(f"{label} 引用不存在的工单 {token}")
    record("G6", "工单引用可解析", not ref_errors, "; ".join(ref_errors) or "引用全部可解析")

    joined = " ".join(text for _, text, _ in texts)
    hits = [phrase for phrase in FORBIDDEN if phrase in joined]
    record("G7", "禁止表述", not hits, f"命中禁用词：{hits}" if hits else "未出现禁用表述")

    return _report(checks)


def _numbers_of(ticket: dict[str, Any]) -> set[Decimal]:
    bucket: set[Decimal] = set()
    _walk_numbers(ticket, bucket)
    return bucket


def normalize_reply(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def require_pass(report: dict[str, Any]) -> None:
    if not report["passed"]:
        raise GateRejected(report)


def payload_digest_source(output: dict[str, Any]) -> str:
    return json.dumps(output, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

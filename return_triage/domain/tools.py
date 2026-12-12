"""Read-only evidence tools for return-triage.

Every tool returns a deterministic observation plus its SHA-256. The planner may
inspect tickets, queues, evidence gaps, risk flags and sources; it can never
mutate them or invent routing facts.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any

from return_triage.domain.spec import PRIORITIES, QUEUES

TOOL_VERSION = "1.0"
TOOL_STEP_LIMIT = 5


class ToolError(ValueError):
    """Unknown tool, bad arguments or unavailable object."""


class ToolNotFoundError(ToolError):
    """The requested tool is not registered."""


class ToolArgumentError(ToolError):
    """Arguments do not match the tool contract."""


def _sha(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _require_str(args: dict[str, Any], key: str) -> str:
    if key not in args:
        raise ToolArgumentError(f"missing argument: {key}")
    value = args[key]
    if not isinstance(value, str) or not value.strip():
        raise ToolArgumentError(f"argument {key} must be a non-empty string")
    return value.strip()


def _only(args: dict[str, Any], keys: tuple[str, ...]) -> None:
    extra = [key for key in args if key not in keys]
    if extra:
        raise ToolArgumentError(f"unexpected arguments: {sorted(extra)}")


class ToolRegistry:
    """Deterministic read-only view over hard triage facts and sources."""

    def __init__(self, facts: dict[str, Any], source_refs: list[dict[str, Any]]) -> None:
        self.facts = facts
        self.source_refs = source_refs
        self._tickets = {row["ticket_id"]: row for row in facts["tickets"]}
        self._tools: dict[str, tuple[str, Callable[[dict[str, Any]], dict[str, Any]]]] = {
            "triage_overview": (
                "总览：店铺、退货政策、工单/急件/待补证/风控/高价值数与退款合计",
                self._triage_overview,
            ),
            "ticket_detail": (
                "按 T 编号读取工单：原因、签收天数、窗口、责任、方案、金额、运费、允许队列与优先级",
                self._ticket_detail,
            ),
            "queue_detail": (
                "按队列名读取可进入该队列的工单及各自原因、优先级、金额与 SLA",
                self._queue_detail,
            ),
            "evidence_detail": (
                "按 T 编号读取凭证与买家陈述：照片、是否拆封、原因文本、历史退货与风险标记",
                self._evidence_detail,
            ),
            "risk_detail": (
                "读取全部风险工单：风控复核、高价值、频繁退货、空包调包及风险原因",
                self._risk_detail,
            ),
            "sla_detail": (
                "按 P0/P1/P2 读取候选工单、SLA 小时数与最迟处理口径",
                self._sla_detail,
            ),
            "source_lookup": (
                "按 S 序号读取来源名称、版本与备注",
                self._source_lookup,
            ),
        }

    @property
    def names(self) -> list[str]:
        return sorted(self._tools)

    def describe(self) -> list[dict[str, Any]]:
        return [
            {"name": name, "description": desc}
            for name, (desc, _) in sorted(self._tools.items())
        ]

    def call(self, name: Any, args: Any) -> dict[str, Any]:
        if not isinstance(name, str) or name not in self._tools:
            raise ToolNotFoundError(f"unknown tool: {name!r}")
        if not isinstance(args, dict):
            raise ToolArgumentError("arguments must be an object")
        _, handler = self._tools[name]
        observation = handler(args)
        return {
            "tool": name,
            "args": args,
            "observation": observation,
            "observation_sha256": _sha(observation),
        }

    def _triage_overview(self, args: dict[str, Any]) -> dict[str, Any]:
        _only(args, ())
        facts = self.facts
        queue_counts = {queue: 0 for queue in QUEUES}
        priority_counts = {priority: 0 for priority in PRIORITIES}
        for ticket in facts["tickets"]:
            for queue in ticket["allowed_queues"]:
                queue_counts[queue] = queue_counts.get(queue, 0) + 1
            for priority in ticket["allowed_priorities"]:
                priority_counts[priority] = priority_counts.get(priority, 0) + 1
        return {
            "store": facts["store"],
            "policy": facts["policy"],
            "counts": facts["counts"],
            "queue_counts": queue_counts,
            "priority_counts": priority_counts,
            "ticket_order": [
                {
                    "ticket_id": row["ticket_id"],
                    "reason_label": row["reason_label"],
                    "priority": row["allowed_priorities"][0],
                    "queue": row["allowed_queues"][0],
                    "amount": row["refund_amount"],
                }
                for row in facts["tickets"]
            ],
        }

    def _ticket_detail(self, args: dict[str, Any]) -> dict[str, Any]:
        ticket_id = _require_str(args, "ticket_id")
        _only(args, ("ticket_id",))
        row = self._tickets.get(ticket_id)
        if row is None:
            raise ToolArgumentError(f"unknown ticket: {ticket_id}")
        return dict(row)

    def _queue_detail(self, args: dict[str, Any]) -> dict[str, Any]:
        queue = _require_str(args, "queue")
        _only(args, ("queue",))
        if queue not in QUEUES:
            raise ToolArgumentError(f"unknown queue: {queue}")
        rows = [
            {
                "ticket_id": row["ticket_id"],
                "reason_label": row["reason_label"],
                "responsibility": row["responsibility"],
                "refund_type": row["refund_type"],
                "refund_amount": row["refund_amount"],
                "allowed_priorities": row["allowed_priorities"],
                "sla_hours": row["sla_hours"],
            }
            for row in self.facts["tickets"]
            if queue in row["allowed_queues"]
        ]
        return {"queue": queue, "count": len(rows), "tickets": rows}

    def _evidence_detail(self, args: dict[str, Any]) -> dict[str, Any]:
        ticket_id = _require_str(args, "ticket_id")
        _only(args, ("ticket_id",))
        row = self._tickets.get(ticket_id)
        if row is None:
            raise ToolArgumentError(f"unknown ticket: {ticket_id}")
        return {
            "ticket_id": ticket_id,
            "reason_code": row["reason_code"],
            "reason_label": row["reason_label"],
            "reason_text": row["reason_text"],
            "has_photo": row["has_photo"],
            "opened": row["opened"],
            "repeat_returns": row["repeat_returns"],
            "member_level": row["member_level"],
            "days_since_delivery": row["days_since_delivery"],
            "window_days": row["window_days"],
            "days_left": row["days_left"],
            "risk_flags": row["risk_flags"],
        }

    def _risk_detail(self, args: dict[str, Any]) -> dict[str, Any]:
        _only(args, ())
        rows = []
        for row in self.facts["tickets"]:
            if not row["risk_flags"] and row["allowed_queues"] != ["风控复核"]:
                continue
            rows.append(
                {
                    "ticket_id": row["ticket_id"],
                    "reason_label": row["reason_label"],
                    "refund_amount": row["refund_amount"],
                    "repeat_returns": row["repeat_returns"],
                    "allowed_queues": row["allowed_queues"],
                    "risk_flags": row["risk_flags"],
                }
            )
        return {"count": len(rows), "tickets": rows}

    def _sla_detail(self, args: dict[str, Any]) -> dict[str, Any]:
        priority = _require_str(args, "priority")
        _only(args, ("priority",))
        if priority not in PRIORITIES:
            raise ToolArgumentError(f"unknown priority: {priority}")
        rows = [
            {
                "ticket_id": row["ticket_id"],
                "reason_label": row["reason_label"],
                "days_left": row["days_left"],
                "refund_amount": row["refund_amount"],
                "sla_hours": row["sla_hours"],
            }
            for row in self.facts["tickets"]
            if priority in row["allowed_priorities"]
        ]
        return {"priority": priority, "count": len(rows), "tickets": rows}

    def _source_lookup(self, args: dict[str, Any]) -> dict[str, Any]:
        source_id = _require_str(args, "source_id")
        _only(args, ("source_id",))
        if not source_id.startswith("S") or not source_id[1:].isdigit():
            raise ToolArgumentError("source_id must look like S1")
        position = int(source_id[1:]) - 1
        if position < 0 or position >= len(self.source_refs):
            raise ToolArgumentError(f"unknown source: {source_id}")
        return {"source_id": source_id, **self.source_refs[position]}

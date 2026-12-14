"""Markdown rendering of the return triage sheet and reply drafts."""
from __future__ import annotations

from typing import Any


def _money(value: float) -> str:
    return f"¥{value:.2f}"


def render_sheet(review: dict[str, Any]) -> str:
    facts = review["hard_facts"]
    output = review.get("model_output") or {}
    counts = facts["counts"]
    decisions = {
        item.get("ticket_id"): item
        for item in output.get("decisions", [])
        if isinstance(item, dict)
    }
    replies = {
        item.get("ticket_id"): item for item in output.get("replies", []) if isinstance(item, dict)
    }
    lines: list[str] = []
    lines.append(f"# 退货分办单与回复草稿 · {review.get('case_id', '')}")
    lines.append("")
    lines.append(f"店铺：{facts['store']['name']}｜渠道：{facts['store']['channel'] or '—'}")
    lines.append(
        f"政策：质量类 {facts['policy']['quality_window_days']} 天、无理由 "
        f"{facts['policy']['no_reason_window_days']} 天；退货运费 ¥"
        f"{facts['policy']['return_shipping_fee']:.0f}；延误补偿 ¥"
        f"{facts['policy']['late_compensation']:.0f}"
    )
    lines.append("")
    lines.append("## 一、总览")
    lines.append("")
    lines.append(
        f"- 工单 {counts['tickets']} 张｜P0 {counts['urgent']} 张｜待补证 "
        f"{counts['evidence_missing']} 张｜风控复核 {counts['risk_review']} 张｜高价值 "
        f"{counts['high_value']} 张"
    )
    lines.append(f"- 本批退款与补偿合计 {_money(counts['refund_total'])}")
    if facts["counts"]["by_queue"]:
        detail = "、".join(
            f"{queue} {count} 张" for queue, count in sorted(counts["by_queue"].items())
        )
        lines.append(f"- 默认队列分布：{detail}")
    lines.append("")
    if output.get("summary"):
        lines.append("## 二、结论")
        lines.append("")
        lines.append(output["summary"])
        lines.append("")
    lines.append("## 三、分办单")
    lines.append("")
    lines.append(
        "| 工单 | 原因 | 签收后天数/窗口 | 责任 | 方案 | 金额 | 队列 | 优先级 | SLA |"
    )
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for ticket in facts["tickets"]:
        item = decisions.get(ticket["ticket_id"], {})
        lines.append(
            f"| {ticket['ticket_id']} | {ticket['reason_label']} "
            f"| {ticket['days_since_delivery']}/{ticket['window_days']} "
            f"| {ticket['responsibility']} | {ticket['refund_type']} "
            f"| {_money(ticket['refund_amount'])} | {item.get('queue', '—')} "
            f"| {item.get('priority', '—')} | {ticket['sla_hours']}h |"
        )
    lines.append("")
    lines.append("分流依据：")
    for ticket in facts["tickets"]:
        item = decisions.get(ticket["ticket_id"], {})
        lines.append(
            f"- **{ticket['ticket_id']}**："
            f"{item.get('basis', ticket['responsibility_basis'])}"
        )
    lines.append("")
    if facts["tickets"]:
        risky = [item for item in facts["tickets"] if item["risk_flags"]]
        if risky:
            lines.append("风险提示：")
            for ticket in risky:
                lines.append(f"- {ticket['ticket_id']}：{'；'.join(ticket['risk_flags'])}")
            lines.append("")
    lines.append("## 四、待确认回复")
    lines.append("")
    for ticket in facts["tickets"]:
        item = replies.get(ticket["ticket_id"], {})
        lines.append(f"**{ticket['ticket_id']} · {item.get('tone', '—')}**")
        lines.append("")
        lines.append(item.get("text", "（模型未给出回复）"))
        lines.append("")
    lines.append("## 五、核对信息")
    lines.append("")
    lines.append(f"- 复核编号：{review.get('review_id', '')}｜状态：{review.get('status', '')}")
    lines.append(
        f"- 工单 {counts['tickets']} 张｜退款合计 {_money(counts['refund_total'])}"
        f"｜门禁 {len((review.get('gate') or {}).get('checks', []))} 项"
    )
    lines.append(
        f"- 摘要：input {review['input_sha256'][:8]} / facts {review['hard_facts_sha256'][:8]} / "
        f"原模型稿 {review.get('original_output_sha256', '')[:8]} / "
        f"编辑终稿 {review.get('edited_output_sha256', '')[:8]} / "
        f"final {review['final_sha256'][:8]}"
    )
    lines.append(
        f"- 来源：原模型稿 {review.get('original_output_sha256', '')}"
        f"｜编辑终稿 {review.get('edited_output_sha256', '')}"
        f"｜编辑 {len(review.get('edit_log') or [])} 处回复"
    )
    lines.append("")
    lines.append(
        "退货窗口、责任归属、退款类型与金额、运费承担、可选队列与 SLA 均由程序算定；"
        "模型只在允许集合内分流并撰写回复。"
    )
    return "\n".join(lines)

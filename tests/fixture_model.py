"""Build a gate-compliant model answer from hard facts (synthetic fixtures only)."""
from __future__ import annotations

from typing import Any

TONE = {
    "全额退款": "致歉",
    "部分退款": "致歉",
    "换货": "致歉",
    "待补证": "说明",
    "待核实": "安抚",
    "拒退": "拒绝",
}


def _money(value: float) -> str:
    return f"{value:.2f}"


def _reply(ticket: dict[str, Any]) -> str:
    tid = ticket["ticket_id"]
    label = ticket["reason_label"]
    days = ticket["days_since_delivery"]
    window = ticket["window_days"]
    amount = _money(ticket["refund_amount"])
    refund = ticket["refund_type"]
    payer = ticket["freight_payer"]

    if refund == "拒退":
        return (
            f"您好，{tid} 的退货申请距签收已 {days} 天，超过 {window} 天无理由退货窗口，"
            "按平台政策不符合受理条件，本次无法办理退货退款；"
            "如商品确有质量问题，请补充凭证后重新申请。"
        )
    if refund == "待补证":
        return (
            f"您好，{tid} 的{label}需要先补充凭证：请上传能看清问题部位的图片或视频，"
            f"我们在 {window} 天窗口内会优先完成复核并给出处理结论，感谢配合。"
        )
    if refund == "待核实":
        return (
            f"您好，{tid} 的情况需要进一步核实，仓库与风控正在比对开箱记录与历史退货情况。"
            "核实完成后会第一时间告知处理方案，期间请勿通过其他渠道自行处理，感谢您的耐心。"
        )
    if refund == "换货":
        return (
            f"您好，{tid} 已确认为发错货，责任在商家仓库。我们已安排换货，"
            "正确商品会尽快重新发出，退回运费由我们承担，给您造成的不便我们深表歉意。"
        )
    if refund == "部分退款":
        return (
            f"您好，{tid} 确认物流超出承诺时效，责任在物流方。本次按部分退款处理，"
            f"补偿 ¥{amount} 将原路退回，其余订单款项保留，"
            "后续我们会跟进承运商整改，感谢您的反馈。"
        )
    if payer == "商家":
        return (
            f"您好，{tid} 已核实为{label}，签收后 {days} 天内提出且在 {window} 天窗口内，"
            f"责任由{ticket['responsibility']}承担，退款 ¥{amount} 将原路退回，"
            "退货运费也由我们承担，给您添麻烦了。"
        )
    return (
        f"您好，{tid} 的{label}申请已受理，签收后 {days} 天仍在 {window} 天窗口内，"
        f"可按标准退货办理，退款 ¥{amount} 将原路退回，"
        f"退回运费 ¥{_money(ticket['return_shipping_fee'])} 需由您承担，请留意物流安排。"
    )


def _basis(ticket: dict[str, Any], queue: str, priority: str) -> str:
    queues = "、".join(ticket["allowed_queues"])
    return (
        f"{ticket['ticket_id']} 原因为{ticket['reason_label']}，签收后 "
        f"{ticket['days_since_delivery']} 天、窗口 {ticket['window_days']} 天，"
        f"程序判定责任{ticket['responsibility']}、方案{ticket['refund_type']}，"
        f"退款 {_money(ticket['refund_amount'])}；允许队列 {queues}，"
        f"本次选择 {queue}，按 {priority} 处理。"
    )


def build_output(facts: dict[str, Any], variant: int = 0) -> dict[str, Any]:
    decisions = []
    replies = []
    for ticket in facts["tickets"]:
        queue = ticket["allowed_queues"][-1]
        priority = ticket["allowed_priorities"][-1]
        decisions.append(
            {
                "ticket_id": ticket["ticket_id"],
                "queue": queue,
                "priority": priority,
                "responsibility": ticket["responsibility"],
                "refund_type": ticket["refund_type"],
                "refund_amount": ticket["refund_amount"],
                "basis": _basis(ticket, queue, priority),
            }
        )
        replies.append(
            {
                "ticket_id": ticket["ticket_id"],
                "tone": TONE.get(ticket["refund_type"], "说明"),
                "text": _reply(ticket),
            }
        )
    counts = facts["counts"]
    summary = (
        f"本批共 {counts['tickets']} 张退货工单，其中需当日首响的 P0 工单 {counts['urgent']} 张，"
        f"待补证 {counts['evidence_missing']} 张，风控复核 {counts['risk_review']} 张，"
        f"高价值工单 {counts['high_value']} 张，退款与补偿合计 ¥{_money(counts['refund_total'])}。"
        "破损与发错货属于责任明确的急件，应先进物流理赔与仓库复核；"
        "空包调包与高频退货必须先走风险核实，不能先承诺退款；"
        "超窗与无理由工单按政策拒绝或走标准退货，避免把规则成本转嫁给商家。"
    )
    result = {"summary": summary, "decisions": decisions, "replies": replies}
    if variant:
        result["summary"] = "复核版本：" + summary
        result["replies"][0]["text"] += "（复核版本）"
    return result

const $ = (selector) => document.querySelector(selector);

function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function money(value) {
  return `¥${Number(value).toFixed(2)}`;
}

function showError(message) {
  const box = $("#detail-error");
  box.textContent = message;
  box.classList.remove("hidden");
}

function clearError() {
  $("#detail-error").classList.add("hidden");
  $("#detail-error").textContent = "";
}

function render(review) {
  const facts = review.hard_facts;
  const counts = facts.counts;
  $("#detail-title").textContent = review.title || review.case_id;
  $("#detail-sub").textContent = `复核编号 ${review.review_id} · ${review.status}`;
  $("#detail-badge").textContent = review.status === "confirmed" ? "已确认" : "待确认";
  $("#m-tickets").textContent = counts.tickets;
  $("#m-urgent").textContent = counts.urgent;
  $("#m-refund").textContent = money(counts.refund_total);
  $("#m-risk").textContent = counts.risk_review;
  $("#summary").textContent = review.model_output.summary;

  const decisions = new Map(review.model_output.decisions.map((item) => [item.ticket_id, item]));
  const replies = new Map(review.model_output.replies.map((item) => [item.ticket_id, item]));

  $("#decision-table tbody").innerHTML = facts.tickets
    .map((ticket) => {
      const decision = decisions.get(ticket.ticket_id) || {};
      return `<tr>
        <td><b>${esc(ticket.ticket_id)}</b></td><td>${esc(ticket.reason_label)}</td>
        <td>${esc(ticket.responsibility)}</td><td>${esc(ticket.refund_type)}</td>
        <td>${money(ticket.refund_amount)}</td><td>${esc(decision.queue || "—")}</td>
        <td><span class="tag ${decision.priority === "P0" ? "p0" : ""}">${esc(decision.priority || "—")}</span></td>
        <td>${ticket.sla_hours}h</td></tr>`;
    })
    .join("");

  $("#basis").innerHTML = facts.tickets
    .map((ticket) => {
      const decision = decisions.get(ticket.ticket_id) || {};
      return `<div class="action"><div class="head"><b>${esc(ticket.ticket_id)}</b>
        <span class="tag">${esc(decision.queue || "—")}</span></div>
        <p>${esc(decision.basis || ticket.responsibility_basis)}</p></div>`;
    })
    .join("");

  const risky = facts.tickets.filter(
    (ticket) => ticket.risk_flags.length || ticket.refund_type === "待补证",
  );
  $("#risks").innerHTML = risky.length
    ? risky
        .map((ticket) => {
          const reasons = ticket.risk_flags.length ? ticket.risk_flags : ["缺少凭证，需补证"];
          return `<div class="action"><div class="head"><b>${esc(ticket.ticket_id)}</b>
            <span class="tag high">${esc(ticket.refund_type)}</span></div>
            <p>${esc(reasons.join("；"))}</p></div>`;
        })
        .join("")
    : '<p class="muted">本批没有风险或待补证工单。</p>';

  $("#replies").innerHTML = facts.tickets
    .map((ticket) => {
      const reply = replies.get(ticket.ticket_id) || {};
      return `<div class="action"><div class="head"><b>${esc(ticket.ticket_id)}</b>
        <span class="tag">${esc(reply.tone || "—")}</span></div>
        <p>${esc(reply.text || "模型未给出回复")}</p></div>`;
    })
    .join("");

  const trace = review.plan || [];
  $("#trace").innerHTML = `<ol class="trace">${trace
    .map((step) =>
      step.action === "tool"
        ? `<li>第 ${step.step} 步：查 <b>${esc(step.tool)}</b>（${step.ok ? "成功" : "失败"}）— ${esc(step.reason)}</li>`
        : `<li>第 ${step.step} 步：<b>final</b> — ${esc(step.reason)}</li>`,
    )
    .join("")}</ol>`;

  const rows = [
    ["输入", review.input_sha256],
    ["硬事实", review.hard_facts_sha256],
    ["原模型稿", review.original_output_sha256 || review.model_output_sha256],
    ["编辑终稿", review.edited_output_sha256 || review.model_output_sha256],
    ["最终", review.final_sha256],
    ["编辑", `${(review.edit_log || []).length} 处回复变更`],
    ["门禁", `${review.gate.checks.length} 项 · ${review.gate.passed ? "全过" : "未过"}`],
  ];
  $("#digests").innerHTML = rows
    .map(([label, value]) => `<dt>${esc(label)}</dt><dd>${esc(value)}</dd>`)
    .join("");
}

async function load() {
  clearError();
  const response = await fetch(`/reviews/${encodeURIComponent(window.REVIEW_ID)}`);
  const body = await response.json();
  if (!response.ok) {
    showError(body.detail || "分办单读取失败");
    $("#detail-title").textContent = "分办单不存在";
    return;
  }
  render(body);
}

async function confirm() {
  clearError();
  const button = $("#confirm-review");
  button.disabled = true;
  try {
    const response = await fetch(`/reviews/${encodeURIComponent(window.REVIEW_ID)}/confirm`, {
      method: "POST",
    });
    const body = await response.json();
    if (!response.ok) throw new Error(body.detail || `确认失败：${response.status}`);
    await load();
  } catch (error) {
    showError(error.message);
  } finally {
    button.disabled = false;
  }
}

async function exportCard() {
  clearError();
  try {
    const response = await fetch(`/reviews/${encodeURIComponent(window.REVIEW_ID)}/card`);
    if (!response.ok) throw new Error(`导出失败：${response.status}`);
    const text = await response.text();
    const blob = new Blob([text], { type: "text/markdown;charset=utf-8" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `${window.REVIEW_ID}.md`;
    link.click();
    URL.revokeObjectURL(link.href);
  } catch (error) {
    showError(error.message);
  }
}

$("#confirm-review").addEventListener("click", confirm);
$("#export-card").addEventListener("click", exportCard);
load();

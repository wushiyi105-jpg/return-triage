const $ = (selector) => document.querySelector(selector);

function showError(message) {
  const box = $("#error");
  box.textContent = message;
  box.classList.remove("hidden");
}

function clearError() {
  $("#error").classList.add("hidden");
  $("#error").textContent = "";
}

async function loadSample() {
  clearError();
  const response = await fetch("/sample");
  if (!response.ok) throw new Error(`样例读取失败：${response.status}`);
  const sample = await response.json();
  $("#case-json").value = JSON.stringify(sample, null, 2);
}

async function loadHistory() {
  const list = $("#review-list");
  const response = await fetch("/reviews");
  if (!response.ok) {
    list.textContent = "历史分办单读取失败";
    return;
  }
  const items = await response.json();
  if (!items.length) {
    list.textContent = "暂无复核记录。";
    return;
  }
  list.innerHTML = items
    .map(
      (item) => `<div class="list-row">
        <div><a href="/detail/${item.review_id}">${item.review_id}</a>
        <small>${item.status} · ${item.tickets} 张 · P0 ${item.urgent}</small></div>
        <small>¥${Number(item.refund_total).toFixed(2)}</small>
      </div>`,
    )
    .join("");
}

async function runAgent() {
  clearError();
  const button = $("#run-agent");
  const badge = $("#result-badge");
  let payload;
  try {
    payload = JSON.parse($("#case-json").value);
  } catch (error) {
    showError("输入不是合法 JSON。");
    return;
  }
  button.disabled = true;
  badge.textContent = "生成中";
  badge.className = "pill muted";
  $("#review-result").className = "result empty";
  $("#review-result").textContent = "模型正在查证据并生成分办单…";
  $("#plan-summary").innerHTML = "";
  try {
    const response = await fetch("/agent/reviews", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const body = await response.json();
    if (!response.ok) {
      const detail = body.detail;
      showError(typeof detail === "string" ? detail : JSON.stringify(detail));
      badge.textContent = "失败";
      badge.className = "pill";
      return;
    }
    badge.textContent = "已生成";
    badge.className = "pill";
    const result = $("#review-result");
    result.className = "result";
    result.innerHTML = `<h3>${body.review_id}</h3>
      <p>状态 ${body.status} · 规划 ${body.plan_summary.step_count} 步 · 工具 ${body.plan_summary.tool_calls} 次</p>
      <div class="inline">
        <a class="button primary small" href="/detail/${body.review_id}">打开分办单</a>
        <a class="button ghost small" href="/reviews/${body.review_id}/card">下载 Markdown</a>
      </div>`;
    $("#plan-summary").innerHTML = `<h3>规划轨迹</h3><ol class="trace">${body.plan
      .map((step) =>
        step.action === "tool"
          ? `<li>第 ${step.step} 步：<b>${step.tool}</b>（${step.ok ? "成功" : "失败"}）— ${step.reason}</li>`
          : `<li>第 ${step.step} 步：<b>final</b> — ${step.reason}</li>`,
      )
      .join("")}</ol>`;
    await loadHistory();
  } catch (error) {
    showError(`请求失败：${error.message}`);
    badge.textContent = "失败";
  } finally {
    button.disabled = false;
  }
}

$("#load-sample").addEventListener("click", () => loadSample().catch((error) => showError(error.message)));
$("#run-agent").addEventListener("click", () => runAgent());
loadHistory();

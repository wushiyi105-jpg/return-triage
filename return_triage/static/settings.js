const $ = (selector) => document.querySelector(selector);

function showError(message) {
  const box = $("#settings-error");
  box.textContent = message;
  box.classList.remove("hidden");
}

function clearError() {
  $("#settings-error").classList.add("hidden");
  $("#settings-error").textContent = "";
}

function render(view) {
  const labels = {
    environment: "环境变量（逐字段优先）",
    database: "SQLite 保存值",
    mixed: "环境变量 + SQLite 混合",
    unset: "未配置",
  };
  const source = labels[view.source] || view.source;
  $("#settings-source").textContent = source;
  $("#v-source").textContent = source;
  $("#v-base").textContent = view.base_url || "未配置";
  $("#v-model").textContent = view.model || "未配置";
  $("#v-key").textContent = view.key_masked || "未配置";
  $("#v-updated").textContent = view.updated_at || "—";
  $("#settings-updated").textContent = view.updated_at || "";
  $("#base-url").value = view.base_url || "";
  $("#model-name").value = view.model || "";
  $("#api-key").value = "";
  $("#api-key").placeholder = view.has_key ? `已生效 ${view.key_masked}` : "只显示密钥末四位";
}

async function load() {
  const response = await fetch("/api/settings");
  render(await response.json());
}

async function save() {
  clearError();
  const base_url = $("#base-url").value.trim();
  const model = $("#model-name").value.trim();
  const api_key = $("#api-key").value.trim();
  if (!base_url || !model) {
    showError("地址与模型名都不能为空。");
    return;
  }
  const response = await fetch("/api/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ base_url, model, api_key: api_key || null }),
  });
  const body = await response.json();
  if (!response.ok) {
    showError(typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail));
    return;
  }
  render(body);
  $("#settings-status").textContent = "设置已保存；密钥不会明文回显。";
}

async function probe() {
  clearError();
  $("#settings-status").textContent = "探测中…";
  const response = await fetch("/api/settings/probe", { method: "POST" });
  const body = await response.json();
  if (!response.ok) {
    showError(typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail));
    $("#settings-status").textContent = "";
    return;
  }
  $("#settings-status").textContent = `探测成功：${body.model}`;
}

async function clearKey() {
  clearError();
  const response = await fetch("/api/settings/clear-key", { method: "POST" });
  render(await response.json());
  $("#settings-status").textContent = "密钥已清除。";
}

$("#save-settings").addEventListener("click", () => save().catch((error) => showError(error.message)));
$("#probe-settings").addEventListener("click", () => probe().catch((error) => showError(error.message)));
$("#clear-key").addEventListener("click", () => clearKey().catch((error) => showError(error.message)));
load();

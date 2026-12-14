"""Runtime model client for return-triage.

The model picks a queue inside the allowed set and writes the customer reply.
Missing configuration, timeouts, non-2xx responses and malformed output must
fail loudly; a triage sheet is never produced from a fake answer.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

SUMMARY_MIN, SUMMARY_MAX = 80, 500

SYSTEM_PROMPT = """你是电商客服侧的退货分诊助手。程序已按原因码、退货窗口、凭证与历史退货算出：
责任归属、退款类型与金额、运费承担、可进入的处理队列、可选优先级与 SLA。
你只做程序做不到的三件事：
1. 在允许的队列与优先级里选定一个，并说明为什么这样分流；
2. 为每张工单写一条待人工确认的客服回复；
3. 给出整体处理顺序上的判断（谁先处理、风险在哪）。

硬性规则：
- 只能从该工单的 allowed_queues 里选 queue，从 allowed_priorities 里选 priority；
- responsibility 与 refund_type 必须与程序一致，refund_amount 必须等于程序算出的金额；
- 只能使用输入中出现的数字，不得自己编造金额、天数、比例、时效；
- 回复不得承诺程序没有批准的内容（例如待补证却承诺全额退款），不得提现、私下转账、删评价；
- 不得威胁、骚扰顾客，不得泄露其他顾客信息，不得使用「百分百」「绝对」等绝对化承诺。

只输出一个 JSON 对象，不要 Markdown 代码块，键固定为：
{
  "summary": "80-500 字综述：本批工单结构、最急的几类、风险点",
  "decisions": [
    {"ticket_id": "工单编号", "queue": "允许队列之一", "priority": "P0|P1|P2",
     "responsibility": "商家|买家|物流|待定", "refund_type": "程序给出的类型",
     "refund_amount": 0, "basis": "40-260 字分流依据，引用该工单的事实"}
  ],
  "replies": [
    {"ticket_id": "工单编号", "tone": "安抚|说明|挽留|拒绝|致歉",
     "text": "40-300 字待确认回复，需与分流结论一致"}
  ]
}
decisions 与 replies 都必须恰好覆盖全部工单，不多不少。"""


PLANNER_SYSTEM = """你是电商客服侧的退货分诊规划器。
必须遵循 tool-or-final 协议，每次只输出一个 JSON 对象。
允许两种动作，键集必须精确匹配：
1. 查证据：{"action":"tool","tool":"工具名","args":{...},"reason":"为什么现在查它"}
2. 收口：{"action":"final","output":{三个正式键},"reason":"为什么证据已足够"}

规则：
- 最多 5 步；final 之前必须至少成功调用一个工具，不能凭记忆直接收口。
- 工具只读，返回硬事实与工单原文；不得要求修改、删除或新增工单。
- final 的 output 必须与直接分诊任务同一 schema，且只能基于工具实际返回的证据。
- 只输出 JSON，不要 Markdown 代码块，不要解释文本。

final output 固定三键：
{
  "summary": "80-500 字综述：本批工单结构、最急的几类、风险点",
  "decisions": [
    {"ticket_id": "工单编号", "queue": "允许队列之一", "priority": "P0|P1|P2",
     "responsibility": "商家|买家|物流|待定", "refund_type": "程序给出的类型",
     "refund_amount": 0, "basis": "40-260 字分流依据，引用该工单的事实"}
  ],
  "replies": [
    {"ticket_id": "工单编号", "tone": "安抚|说明|挽留|拒绝|致歉",
     "text": "40-300 字待确认回复，需与分流结论一致"}
  ]
}
decisions 与 replies 必须恰好覆盖全部工单。"""


class ModelError(RuntimeError):
    """Base class for explicit model failures."""


class ModelNotConfigured(ModelError):
    """Raised when base url / model name are absent."""


class ModelTimeout(ModelError):
    """Raised when the model call exceeds the configured timeout."""


class ModelHTTPError(ModelError):
    """Raised on non-2xx model responses."""


class ModelOutputError(ModelError):
    """Raised when the model answer is not the required JSON object."""


@dataclass(frozen=True)
class ModelConfig:
    base_url: str
    model: str
    api_key: str
    timeout: float


class Transport(Protocol):
    def post(self, url: str, headers: dict[str, str], payload: dict[str, Any]) -> dict[str, Any]:
        """Return the decoded JSON response body."""


def config_from_env(env: dict[str, str] | None = None) -> ModelConfig:
    source = os.environ if env is None else env
    base_url = (source.get("LLM_BASE_URL") or "").strip().rstrip("/")
    model = (source.get("LLM_MODEL") or "").strip()
    if not base_url or not model:
        raise ModelNotConfigured("LLM_BASE_URL 与 LLM_MODEL 必须配置；未配置时不会生成正式结果")
    timeout = float(source.get("LLM_TIMEOUT_SECONDS") or 30)
    return ModelConfig(
        base_url=base_url,
        model=model,
        api_key=source.get("LLM_API_KEY", ""),
        timeout=timeout,
    )


def resolve_config() -> ModelConfig:
    """Resolve the live effective configuration (env overrides saved values)."""
    from return_triage.domain.ai_settings import effective_config

    return effective_config()


class HttpTransport:
    """httpx transport; one attempt, no silent retries."""

    def __init__(self, timeout: float) -> None:
        self._timeout = timeout

    def post(self, url: str, headers: dict[str, str], payload: dict[str, Any]) -> dict[str, Any]:
        try:
            with httpx.Client(timeout=self._timeout) as client:
                response = client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise ModelTimeout(f"模型调用超时（{self._timeout}s）") from exc
        except httpx.HTTPError as exc:
            raise ModelHTTPError(f"模型调用失败：{exc}") from exc
        if response.status_code >= 400:
            raise ModelHTTPError(f"模型返回 HTTP {response.status_code}: {response.text[:200]}")
        try:
            return response.json()
        except ValueError as exc:
            raise ModelOutputError("模型响应不是 JSON") from exc


def model_facts(facts: dict[str, Any]) -> dict[str, Any]:
    return {
        "store": facts["store"],
        "policy": facts["policy"],
        "counts": facts["counts"],
        "tickets": facts["tickets"],
    }


def build_payload(case: dict[str, Any], facts: dict[str, Any]) -> dict[str, Any]:
    user_payload = {
        "case_id": case["case_id"],
        "context": case["context"],
        "facts": model_facts(facts),
    }
    return {
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": "以下为唯一事实来源，请按系统提示输出 JSON：\n"
                + json.dumps(user_payload, ensure_ascii=False, sort_keys=True),
            },
        ]
    }


def _extract_content(response: dict[str, Any]) -> str:
    try:
        content = response["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ModelOutputError("模型响应缺少 choices[0].message.content") from exc
    if not isinstance(content, str) or not content.strip():
        raise ModelOutputError("模型返回了空内容")
    return content.strip()


def _strip_fence(text: str) -> str:
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        return "\n".join(lines).strip()
    return text


def parse_output(text: str) -> dict[str, Any]:
    body = _strip_fence(text)
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        raise ModelOutputError(f"模型输出不是合法 JSON：{exc.msg}") from exc
    if not isinstance(data, dict):
        raise ModelOutputError("模型输出必须是 JSON 对象")
    expected = {"summary", "decisions", "replies"}
    missing = expected - set(data)
    extra = set(data) - expected
    if missing:
        raise ModelOutputError(f"模型输出缺少键：{sorted(missing)}")
    if extra:
        raise ModelOutputError(f"模型输出包含未知键：{sorted(extra)}")
    if not isinstance(data["summary"], str):
        raise ModelOutputError("summary 必须是字符串")
    for key in ("decisions", "replies"):
        if not isinstance(data[key], list):
            raise ModelOutputError(f"{key} 必须是数组")
    return data


def call_model(
    case: dict[str, Any],
    facts: dict[str, Any],
    config: ModelConfig | None = None,
    transport: Transport | None = None,
) -> tuple[dict[str, Any], int]:
    """Return (parsed_output, http_requests)."""
    cfg = config or resolve_config()
    client = transport or HttpTransport(cfg.timeout)
    headers = {"Content-Type": "application/json"}
    if cfg.api_key:
        headers["Authorization"] = f"Bearer {cfg.api_key}"
    body = client.post(
        f"{cfg.base_url}/chat/completions",
        headers,
        {
            "model": cfg.model,
            "temperature": 0,
            "messages": build_payload(case, facts)["messages"],
        },
    )
    return parse_output(_extract_content(body)), 1


def _json_object(text: str) -> dict[str, Any]:
    body = _strip_fence(text)
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        raise ModelOutputError(f"模型输出不是合法 JSON：{exc.msg}") from exc
    if not isinstance(data, dict):
        raise ModelOutputError("模型输出必须是 JSON 对象")
    return data


def chat_json(
    messages: list[dict[str, str]],
    config: ModelConfig | None = None,
    transport: Transport | None = None,
) -> dict[str, Any]:
    """One model decision; no hidden retries."""
    cfg = config or resolve_config()
    client = transport or HttpTransport(cfg.timeout)
    headers = {"Content-Type": "application/json"}
    if cfg.api_key:
        headers["Authorization"] = f"Bearer {cfg.api_key}"
    body = client.post(
        f"{cfg.base_url}/chat/completions",
        headers,
        {"model": cfg.model, "temperature": 0, "messages": messages},
    )
    return _json_object(_extract_content(body))


def planner_messages(
    case: dict[str, Any],
    facts: dict[str, Any],
    state: dict[str, Any],
    trace: list[dict[str, Any]],
) -> list[dict[str, str]]:
    history = [
        {
            "step": item.get("step"),
            "action": item.get("action"),
            "tool": item.get("tool"),
            "args": item.get("args"),
            "reason": item.get("reason"),
            "ok": item.get("ok"),
            "observation": item.get("observation"),
            "observation_sha256": item.get("observation_sha256"),
            "error": item.get("error"),
        }
        for item in trace
        if item.get("action") == "tool"
    ]
    payload = {
        "case_id": case["case_id"],
        "context": case["context"],
        "step": state["step"],
        "tools": state["tools"],
        "facts": model_facts(facts),
        "previous_steps": history,
    }
    return [
        {"role": "system", "content": PLANNER_SYSTEM},
        {
            "role": "user",
            "content": (
                "以下为唯一证据。请决定下一步：查一个工具，或证据足够时输出 final。\n"
                + json.dumps(payload, ensure_ascii=False, sort_keys=True)
            ),
        },
    ]


def probe_model(
    config: ModelConfig | None = None,
    transport: Transport | None = None,
) -> dict[str, Any]:
    cfg = config or resolve_config()
    data = chat_json(
        [{"role": "user", "content": "只输出一个 JSON 对象：{\"ok\": true}"}],
        config=cfg,
        transport=transport,
    )
    if data.get("ok") is not True:
        raise ModelOutputError("探测响应缺少 ok=true")
    return {"status": "ok", "model": cfg.model, "base_url": cfg.base_url}

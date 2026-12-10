"""Model client tests: configuration, transport failures and strict parsing."""
from __future__ import annotations

from typing import Any

import pytest

from return_triage.domain.facts import build_facts
from return_triage.domain.model import (
    HttpTransport,
    ModelConfig,
    ModelHTTPError,
    ModelNotConfigured,
    ModelOutputError,
    ModelTimeout,
    build_payload,
    call_model,
    config_from_env,
    parse_output,
)
from tests.fixture_model import build_output


def config(base_url: str, timeout: float = 5.0) -> ModelConfig:
    return ModelConfig(base_url=base_url, model="synthetic-model", api_key="", timeout=timeout)


def test_missing_configuration_fails_loudly(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    with pytest.raises(ModelNotConfigured):
        config_from_env({})


def test_payload_carries_facts_not_prose(sample_case: dict[str, Any]) -> None:
    facts = build_facts(sample_case)
    payload = build_payload(sample_case, facts)
    user = payload["messages"][1]["content"]
    assert "T-010" in user
    assert "allowed_queues" in user
    assert sample_case["case_id"] in user


def test_successful_call_uses_one_request(
    sample_case: dict[str, Any], model_server: Any
) -> None:
    facts = build_facts(sample_case)
    model_server.answer(build_output(facts))
    output, requests = call_model(sample_case, facts, config=config(model_server.base_url))
    assert requests == 1
    assert model_server.requests == 1
    assert len(output["decisions"]) == 10
    assert model_server.last_body["model"] == "synthetic-model"


def test_timeout_is_explicit(sample_case: dict[str, Any], model_server: Any) -> None:
    facts = build_facts(sample_case)
    model_server.answer(build_output(facts))
    model_server.delay = 1.5
    with pytest.raises(ModelTimeout):
        call_model(
            sample_case,
            facts,
            config=config(model_server.base_url, timeout=0.3),
            transport=HttpTransport(0.3),
        )


def test_http_error_is_explicit(sample_case: dict[str, Any], model_server: Any) -> None:
    facts = build_facts(sample_case)
    model_server.fail(500)
    with pytest.raises(ModelHTTPError):
        call_model(sample_case, facts, config=config(model_server.base_url))


def test_non_json_body_is_rejected(sample_case: dict[str, Any], model_server: Any) -> None:
    facts = build_facts(sample_case)
    model_server.answer("这不是 JSON")
    with pytest.raises(ModelOutputError):
        call_model(sample_case, facts, config=config(model_server.base_url))


@pytest.mark.parametrize(
    "payload",
    [
        '["summary"]',
        '{"summary": 1, "decisions": [], "replies": []}',
        '{"summary": "x", "decisions": {}, "replies": []}',
        '{"summary": "x", "decisions": [], "replies": [], "extra": 1}',
        '{"summary": "x", "decisions": []}',
    ],
)
def test_malformed_outputs_are_rejected(payload: str) -> None:
    with pytest.raises(ModelOutputError):
        parse_output(payload)


def test_fenced_json_is_accepted() -> None:
    body = '```json\n{"summary": "x", "decisions": [], "replies": []}\n```'
    assert parse_output(body)["summary"] == "x"

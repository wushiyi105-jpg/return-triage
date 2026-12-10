# 退货分诊

客服工单分流工具. This repository is an independent task tool for the "电商/零售" domain, not a generic chat wrapper.

## Stage

Stage A: original repository skeleton. The runtime model path is not implemented yet. The CLI and Web entry points currently validate input, summarize deterministic facts, and emit a `model_pending` draft only. Stage B will add the real model call, confirmation, persistence, and export.

## Core model task

> 结合工单事实选择退货处理队列并生成待确认客服回复

Formal artifact: 退货分办单与回复草稿

The model performs semantic judgement, evidence selection, attribution, routing, or generation. Amounts, ratios, thresholds, and eligibility are computed by code first and cannot be rewritten by the model. Missing model configuration, timeouts, invalid output, and unknown references keep an explicit failure state; they never fabricate success.

## Quick start

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
python -m return_triage intake --input examples/return-triage-case.json --out draft.json
uvicorn return_triage.iface.web:app --reload
```

## Author

Xiaomi · GitHub @wushiyi105-jpg · 17612850106

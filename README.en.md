# 退货分诊 (Return Triage)

A customer-service tool that routes return tickets. Given a batch of return requests, it produces a reviewable **triage sheet with reply drafts**.

## What it solves

The program computes the hard facts: return windows by reason code (15 days for quality issues, 7 days otherwise), days since delivery and days left, responsibility (merchant / buyer / logistics / pending), refund type and amount, freight bearer, the queues a ticket may enter, the priority band, and the SLA. It also flags out-of-window tickets, missing evidence, repeat returns, high-value tickets, and logistics delays.

The runtime model then does what code cannot: it picks a queue and priority inside the allowed sets, explains the routing, and drafts a pending customer reply. The model may not rewrite responsibility, refund type or amount, and the seven gate families must pass before a sheet is produced.

## Gate families

| Gate | Blocks |
| --- | --- |
| G1 structure | summary 80-500 chars; exact key sets, enums, basis 40-260, reply 40-300 |
| G2 coverage | decisions and replies must cover every ticket exactly once |
| G3 compliance | queue and priority inside allowed sets; responsibility and refund type equal code output; amount within ¥0.01 |
| G4 numbers | every number must trace back to that ticket or the summary block; no cross-ticket borrowing |
| G5 consistency | rejections cite policy and never promise refunds; evidence requests ask for material; pending verification never promises a full refund; exchanges say exchange; partial refunds say compensation |
| G6 references | mentioned ticket ids must exist |
| G7 wording | no absolute promises, review deletion, cashback, private transfers, threats or harassment |

## Quick start

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"

python -m return_triage intake --input examples/return-triage-case.json --out draft.json

export LLM_BASE_URL=https://your-endpoint/v1
export LLM_MODEL=your-model
python -m return_triage run --input examples/return-triage-case.json --out review.json
python -m return_triage show --review RT-XXXXXXXXXXXX

uvicorn return_triage.iface.web:app --reload
```

## Failure behaviour

Missing model configuration, timeouts, non-2xx responses, non-JSON bodies and key-set violations fail loudly; the CLI exits with code 3 and the Web API returns 502. Gate failures raise a report listing every failed rule and store nothing.

## Author

小米 · GitHub @wushiyi105-jpg · 17612850106

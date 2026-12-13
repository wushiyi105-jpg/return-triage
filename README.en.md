# 退货分诊 (Return Triage)

A customer-service tool that routes return tickets. Given a batch of return requests, it produces a reviewable **triage sheet with reply drafts**.

## What it solves

The program computes the hard facts: return windows by reason code (15 days for quality issues, 7 days otherwise), days since delivery and days left, responsibility (merchant / buyer / logistics / pending), refund type and amount, freight bearer, the queues a ticket may enter, the priority band, and the SLA. It also flags out-of-window tickets, missing evidence, repeat returns, high-value tickets, and logistics delays.

The runtime model then does what code cannot: it inspects up to five read-only evidence steps (overview, ticket, queue, evidence, risk, SLA, source lookups) and only then picks a queue and priority inside the allowed sets, explains the routing, and drafts a pending customer reply. A final answer is rejected unless at least one tool succeeded first. The model may not rewrite responsibility, refund type or amount, and the seven gate families must pass before a sheet is produced. Confirmation replays every tool observation and its SHA-256 before re-running the gates.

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
python -m return_triage agent --input examples/return-triage-case.json --out agent-review.json
python -m return_triage show --review RT-XXXXXXXXXXXX
python -m return_triage settings-set --base-url https://your-endpoint/v1 --model your-model --api-key sk-...
python -m return_triage settings-probe

uvicorn return_triage.iface.web:app --reload
```

The Web UI has seven pages: landing, workbench, sheet detail, method, model assistant, BYOK settings, and reliability. The workbench inspects evidence before producing a sheet; the detail page can edit replies, confirm, and export Markdown. BYOK responses only expose the last four characters.

## Failure behaviour

Missing model configuration, timeouts, non-2xx responses, non-JSON bodies and key-set violations fail loudly; the CLI exits with code 3 and the Web API returns 502. Gate failures raise a report listing every failed rule and store nothing.

## Author

Alistair Monroe · GitHub @wuAlistair Monroe105-jpg · ValterRandy@outlook.com

"""Typer command line for return-triage."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from return_triage import __version__
from return_triage.domain import store
from return_triage.domain.engine import (
    CaseValidationError,
    GateRejected,
    apply_edits,
    build_draft,
    confirm_review,
    load_case,
    run_review,
)
from return_triage.domain.model import ModelError

app = typer.Typer(help="退货分诊：按原因码与责任规则分流工单并起草客服回复")
console = Console()


def default_db() -> Path:
    return Path(os.environ.get("RETURN_TRIAGE_DB") or "build/return-triage.sqlite3")


@app.command()
def intake(
    input_path: Annotated[Path, typer.Option("--input", "-i", exists=True, dir_okay=False)],
    out: Annotated[Path, typer.Option("--out", "-o", dir_okay=False)],
) -> None:
    """Validate a case and write a model-pending draft with triage facts."""
    try:
        case = load_case(input_path)
        draft = build_draft(case)
    except (CaseValidationError, json.JSONDecodeError, OSError) as exc:
        console.print(f"[red]输入无效：{exc}[/red]")
        raise typer.Exit(2) from exc
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(draft, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary = draft["hard_fact_summary"]
    console.print(f"[green]已写出草稿：{out}[/green]")
    console.print(
        f"工单 {summary['tickets']} 张，P0 {summary['urgent']} 张，"
        f"待补证 {summary['evidence_missing']} 张，退款合计 ¥{summary['refund_total']:.2f}"
    )
    console.print("状态：model_pending（阶段 A，尚未调用模型）")


@app.command()
def run(
    input_path: Annotated[Path, typer.Option("--input", "-i", exists=True, dir_okay=False)],
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
    out: Annotated[Path | None, typer.Option("--out", "-o", dir_okay=False)] = None,
) -> None:
    """Call the runtime model, run seven gate families and persist the triage sheet."""
    try:
        case = load_case(input_path)
        review = run_review(case)
    except CaseValidationError as exc:
        console.print(f"[red]输入无效：{exc}[/red]")
        raise typer.Exit(2) from exc
    except (ModelError, GateRejected) as exc:
        console.print(f"[red]模型失败或门禁未通过：{exc}[/red]")
        raise typer.Exit(3) from exc
    conn = store.connect(db or default_db())
    try:
        store.save_review(conn, review)
    finally:
        conn.close()
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(review, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    counts = review["hard_facts"]["counts"]
    console.print(f"[green]复核 {review['review_id']} 已生成[/green]")
    console.print(
        f"工单 {counts['tickets']} 张｜P0 {counts['urgent']} 张｜退款合计 "
        f"¥{counts['refund_total']:.2f}｜门禁 {len(review['gate']['checks'])} 项全过"
    )


def _load(db: Path, review_id: str) -> dict:
    conn = store.connect(db)
    try:
        review = store.get_review(conn, review_id)
    finally:
        conn.close()
    if review is None:
        console.print(f"[red]未找到复核：{review_id}[/red]")
        raise typer.Exit(1)
    return review


@app.command()
def show(
    review_id: Annotated[str, typer.Option("--review", "-r")],
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
) -> None:
    """Print the stored triage sheet."""
    review = _load(db or default_db(), review_id)
    console.print(review["triage_markdown"])


@app.command()
def export(
    review_id: Annotated[str, typer.Option("--review", "-r")],
    out: Annotated[Path, typer.Option("--out", "-o", dir_okay=False)],
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
) -> None:
    """Export the markdown triage sheet."""
    review = _load(db or default_db(), review_id)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(review["triage_markdown"] + "\n", encoding="utf-8")
    console.print(f"[green]已导出：{out}[/green]")


@app.command()
def revise(
    review_id: Annotated[str, typer.Option("--review", "-r")],
    replies_file: Annotated[Path, typer.Option("--replies", exists=True, dir_okay=False)],
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
) -> None:
    """Replace reply drafts (gates re-run) and store a new version."""
    target = db or default_db()
    review = _load(target, review_id)
    payload = json.loads(replies_file.read_text(encoding="utf-8"))
    if isinstance(payload, dict):
        payload = payload.get("replies")
    try:
        edited = apply_edits(review, replies=payload)
    except (GateRejected, ValueError) as exc:
        console.print(f"[red]改写未通过门禁：{exc}[/red]")
        raise typer.Exit(3) from exc
    conn = store.connect(target)
    try:
        store.save_review(conn, edited)
    finally:
        conn.close()
    console.print(f"[green]已生成新版本：{edited['review_id']}[/green]")


@app.command()
def confirm(
    review_id: Annotated[str, typer.Option("--review", "-r")],
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
) -> None:
    """Confirm a stored triage sheet after digest verification."""
    target = db or default_db()
    review = _load(target, review_id)
    try:
        confirmed = confirm_review(review)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(3) from exc
    conn = store.connect(target)
    try:
        store.save_review(conn, confirmed)
    finally:
        conn.close()
    console.print(f"[green]已确认：{confirmed['review_id']}[/green]")


@app.command()
def history(
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
    limit: Annotated[int, typer.Option("--limit")] = 20,
) -> None:
    """List stored triage sheets."""
    conn = store.connect(db or default_db())
    try:
        items = store.list_reviews(conn, limit=limit)
    finally:
        conn.close()
    table = Table("复核编号", "状态", "工单", "P0", "退款合计")
    for item in items:
        table.add_row(
            item["review_id"],
            item["status"],
            str(item["tickets"]),
            str(item["urgent"]),
            f"¥{item['refund_total']:.2f}",
        )
    console.print(table)


@app.command()
def doctor() -> None:
    """Report package, sample and model configuration availability."""
    root = Path(__file__).resolve().parents[2]
    sample = root / "examples" / "return-triage-case.json"
    console.print(f"package=return_triage version={__version__}")
    console.print(f"sample={'ok' if sample.exists() else 'missing'} path={sample}")
    configured = bool(os.environ.get("LLM_BASE_URL")) and bool(os.environ.get("LLM_MODEL"))
    console.print(f"model_config={'ok' if configured else 'missing'}")
    if not sample.exists():
        raise typer.Exit(1)


if __name__ == "__main__":
    app()

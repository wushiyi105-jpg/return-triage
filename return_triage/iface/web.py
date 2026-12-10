"""FastAPI entry point for return-triage."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.templating import Jinja2Templates

from return_triage import __version__
from return_triage.domain import store
from return_triage.domain.engine import (
    CaseValidationError,
    GateRejected,
    apply_edits,
    build_draft,
    confirm_review,
    run_review,
)
from return_triage.domain.model import ModelError

ROOT = Path(__file__).resolve().parents[2]
SAMPLE_PATH = ROOT / "examples" / "return-triage-case.json"

app = FastAPI(title="退货分诊", version=__version__)
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[1] / "templates"))


def db_path() -> Path:
    return Path(os.environ.get("RETURN_TRIAGE_DB") or "build/return-triage.sqlite3")


def _load(review_id: str) -> dict[str, Any]:
    conn = store.connect(db_path())
    try:
        review = store.get_review(conn, review_id)
    finally:
        conn.close()
    if review is None:
        raise HTTPException(status_code=404, detail="复核不存在")
    return review


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "title": "退货分诊",
            "difference": "客服工单分流工具",
            "model_task": "结合工单事实选择退货处理队列并生成待确认客服回复",
            "artifact": "退货分办单与回复草稿",
            "stage": "B · 模型在允许队列内分流并起草回复，七类门禁",
        },
    )


@app.post("/intake")
def intake(case: dict[str, Any]) -> dict[str, Any]:
    try:
        return build_draft(case)
    except CaseValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/reviews")
def create_review(case: dict[str, Any]) -> dict[str, Any]:
    try:
        review = run_review(case)
    except CaseValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (ModelError, GateRejected) as exc:
        raise HTTPException(status_code=502, detail=f"模型失败或门禁未通过：{exc}") from exc
    conn = store.connect(db_path())
    try:
        store.save_review(conn, review)
    finally:
        conn.close()
    return review


@app.get("/reviews")
def list_reviews() -> list[dict[str, Any]]:
    conn = store.connect(db_path())
    try:
        return store.list_reviews(conn)
    finally:
        conn.close()


@app.get("/reviews/{review_id}")
def get_review(review_id: str) -> dict[str, Any]:
    return _load(review_id)


@app.get("/reviews/{review_id}/card", response_class=PlainTextResponse)
def get_card(review_id: str) -> str:
    return _load(review_id)["triage_markdown"]


@app.post("/reviews/{review_id}/edits")
def edit_review(review_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    review = _load(review_id)
    try:
        edited = apply_edits(review, replies=payload.get("replies"))
    except (GateRejected, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    conn = store.connect(db_path())
    try:
        store.save_review(conn, edited)
    finally:
        conn.close()
    return edited


@app.post("/reviews/{review_id}/confirm")
def confirm(review_id: str) -> dict[str, Any]:
    review = _load(review_id)
    try:
        confirmed = confirm_review(review)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    conn = store.connect(db_path())
    try:
        store.save_review(conn, confirmed)
    finally:
        conn.close()
    return confirmed


@app.get("/sample")
def sample() -> dict[str, Any]:
    return json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", "version": __version__}

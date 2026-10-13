"""Маршруты таблицы результатов (``/results/{token}``) и сводки трассы (``/v1/traces/{id}``)."""

from __future__ import annotations

import math

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse

from api.http_common import COOKIE_NAME, results_store, templates, traces_dir, web_config
from api.traces import read_trace_summary

router = APIRouter()


@router.get("/v1/traces/{trace_id}")
def get_trace(request: Request, trace_id: str) -> Response:
    """Сводка JSONL-трассы хода по ``trace_id``; 404, если трассы нет или панель трасс выключена."""
    if not web_config(request).show_trace_panel:
        return JSONResponse(status_code=404, content={"detail": "not found"})
    summary = read_trace_summary(trace_id, traces_dir(request))
    if summary is None:
        return JSONResponse(status_code=404, content={"detail": "not found"})
    return JSONResponse(content=summary)


@router.get("/results/{token}", response_class=HTMLResponse)
def results_table(
    request: Request,
    token: str,
    page: int = Query(default=1, ge=1),
) -> Response:
    """Серверная таблица снимка результатов с простой пагинацией.

    404 для неизвестного/просроченного токена и для снимка чужого диалога
    (владелец — cookie ``conversation_id``).
    """
    store = results_store(request)
    owner = (request.cookies.get(COOKIE_NAME) or "").strip() or None
    snap = store.get(token, conversation_id=owner)
    if snap is None:
        return templates(request).TemplateResponse(
            request,
            "pages/results.html",
            {
                "request": request,
                "missing": True,
                "token": token,
                "rows": [],
                "page": 1,
                "page_count": 0,
                "total_count": 0,
                "category": None,
                "page_size": web_config(request).results_table_page_size,
            },
            status_code=404,
        )
    page_size = web_config(request).results_table_page_size
    total_rows = len(snap.rows)
    page_count = max(1, math.ceil(total_rows / page_size)) if total_rows else 1
    page_clamped = min(page, page_count)
    start = (page_clamped - 1) * page_size
    chunk = snap.rows[start : start + page_size]
    return templates(request).TemplateResponse(
        request,
        "pages/results.html",
        {
            "request": request,
            "missing": False,
            "token": token,
            "rows": chunk,
            "page": page_clamped,
            "page_count": page_count,
            "total_count": snap.count,
            "shown_total": total_rows,
            "category": snap.category,
            "page_size": page_size,
        },
    )

"""Агрегатор маршрутов веб-чата (подключается в ``api.main``).

Включает:

- ``api.routes_html`` — ``GET /``, ``POST /``, ``POST /session/reset``;
- ``api.routes_json`` — ``GET /health``, ``POST /v1/chat``, ``POST /v1/session/reset``,
  ``GET /v1/hints``;
- ``api.routes_results`` — ``GET /results/{token}``, ``GET /v1/traces/{trace_id}``.
"""

from __future__ import annotations

from fastapi import APIRouter

from api.routes_html import router as html_router
from api.routes_json import router as json_router
from api.routes_results import router as results_router

router = APIRouter()
router.include_router(json_router)
router.include_router(html_router)
router.include_router(results_router)

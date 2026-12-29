from __future__ import annotations

import hashlib
import hmac
import json
import asyncio
import logging
import os
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path

import psycopg
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parent


def connect():
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row,
                           connect_timeout=4, options="-c timezone=UTC -c statement_timeout=8000")


def require_key(name, value):
    key = os.environ.get(name, "")
    if len(key) < 32 or not secrets.compare_digest(key.encode(), value.encode()):
        raise HTTPException(403, "Valid workspace key required")


def operator(x_ops_key: str = Header("")):
    require_key("OPS_KEY", x_ops_key)


def application(title, seed, worker=None):
    @asynccontextmanager
    async def startup(app):
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(72000)")
            db.execute((ROOT / "schema.sql").read_text(encoding="utf8"))
            if os.getenv("SEED_DEMO") == "1":
                seed(db)
        async def pump():
            while True:
                try:
                    await asyncio.to_thread(worker)
                except psycopg.Error:
                    logging.warning("Worker storage unavailable")
                await asyncio.sleep(5)
        task = asyncio.create_task(pump()) if worker and os.getenv("RUN_WORKER") == "1" else None
        try:
            yield
        finally:
            if task:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    app = FastAPI(title=title, lifespan=startup, docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/web", StaticFiles(directory=ROOT / "web"), name="web")

    @app.get("/")
    def home():
        return FileResponse(ROOT / "web/index.html")

    @app.get("/health")
    def health():
        with connect() as db:
            db.execute("SELECT 1")
        return {"status": "ready"}

    @app.middleware("http")
    async def headers(request: Request, call_next):
        if request.method == "POST" and (not request.headers.get("content-length","").isdigit()
                                          or int(request.headers["content-length"]) > 16384):
            return JSONResponse({"detail":"Request too large or missing length"}, 413)
        result = await call_next(request)
        result.headers.update({"Cache-Control":"no-store","X-Content-Type-Options":"nosniff",
            "Referrer-Policy":"no-referrer",
            "Content-Security-Policy":"default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"})
        return result

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail":"Check the required fields and formats"}, 422)

    @app.exception_handler(psycopg.Error)
    async def database_error(request, exc):
        return JSONResponse({"detail":"Storage unavailable. Retry with the same event ID."}, 503)
    return app


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    event_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{8,80}$")


def transact(event, operation, scope="intake"):
    encoded = json.dumps(event.model_dump(mode="json"), sort_keys=True).encode()
    signature = hmac.new(os.environ["OPS_KEY"].encode(), encoded, hashlib.sha256).hexdigest()
    key = hashlib.sha256(event.event_id.encode()).hexdigest()
    for attempt in range(3):
        try:
            with connect() as db:
                db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,1))", (key,))
                saved = db.execute("SELECT * FROM events WHERE key=%s", (key,)).fetchone()
                if saved:
                    if saved["signature"] != signature:
                        raise HTTPException(409, "Event ID reused with changed content")
                    return JSONResponse(saved["body"], saved["code"], headers={"X-Replay":"true"})
                code, body = operation(db, event)
                db.execute("INSERT INTO events VALUES (%s,%s,%s,%s)", (key, signature, code, Jsonb(body)))
                db.execute("INSERT INTO audit(kind,object_id,result) VALUES (%s,%s,%s)",
                           (scope, body.get("id"), code))
                return JSONResponse(body, code)
        except (psycopg.errors.SerializationFailure, psycopg.errors.DeadlockDetected,
                psycopg.OperationalError):
            if attempt == 2:
                raise
            time.sleep(0.04 * 2**attempt)

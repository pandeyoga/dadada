"""Kerangka estate: public_api, /api/estate/ready, job, hook server.py yang terjaga try."""

import ast
import json
from pathlib import Path

from estate import api as estate_api
from estate import jobs, public_api
from estate.api import errors as errors_api
from fastapi import FastAPI
from platform_data import errors, indexes, readiness, registry

BACKEND = Path(__file__).resolve().parent.parent


async def test_ready_route_and_health(client):
    r = await client.get("/api/estate/ready")
    assert r.status_code == 200 and r.json()["ready"] is True and "problems" in r.json()
    assert (await client.get("/api/health")).status_code == 200


async def test_ready_route_503_hides_names(client, monkeypatch):
    async def red(**_):
        return readiness.Readiness(False, True, [indexes.Problem("index_missing", "estates", "x")], [])

    monkeypatch.setattr(readiness, "check", red)
    r = await client.get("/api/estate/ready")
    assert r.status_code == 503 and r.json()["problems"] == [{"code": "index_missing"}]
    assert "estates" not in r.text


async def test_estate_jobs_registered(app):
    import engine

    assert all(engine._scheduler.get_job(j) is not None for j in jobs.JOB_IDS)


def test_problem_response_shape():
    r = errors_api.problem_response(errors.EstateDisabled())
    body = json.loads(r.body)
    assert r.status_code == 503 and r.media_type == "application/problem+json"
    assert body == {
        "type": "urn:estora:problem:estate_disabled",
        "title": errors.EstateDisabled.message,
        "status": 503,
        "code": "estate_disabled",
        "detail": errors.EstateDisabled.message,
    }


async def test_public_api_never_raises(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("rusak")

    monkeypatch.setattr(registry, "load_all", boom)
    monkeypatch.setattr(indexes, "install_all", boom)
    await public_api.startup()
    assert public_api.owned_collections() == frozenset()
    assert await public_api.is_referenced("project", "p1") is True
    assert await public_api.referenced_ids("project", "o") is None
    assert (await public_api.ready())["ready"] is False


async def test_ready_fallback_shape(monkeypatch):
    async def boom(**_):
        raise RuntimeError("rusak")

    monkeypatch.setattr(readiness, "check", boom)
    assert await public_api.ready() == {
        "ready": False,
        "problems": [{"code": "check_failed"}],
        "warnings": [],
    }


def test_register_survives_bad_router(monkeypatch):
    monkeypatch.setattr(estate_api, "ROUTERS", [object()])
    public_api.register(FastAPI())


def test_server_hooks_are_guarded():
    tree = ast.parse((BACKEND / "server.py").read_text())
    guarded = [n for n in ast.walk(tree) if isinstance(n, ast.Try) and "estate_public_api" in ast.unparse(n)]
    names = {
        c
        for t in guarded
        for c in ("register(app)", "startup()", "register_jobs(")
        if c in ast.unparse(t.body)
    }
    assert names == {"register(app)", "startup()", "register_jobs("}
    assert all(
        any(isinstance(h.type, ast.Name) and h.type.id == "Exception" for h in t.handlers) for t in guarded
    )


async def test_jobs_noop_when_disabled(app):
    await jobs.outbox_dispatch_job()
    await jobs.outbox_alerts_job()

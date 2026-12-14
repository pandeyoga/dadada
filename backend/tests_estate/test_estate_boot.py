"""Kerangka estate: public_api, /api/estate/ready, job, hook server.py yang terjaga try."""

import ast
import json
import logging
import secrets
from pathlib import Path

from estate import api as estate_api
from estate import jobs, public_api
from estate.api import errors as errors_api
from fastapi import FastAPI
from platform_data import errors, flags, indexes, invariants, outbox, readiness, registry, tx
from platform_data.schema import ActorRef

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
    from datetime import timedelta

    import engine

    assert jobs.JOB_IDS == (
        "estate_outbox_dispatch",
        "estate_outbox_alerts",
        "estate_invariants_nightly",
        "estate_handover_reconcile",
        "estate_member_validity_sweep",
    )
    assert all(engine._scheduler.get_job(j) is not None for j in jobs.JOB_IDS)
    assert engine._scheduler.get_job("estate_handover_reconcile").trigger.interval == timedelta(minutes=15)
    assert engine._scheduler.get_job("estate_member_validity_sweep").trigger.interval == timedelta(minutes=15)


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
    assert await public_api.is_referenced("project", "p1", org_id="o") is True
    assert await public_api.referenced_ids("project", "o") is None
    assert (await public_api.ready())["ready"] is False

    async def aboom(*a, **k):
        raise RuntimeError("rusak")

    async def yes(org):
        return True

    ev = {"id": "h", "org_id": "o", "unit_id": "u"}
    monkeypatch.setattr(tx, "available", lambda: True)
    monkeypatch.setattr(flags, "is_enabled", aboom)
    assert await public_api.record_handover_event(ev, "issued") is None
    monkeypatch.setattr(flags, "is_enabled", yes)
    monkeypatch.setattr(outbox, "publish_standalone", aboom)
    assert await public_api.record_handover_event(ev, "issued") is None


async def test_is_referenced_scoped_to_org(world):
    """Rujukan dibaca per org: id proyek org A tidak dianggap dirujuk di org B."""
    pid = world.a.project_id
    assert await public_api.is_referenced("project", pid, org_id=world.a.org_id) is True
    assert await public_api.is_referenced("project", pid, org_id=world.b.org_id) is False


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


async def _enable(org: str) -> None:
    actor = ActorRef(type="staff", id="u-job")
    await tx.run_in_transaction(lambda s: flags.enable(org, actor, session=s))


def _record(monkeypatch):
    calls: dict[str, list] = {"dispatch": [], "run": []}

    async def dispatch_once(**kw):
        calls["dispatch"].append(kw)
        return 0

    async def run(org_id, codes=None):
        calls["run"].append((org_id, codes))
        return {}

    monkeypatch.setattr(outbox, "dispatch_once", dispatch_once)
    monkeypatch.setattr(invariants, "run", run)
    return calls


async def test_jobs_skip_when_tx_unavailable(app, monkeypatch):
    org = f"org-job-{secrets.token_hex(4)}"
    await _enable(org)
    calls = _record(monkeypatch)
    monkeypatch.setattr(tx, "available", lambda: False)
    await jobs.outbox_dispatch_job()
    await jobs.outbox_alerts_job()
    await jobs.invariants_nightly_job()
    assert calls == {"dispatch": [], "run": []}


async def test_jobs_skip_when_no_org_enabled(app, monkeypatch):
    async def none():
        return []

    calls = _record(monkeypatch)
    monkeypatch.setattr(flags, "enabled_orgs", none)
    await jobs.outbox_dispatch_job()
    await jobs.outbox_alerts_job()
    await jobs.invariants_nightly_job()
    assert calls == {"dispatch": [], "run": []}


async def test_jobs_use_enabled_orgs(app, monkeypatch):
    org = f"org-job-{secrets.token_hex(4)}"
    await _enable(org)
    calls = _record(monkeypatch)

    async def stats(org_id=None):
        return {"oldest_pending_age_seconds": None}

    monkeypatch.setattr(outbox, "stats", stats)
    await jobs.outbox_dispatch_job()
    assert len(calls["dispatch"]) == 1 and org in calls["dispatch"][0]["org_ids"]
    await jobs.outbox_alerts_job()
    assert (org, ["PD-01"]) in calls["run"]
    await jobs.invariants_nightly_job()
    assert (org, None) in calls["run"]


async def test_alert_lag_threshold(app, monkeypatch, caplog):
    org = f"org-job-{secrets.token_hex(4)}"
    await _enable(org)
    _record(monkeypatch)
    for age, expect in ((61.0, True), (59.0, False), (-5.0, False)):

        async def stats(org_id=None, age=age):
            return {"oldest_pending_age_seconds": age}

        monkeypatch.setattr(outbox, "stats", stats)
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="estate.jobs"):
            await jobs.outbox_alerts_job()
        mine = [r for r in caplog.records if r.name == "estate.jobs" and org in r.getMessage()]
        assert bool(mine) is expect, age


class _Boom(errors.PDError):
    status, code, message = 500, "boom", "Terjadi kesalahan internal."


def test_5xx_hides_detail_and_is_logged(caplog):
    err = _Boom("org_id kosong")
    body = json.loads(errors_api.problem_response(err).body)
    assert body["detail"] == _Boom.message and "kosong" not in json.dumps(body)
    import asyncio

    with caplog.at_level(logging.ERROR, logger="estate.api.errors"):
        asyncio.run(errors_api._handle(None, err))
    assert any(r.exc_info and r.exc_info[1] is err for r in caplog.records)


def test_owned_collections_failure_is_logged(monkeypatch, caplog):
    def boom():
        raise RuntimeError("rusak")

    monkeypatch.setattr(registry, "load_all", boom)
    with caplog.at_level(logging.ERROR, logger="estate.public_api"):
        assert public_api.owned_collections() == frozenset()
    assert any("owned_collections" in r.getMessage() for r in caplog.records)


def test_problem_response_carries_extra_and_headers():
    body = json.loads(errors_api.problem_response(errors.InvalidRequest("x", missing=["book"])).body)
    assert body["missing"] == ["book"] and body["code"] == "invalid_request"
    resp = errors_api.problem_response(errors.Unauthenticated())
    assert resp.status_code == 401 and resp.headers["www-authenticate"] == "Bearer"
    assert "missing" not in json.loads(errors_api.problem_response(errors.PDError("x", missing=[1])).body)
    forged = json.loads(errors_api.problem_response(errors.InvalidRequest("x", code="z")).body)
    assert forged["code"] == "invalid_request"


def test_problem_body_never_leaks_internal_context():
    for err in (
        errors.NotFound(context={"collection": "households"}),
        errors.StateConflict(context={"collection": "households"}),
        errors.Duplicate(context={"collection": "households"}),
    ):
        body = json.loads(errors_api.problem_response(err).body)
        assert "collection" not in body and "households" not in json.dumps(body)
        assert err.context == {"collection": "households"}


def test_handler_modules_loaded_and_failures_logged(monkeypatch, caplog):
    from estate import handler_modules

    assert handler_modules.HANDLER_MODULES == (
        "estate.identity.household_service",
        "estate.identity.auth_service",
        "estate.communication.service",
    )
    assert "identity.on_handover_issued" in outbox._HANDLERS["handover.issued"]
    # Notifikasi undangan in-app melihat login yang baru dibuat handler P2: urutan ini disengaja (R21).
    assert list(outbox._HANDLERS["member.invited"]) == [
        "identity.ensure_invitee_login",
        "communication.member_invited_inapp",
    ]
    assert list(outbox._HANDLERS["step_up.staff_code_used"]) == ["communication.step_up_notice"]
    assert "identity.on_handover_cancelled" in outbox._HANDLERS["handover.cancelled"]
    assert "identity.relink_pending" in outbox._HANDLERS["scope.created"]
    monkeypatch.setattr(handler_modules, "HANDLER_MODULES", ("estate.modul_handler_tidak_ada",))
    with caplog.at_level(logging.ERROR, logger="estate.public_api"):
        public_api._load_estate_handlers()
    assert any(r.exc_info for r in caplog.records if r.name == "estate.public_api")


async def test_reconcile_job_uses_enabled_orgs_and_swallows(app, monkeypatch):
    org = f"org-job-{secrets.token_hex(4)}"
    await _enable(org)
    seen: list[str] = []

    async def once(org_id):
        seen.append(org_id)
        raise RuntimeError("rekonsiliasi rusak")

    monkeypatch.setattr(jobs, "reconcile_handovers_once", once)
    await jobs.handover_reconcile_job()  # tidak melempar
    assert org in seen
    monkeypatch.setattr(tx, "available", lambda: False)
    seen.clear()
    await jobs.handover_reconcile_job()
    assert seen == []

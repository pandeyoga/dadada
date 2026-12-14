"""Handler outbox BAST -> orang, kepemilikan, rumah tangga; tautan tertunda (DD-23, R12, R13, R20).

Setiap handler berjalan di transaksi dispatcher (`session`) dan idempoten: event yang sama, event
ulang lewat rekonsiliasi atau relink, dan pemanggilan ganda hanya berefek sekali. Indeks unik
bisnis menjadi penjaga terakhir. Status hanya lewat `platform_data.transitions` (G4).
"""

from __future__ import annotations

import logging
import re
from dataclasses import replace
from datetime import UTC, date, datetime
from typing import Any

from platform_data import bizdate, flags, outbox, repo, transitions
from platform_data.schema import ActorRef

from estate.adapters import customers, handover, units
from estate.identity import member_service, queries, roles
from estate.identity.household_models import (
    HOUSEHOLDS,
    MEMBERS,
    OWNERSHIPS,
    PENDING_LINKS,
    PERSONS,
    BillTo,
    Household,
    Onboarding,
    OwnershipParty,
    PendingLink,
    Person,
    UnitOwnership,
)

log = logging.getLogger("estate.identity.household_service")

ACTOR = ActorRef(type="system", id="handover")
OPEN_HOUSEHOLD = ("pending_activation", "active", "suspended")
OPEN_OWNERSHIP = ("active", "disputed")
LIVE, BACKFILL = "bast_live", "bast_backfill"
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


# --- murni -----------------------------------------------------------------------------------


def ipl_start_period(handed_over_on: str, go_live_period: str | None) -> str:
    """DD-28: bulan setelah tanggal BAST lokal, tetapi tidak sebelum `go_live_period` kawasan."""
    return max(bizdate.next_period(bizdate.period_of(handed_over_on)), go_live_period or "")


def _instant(raw: Any) -> datetime | None:
    """ISO legacy -> datetime aware UTC. Naif dianggap UTC; kosong atau rusak -> `None`."""
    if isinstance(raw, datetime):
        at = raw
    elif isinstance(raw, str) and raw:
        try:
            at = datetime.fromisoformat(raw)
        except ValueError:
            return None
    else:
        return None
    if at.tzinfo is None or at.utcoffset() is None:
        at = at.replace(tzinfo=UTC)
    return at.astimezone(UTC)


def _is_day(raw: Any) -> bool:
    if not isinstance(raw, str) or not _DAY.fullmatch(raw):
        return False
    try:
        date.fromisoformat(raw)
    except ValueError:
        return False
    return True


def _local_day(raw: Any, est: dict) -> str:
    """Tanggal lokal kawasan dari instan legacy; tanpa instan sah -> hari ini di zona kawasan."""
    at = _instant(raw)
    if at is None:
        return bizdate.estate_today(est)
    return bizdate.local_date(at, est.get("timezone") or bizdate.DEFAULT_TZ)


def _handover_day(h: handover.HandoverRef, est: dict) -> str:
    raw = (h.handed_over_at or "")[:10]
    return raw if _is_day(raw) else _local_day(h.issued_at, est)


def onboarding_source(issued_at: Any, scope_valid_from: Any, enabled_at: Any) -> str:
    """R12: `bast_live` hanya bila instan terbit BAST >= `valid_from` cakupan dan >= `enabled_at`."""
    issued, start, enabled = _instant(issued_at), _instant(scope_valid_from), _instant(enabled_at)
    if issued is None or start is None or enabled is None:
        return BACKFILL
    return LIVE if issued >= start and issued >= enabled else BACKFILL


# --- baca bantu ------------------------------------------------------------------------------


def _at(ctx: repo.Ctx, estate_id: str) -> repo.Ctx:
    return replace(ctx, estate_id=estate_id)


async def _first(spec: Any, ctx: repo.Ctx, flt: dict, session: Any) -> dict | None:
    rows = await repo.scoped(spec, ctx).find(flt, limit=1, session=session)
    return rows[0] if rows else None


# --- tautan tertunda (R18: tanpa scope kawasan) ----------------------------------------------


async def _hold(
    ctx: repo.Ctx,
    h: handover.HandoverRef,
    unit: units.UnitRef,
    project_id: str,
    reason: str,
    detail: str | None,
    session: Any,
) -> None:
    """Upsert tautan `open` untuk BAST ini. Evaluasi ulang memperbarui alasan dan menaikkan
    `version`, sehingga cakupan berikutnya memakai kunci relink baru (R20). Tautan `resolved` diam."""
    links = repo.scoped(PENDING_LINKS, ctx)
    link = await _first(PENDING_LINKS, ctx, {"handover_id": h.id}, session)
    if link is None:
        model = PendingLink(
            handover_id=h.id,
            unit_id=unit.id,
            project_id=project_id,
            cluster_id=unit.cluster_id,
            reason=reason,
            detail=detail,
            status="open",
        )
        await links.insert(model, session=session)
    elif link["status"] == "open":
        await links.patch(
            link["id"],
            {"reason": reason, "detail": detail},
            expected_version=link["version"],
            session=session,
        )


async def _resolve(ctx: repo.Ctx, handover_id: str, detail: str | None, session: Any) -> None:
    link = await _first(PENDING_LINKS, ctx, {"handover_id": handover_id, "status": "open"}, session)
    if link is None:
        return
    await transitions.transition(
        repo.scoped(PENDING_LINKS, ctx),
        link["id"],
        field="status",
        from_states=["open"],
        to_state="resolved",
        expected_version=link["version"],
        set_fields={"detail": detail} if detail else None,
        session=session,
    )


async def _relink(ctx: repo.Ctx, flt: dict, session: Any, *, skip: str | None = None) -> None:
    """R20: terbitkan ulang `handover.issued` untuk tautan `open` yang cocok `flt`.

    Kunci `handover:{hid}:issued:relink:{version}`. Tautan disentuh dulu (versi naik) di transaksi
    ini, jadi evaluasi ulang yang berjalan bersamaan pada tautan yang sama bertabrakan (CAS) dan
    diulang, bukan menelan relink berikutnya lewat kunci dedup yang sama."""
    links = repo.scoped(PENDING_LINKS, ctx)
    after = ""
    while True:
        rows = await links.find(
            {**flt, "status": "open", "handover_id": {"$gt": after}},
            sort=[("handover_id", 1)],
            session=session,
        )
        for link in rows:
            hid = link["handover_id"]
            if hid == skip:
                continue
            touched = await links.patch(
                link["id"],
                {"reason": link["reason"], "detail": link.get("detail")},
                expected_version=link["version"],
                session=session,
            )
            await outbox.publish(
                session,
                org_id=ctx.org_id,
                topic="handover.issued",
                aggregate={"type": "unit_handover", "id": hid},
                payload={"handover_id": hid, "unit_id": link["unit_id"], "source": "relink"},
                dedup_key=f"handover:{hid}:issued:relink:{touched['version']}",
            )
        if len(rows) < repo.MAX_LIMIT:
            return
        after = rows[-1]["handover_id"]


# --- orang -----------------------------------------------------------------------------------


async def _person_for(ctx: repo.Ctx, party: customers.Party, session: Any) -> tuple[dict | None, str]:
    """Orang pembeli (kunci: nomor HP). `(None, alasan)` bila bertabrakan dengan data lain."""
    persons = repo.scoped(PERSONS, ctx)
    by_phone = await _first(PERSONS, ctx, {"phone_e164": party.phone_e164}, session)
    by_cust = None
    if party.customer_id:
        by_cust = await _first(PERSONS, ctx, {"customer_id": party.customer_id}, session)
    if by_phone is not None:
        if by_phone.get("is_minor"):
            return None, "nomor HP pembeli tercatat milik anak di bawah umur"
        cid = by_phone.get("customer_id")
        if cid is not None and party.customer_id is not None and cid != party.customer_id:
            return None, "nomor HP pembeli sudah milik pelanggan lain"
        if cid is None and party.customer_id is not None:
            if by_cust is not None and by_cust["id"] != by_phone["id"]:
                return None, "pelanggan sudah terhubung ke orang dengan nomor HP lain"
            by_phone = await persons.patch(
                by_phone["id"],
                {"customer_id": party.customer_id},
                expected_version=by_phone["version"],
                session=session,
            )
        return by_phone, ""
    if by_cust is not None:
        return None, "pelanggan sudah terhubung ke orang dengan nomor HP lain"
    name = (party.name or "").strip()[:120] or "Pemilik"
    model = Person(full_name=name, phone_e164=party.phone_e164, customer_id=party.customer_id)
    return await persons.insert(model, session=session), ""


# --- R13: BAST terbit ulang di unit yang rumah tangganya `suspended` ---------------------------


async def _same_owner_active(ectx: repo.Ctx, household: dict, person_id: str, session: Any) -> bool:
    """Pemilik sama (pihak pemilik kepemilikan lama) dan ia masih anggota `owner` yang `active`."""
    old = await repo.scoped(OWNERSHIPS, ectx).get(household["ownership_id"], session=session)
    if old is not None:
        owners = {p["person_id"] for p in old["parties"] if p["role"] in roles.OWNER_ROLES}
    else:
        owners = {household["bill_to"]["person_id"]}
    if person_id not in owners:
        return False
    flt = {"household_id": household["id"], "person_id": person_id, "role": "owner", "status": "active"}
    return await repo.scoped(MEMBERS, ectx).count(flt, session=session) > 0


async def _end_household(ectx: repo.Ctx, household: dict, event_id: str, est: dict, session: Any) -> None:
    old = await repo.scoped(OWNERSHIPS, ectx).get(household["ownership_id"], session=session)
    ended_on = (old or {}).get("valid_to") or bizdate.estate_today(est)
    await transitions.transition(
        repo.scoped(HOUSEHOLDS, ectx),
        household["id"],
        field="status",
        from_states=["suspended"],
        to_state="ended",
        expected_version=household["version"],
        reason="handover_reissued",
        set_fields={"ended_on": ended_on, "status_reason": "handover_reissued", "status_event_id": event_id},
        session=session,
    )
    await member_service.revoke_open_members(ectx, household, reason="household_ended", session=session)


# --- handler ---------------------------------------------------------------------------------


@outbox.handler("handover.issued", "identity.on_handover_issued")
async def on_handover_issued(event: dict, session: Any) -> None:
    org = event["org_id"]
    hid = (event.get("payload") or {}).get("handover_id")
    if not hid:
        return
    h = await handover.get_handover(org, hid, session=session)
    if h is None or h.state != "issued":
        return
    unit = await units.get_unit(org, h.unit_id, session=session)
    project_id = (unit.project_id if unit else "") or h.project_id
    if unit is None or not project_id:
        log.warning("estate: BAST %s tanpa unit/proyek legacy; dilewati", hid)
        return
    ctx = repo.Ctx(org_id=org, actor=ACTOR)
    est = await queries.estate_for_project(ctx, project_id, session=session)
    if est is not None and await _first(OWNERSHIPS, _at(ctx, est["id"]), {"handover_id": hid}, session):
        return  # sudah diproses (langkah 5, diperiksa paling awal)

    scope = await queries.find_active_scope(ctx, project_id, unit.cluster_id, session=session)
    if scope is None or est is None:  # cakupan selalu milik kawasan proyeknya (`est`)
        await _hold(ctx, h, unit, project_id, "no_scope", None, session)
        return
    ectx = _at(ctx, est["id"])

    party = await customers.buyer_party(
        org,
        customer_id=h.customer_id,
        deal_id=h.deal_id,
        fallback_name=h.buyer_name,
        fallback_phone=h.buyer_phone,
        session=session,
    )
    if party.phone_e164 is None:
        await _hold(ctx, h, unit, project_id, "no_party_phone", None, session)
        return
    person, why = await _person_for(ctx, party, session)
    if person is None:
        await _hold(ctx, h, unit, project_id, "conflict", why, session)
        return

    on_unit = {"unit_id": unit.id}
    if await _first(OWNERSHIPS, ectx, {**on_unit, "status": {"$in": list(OPEN_OWNERSHIP)}}, session):
        why = "unit masih punya kepemilikan terbuka lain"
        await _hold(ctx, h, unit, project_id, "conflict", why, session)
        return
    current = await _first(HOUSEHOLDS, ectx, {**on_unit, "status": {"$in": list(OPEN_HOUSEHOLD)}}, session)
    if current is not None and current["status"] != "suspended":
        why = "unit masih punya rumah tangga terbuka lain"
        await _hold(ctx, h, unit, project_id, "conflict", why, session)
        return
    reuse = current if current and await _same_owner_active(ectx, current, person["id"], session) else None
    if current is not None and reuse is None:
        await _end_household(ectx, current, event["id"], est, session)

    day = _handover_day(h, est)
    own = await repo.scoped(OWNERSHIPS, ectx).insert(
        UnitOwnership(
            unit_id=unit.id,
            basis="bast_developer",
            handover_id=h.id,
            deal_id=h.deal_id,
            parties=[OwnershipParty(person_id=person["id"], role="owner")],
            valid_from=day,
            status="active",
        ),
        session=session,
    )
    flag = await flags.get(org)
    source = onboarding_source(h.issued_at, scope["valid_from"], flag.get("enabled_at"))
    if reuse is not None:
        household = await transitions.transition(
            repo.scoped(HOUSEHOLDS, ectx),
            reuse["id"],
            field="status",
            from_states=["suspended"],
            to_state="active",
            expected_version=reuse["version"],
            reason="handover_reissued",
            set_fields={
                "ownership_id": own["id"],
                "status_reason": "handover_reissued",
                "status_event_id": event["id"],
            },
            session=session,
        )
    else:
        household = await repo.scoped(HOUSEHOLDS, ectx).insert(
            Household(
                unit_id=unit.id,
                unit_code=unit.code or unit.id,
                ownership_id=own["id"],
                status="pending_activation",
                occupancy="unknown",
                bill_to=BillTo(type="owner", person_id=person["id"], name_snapshot=person["full_name"]),
                ipl_start_period=ipl_start_period(day, est.get("go_live_period")),
                onboarding=Onboarding(source=source),
                started_on=day,
            ),
            session=session,
        )
    if source == LIVE:
        await member_service.invite_owner(ctx, household, person["id"], invited_by=ACTOR, session=session)
    await _resolve(ctx, h.id, None, session)


@outbox.handler("handover.cancelled", "identity.on_handover_cancelled")
async def on_handover_cancelled(event: dict, session: Any) -> None:
    """N-15: kepemilikan berakhir, rumah tangga `suspended`, anggota non-pemilik dicabut; tautan
    `open` BAST lain di unit yang sama diproses ulang (T8-e)."""
    org = event["org_id"]
    hid = (event.get("payload") or {}).get("handover_id")
    if not hid:
        return
    h = await handover.get_handover(org, hid, session=session)
    if h is None or h.state != "cancelled":
        return
    ctx = repo.Ctx(org_id=org, actor=ACTOR)
    unit = await units.get_unit(org, h.unit_id, session=session)
    project_id = (unit.project_id if unit else "") or h.project_id
    est = await queries.estate_for_project(ctx, project_id, session=session) if project_id else None
    own = await _first(OWNERSHIPS, _at(ctx, est["id"]), {"handover_id": hid}, session) if est else None
    if own is None:
        await _resolve(ctx, hid, "dibatalkan", session)
        return
    ectx = _at(ctx, est["id"])
    if own["status"] == "active":
        await transitions.transition(
            repo.scoped(OWNERSHIPS, ectx),
            own["id"],
            field="status",
            from_states=["active"],
            to_state="ended",
            expected_version=own["version"],
            reason="handover_cancelled",
            set_fields={"valid_to": _local_day(h.cancelled_at, est)},
            session=session,
        )
    flt = {"ownership_id": own["id"], "status": {"$in": list(OPEN_HOUSEHOLD)}}
    household = await _first(HOUSEHOLDS, ectx, flt, session)
    if household is not None:
        if household["status"] != "suspended":
            household = await transitions.transition(
                repo.scoped(HOUSEHOLDS, ectx),
                household["id"],
                field="status",
                from_states=[household["status"]],
                to_state="suspended",
                expected_version=household["version"],
                reason="handover_cancelled",
                set_fields={"status_reason": "handover_cancelled", "status_event_id": event["id"]},
                session=session,
            )
        await member_service.revoke_open_members(
            ectx, household, reason="handover_cancelled", keep_roles=roles.OWNER_ROLES, session=session
        )
    # T8-e: BAST lain di unit ini yang tertahan kepemilikan ini (`conflict`) dievaluasi ulang.
    await _relink(ctx, {"unit_id": own["unit_id"]}, session, skip=hid)


@outbox.handler("scope.created", "identity.relink_pending")
async def on_scope_created(event: dict, session: Any) -> None:
    """R20: terbitkan ulang `handover.issued` untuk tautan `open` proyek cakupan baru."""
    org = event["org_id"]
    project_id = (event.get("payload") or {}).get("project_id")
    if not project_id:
        return
    await _relink(repo.Ctx(org_id=org, actor=ACTOR), {"project_id": project_id}, session)

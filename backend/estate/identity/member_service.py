"""Tulis `household_members` dan `consent_records`: undangan pemilik dan anggota, penerimaan (R11), ubah dan
cabut anggota, kontak darurat rumah tangga, penyapu masa berlaku, dan pencabutan massal per rumah tangga.

Status hanya lewat `platform_data.transitions` (G4). Penulis memakai sesi transaksi pemanggil, kecuali
`sweep_validity` (satu transaksi per anggota). Tidak mengimpor `estate.api`: router meneruskan `member` dan
`household` dari `MemberPrincipal`, dan service membacanya ulang di transaksi. Kartu desain:
`design_card.md`."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any

from platform_data import bizdate, errors, outbox, repo, transitions, tx
from platform_data.schema import ActorRef
from pydantic import BaseModel, ConfigDict, Field

from estate.adapters import identity
from estate.identity import occupancy_service, queries, roles
from estate.identity.household_models import (
    CONSENTS,
    HOUSEHOLDS,
    MEMBERS,
    PERSONS,
    ConsentEvidence,
    ConsentRecord,
    EmergencyContact,
    HouseholdMember,
    Invite,
    MemberRole,
    Person,
)

INVITE_TTL_HOURS = 72
INVITE_TTL = timedelta(hours=INVITE_TTL_HOURS)
PENDING_LIMIT = 10
CONSENT_TEXT_VERSION = "pdp-2026-12"
MAX_EMERGENCY_CONTACTS = 10
PURGE_AFTER = timedelta(days=365)
OPEN = queries.OPEN_MEMBER
INVITE_NAME_MAX = 80  # = `Invite.name`
# Satu pesan untuk semua penolakan tingkat nomor/orang: tidak membocorkan bahwa nomor milik anak atau
# orang yang sudah digabung (T11-b). Alasan sebenarnya hanya di `context` (internal, tidak ke klien).
PHONE_REFUSED = "Nomor HP tidak valid atau tidak bisa diundang."
SWEEPER = ActorRef(type="system", id="member_validity_sweep")

_STRICT = ConfigDict(extra="forbid", strict=True)
_DAY = r"^\d{4}-\d{2}-\d{2}$"

# --- DTO masuk -----------------------------------------------------------------------------------


class MemberInviteIn(BaseModel):
    """Undangan anggota. `permissions` kosong (`null`) = batas peran; `valid_until` wajib untuk
    penyewa/ART."""

    model_config = _STRICT
    full_name: str = Field(min_length=1, max_length=INVITE_NAME_MAX)
    phone: str = Field(min_length=1, max_length=32)
    role: MemberRole
    resides: bool
    permissions: list[str] | None = Field(None, max_length=5)
    valid_until: str | None = Field(None, pattern=_DAY)


class EmergencyContactIn(BaseModel):
    model_config = _STRICT
    name: str = Field(min_length=1, max_length=80)
    phone: str = Field(min_length=1, max_length=32)
    relation: str = Field(min_length=1, max_length=40)


# --- pembantu ------------------------------------------------------------------------------------


def _members(ctx: repo.Ctx, household: dict) -> repo.TenantRepo:
    return repo.scoped(MEMBERS, replace(ctx, estate_id=household["estate_id"]))


def _day(raw: str | None) -> str | None:
    if raw is None:
        return None
    try:
        date.fromisoformat(raw)
    except ValueError:
        raise errors.InvalidRequest("Tanggal tidak sah.", context={"reason": "date_invalid"}) from None
    return raw


def _perms(raw: list[str], allowed: frozenset[str]) -> list[str]:
    if len(set(raw)) != len(raw) or not set(raw) <= allowed:
        raise errors.InvalidRequest(
            "Izin melebihi batas peran atau izin anggota saat ini.",
            context={"reason": "permissions_out_of_bounds"},
        )
    return sorted(raw)


async def _today(ctx: repo.Ctx, estate_id: str) -> str:
    return bizdate.estate_today(await queries.get_estate(ctx, estate_id) or {})


def _revoke_fields(m: dict, now: datetime, actor: ActorRef, reason: str) -> dict[str, Any]:
    fields: dict[str, Any] = {"revoked_at": now, "revoked_by": actor, "revoked_reason": reason}
    if m["role"] in roles.TIME_BOUND_ROLES:
        fields["purge_after"] = now + PURGE_AFTER
    if m.get("invite") and m["invite"]["status"] == "pending":
        fields["invite"] = {**m["invite"], "status": "revoked"}
    return fields


async def _publish_invited(ctx: repo.Ctx, household: dict, member: dict, session: Any) -> None:
    """`member.invited` (dikonsumsi `identity.ensure_invitee_login`, P2). Bentuk payload tetap."""
    await outbox.publish(
        session,
        org_id=ctx.org_id,
        topic="member.invited",
        aggregate={"type": "household_member", "id": member["id"]},
        payload={
            "member_id": member["id"],
            "household_id": household["id"],
            "estate_id": household["estate_id"],
            "person_id": member["person_id"],
            "role": member["role"],
        },
        dedup_key=f"member.invited:{member['id']}:1",
    )


async def _fresh(ctx: repo.Ctx, household: dict, actor_member: dict, session: Any) -> tuple[dict, dict]:
    """Rumah tangga dan anggota pelaku dibaca ulang di transaksi. Pelaku harus masih `active` dengan
    `members.manage`; tulis anggota hanya di rumah tangga `active` (T11-a)."""
    ectx = replace(ctx, estate_id=household["estate_id"])
    hh = await repo.scoped(HOUSEHOLDS, ectx).get(household["id"], session=session)
    actor = await repo.scoped(MEMBERS, ectx).get(actor_member["id"], session=session)
    if hh is None or actor is None or actor["household_id"] != hh["id"] or actor["status"] != "active":
        raise errors.NotFound("Rumah tangga tidak ditemukan.")
    if "members.manage" not in roles.effective_permissions(actor, hh["bill_to"]["type"]):
        raise errors.Forbidden()
    if hh["status"] != "active":
        raise errors.InvalidRequest(
            "Rumah tangga sedang tidak aktif; anggota hanya bisa dilihat.",
            context={"reason": "household_inactive"},
        )
    return hh, actor


async def _target(ctx: repo.Ctx, household: dict, member_id: str, session: Any) -> dict:
    """Anggota terbuka di rumah tangga ini. Anggota rumah tangga atau kawasan lain -> 404."""
    target = await _members(ctx, household).get(member_id, session=session)
    if target is None or target["household_id"] != household["id"]:
        raise errors.NotFound("Anggota tidak ditemukan.")
    if target["status"] not in OPEN:
        raise errors.IllegalTransition("Anggota sudah dicabut atau kedaluwarsa.")
    return target


# --- undangan ------------------------------------------------------------------------------------


def check_invite(
    actor_member: dict, household: dict, data: MemberInviteIn, today: str
) -> tuple[str, list[str]]:
    """Aturan undangan tanpa DB: `(nomor E.164, izin)`. Router memanggilnya sebelum tulis legacy (R6) agar
    permintaan yang pasti ditolak tidak membuat login; `invite_member` memanggilnya lagi di transaksi."""
    if data.role not in roles.INVITABLE_ROLES:
        raise errors.InvalidRequest(
            "Peran ini tidak bisa diundang.", context={"reason": "role_not_invitable"}
        )
    until = _day(data.valid_until)
    if data.role in roles.TIME_BOUND_ROLES and until is None:
        raise errors.InvalidRequest(
            "Penyewa dan ART wajib punya tanggal akhir.", context={"reason": "valid_until_required"}
        )
    if until is not None and until < today:
        raise errors.InvalidRequest("Tanggal akhir sudah lewat.", context={"reason": "valid_until_past"})
    bounds = roles.role_bounds(data.role, resides=data.resides, bill_to_type=household["bill_to"]["type"])
    perms = sorted(bounds) if data.permissions is None else _perms(data.permissions, bounds)
    if not roles.can_manage(actor_member["role"], data.role):
        raise errors.Forbidden("Anda tidak boleh mengundang peran ini.")
    if household["status"] != "active":
        raise errors.InvalidRequest(
            "Rumah tangga sedang tidak aktif; anggota hanya bisa dilihat.",
            context={"reason": "household_inactive"},
        )
    phone = identity.normalize_phone(data.phone)
    if phone is None:
        raise errors.InvalidRequest(PHONE_REFUSED, context={"reason": "phone_invalid"})
    if not data.full_name.strip():
        raise errors.InvalidRequest("Nama wajib diisi.")
    return phone, perms


async def _phone_person(ctx: repo.Ctx, phone: str, session: Any) -> dict | None:
    """Orang bernomor `phone` (unik per org, `uq_persons_phone`), atau None. Anak atau orang tergabung
    ditolak dengan pesan umum yang sama dengan nomor tidak sah (`PHONE_REFUSED`); alasan hanya di
    `context`."""
    found = await repo.scoped(PERSONS, replace(ctx, estate_id=None)).find(
        {"phone_e164": phone}, limit=1, session=session
    )
    if not found:
        return None
    person = found[0]
    if person.get("is_minor") or person.get("merged_into"):
        reason = "person_minor" if person.get("is_minor") else "person_merged"
        raise errors.InvalidRequest(PHONE_REFUSED, context={"reason": reason})
    return person


async def check_invitee(ctx: repo.Ctx, data: MemberInviteIn) -> None:
    """Pra-cek orang penerima sebelum login legacy dibuat (R6, T11-g): nomor tidak sah, nomor anak (I-04:
    anak tanpa akun di F2), atau orang tergabung -> `PHONE_REFUSED`, sehingga undangan yang ditolak tidak
    meninggalkan baris `portal_users`. Dibaca di luar transaksi; `invite_member` memeriksa ulang."""
    phone = identity.normalize_phone(data.phone)
    if phone is None:
        raise errors.InvalidRequest(PHONE_REFUSED, context={"reason": "phone_invalid"})
    await _phone_person(ctx, phone, None)


async def _person_for_phone(ctx: repo.Ctx, phone: str, full_name: str, session: Any) -> dict:
    """Satu orang per nomor E.164 (dibuat dengan nama ketikan pengundang bila belum ada)."""
    person = await _phone_person(ctx, phone, session)
    if person is not None:
        return person
    persons = repo.scoped(PERSONS, replace(ctx, estate_id=None))
    return await persons.insert(Person(full_name=full_name.strip(), phone_e164=phone), session=session)


async def invite_member(
    ctx: repo.Ctx, *, actor_member: dict, household: dict, data: MemberInviteIn, session: Any
) -> dict:
    """Undangan `invited` (72 jam) + event `member.invited`. Aturan: `check_invite`, lalu undangan tertunda
    `< PENDING_LIMIT` (`LimitReached`) dan tanpa keanggotaan terbuka orang itu (`Duplicate`)."""
    hh, actor = await _fresh(ctx, household, actor_member, session)
    phone, perms = check_invite(actor, hh, data, await _today(ctx, hh["estate_id"]))
    members = _members(ctx, hh)
    if await members.count({"household_id": hh["id"], "status": "invited"}, session=session) >= PENDING_LIMIT:
        raise errors.LimitReached(f"Undangan tertunda paling banyak {PENDING_LIMIT} per rumah tangga.")
    person = await _person_for_phone(ctx, phone, data.full_name, session)
    flt = {"household_id": hh["id"], "person_id": person["id"], "status": {"$in": list(OPEN)}}
    if await members.count(flt, session=session):
        raise errors.Duplicate("Orang ini sudah menjadi anggota atau sudah diundang.")
    member = await members.insert(
        HouseholdMember(
            household_id=hh["id"],
            unit_id=hh["unit_id"],
            person_id=person["id"],
            role=data.role,
            resides=data.resides,
            permissions=perms,
            valid_until=data.valid_until,
            invite=Invite(
                status="pending",
                name=data.full_name.strip(),
                expires_at=bizdate.now_utc() + INVITE_TTL,
                invited_by=ctx.actor,
                invited_by_member_id=actor["id"],
            ),
            status="invited",
        ),
        session=session,
    )
    await _publish_invited(ctx, hh, member, session)
    return member


async def _owner_invite_name(ctx: repo.Ctx, household: dict, person_id: str, session: Any) -> str:
    """`Invite.name` undangan pemilik: nama tagihan rumah tangga (`bill_to.name_snapshot`), atau nama orang
    pemilik bila kosong; dipotong ke `INVITE_NAME_MAX`."""
    name = ((household.get("bill_to") or {}).get("name_snapshot") or "").strip()
    if not name:
        person = await repo.scoped(PERSONS, replace(ctx, estate_id=None)).get(person_id, session=session)
        name = ((person or {}).get("full_name") or "").strip()
    return name[:INVITE_NAME_MAX].strip() or "Pemilik"


async def invite_owner(
    ctx: repo.Ctx, household: dict, person_id: str, *, invited_by: ActorRef, session: Any
) -> dict:
    """Anggota `owner` (`invited`, tinggal di unit, izin = batas peran pemilik) + event `member.invited`.

    Idempoten: keanggotaan terbuka orang itu di rumah tangga ini dikembalikan apa adanya."""
    members = _members(ctx, household)
    found = await members.find(
        {"household_id": household["id"], "person_id": person_id, "status": {"$in": list(OPEN)}},
        limit=1,
        session=session,
    )
    if found:
        return found[0]
    bounds = roles.role_bounds("owner", resides=True, bill_to_type=household["bill_to"]["type"])
    name = await _owner_invite_name(ctx, household, person_id, session)
    member = await members.insert(
        HouseholdMember(
            household_id=household["id"],
            unit_id=household["unit_id"],
            person_id=person_id,
            role="owner",
            resides=True,
            permissions=sorted(bounds),
            invite=Invite(
                status="pending", name=name, expires_at=bizdate.now_utc() + INVITE_TTL, invited_by=invited_by
            ),
            status="invited",
        ),
        session=session,
    )
    await _publish_invited(ctx, household, member, session)
    return member


# --- penerimaan (R11) ----------------------------------------------------------------------------


async def accept_invitation(
    ctx: repo.Ctx,
    *,
    portal_user_id: str,
    phone_e164: str | None,
    device_id: str,
    member_id: str,
    consent_text_version: str,
    session: Any,
) -> dict:
    """Login yang tertaut ke orang undangan, atau yang nomornya sama dengan orang yang belum tertaut,
    menerima undangan `invited` yang belum lewat `expires_at`. Satu transaksi: anggota `active`
    (`valid_from` = hari ini zona kawasan bila kosong), login ditautkan ke orang, persetujuan PDP dicatat,
    dan undangan pemilik mengaktifkan rumah tangga `pending_activation` (+ hunian bila tinggal). Rumah
    tangga selain `pending_activation`/`active` -> `InvalidRequest` (T11-a). Penerima lain bersamaan kalah
    CAS (409)."""
    if consent_text_version != CONSENT_TEXT_VERSION:
        raise errors.InvalidRequest(
            "Teks persetujuan sudah diperbarui. Muat ulang aplikasi.", context={"reason": "consent_version"}
        )
    member = await queries.login_member(ctx.org_id, member_id, portal_user_id, phone_e164, session=session)
    if member is None:
        raise errors.NotFound("Undangan tidak ditemukan.")
    now = bizdate.now_utc()
    invite = member.get("invite")
    if member["status"] != "invited" or not invite or invite["status"] != "pending":
        raise errors.IllegalTransition("Undangan sudah tidak berlaku.")
    if invite["expires_at"] <= now:
        raise errors.IllegalTransition("Undangan sudah kedaluwarsa. Minta undangan baru.")
    ectx = replace(ctx, estate_id=member["estate_id"])
    hh = await repo.scoped(HOUSEHOLDS, ectx).get(member["household_id"], session=session)
    if hh is None or hh["status"] not in queries.ACCEPTING:
        raise errors.InvalidRequest(
            "Rumah tangga ini sedang tidak bisa menerima anggota.",
            context={"reason": "household_not_accepting"},
        )
    today = await _today(ctx, member["estate_id"])
    if member.get("valid_until") and member["valid_until"] < today:
        raise errors.IllegalTransition("Masa berlaku keanggotaan sudah lewat. Minta undangan baru.")
    accepted = await transitions.transition(
        repo.scoped(MEMBERS, ectx),
        member_id,
        field="status",
        from_states=["invited"],
        to_state="active",
        expected_version=member["version"],
        reason="invite_accepted",
        set_fields={
            "invite": {**invite, "status": "accepted", "accepted_at": now},
            "valid_from": member.get("valid_from") or today,
        },
        session=session,
    )
    persons = repo.scoped(PERSONS, replace(ctx, estate_id=None))
    person = await persons.get(member["person_id"], session=session)
    if person is not None and not person.get("portal_user_id"):
        await persons.patch(
            person["id"],
            {"portal_user_id": portal_user_id},
            expected_version=person["version"],
            session=session,
        )
    consent = ConsentRecord(
        person_id=member["person_id"],
        given_by_person_id=member["person_id"],
        purpose="pdp_resident_app",
        text_version=consent_text_version,
        action="given",
        channel="app",
        evidence=ConsentEvidence(device_id=device_id),
        at=now,
    )
    await repo.scoped(CONSENTS, replace(ctx, estate_id=None)).insert(consent, session=session)
    if member["role"] in roles.OWNER_ROLES and hh["status"] == "pending_activation":
        await occupancy_service.activate_for_owner(ectx, hh, accepted, today, session=session)
    return accepted


# --- ubah dan cabut ------------------------------------------------------------------------------


async def update_member(
    ctx: repo.Ctx,
    *,
    actor_member: dict,
    household: dict,
    member_id: str,
    permissions: list[str] | None,
    valid_until: str | None,
    version: int,
    session: Any,
) -> dict:
    """Hanya mempersempit: izin baru ⊆ izin sekarang ∩ batas peran; `valid_until` hanya dimajukan (lebih
    awal) atau tetap, tidak pernah diperpanjang atau dikosongkan (`None` = tidak diubah), dan tidak sebelum
    hari ini. Anggota tanpa `valid_until` boleh diberi tanggal akhir. CAS `version` (409)."""
    if permissions is None and valid_until is None:
        raise errors.InvalidRequest("Tidak ada perubahan.")
    hh, actor = await _fresh(ctx, household, actor_member, session)
    target = await _target(ctx, hh, member_id, session)
    if not roles.can_manage(actor["role"], target["role"]):
        raise errors.Forbidden("Anda tidak boleh mengubah anggota ini.")
    fields: dict[str, Any] = {}
    if permissions is not None:
        bounds = roles.role_bounds(
            target["role"], resides=target["resides"], bill_to_type=hh["bill_to"]["type"]
        )
        fields["permissions"] = _perms(permissions, bounds & frozenset(target["permissions"]))
    if valid_until is not None:
        day = _day(valid_until)
        current = target.get("valid_until")
        if day < await _today(ctx, hh["estate_id"]) or (current is not None and day > current):
            raise errors.InvalidRequest(
                "Tanggal akhir hanya bisa dimajukan, tidak diperpanjang, dan tidak sebelum hari ini.",
                context={"reason": "valid_until_extend"},
            )
        fields["valid_until"] = day
    return await _members(ctx, hh).patch(member_id, fields, expected_version=version, session=session)


async def revoke_member(
    ctx: repo.Ctx, *, actor_member: dict, household: dict, member_id: str, version: int, session: Any
) -> dict:
    """`invited|active -> revoked`. Pemilik (`owner`/`co_owner`) `active` terakhir -> `InvalidRequest`;
    selain itu `can_manage`. Penyewa/ART -> `purge_after = now + 365 hari`. CAS `version` (409)."""
    hh, actor = await _fresh(ctx, household, actor_member, session)
    target = await _target(ctx, hh, member_id, session)
    members = _members(ctx, hh)
    if target["role"] in roles.OWNER_ROLES and target["status"] == "active":
        flt = {
            "household_id": hh["id"],
            "role": {"$in": sorted(roles.OWNER_ROLES)},
            "status": "active",
            "id": {"$ne": member_id},
        }
        if await members.count(flt, session=session) == 0:
            raise errors.InvalidRequest(
                "Pemilik aktif terakhir tidak bisa dicabut.", context={"reason": "last_owner"}
            )
    if not roles.can_manage(actor["role"], target["role"]):
        raise errors.Forbidden("Anda tidak boleh mencabut anggota ini.")
    reason = "revoked_by_member"
    return await transitions.transition(
        members,
        member_id,
        field="status",
        from_states=[target["status"]],
        to_state="revoked",
        expected_version=version,
        reason=reason,
        set_fields=_revoke_fields(target, bizdate.now_utc(), ctx.actor, reason),
        session=session,
    )


async def revoke_open_members(
    ctx: repo.Ctx,
    household: dict,
    *,
    reason: str,
    keep_roles: Collection[str] = (),
    session: Any,
) -> int:
    """Cabut semua anggota terbuka rumah tangga kecuali peran `keep_roles`. Undangan yang belum
    diterima ikut `revoked`; penyewa/ART mendapat `purge_after` +1 tahun. Mengembalikan jumlahnya."""
    members = _members(ctx, household)
    now = bizdate.now_utc()
    n = 0
    while True:
        rows = await members.find(
            {
                "household_id": household["id"],
                "status": {"$in": list(OPEN)},
                "role": {"$nin": list(keep_roles)},
            },
            session=session,
        )
        for m in rows:
            await transitions.transition(
                members,
                m["id"],
                field="status",
                from_states=[m["status"]],
                to_state="revoked",
                expected_version=m["version"],
                reason=reason,
                set_fields=_revoke_fields(m, now, ctx.actor, reason),
                session=session,
            )
            n += 1
        if len(rows) < repo.MAX_LIMIT:
            return n


# --- kontak darurat ------------------------------------------------------------------------------


async def set_emergency_contacts(
    ctx: repo.Ctx, *, household: dict, contacts: list[EmergencyContactIn], version: int, session: Any
) -> dict:
    """Ganti seluruh daftar kontak darurat (≤ 10) rumah tangga `active`. Nomor dinormalisasi ke E.164;
    tidak sah -> `InvalidRequest`. CAS `version` rumah tangga (409)."""
    if len(contacts) > MAX_EMERGENCY_CONTACTS:
        raise errors.InvalidRequest(f"Kontak darurat paling banyak {MAX_EMERGENCY_CONTACTS}.")
    rows: list[dict] = []
    for c in contacts:
        phone = identity.normalize_phone(c.phone)
        name, relation = c.name.strip(), c.relation.strip()
        if phone is None:
            raise errors.InvalidRequest(
                "Nomor HP kontak darurat tidak valid.", context={"reason": "phone_invalid"}
            )
        if not name or not relation:
            raise errors.InvalidRequest("Nama dan hubungan kontak darurat wajib diisi.")
        rows.append(EmergencyContact(name=name, phone_e164=phone, relation=relation).model_dump())
    households = repo.scoped(HOUSEHOLDS, replace(ctx, estate_id=household["estate_id"]))
    hh = await households.get(household["id"], session=session)
    if hh is None:
        raise errors.NotFound("Rumah tangga tidak ditemukan.")
    if hh["status"] != "active":
        raise errors.InvalidRequest(
            "Rumah tangga sedang tidak aktif; kontak hanya bisa dilihat.",
            context={"reason": "household_inactive"},
        )
    return await households.patch(
        hh["id"], {"emergency_contacts": rows}, expected_version=version, session=session
    )


# --- penyapu masa berlaku (job `estate_member_validity_sweep`) -----------------------------------


async def _expire(members: repo.TenantRepo, m: dict, now: datetime, reason: str) -> int:
    fields: dict[str, Any] = {}
    if m["role"] in roles.TIME_BOUND_ROLES:
        fields["purge_after"] = now + PURGE_AFTER
    if m.get("invite") and m["invite"]["status"] == "pending":
        fields["invite"] = {**m["invite"], "status": "expired"}

    async def fn(s: Any) -> None:
        await transitions.transition(
            members,
            m["id"],
            field="status",
            from_states=[m["status"]],
            to_state="expired",
            expected_version=m["version"],
            reason=reason,
            set_fields=fields or None,
            session=s,
        )

    try:
        await tx.run_in_transaction(fn)
    except (errors.StateConflict, errors.IllegalTransition):
        return 0  # berubah bersamaan (diterima/dicabut): penyapu berikutnya menilai ulang
    return 1


async def _expire_matching(members: repo.TenantRepo, flt: dict, now: datetime, reason: str) -> int:
    n, after = 0, ""
    while True:
        rows = await members.find({**flt, "id": {"$gt": after}}, sort=[("id", 1)])
        for m in rows:
            n += await _expire(members, m, now, reason)
        if len(rows) < repo.MAX_LIMIT:
            return n
        after = rows[-1]["id"]


async def sweep_validity(org_id: str, now: datetime) -> dict:
    """Undangan lewat `expires_at` (72 jam) -> `invited→expired`; anggota `active` dengan `valid_until` <
    hari ini zona kawasan (`now`) -> `active→expired`. Penyewa/ART mendapat `purge_after` +1 tahun."""
    ctx = repo.Ctx(org_id=org_id, actor=SWEEPER)
    out = {"invites_expired": 0, "members_expired": 0}
    for est in await queries.list_estates(ctx):
        members = repo.scoped(MEMBERS, replace(ctx, estate_id=est["id"]))
        stale = {"status": "invited", "invite.expires_at": {"$lte": now}}
        out["invites_expired"] += await _expire_matching(members, stale, now, "invite_expired")
        ended = {"status": "active", "valid_until": {"$lt": bizdate.estate_today(est, now)}}
        out["members_expired"] += await _expire_matching(members, ended, now, "validity_ended")
    return out

"""Penulis tunggal `resident_notifications`: `notify` (sekali per `dedup_key`), tandai dibaca, dan handler
outbox in-app F2: `step_up.staff_code_used` (DD-31) dan `member.invited` (R21). WA menyusul di F5.

Semua tulis memakai sesi transaksi pemanggil (handler: transaksi konsumsi outbox). Penerima selalu login
aktif (`portal_users`, dibaca lewat adapter); anak tidak pernah menjadi penerima (I-04). Kode, token, dan
nomor HP polos tidak pernah masuk judul/isi notifikasi atau log. Kartu desain: `design_card.md`.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import replace
from datetime import timedelta
from typing import Any

from platform_data import bizdate, errors, outbox, repo
from platform_data.schema import ActorRef

from estate.adapters import identity
from estate.adapters.identity import LoginRef
from estate.communication.models import NOTIFICATIONS, NotificationKind, NotificationRef, ResidentNotification
from estate.identity import queries

log = logging.getLogger("estate.communication.service")

RETENTION_DAYS = 180  # Global Constraints F2
RETENTION = timedelta(days=RETENTION_DAYS)
MARK_ALL_MAX_PAGES = 10  # batas satu transaksi `mark_all_read`: 10 x 100 notifikasi
SYSTEM = ActorRef(type="system", id="communication")
STEP_UP_TITLE = "Verifikasi akun dengan kode dari pengelola"
INVITED_TITLE = "Undangan bergabung ke rumah tangga"
_NAME_MAX = 120
_REASON_MAX = 200


def _notes(ctx: repo.Ctx) -> repo.TenantRepo:
    return repo.scoped(NOTIFICATIONS, replace(ctx, estate_id=None))


def _clip(value: Any, limit: int) -> str:
    """Satu baris (spasi dirapikan), paling banyak `limit` karakter; bukan string -> kosong."""
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


# --- tulis ---------------------------------------------------------------------------------------


async def notify(
    ctx: repo.Ctx,
    *,
    portal_user_id: str,
    household_id: str | None,
    kind: NotificationKind,
    title: str,
    body: str,
    ref: Mapping[str, str],
    dedup_key: str,
    session: Any,
) -> bool:
    """Satu notifikasi per `dedup_key` di org ini. True bila baru; False bila kunci itu sudah ada.

    Dicek dulu di sesi (event dikirim ulang). Bila penulis lain menang balapan, insert -> `Duplicate` dan
    Mongo membatalkan transaksinya; operasi sesi berikutnya memicu coba-ulang `with_transaction`, yang lalu
    melihat baris pemenang di cek pertama."""
    notes = _notes(ctx)
    if await notes.find({"dedup_key": dedup_key}, limit=1, session=session):
        return False
    row = ResidentNotification(
        portal_user_id=portal_user_id,
        household_id=household_id,
        kind=kind,
        title=title,
        body=body,
        ref=NotificationRef(**ref),
        dedup_key=dedup_key,
        purge_after=bizdate.now_utc() + RETENTION,
    )
    try:
        await notes.insert(row, session=session)
    except errors.Duplicate:
        return False
    return True


async def mark_read(ctx: repo.Ctx, portal_user_id: str, nid: str, *, session: Any) -> dict:
    """Tandai dibaca (idempoten: `read_at` pertama dipertahankan). Milik login lain atau tidak ada -> 404."""
    notes = _notes(ctx)
    found = await notes.find({"id": nid, "portal_user_id": portal_user_id}, limit=1, session=session)
    if not found:
        raise errors.NotFound("Notifikasi tidak ditemukan.")
    doc = found[0]
    if doc.get("read_at") is not None:
        return doc
    fields = {"read_at": bizdate.now_utc()}
    return await notes.patch(nid, fields, expected_version=doc["version"], session=session)


async def mark_all_read(ctx: repo.Ctx, portal_user_id: str, *, session: Any) -> int:
    """Tandai semua notifikasi belum dibaca milik login ini; kembalikan jumlahnya. Paling banyak
    `MARK_ALL_MAX_PAGES` x 100 per panggilan (sisanya pada panggilan berikutnya)."""
    notes = _notes(ctx)
    now = bizdate.now_utc()
    flt = {"portal_user_id": portal_user_id, "read_at": None}
    count = 0
    for _ in range(MARK_ALL_MAX_PAGES):
        rows = await notes.find(flt, limit=repo.MAX_LIMIT, session=session)
        for doc in rows:
            await notes.patch(doc["id"], {"read_at": now}, expected_version=doc["version"], session=session)
        count += len(rows)
        if len(rows) < repo.MAX_LIMIT:
            break
    return count


# --- handler outbox ------------------------------------------------------------------------------


@outbox.handler("step_up.staff_code_used", "communication.step_up_notice")
async def on_step_up_staff_code(event: dict, session: Any) -> None:
    """DD-31 (T12-b): untuk setiap rumah tangga yang belum `ended` (termasuk `suspended`) tempat pemilik akun
    step-up anggota `active`, setiap `owner`/`co_owner` `active` yang berlaku hari ini dan punya login aktif
    mendapat satu notifikasi per event (`dedup_key = {event.id}:{penerima}`). Isi menyebut nama akun (nama
    orang di rumah tangga itu, yang sudah dilihat pemilik) dan alasan staf."""
    org = event["org_id"]
    payload = event.get("payload") or {}
    who = payload.get("portal_user_id")
    if not isinstance(who, str) or not who:
        return
    login = await identity.get_login(org, who)
    rows = await queries.step_up_households(org, who, login.phone_e164 if login else None, session=session)
    reason = _clip(payload.get("reason"), _REASON_MAX) or "-"
    ctx = repo.Ctx(org_id=org, actor=SYSTEM)
    sent: set[str] = set()
    for row in rows:
        hid = row["household"]["id"]
        name = _clip(row["person"].get("full_name"), _NAME_MAX) or "Warga"
        body = (
            f"Akun {name} baru saja diverifikasi dengan kode dari pengelola, bukan OTP. Alasan: {reason}. "
            "Bila Anda tidak mengenali ini, hubungi pengelola."
        )
        for owner in await queries.owner_logins(org, row["estate"], hid, session=session):
            if owner in sent or await identity.get_login(org, owner) is None:
                continue
            sent.add(owner)
            await notify(
                ctx,
                portal_user_id=owner,
                household_id=hid,
                kind="step_up_notice",
                title=STEP_UP_TITLE,
                body=body,
                ref={"type": "household", "id": hid},
                dedup_key=f"{event['id']}:{owner}",
                session=session,
            )


async def _invitee_login(org_id: str, person: dict) -> LoginRef | None:
    """Login yang melihat undangan ini (R11): login tertaut, atau login nomornya bila orang belum tertaut."""
    if person.get("portal_user_id"):
        return await identity.get_login(org_id, person["portal_user_id"])
    phone = person.get("phone_e164")
    return await identity.find_login(org_id, phone) if phone else None


@outbox.handler("member.invited", "communication.member_invited_inapp")
async def on_member_invited(event: dict, session: Any) -> None:
    """R21: notifikasi in-app bila penerima sudah punya login aktif. Berjalan sesudah
    `identity.ensure_invitee_login` (urutan impor; dikunci `test_estate_boot`). Dilewati bila undangan sudah
    tidak `invited` atau kedaluwarsa, rumah tangga tidak `pending_activation`/`active` (T12-b), atau
    penerima anak/orang tergabung. Isi hanya unit dan kawasan (N-24), tanpa nama pengundang."""
    org = event["org_id"]
    payload = event.get("payload") or {}
    mid, eid = payload.get("member_id"), payload.get("estate_id")
    if not mid or not eid:
        return
    found = await queries.member_with_context(org, eid, mid, session=session)
    if found is None:
        return
    member, household, estate, person = found
    expires = (member.get("invite") or {}).get("expires_at")
    if member["status"] != "invited" or expires is None or expires <= bizdate.now_utc():
        return
    if household["status"] not in queries.ACCEPTING or person.get("is_minor") or person.get("merged_into"):
        return
    login = await _invitee_login(org, person)
    if login is None:
        log.info("estate: undangan %s tanpa login penerima; notifikasi in-app dilewati", mid)
        return
    await notify(
        repo.Ctx(org_id=org, actor=SYSTEM),
        portal_user_id=login.portal_user_id,
        household_id=household["id"],
        kind="member_invited",
        title=INVITED_TITLE,
        body=(
            f"Anda diundang bergabung ke rumah {household['unit_code']} di {estate['name']}. "
            "Buka menu Undangan untuk menerimanya."
        ),
        ref={"type": "household_member", "id": mid},
        dedup_key=f"{event['id']}:{login.portal_user_id}",
        session=session,
    )

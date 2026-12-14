"""Baca koleksi identitas kawasan (selalu terscope org/kawasan lewat repo)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Any, TypedDict

from platform_data import bizdate, collections, crypto, repo
from platform_data.schema import ActorRef

from estate.adapters import units
from estate.identity import roles
from estate.identity.household_models import HOUSEHOLDS, INVITE_BATCHES, MEMBERS, PENDING_LINKS, PERSONS
from estate.identity.models import BOOKS, ESTATES, OPERATORS, SCOPES, STAFF, TERMS

# Butir syarat aktivasi (DD-30). Nama ini ikut ke `extra["missing"]` problem+json.
GAP_TERM = "term"
GAP_BOOK = "book"
GAP_GO_LIVE = "go_live_period"
GAP_CONTACT = "escalation_contact"
_READER = ActorRef(type="system", id="identity-read")
OPEN_MEMBER = ("invited", "active")
# Rumah tangga yang undangannya bisa diterima (T11-a) dan yang anggotanya masih bisa masuk (`require_member`).
ACCEPTING = ("pending_activation", "active")
NOT_ENDED = ("pending_activation", "active", "suspended")
_JOINED = [("created_at", 1), ("id", 1)]


def _at(ctx: repo.Ctx, estate_id: str) -> repo.Ctx:
    return replace(ctx, estate_id=estate_id)


async def get_estate(ctx: repo.Ctx, estate_id: str) -> dict | None:
    return await repo.scoped(ESTATES, ctx).get(estate_id)


async def list_estates(ctx: repo.Ctx) -> list[dict]:
    return await repo.scoped(ESTATES, ctx).find(sort=[("code", 1)])


async def app_config_estate(org_id: str) -> dict | None:
    """R19: `{name, emergency_numbers}` (kontak `estate_emergency`, urut `order`) bila org punya tepat satu
    kawasan `active`; selain itu None. Klien selalu menambah 112."""
    ctx = repo.Ctx(org_id=org_id, actor=ActorRef(type="system", id="app-config"))
    rows = await repo.scoped(ESTATES, ctx).find({"status": "active"}, limit=2)
    if len(rows) != 1:
        return None
    contacts = [c for c in rows[0].get("escalation_contacts") or [] if c.get("kind") == "estate_emergency"]
    contacts.sort(key=lambda c: (c.get("order", 0), c.get("id", "")))
    return {"name": rows[0]["name"], "emergency_numbers": [c["phone_e164"] for c in contacts]}


async def active_assignments(
    ctx: repo.Ctx, estate_id: str, user_id: str, *, session: Any = None
) -> list[dict]:
    """Penugasan `active` satu staf di satu kawasan (jendela berlaku dicek pemanggil)."""
    return await repo.scoped(STAFF, _at(ctx, estate_id)).find(
        {"user_id": user_id, "status": "active"}, session=session
    )


async def list_scopes(
    ctx: repo.Ctx, estate_id: str, *, status: str | None = None, session: Any = None
) -> list[dict]:
    flt = {"status": status} if status else None
    return await repo.scoped(SCOPES, _at(ctx, estate_id)).find(flt, sort=[("created_at", 1)], session=session)


async def estate_for_project(ctx: repo.Ctx, project_id: str, *, session: Any = None) -> dict | None:
    """Kawasan milik proyek legacy (unik per org, `uq_estates_project`)."""
    rows = await repo.scoped(ESTATES, ctx).find({"project_id": project_id}, limit=1, session=session)
    return rows[0] if rows else None


async def find_active_scope(
    ctx: repo.Ctx, project_id: str, cluster_id: str | None, *, session: Any = None
) -> dict | None:
    """Cakupan `active` yang menaungi unit: cakupan cluster dulu, lalu proyek utuh (`"*"`)."""
    est = await estate_for_project(ctx, project_id, session=session)
    if est is None:
        return None
    scopes = repo.scoped(SCOPES, _at(ctx, est["id"]))
    for key in (cluster_id, "*") if cluster_id else ("*",):
        rows = await scopes.find(
            {"project_id": project_id, "cluster_key": key, "status": "active"}, limit=1, session=session
        )
        if rows:
            return rows[0]
    return None


async def get_operator(ctx: repo.Ctx, operator_id: str, *, session: Any = None) -> dict | None:
    return await repo.scoped(OPERATORS, ctx).get(operator_id, session=session)


async def list_operators(ctx: repo.Ctx) -> list[dict]:
    return await repo.scoped(OPERATORS, ctx).find(sort=[("legal_name", 1)])


async def list_books(ctx: repo.Ctx, estate_id: str) -> list[dict]:
    return await repo.scoped(BOOKS, _at(ctx, estate_id)).find(sort=[("code", 1)])


async def active_term(ctx: repo.Ctx, estate_id: str, *, session: Any = None) -> dict | None:
    rows = await repo.scoped(TERMS, _at(ctx, estate_id)).find({"status": "active"}, limit=1, session=session)
    return rows[0] if rows else None


async def list_staff(ctx: repo.Ctx, estate_id: str, *, session: Any = None) -> list[dict]:
    return await repo.scoped(STAFF, _at(ctx, estate_id)).find(
        sort=[("created_at", 1), ("user_id", 1)], session=session
    )


async def activation_gaps(ctx: repo.Ctx, estate: dict, *, session: Any = None) -> list[str]:
    """Butir syarat `setup→active` yang belum terpenuhi (DD-30): urutan tetap."""
    ectx = _at(ctx, estate["id"])
    gaps: list[str] = []
    if await repo.scoped(TERMS, ectx).count({"status": "active"}, session=session) == 0:
        gaps.append(GAP_TERM)
    if await repo.scoped(BOOKS, ectx).count({"status": "active"}, session=session) == 0:
        gaps.append(GAP_BOOK)
    if not estate.get("go_live_period"):
        gaps.append(GAP_GO_LIVE)
    if not estate.get("escalation_contacts"):
        gaps.append(GAP_CONTACT)
    return gaps


# --- rumah tangga (pengelola) ----------------------------------------------------------------


class Page(TypedDict):
    items: list[dict]
    next_cursor: str | None


async def household_estate_id(org_id: str, hid: str, *, session: Any = None) -> str | None:
    """Kawasan pemilik rumah tangga di org ini. Org lain atau tidak ada -> `None` (pemanggil: 404)."""
    doc = await collections.raw(HOUSEHOLDS).find_one(
        {"org_id": org_id, "id": hid}, {"_id": 0, "estate_id": 1}, session=session
    )
    return doc["estate_id"] if doc else None


async def list_households(
    ctx: repo.Ctx, estate_id: str, *, status: str | None, cursor: str | None, limit: int
) -> Page:
    """Satu halaman rumah tangga kawasan, urutan `id` naik, tiap item dengan `owner_invite_open`
    (`open_owner_households`). `next_cursor` = `id` terakhir bila masih ada."""
    base: dict[str, Any] = {"status": status} if status else {}
    flt = {**base, "id": {"$gt": cursor}} if cursor else base
    households = repo.scoped(HOUSEHOLDS, _at(ctx, estate_id))
    items = await households.find(flt or None, sort=[("id", 1)], limit=limit)
    invited = await open_owner_households(ctx, estate_id, [h["id"] for h in items])
    items = [{**h, "owner_invite_open": h["id"] in invited} for h in items]
    if len(items) < limit:
        return {"items": items, "next_cursor": None}
    # Halaman penuh: `limit` bisa 100 (= batas repo), jadi intip satu baris sesudahnya.
    last = items[-1]["id"]
    more = await households.find({**base, "id": {"$gt": last}}, sort=[("id", 1)], limit=1)
    return {"items": items, "next_cursor": last if more else None}


async def open_owner_households(
    ctx: repo.Ctx, estate_id: str, ids: list[str], *, session: Any = None
) -> set[str]:
    """Rumah tangga di `ids` yang punya anggota pemilik terbuka (`invited`/`active`). Undangan pemilik yang
    lewat 72 jam tetap terbuka sampai penyapu mengubahnya `expired` (indeks `uq_members_open`). Rumah tangga
    `pending_activation` di luar himpunan ini boleh masuk batch undangan baru (I-1)."""
    found: set[str] = set()
    members = repo.scoped(MEMBERS, _at(ctx, estate_id))
    for i in range(0, len(ids), repo.MAX_LIMIT):
        flt = {
            "household_id": {"$in": ids[i : i + repo.MAX_LIMIT]},
            "role": {"$in": sorted(roles.OWNER_ROLES)},
            "status": {"$in": list(OPEN_MEMBER)},
        }
        after = ""
        while True:  # satu rumah tangga bisa punya lebih dari satu pemilik: halaman per `id` anggota
            rows = await members.find({**flt, "id": {"$gt": after}}, sort=[("id", 1)], session=session)
            found |= {m["household_id"] for m in rows}
            if len(rows) < repo.MAX_LIMIT:
                break
            after = rows[-1]["id"]
    return found


async def list_invite_batches(
    ctx: repo.Ctx, estate_id: str, *, status: str | None = None, limit: int = 50
) -> list[dict]:
    """Batch undangan kawasan, terbaru dulu (indeks `(org_id, estate_id, status)`). Dipakai layar pengelola
    untuk melanjutkan batch `draft`/`sending` sesudah halaman ditinggalkan."""
    batches = repo.scoped(INVITE_BATCHES, _at(ctx, estate_id))
    return await batches.find(
        {"status": status} if status else None, sort=[("created_at", -1), ("id", -1)], limit=limit
    )


async def household_detail(ctx: repo.Ctx, hid: str) -> dict | None:
    """Rumah tangga + `owner_invite_open` + anggotanya (nama dan `phone_masked`; nomor polos tidak pernah
    keluar dari sini)."""
    estate_id = await household_estate_id(ctx.org_id, hid)
    if estate_id is None:
        return None
    ectx = _at(ctx, estate_id)
    household = await repo.scoped(HOUSEHOLDS, ectx).get(hid)
    if household is None:
        return None
    members = await repo.scoped(MEMBERS, ectx).find({"household_id": hid}, sort=_JOINED)
    invited = any(m["role"] in roles.OWNER_ROLES and m["status"] in OPEN_MEMBER for m in members)
    return {**household, "owner_invite_open": invited, "members": await with_people(ctx, members)}


async def with_people(ctx: repo.Ctx, members: list[dict], *, session: Any = None) -> list[dict]:
    """Anggota + `full_name` dan `phone_masked` orangnya. Nomor polos tidak pernah keluar dari sini."""
    persons: dict[str, dict] = {}
    if members:
        ids = sorted({m["person_id"] for m in members})
        found = await repo.scoped(PERSONS, ctx).find({"id": {"$in": ids}}, session=session)
        persons = {p["id"]: p for p in found}
    out = []
    for m in members:
        p = persons.get(m["person_id"]) or {}
        phone = p.get("phone_e164")
        out.append(
            {
                **m,
                "full_name": p.get("full_name"),
                "phone_masked": crypto.mask_phone(phone) if isinstance(phone, str) else None,
            }
        )
    return out


async def list_pending_links(ctx_org: repo.Ctx, project_id: str, status: str = "open") -> list[dict]:
    """Tautan BAST tertunda proyek (R18: tanpa scope kawasan), terlama dulu, dengan `unit_code` legacy."""
    rows = await repo.scoped(PENDING_LINKS, ctx_org).find(
        {"project_id": project_id, "status": status}, sort=[("created_at", 1), ("id", 1)]
    )
    out = []
    for link in rows:
        unit = await units.get_unit(ctx_org.org_id, link["unit_id"])
        out.append({**link, "unit_code": (unit.code or None) if unit else None})
    return out


# --- anggota dan undangan (warga) ------------------------------------------------------------


def in_window(member: Mapping[str, Any], today: str) -> bool:
    """`valid_from <= hari ini <= valid_until` (tanggal zona kawasan); batas yang kosong = terbuka."""
    start, end = member.get("valid_from"), member.get("valid_until")
    return (start is None or start <= today) and (end is None or today <= end)


async def persons_for_login(
    org_id: str, portal_user_id: str, phone: str | None, *, session: Any = None
) -> list[dict]:
    """Orang milik login (R11): tertaut `portal_user_id`, atau belum tertaut ke login mana pun dan nomornya
    sama. Orang yang sudah tertaut ke login lain tidak pernah cocok lewat nomor. Anak tidak pernah cocok
    lewat jalur mana pun (I-04: anak tanpa akun selama belum ada persetujuan wali; T11-g)."""
    alts: list[dict] = [{"portal_user_id": portal_user_id}]
    if phone:
        alts.append({"phone_e164": phone, "portal_user_id": None})
    ctx = repo.Ctx(org_id=org_id, actor=_READER)
    flt = {"$or": alts, "merged_into": None, "is_minor": {"$ne": True}}
    return await repo.scoped(PERSONS, ctx).find(flt, sort=_JOINED, limit=10, session=session)


async def member_estate_id(org_id: str, mid: str, *, session: Any = None) -> str | None:
    """Kawasan pemilik anggota/undangan di org ini. Org lain atau tidak ada -> `None` (pemanggil: 404)."""
    doc = await collections.raw(MEMBERS).find_one(
        {"org_id": org_id, "id": mid}, {"_id": 0, "estate_id": 1}, session=session
    )
    return doc["estate_id"] if doc else None


async def login_member(
    org_id: str, mid: str, portal_user_id: str, phone: str | None, *, session: Any = None
) -> dict | None:
    """Anggota/undangan `mid` (status apa pun) milik orang login ini; selain itu `None` (404, bukan 403)."""
    eid = await member_estate_id(org_id, mid, session=session)
    if eid is None:
        return None
    ectx = repo.Ctx(org_id=org_id, actor=_READER, estate_id=eid)
    member = await repo.scoped(MEMBERS, ectx).get(mid, session=session)
    if member is None:
        return None
    mine = {p["id"] for p in await persons_for_login(org_id, portal_user_id, phone, session=session)}
    return member if member["person_id"] in mine else None


async def member_context(
    org_id: str, hid: str, portal_user_id: str, phone: str | None
) -> tuple[dict, dict, dict] | None:
    """`(rumah tangga, anggota, kawasan)` untuk `require_member`: rumah tangga org ini yang belum `ended` dan
    keanggotaan `active` login ini yang jendela berlakunya memuat hari ini (zona kawasan). Selain itu None."""
    eid = await household_estate_id(org_id, hid)
    if eid is None:
        return None
    ctx = repo.Ctx(org_id=org_id, actor=_READER)
    ectx = _at(ctx, eid)
    household = await repo.scoped(HOUSEHOLDS, ectx).get(hid)
    estate = await get_estate(ctx, eid)
    if household is None or estate is None or household["status"] not in NOT_ENDED:
        return None
    ids = [p["id"] for p in await persons_for_login(org_id, portal_user_id, phone)]
    if not ids:
        return None
    flt = {"household_id": hid, "person_id": {"$in": ids}, "status": "active"}
    today = bizdate.estate_today(estate)
    for m in await repo.scoped(MEMBERS, ectx).find(flt, sort=_JOINED):
        if in_window(m, today):
            return household, m, estate
    return None


async def _for_login(org_id: str, portal_user_id: str, phone: str | None, *, invited: bool) -> list[dict]:
    """`[{member, household, estate}]` login ini lintas kawasan org, urut kawasan lalu waktu bergabung."""
    ids = [p["id"] for p in await persons_for_login(org_id, portal_user_id, phone)]
    if not ids:
        return []
    ctx = repo.Ctx(org_id=org_id, actor=_READER)
    now = bizdate.now_utc()
    out: list[dict] = []
    for est in await list_estates(ctx):
        ectx = _at(ctx, est["id"])
        flt: dict[str, Any] = {"person_id": {"$in": ids}, "status": "invited" if invited else "active"}
        if invited:
            flt["invite.expires_at"] = {"$gt": now}
        rows = await repo.scoped(MEMBERS, ectx).find(flt, sort=_JOINED)
        if not rows:
            continue
        hids = sorted({m["household_id"] for m in rows})
        homes = {h["id"]: h for h in await repo.scoped(HOUSEHOLDS, ectx).find({"id": {"$in": hids}})}
        today = bizdate.estate_today(est)
        for m in rows:
            h = homes.get(m["household_id"])
            if h is None or h["status"] not in (ACCEPTING if invited else NOT_ENDED):
                continue
            if invited or in_window(m, today):
                out.append({"member": m, "household": h, "estate": est})
    return out


async def memberships_for_login(org_id: str, portal_user_id: str, phone: str | None) -> list[dict]:
    """Keanggotaan `active` yang berlaku hari ini di rumah tangga yang belum `ended` (lewat `persons` dengan
    `portal_user_id` atau nomor): `[{member, household, estate}]`."""
    return await _for_login(org_id, portal_user_id, phone, invited=False)


async def invitations_for_login(org_id: str, portal_user_id: str, phone: str | None) -> list[dict]:
    """Undangan `invited` yang belum lewat `expires_at` di rumah tangga yang masih bisa menerimanya
    (`pending_activation`/`active`, T11-a): `[{member, household, estate}]`."""
    return await _for_login(org_id, portal_user_id, phone, invited=True)


async def get_household(ctx: repo.Ctx, estate_id: str, hid: str, *, session: Any = None) -> dict | None:
    return await repo.scoped(HOUSEHOLDS, _at(ctx, estate_id)).get(hid, session=session)


async def member_with_context(
    org_id: str, estate_id: str, mid: str, *, session: Any = None
) -> tuple[dict, dict, dict, dict] | None:
    """`(anggota, rumah tangga, kawasan, orang)` untuk anggota `mid` di kawasan `estate_id` org ini (status
    apa pun). Salah satunya tidak ada -> None."""
    ctx = repo.Ctx(org_id=org_id, actor=_READER)
    ectx = _at(ctx, estate_id)
    member = await repo.scoped(MEMBERS, ectx).get(mid, session=session)
    if member is None:
        return None
    household = await repo.scoped(HOUSEHOLDS, ectx).get(member["household_id"], session=session)
    estate = await repo.scoped(ESTATES, ctx).get(estate_id, session=session)
    person = await repo.scoped(PERSONS, ctx).get(member["person_id"], session=session)
    if household is None or estate is None or person is None:
        return None
    return member, household, estate, person


async def step_up_households(
    org_id: str, portal_user_id: str, phone: str | None, *, session: Any = None
) -> list[dict]:
    """Rumah tangga yang belum `ended` tempat orang login ini anggota `active`, jendela berlaku apa pun
    (T12-b: pemberitahuan keamanan lebih baik berlebih): `[{person, household, estate}]`, satu baris per
    rumah tangga, urut kawasan lalu waktu bergabung."""
    people = {p["id"]: p for p in await persons_for_login(org_id, portal_user_id, phone, session=session)}
    if not people:
        return []
    ctx = repo.Ctx(org_id=org_id, actor=_READER)
    out: list[dict] = []
    for est in await repo.scoped(ESTATES, ctx).find(sort=[("code", 1)], session=session):
        ectx = _at(ctx, est["id"])
        flt = {"person_id": {"$in": sorted(people)}, "status": "active"}
        rows = await repo.scoped(MEMBERS, ectx).find(flt, sort=_JOINED, session=session)
        hids = sorted({m["household_id"] for m in rows})
        if not hids:
            continue
        homes = await repo.scoped(HOUSEHOLDS, ectx).find({"id": {"$in": hids}}, session=session)
        open_homes = {h["id"]: h for h in homes if h["status"] in NOT_ENDED}
        for m in rows:
            h = open_homes.pop(m["household_id"], None)
            if h is not None:
                out.append({"person": people[m["person_id"]], "household": h, "estate": est})
    return out


async def owner_logins(org_id: str, estate: dict, hid: str, *, session: Any = None) -> list[str]:
    """`portal_user_id` anggota `owner`/`co_owner` rumah tangga `hid` yang `active` dan jendela berlakunya
    memuat hari ini (zona kawasan), orangnya bukan anak, tidak tergabung, dan sudah tertaut login. Urut
    waktu bergabung, tanpa duplikat. Login nonaktif disaring pemanggil (adapter)."""
    ctx = repo.Ctx(org_id=org_id, actor=_READER)
    flt = {"household_id": hid, "role": {"$in": sorted(roles.OWNER_ROLES)}, "status": "active"}
    rows = await repo.scoped(MEMBERS, _at(ctx, estate["id"])).find(flt, sort=_JOINED, session=session)
    today = bizdate.estate_today(estate)
    rows = [m for m in rows if in_window(m, today)]
    if not rows:
        return []
    ids = sorted({m["person_id"] for m in rows})
    found = await repo.scoped(PERSONS, ctx).find({"id": {"$in": ids}}, session=session)
    persons = {p["id"]: p for p in found}
    out: list[str] = []
    for m in rows:
        p = persons.get(m["person_id"]) or {}
        pu = p.get("portal_user_id")
        if pu and not p.get("is_minor") and p.get("merged_into") is None and pu not in out:
            out.append(pu)
    return out


async def household_members(ctx: repo.Ctx, estate_id: str, hid: str, *, session: Any = None) -> list[dict]:
    """Anggota terbuka (`invited`/`active`) rumah tangga, urut bergabung, dengan nama dan nomor bermasker."""
    flt = {"household_id": hid, "status": {"$in": list(OPEN_MEMBER)}}
    rows = await repo.scoped(MEMBERS, _at(ctx, estate_id)).find(flt, sort=_JOINED, session=session)
    return await with_people(ctx, rows, session=session)

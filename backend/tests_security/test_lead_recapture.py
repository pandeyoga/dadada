"""Kiriman ulang dari nomor yang sudah punya lead (ADR 0018, 0019): dicatat pada lead itu, retry penyedia tidak."""
import asyncio
import secrets
from datetime import datetime, timedelta, timezone

import pytest
from core_utils import new_id, now_iso
from db import ORG_ID, db

pytestmark = pytest.mark.usefixtures("client")


@pytest.fixture
def phone():
    return "+62813" + "".join(str(secrets.randbelow(10)) for _ in range(8))


async def kirim(client, kanal, phone, **isi):
    r = await client.post(f"/api/webhooks/{kanal}", json={"name": "Calon Uji", "phone": phone, **isi})
    return r.status_code, r.json()["data"]


async def lead_of(phone):
    rows = await db.leads.find({"org_id": ORG_ID, "phone": phone}, {"_id": 0}).to_list(10)
    assert len(rows) == 1, f"harus tepat satu lead, ada {len(rows)}"
    return rows[0]


async def pesan_masuk(lead_id):
    """Pesan masuk di percakapan lead, urut waktu: yang dilihat sales di halaman lead dan Inbox."""
    convs = await db.conversations.find({"lead_id": lead_id}, {"_id": 0, "id": 1}).to_list(10)
    assert len(convs) <= 1, "percakapan lead tidak boleh terpecah"
    rows = await db.messages.find({"conversation_id": {"$in": [c["id"] for c in convs]}, "direction": "in"},
                                  {"_id": 0, "body": 1}).sort("created_at", 1).to_list(20)
    return [m["body"] for m in rows]


async def notif(lead_id):
    return await db.notifications.find({"related_entity_type": "lead", "related_entity_id": lead_id},
                                       {"_id": 0}).to_list(20)


async def gagal(phone):
    return await db.lead_capture_failures.count_documents({"payload.phone": phone})


async def tuakan(lead_id, hari):
    """Mundurkan waktu lead dan semua catatan tangkapannya, seolah kiriman lama terjadi `hari` hari lalu."""
    ts = (datetime.now(timezone.utc) - timedelta(days=hari)).isoformat()
    await db.leads.update_one({"id": lead_id}, {"$set": {"created_at": ts}})
    await db.lead_capture_events.update_many({"lead_id": lead_id}, {"$set": {"created_at": ts}})


# ------------------------------------------------------------------ pesan baru
async def test_new_message_is_recorded_on_the_same_lead(client, phone):
    _, a = await kirim(client, "web", phone, message="Minta demo 20 unit", campaign="juni")
    awal = await lead_of(phone)
    kode, b = await kirim(client, "web", phone, message="Minta demo lagi, 150 unit", campaign="desember")

    assert (kode, b["duplicate"], b["captured"], b["lead_id"]) == (200, True, True, a["lead_id"])
    kini = await lead_of(phone)
    assert await pesan_masuk(kini["id"]) == ["Minta demo 20 unit", "Minta demo lagi, 150 unit"]
    assert kini["last_touch"]["at"] > awal["last_touch"]["at"]
    assert (kini["last_touch"]["provider"], kini["last_touch"]["campaign"]) == ("website", "desember")
    for tetap in ("first_touch", "assigned_to", "stage"):
        assert kini[tetap] == awal[tetap], tetap
    conv = await db.conversations.find_one({"lead_id": kini["id"]})
    assert (conv["unread"], conv["last_direction"]) == (2, "in")
    riwayat = await db.activities.find({"entity_id": kini["id"]}, {"_id": 0, "body": 1}).to_list(20)
    assert any("150 unit" in r["body"] for r in riwayat)


async def test_owner_is_notified_without_a_second_lead_captured(client, phone):
    await kirim(client, "web", phone, message="Minta demo 20 unit")
    lead = await lead_of(phone)
    assert await notif(lead["id"]) == []
    await kirim(client, "web", phone, message="Minta demo lagi, 150 unit")

    rows = await notif(lead["id"])
    assert [r["user_email"] for r in rows] == [lead["assigned_to"]]
    assert "150 unit" in rows[0]["body"]
    # lead.captured kedua = template sapaan dan konversi iklan terkirim dua kali.
    assert await db.events.count_documents({"type": "lead.captured", "entity_id": lead["id"]}) == 1


async def test_changed_interest_with_same_text_is_new(client, phone):
    await kirim(client, "web", phone, message="Minta demo", interest="Tipe 36/72")
    await kirim(client, "web", phone, message="Minta demo", interest="Ruko")
    rows = await notif((await lead_of(phone))["id"])
    assert len(rows) == 1 and "Ruko" in rows[0]["body"]


async def test_lost_lead_stays_lost_but_owner_knows(client, phone):
    await kirim(client, "web", phone, message="Minta demo 20 unit")
    lead = await lead_of(phone)
    await db.leads.update_one({"id": lead["id"]}, {"$set": {"stage": "lost"}})
    await kirim(client, "web", phone, message="Minta demo lagi, 150 unit")
    assert (await lead_of(phone))["stage"] == "lost"
    assert len(await notif(lead["id"])) == 1


# ------------------------------------------------------------------ retry penyedia
async def test_identical_retry_leaves_no_trace(client, phone):
    for _ in range(3):
        await kirim(client, "web", phone, message="Minta demo 20 unit")
    lead = await lead_of(phone)
    assert (await pesan_masuk(lead["id"]), await notif(lead["id"])) == (["Minta demo 20 unit"], [])
    for _ in range(3):
        kode, d = await kirim(client, "web", phone, message="Minta demo lagi, 150 unit")
        assert (kode, d["duplicate"], d["lead_id"]) == (200, True, lead["id"])
    await kirim(client, "web", phone, message="Minta demo 20 unit")  # retry telat dari kiriman pertama
    assert await pesan_masuk(lead["id"]) == ["Minta demo 20 unit", "Minta demo lagi, 150 unit"]
    assert len(await notif(lead["id"])) == 1


async def test_concurrent_retry_of_first_capture(client, phone):
    hasil = await asyncio.gather(*[kirim(client, "web", phone, message="Minta demo 20 unit") for _ in range(4)])
    lead = await lead_of(phone)
    assert [k for k, _ in hasil] == [200] * 4
    assert sorted(d["duplicate"] for _, d in hasil) == [False, True, True, True]
    assert (await pesan_masuk(lead["id"]), await notif(lead["id"])) == (["Minta demo 20 unit"], [])
    assert await gagal(phone) == 0


async def test_concurrent_retry_of_new_message(client, phone):
    await kirim(client, "web", phone, message="Minta demo 20 unit")
    await asyncio.gather(*[kirim(client, "web", phone, message="Minta demo lagi, 150 unit") for _ in range(4)])
    lead = await lead_of(phone)
    assert await pesan_masuk(lead["id"]) == ["Minta demo 20 unit", "Minta demo lagi, 150 unit"]
    assert len(await notif(lead["id"])) == 1
    assert await gagal(phone) == 0


@pytest.mark.parametrize(("hari", "tercatat"), [(6, 0), (8, 1)])
async def test_same_text_counts_as_new_after_seven_days(client, phone, hari, tercatat):
    await kirim(client, "web", phone, message="Saya ingin demo")
    lead = await lead_of(phone)
    await tuakan(lead["id"], hari)
    await kirim(client, "web", phone, message="Saya ingin demo")
    assert len(await pesan_masuk(lead["id"])) == 1 + tercatat
    assert len(await notif(lead["id"])) == tercatat


async def test_event_processed_twice_notifies_once(client, phone):
    import engine
    await kirim(client, "web", phone, message="Minta demo 20 unit")
    await kirim(client, "web", phone, message="Minta demo lagi, 150 unit")
    lead = await lead_of(phone)
    ev = await db.events.find_one({"type": "lead.recaptured", "entity_id": lead["id"]})
    for h in engine.HANDLERS["lead.recaptured"]:
        await h(ev)
    assert len(await notif(lead["id"])) == 1


# ------------------------------------------------------------------ lintas kanal
async def test_lead_from_another_channel(client, phone):
    await kirim(client, "meta-lead", phone, message="Info harga")
    kode, d = await kirim(client, "web", phone, message="Minta demo 150 unit")
    lead = await lead_of(phone)
    assert (kode, d["duplicate"], d["lead_id"]) == (200, True, lead["id"])
    assert await pesan_masuk(lead["id"]) == ["Info harga", "Minta demo 150 unit"]
    assert (lead["first_touch"]["provider"], lead["last_touch"]["provider"]) == ("meta_ads", "website")
    assert len(await notif(lead["id"])) == 1
    assert await gagal(phone) == 0


async def test_manual_lead_without_conversation(client, phone):
    lid = new_id()
    await db.leads.insert_one({"id": lid, "org_id": ORG_ID, "name": "Lead Manual", "phone": phone, "source": "manual",
                               "stage": "nurturing", "assigned_to": "sales@sipro.co.id", "created_at": now_iso()})
    _, d = await kirim(client, "web", phone, message="Minta demo 150 unit")
    assert (d["duplicate"], d["lead_id"]) == (True, lid)
    assert await pesan_masuk(lid) == ["Minta demo 150 unit"]
    conv = await db.conversations.find_one({"lead_id": lid})
    assert (conv["owner"], conv["window_expires_at"]) == ("sales@sipro.co.id", None)
    assert [r["user_email"] for r in await notif(lid)] == ["sales@sipro.co.id"]


async def test_old_number_still_reaches_the_lead_after_sales_changed_it(client, phone):
    _, a = await kirim(client, "web", phone, message="Minta demo 20 unit")
    await db.leads.update_one({"id": a["lead_id"]}, {"$set": {"phone": phone + "9"}})
    _, b = await kirim(client, "web", phone, message="Minta demo lagi, 150 unit")
    assert (b["duplicate"], b["lead_id"]) == (True, a["lead_id"])
    assert await pesan_masuk(a["lead_id"]) == ["Minta demo 20 unit", "Minta demo lagi, 150 unit"]
    assert await db.leads.count_documents({"phone": phone}) == 0


async def test_first_submission_from_another_channel_counts_without_message(client, phone):
    """Formulir iklan Meta sering tanpa pesan; kiriman pertamanya tetap sentuhan baru, retry-nya tidak."""
    await kirim(client, "web", phone, message="Minta demo 20 unit")
    for _ in range(2):
        await kirim(client, "meta-lead", phone, campaign="cluster-a")
    lead = await lead_of(phone)
    assert (lead["last_touch"]["provider"], lead["last_touch"]["campaign"]) == ("meta_ads", "cluster-a")
    assert await pesan_masuk(lead["id"]) == ["Minta demo 20 unit"]
    assert len(await notif(lead["id"])) == 1


async def test_empty_submission_from_known_channel_is_ignored(client, phone):
    await kirim(client, "web", phone, message="Minta demo 20 unit")
    lead = await lead_of(phone)
    await tuakan(lead["id"], 30)
    sebelum = await lead_of(phone)
    _, d = await kirim(client, "web", phone)
    assert d["duplicate"] is True
    assert (await lead_of(phone), await notif(lead["id"])) == (sebelum, [])


async def test_lead_of_another_org_is_untouched(client, phone):
    asing = {"id": new_id(), "org_id": "org_lain_uji", "name": "Org Lain", "phone": phone, "stage": "nurturing",
             "assigned_to": "x@example.test", "created_at": now_iso()}
    await db.leads.insert_one(dict(asing))
    try:
        _, d = await kirim(client, "web", phone, message="Minta demo 20 unit")
        assert (d["duplicate"], (await lead_of(phone))["id"]) == (False, d["lead_id"])
        assert await db.leads.find_one({"id": asing["id"]}, {"_id": 0}) == asing
    finally:
        await db.leads.delete_one({"id": asing["id"]})


# ------------------------------------------------------------------ lead sudah dihapus (ADR 0019)
async def hapus(phone):
    import master_delete
    await master_delete.delete_lead(ORG_ID, await lead_of(phone))


async def test_deleted_lead_gets_a_new_lead(client, phone):
    _, a = await kirim(client, "web", phone, message="Minta demo 20 unit")
    await hapus(phone)
    kode, b = await kirim(client, "web", phone, message="Minta demo lagi, 150 unit")
    lead = await lead_of(phone)
    assert (kode, b["duplicate"], b["captured"], b["lead_id"]) == (200, False, True, lead["id"])
    assert lead["id"] != a["lead_id"]
    assert await pesan_masuk(lead["id"]) == ["Minta demo lagi, 150 unit"]
    assert await db.events.count_documents({"type": "lead.captured", "entity_id": lead["id"]}) == 1
    assert await gagal(phone) == 0

    _, c = await kirim(client, "web", phone, message="Jadi 200 unit")
    assert (c["duplicate"], c["lead_id"]) == (True, lead["id"])
    assert await pesan_masuk(lead["id"]) == ["Minta demo lagi, 150 unit", "Jadi 200 unit"]


async def test_lead_deleted_twice_gets_a_new_lead_each_time(client, phone):
    for unit in (20, 150, 200):
        _, d = await kirim(client, "web", phone, message=f"Minta demo {unit} unit")
        assert (d["duplicate"], d["lead_id"]) == (False, (await lead_of(phone))["id"])
        await hapus(phone)
    assert await gagal(phone) == 0


@pytest.mark.parametrize(("hari", "lead_baru"), [(6, 0), (8, 1)])
@pytest.mark.parametrize("pesan", ["Saya ingin demo", None])
async def test_retry_does_not_bring_a_deleted_lead_back(client, phone, pesan, hari, lead_baru):
    _, a = await kirim(client, "web", phone, message=pesan)
    await tuakan(a["lead_id"], hari)
    await hapus(phone)
    kode, d = await kirim(client, "web", phone, message=pesan)
    assert (kode, d["duplicate"]) == (200, not lead_baru)
    assert await db.leads.count_documents({"phone": phone}) == lead_baru


async def test_retry_from_another_channel_does_not_bring_a_deleted_lead_back(client, phone):
    await kirim(client, "meta-lead", phone, message="Info harga")
    await kirim(client, "web", phone, message="Minta demo 150 unit")
    await hapus(phone)
    _, d = await kirim(client, "web", phone, message="Minta demo 150 unit")
    assert d["duplicate"] is True
    assert await db.leads.count_documents({"phone": phone}) == 0


async def test_concurrent_submissions_after_deletion_make_one_lead(client, phone):
    await kirim(client, "web", phone, message="Minta demo 20 unit")
    await hapus(phone)
    hasil = await asyncio.gather(*[kirim(client, "web", phone, message="Minta demo 150 unit") for _ in range(4)])
    lead = await lead_of(phone)
    assert sorted(d["duplicate"] for _, d in hasil) == [False, True, True, True]
    assert {d["lead_id"] for _, d in hasil} == {lead["id"]}
    assert (await pesan_masuk(lead["id"]), await notif(lead["id"])) == (["Minta demo 150 unit"], [])
    assert await gagal(phone) == 0


# ------------------------------------------------------------------ penerima notifikasi
@pytest.mark.parametrize("pemilik", ["nonaktif", "kosong"])
async def test_sales_manager_is_notified_when_owner_cannot(client, phone, pemilik):
    await kirim(client, "web", phone, message="Minta demo 20 unit")
    lead = await lead_of(phone)
    email = lead["assigned_to"]
    if pemilik == "kosong":
        await db.leads.update_one({"id": lead["id"]}, {"$set": {"assigned_to": None}})
    else:
        await db.users.update_one({"email": email}, {"$set": {"is_active": False}})
    try:
        await kirim(client, "web", phone, message="Minta demo lagi, 150 unit")
    finally:
        await db.users.update_one({"email": email}, {"$set": {"is_active": True}})
    managers = {u["email"] async for u in db.users.find(
        {"org_id": ORG_ID, "role": "sales_manager", "is_active": {"$ne": False}})}
    assert managers
    assert {r["user_email"] for r in await notif(lead["id"])} == managers


# ------------------------------------------------------------------ gagal di tengah
@pytest.mark.parametrize(("fungsi", "gagal_ke"), [("add_activity", 1), ("emit", 1), ("emit", 2)])
async def test_failure_midway_is_retried_without_double_record(client, phone, monkeypatch, fungsi, gagal_ke):
    import capture_failures
    import lead_recapture
    await kirim(client, "web", phone, message="Minta demo 20 unit")
    lead = await lead_of(phone)
    asli, panggilan = getattr(lead_recapture, fungsi), []

    async def rusak(*a, **k):
        panggilan.append(1)
        if len(panggilan) == gagal_ke:
            raise RuntimeError("gangguan uji")
        return await asli(*a, **k)
    monkeypatch.setattr(lead_recapture, fungsi, rusak)

    kode, d = await kirim(client, "web", phone, message="Minta demo lagi, 150 unit")
    assert (kode, d["captured"]) == (202, False)
    assert (await pesan_masuk(lead["id"]), await notif(lead["id"])) == (["Minta demo 20 unit"], [])

    await capture_failures.auto_retry_tick()
    assert await pesan_masuk(lead["id"]) == ["Minta demo 20 unit", "Minta demo lagi, 150 unit"]
    assert len(await notif(lead["id"])) == 1
    aktivitas = await db.activities.count_documents({"entity_id": lead["id"], "body": {"$regex": "150 unit"}})
    assert aktivitas == 1

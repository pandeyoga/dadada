"""Kontak WhatsApp yang lead-nya sudah dihapus bisa dijadikan lead lagi (ADR 0020, 0021)."""
import asyncio
import secrets

import pytest
import seed
import settings_store
import wa_inbound
from db import ORG_ID, db

pytestmark = pytest.mark.usefixtures("client")


@pytest.fixture
def phone():
    return "+62814" + "".join(str(secrets.randbelow(10)) for _ in range(8))


class Layar:
    """Tindakan staf di layar Kontak WA dan Inbox, lewat API yang dipakai layarnya."""

    def __init__(self, client, headers, phone):
        self.client, self.headers, self.phone = client, headers, phone

    async def _post(self, path, **body):
        r = await self.client.post(f"/api/wa/{path}", json=body, headers=self.headers)
        assert r.status_code == 200, r.text
        return r.json()["data"]

    async def impor(self):
        await self._post("contacts/import", text=self.phone)

    async def pesan(self, teks):
        return (await self._post("simulate/inbound", phone=self.phone, name="Kontak Uji", message=teks))["result"]

    async def jadikan_lead(self, **target):
        target = target or {"ids": [(await self.kontak())["id"]]}
        d = await self._post("contacts/capture", **target)
        assert d["errors"] == []
        return d["created"]

    async def kontak(self):
        r = await self.client.get("/api/wa/contacts", params={"q": self.phone}, headers=self.headers)
        rows = r.json()["data"]
        assert len(rows) == 1
        return rows[0]

    async def lead(self):
        rows = await db.leads.find({"org_id": ORG_ID, "phone": self.phone}, {"_id": 0}).to_list(5)
        assert len(rows) <= 1
        return rows[0] if rows else None

    async def hapus_lead(self):
        lead = await self.lead()
        r = await self.client.delete(f"/api/leads/{lead['id']}", headers=self.headers)
        assert r.status_code == 200, r.text
        return lead["id"]


@pytest.fixture
async def layar(client, login, auth, phone):
    headers = auth(await login(seed.SUPERADMIN_EMAIL))
    client.cookies.clear()
    return Layar(client, headers, phone)


@pytest.fixture
async def tangkap_otomatis():
    await settings_store.set_value("wa.auto_capture_lead", True, actor="uji", reason="uji")
    yield
    await settings_store.reset("wa.auto_capture_lead", actor="uji")


async def test_contact_of_a_deleted_lead_becomes_a_new_lead(layar):
    await layar.impor()
    assert await layar.jadikan_lead() == 1
    lama = await layar.hapus_lead()
    assert (await layar.kontak())["lead_gone"] is True

    assert await layar.jadikan_lead() == 1
    lead, kontak = await layar.lead(), await layar.kontak()
    assert lead["id"] != lama
    assert (kontak["status"], kontak["lead_id"], kontak["lead_gone"]) == ("captured", lead["id"], False)
    assert await db.events.count_documents({"type": "lead.captured", "entity_id": lead["id"]}) == 1


async def test_contact_with_a_living_lead_is_left_alone(layar):
    await layar.impor()
    await layar.jadikan_lead()
    lead, semula = await layar.lead(), await layar.kontak()
    assert semula["lead_gone"] is False
    assert await layar.jadikan_lead() == 0
    assert await layar.kontak() == semula
    # Nomor lead diganti sales: leadnya masih ada, jadi kontaknya tidak boleh menjadi lead kedua.
    await db.leads.update_one({"id": lead["id"]}, {"$set": {"phone": layar.phone[:-1] + "x"}})
    assert await layar.jadikan_lead() == 0
    assert (await layar.lead(), await layar.kontak()) == (None, semula)


async def test_capture_all_does_not_bring_deleted_leads_back(layar):
    await layar.impor()
    await layar.jadikan_lead()
    await layar.hapus_lead()
    menunggu = Layar(layar.client, layar.headers, layar.phone[:-2] + str((int(layar.phone[-2:]) + 1) % 100).zfill(2))
    await menunggu.impor()
    await layar.jadikan_lead(all_new=True)
    assert await menunggu.lead()
    assert await layar.lead() is None


async def test_capture_all_leaves_skipped_contacts_alone(layar):
    """Tombolnya menyebut "kontak berstatus Menunggu"; yang dilewati staf tetap dilewati (ADR 0021)."""
    await layar.impor()
    await layar._post(f"contacts/{(await layar.kontak())['id']}/skip", reason="Bukan calon pembeli")
    semula = await layar.kontak()
    await layar.jadikan_lead(all_new=True)
    assert (await layar.lead(), await layar.kontak()) == (None, semula)

    assert await layar.jadikan_lead(phones=[layar.phone]) == 1  # dipilih langsung: staf berubah pikiran
    assert await layar.lead()


@pytest.mark.parametrize("cara", ["restore", "impor ulang"])
async def test_contact_put_back_in_the_queue_becomes_a_new_lead(layar, cara):
    await layar.impor()
    await layar.jadikan_lead()
    await layar.hapus_lead()
    cid = (await layar.kontak())["id"]
    if cara == "restore":
        await layar._post(f"contacts/{cid}/restore")
    else:
        await layar.client.delete(f"/api/wa/contacts/{cid}", headers=layar.headers)
        await layar.impor()
    assert await layar.jadikan_lead() == 1
    assert await layar.lead()


async def test_linked_contact_loses_the_deleted_leads_name(layar):
    await layar.client.post("/api/webhooks/web", json={"name": "Lead Lama", "phone": layar.phone, "message": "Halo"})
    await layar.impor()
    await layar._post("contacts/capture", ids=[(await layar.kontak())["id"]], policy_lead="link")
    assert (await layar.kontak())["match_lead_name"] == "Lead Lama"
    await layar.hapus_lead()
    assert await layar.jadikan_lead() == 1
    kontak = await layar.kontak()
    assert (kontak["status"], kontak["match_lead_id"], kontak["match_lead_name"]) == ("captured", None, None)
    r = await layar.client.get("/api/wa/contacts", params={"q": layar.phone, "dup": "lead"}, headers=layar.headers)
    assert r.json()["data"] == []


async def test_new_message_puts_the_contact_back_in_the_queue(layar):
    await layar.pesan("Halo")
    await layar.jadikan_lead()
    await layar.hapus_lead()
    assert (await layar.pesan("Halo lagi, 150 unit"))["captured"] is False
    kontak = await layar.kontak()
    assert (kontak["status"], kontak["lead_id"], kontak["first_message"]) == ("new", None, "Halo lagi, 150 unit")

    assert await layar.jadikan_lead(phones=[layar.phone]) == 1  # tombol "Jadikan lead" di Inbox
    lead = await layar.lead()
    assert lead["notes"] == "Halo lagi, 150 unit"
    convs = await db.conversations.find({"contact_phone": layar.phone}).to_list(5)
    assert [c["lead_id"] for c in convs] == [lead["id"]]
    pesan = await db.messages.find({"conversation_id": convs[0]["id"], "direction": "in"}).to_list(5)
    assert [m["body"] for m in pesan] == ["Halo lagi, 150 unit"]


async def test_new_message_links_the_contact_to_the_replacement_lead(layar):
    await layar.pesan("Halo")
    await layar.jadikan_lead()
    await layar.hapus_lead()
    await layar.client.post("/api/webhooks/web", json={"name": "Calon Uji", "phone": layar.phone, "message": "Demo"})
    await layar.pesan("Saya sudah isi formulir")
    kontak = await layar.kontak()
    assert (kontak["status"], kontak["lead_id"]) == ("linked", (await layar.lead())["id"])


@pytest.mark.usefixtures("tangkap_otomatis")
async def test_auto_capture_makes_a_new_lead_but_a_webhook_retry_does_not(layar):
    def payload(teks):
        return wa_inbound.build_meta_payload(phone=layar.phone, name="Kontak Uji", text=teks)

    pertama = payload("Halo")
    await wa_inbound.process_meta_payload(pertama, ORG_ID, mode="simulation")
    lama = await layar.hapus_lead()
    await wa_inbound.process_meta_payload(pertama, ORG_ID, mode="simulation")  # retry Meta: id pesan sama
    assert await layar.lead() is None

    await wa_inbound.process_meta_payload(payload("Halo"), ORG_ID, mode="simulation")  # pesan baru, isi sama
    lead = await layar.lead()
    assert lead and lead["id"] != lama


async def test_two_staff_capturing_at_once_make_one_lead(layar):
    await layar.pesan("Halo")
    await layar.jadikan_lead()
    await layar.hapus_lead()
    cid = (await layar.kontak())["id"]
    hasil = await asyncio.gather(*[layar.jadikan_lead(ids=[cid]) for _ in range(3)])
    assert sum(hasil) == 1
    assert (await layar.kontak())["lead_id"] == (await layar.lead())["id"]

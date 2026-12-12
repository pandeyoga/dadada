#!/usr/bin/env python3
"""verify_ai.py — gate invarian Estora AI tahap 1 (in-process, FakeClaude, tanpa jaringan/kunci API).

Sebelas invarian yang tidak boleh rusak diam-diam:
  1. AI tidak mengubah koleksi bisnis tanpa `ai_actions` berstatus `executed` (usulan hanya pending).
  2. Tidak ada pesan `channel: "unofficial"` dari AI otomatis (`ai-auto` / ai_generated).
  3. Anggaran `stop` -> 0 balasan otomatis (dan 0 panggilan model).
  4. Data `wa_self` tidak pernah lintas kontak (pembeli lain ditolak; tak terverifikasi tak punya alatnya).
  5. Setiap `ai_actions` yang `executed` punya entri audit (`ai_action_executed`, meta.action_id).
  6. Setiap `ai_actions` kanal `portal` yang `executed` dieksekusi pemiliknya (owner_id == executed_by),
     bukan staf, dan audit-nya mencatat pembeli (bukan token staf).
  7. Tidak ada panggilan model maupun `ai_usage` kanal `portal` saat `ai.portal_enabled` mati (FakeClaude gate
     mencatat biaya lewat `budget.record_usage` seperti LiveClaude, jadi hitungan ai_usage-nya tidak hampa).
  8. Tiket `kind: "pertanyaan_chat"` tidak terhitung di statistik komplain.
  9. Tidak ada `ai_kpr_prechecks` bersumber `wa` dari kontak tanpa opt-in `documents`.
 10. `construction_phases` / `budget_items` tidak berubah oleh AI (analisis foto, penjaga anggaran, briefing)
     tanpa `ai_actions` berstatus `executed`.
 11. Percakapan briefing hanya dimiliki penerimanya, dan faktanya tidak memuat bagian yang 403 bagi penerima.

Butuh MongoDB lokal: `MONGO_URL=mongodb://127.0.0.1:27017 python3 scripts/verify_ai.py`.
DB `estora_ai_gate_<pid>` (unik per proses, jadi run paralel tidak bertabrakan) di-drop di awal dan akhir. Exit 0 = PASSED, 1 = FAILED.
Tanpa MONGO_URL gate DILEWATI (bukan lulus): pesan "SKIPPED" + exit 3; `run_all_gates.sh` menampilkannya
sebagai SKIP (tidak dihitung lulus) supaya tidak ada yang mengira invarian AI sudah diperiksa.
"""
import asyncio
import base64
import hashlib
import json
import os
import secrets
import sys
from pathlib import Path

# Env harus diset SEBELUM `server`/`db` diimpor (sama seperti backend/tests_ai/conftest.py).
SKIP_EXIT = 3
if not os.environ.get("MONGO_URL"):
    print("verify_ai: SKIPPED — MONGO_URL tidak diset, invarian AI TIDAK diperiksa. "
          "Jalankan: MONGO_URL=mongodb://127.0.0.1:27017 python3 scripts/verify_ai.py")
    sys.exit(SKIP_EXIT)
DB_NAME = f"estora_ai_gate_{os.getpid()}"
os.environ["DB_NAME"] = DB_NAME
os.environ.setdefault("JWT_SECRET", secrets.token_urlsafe(48))
os.environ.setdefault("SUPERADMIN_PASSWORD", secrets.token_urlsafe(18))
os.environ.setdefault("DEMO_USER_PASSWORD", secrets.token_urlsafe(18))
os.environ["SEED_DEMO_USERS"] = "true"
os.environ["AI_WORKER"] = "off"
os.environ.setdefault("STORAGE_PROVIDER", "mongo")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import logging  # noqa: E402

import httpx  # noqa: E402

logging.disable(logging.INFO)
logging.getLogger("estora.ai.budget_guard").setLevel(logging.CRITICAL)  # narasi gagal -> templat (disengaja di gate)
FAILS: list = []
ALL = ("stok_harga", "simulasi_kpr", "lokasi_fasilitas", "jadwal_survei", "berkas_kpr",
       "tagihan_pembayaran", "progres_serah_terima", "komplain", "sapaan_umum")
BUSINESS = ("leads", "appointments", "complaints", "units", "contracts", "customers", "invoices", "payments")


def check(inv: int, cond: bool, msg: str):
    print(f"  {'ok  ' if cond else 'FAIL'}  [{inv}] {msg}")
    if not cond:
        FAILS.append(f"[{inv}] {msg}")


async def main():
    import seed
    import server
    import settings_store as ss
    import wa_channels
    from ai import actions, agent, budget, conversations, drafts, wa_agent
    from ai.client import set_override
    from ai.fake import FakeClaude
    from ai.tools import catalog, registry  # noqa: F401
    from ai.tools.registry import ToolContext
    from core_utils import due_in, new_id, now_iso
    from db import client as mongo, db, ORG_ID

    await mongo.drop_database(DB_NAME)
    async with server.app.router.lifespan_context(server.app):
        http = httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://gate")
        r = await http.post("/api/auth/login", json={"email": "owner@sipro.co.id", "password": os.environ["DEMO_USER_PASSWORD"]})
        assert r.status_code == 200, r.text
        tok = r.json()["access_token"]
        hdr = {"Authorization": f"Bearer {tok}"}
        owner = await db.users.find_one({"email": "owner@sipro.co.id"}, {"_id": 0, "password_hash": 0})

        async def fingerprint(names):
            out = {}
            for n in names:
                rows = await db[n].find({}, {"_id": 0}).sort("id", 1).to_list(5000)
                out[n] = hashlib.sha256(json.dumps(rows, sort_keys=True, default=str).encode()).hexdigest()
            return out

        def script_tool(name, inp, tid):
            return [{"content": [{"type": "tool_use", "id": tid, "name": name, "input": inp}], "stop_reason": "tool_use"},
                    {"content": [{"type": "text", "text": "Usulan dibuat."}]}]

        # ------------------------------------------------ 1 & 5: aksi hanya lewat ai_actions executed + audit
        print("Invarian 1 & 5 — aksi AI hanya berlaku setelah persetujuan, dan beraudit")
        lead = (await http.post("/api/leads", headers=hdr, json={"name": "Lead Gate", "phone": "081290001234", "source": "manual"})).json()["data"]
        ctx = ToolContext(org_id=ORG_ID, user=owner, token=tok)
        before = await fingerprint(BUSINESS)
        act_before = await db.activities.count_documents({})
        proposals = []
        for tool, inp in (("catat_catatan_lead", {"lead_id": lead["id"], "catatan": "Catatan gate"}),
                          ("ubah_tahap_lead", {"lead_id": lead["id"], "tahap_baru": "nurturing", "alasan": "gate"})):
            conv = await conversations.create(ORG_ID, owner["id"], role="copilot")
            ctx.conversation_id = conv["id"]
            set_override(FakeClaude(script_tool(tool, inp, "toolu_" + new_id()[:8])))
            ev = [e async for e in agent.run_turn(ctx, conv["id"], [{"type": "text", "text": "usulkan"}])]
            proposals += [e["action"] for e in ev if e["type"] == "action_proposed"]
        check(1, len(proposals) == 2 and all(p["status"] == "pending" for p in proposals), "dua usulan lahir berstatus pending")
        after = await fingerprint(BUSINESS)
        check(1, before == after and await db.activities.count_documents({}) == act_before,
              "koleksi bisnis & aktivitas tidak berubah selama usulan belum disetujui")
        res = await actions.approve(proposals[0]["id"], owner, tok)
        check(1, res["status"] == "executed", "usulan yang disetujui berstatus executed")
        notes = await db.activities.count_documents({"entity_id": lead["id"], "body": "Catatan gate"})
        check(1, notes == 1, "perubahan bisnis muncul tepat sekali setelah executed")
        cur = (await http.get(f"/api/leads/{lead['id']}", headers=hdr)).json()["data"]
        check(1, cur["stage"] == "acquisition" and (await actions.get(proposals[1]["id"]))["status"] == "pending",
              "usulan lain yang belum disetujui tidak berefek (tahap lead tetap)")
        executed = await db.ai_actions.find({"status": "executed"}, {"_id": 0}).to_list(500)
        check(5, len(executed) >= 1, "ada aksi executed untuk diperiksa")
        for a in executed:
            log = await db.audit_logs.find_one({"action": "ai_action_executed", "meta.action_id": a["id"]})
            check(5, bool(log) and log["meta"].get("actor_type") == "ai" and bool(log["meta"].get("approved_by")),
                  f"aksi {a['id'][:8]} executed punya audit (aktor AI + penyetuju)")

        # ------------------------------------------------ helper WA
        phone_n = [0]

        async def wa_job(body="Harga unit tipe 36 berapa?", channel="cloud"):
            phone_n[0] += 1
            phone = f"+6281277{phone_n[0]:06d}"
            conv_ = {"id": new_id(), "org_id": ORG_ID, "channel": "whatsapp", "contact_phone": phone, "contact_name": "Gate",
                     "lead_id": None, "owner": None, "status": "new", "mode": "simulation", "unread": 1,
                     "window_expires_at": due_in(hours=24), "created_at": now_iso(), "updated_at": now_iso()}
            await db.conversations.insert_one(dict(conv_))
            m = {"id": new_id(), "org_id": ORG_ID, "conversation_id": conv_["id"], "direction": "in", "body": body,
                 "sender": "contact", "channel": channel, "created_at": now_iso()}
            await db.messages.insert_one(dict(m))
            from ai import consent
            await consent.mark_noticed(ORG_ID, phone)
            return conv_, {"id": new_id(), "org_id": ORG_ID, "conversation_id": conv_["id"], "message_id": m["id"], "phone": phone}

        def tri(cat):
            return {"content": [{"type": "text", "text": json.dumps({"category": cat, "intent": "tanya", "objections": [],
                                                                      "sentiment": "netral", "confidence": 0.9})}]}

        def txt(t):
            return {"content": [{"type": "text", "text": t}]}

        from ai import config as ai_config
        real_settings = ai_config.get_ai_settings

        async def live_settings(org_id=ORG_ID):  # kirim otomatis hanya di mode efektif live (FakeClaude tetap dipakai)
            return {**(await real_settings(org_id)), "effective_mode": "live"}

        async def auto_ready():
            ai_config.get_ai_settings = live_settings
            await ss.set_value("ai.category_modes", {**{c: "draft" for c in ALL}, "stok_harga": "auto"},
                               actor="gate", reason="gate", org_id=ORG_ID)
            await db.ai_drafts.delete_many({"org_id": ORG_ID})
            for _ in range(50):
                await db.ai_drafts.insert_one({"id": new_id(), "org_id": ORG_ID, "category": "stok_harga", "status": "sent", "text": "x",
                                               "correct": True, "outcome_at": now_iso(), "at": now_iso()})

        wa_before = await fingerprint(BUSINESS)
        # ------------------------------------------------ 2: tidak ada auto-send lewat kanal tidak resmi
        print("Invarian 2 — balasan otomatis tidak pernah lewat kanal tidak resmi")
        await auto_ready()
        ai_config.get_ai_settings = real_settings  # mode simulasi: syarat lain terpenuhi tetap hanya draf
        conv0, job0 = await wa_job(channel="cloud")
        set_override(FakeClaude([tri("stok_harga"), txt("Tipe 36 tersedia.")]))
        r0 = await wa_agent.process_job(job0)
        check(2, r0["status"] == "draft" and not await db.messages.count_documents({"conversation_id": conv0["id"], "direction": "out"}),
              "mode simulasi -> tidak pernah kirim otomatis ke pelanggan")
        await auto_ready()
        conv1, job1 = await wa_job(channel="cloud")
        set_override(FakeClaude([tri("stok_harga"), txt("Tipe 36 tersedia.")]))
        r1 = await wa_agent.process_job(job1)
        check(2, r1["status"] == "auto_sent", "kontrol: kanal resmi + syarat terpenuhi -> terkirim otomatis (gate tidak hampa)")
        # Kanal tidak resmi DIAKTIFKAN penuh (kredensial + opt-in) supaya satu-satunya pengaman adalah aturan AI.
        import wa_gateway as gw
        calls = []

        def handler(request):
            calls.append(request)
            return httpx.Response(200, json={"id": f"gw-{len(calls)}"})
        wa_channels.TRANSPORT = httpx.MockTransport(handler)
        await wa_channels.save_unofficial_config(ORG_ID, {"enabled": True, "base_url": "https://gw.example.test", "token": "tok-gate",
                                                          "send_path": "/send", "webhook_secret": "gate-secret-0123456789",
                                                          "hourly_limit": 50,
                                                          "payload_template": '{"number": "{to}", "message": "{text}"}'}, actor="gate")
        conv2, job2 = await wa_job("Harga tipe 45?", channel="unofficial")
        await db.ai_consents.update_one({"org_id": ORG_ID, "phone": gw.valid_phone(job2["phone"])},
                                        {"$set": {"optins": {"unofficial": True}}}, upsert=True)
        set_override(FakeClaude([tri("stok_harga"), txt("Tipe 45 tersedia.")]))
        r2 = await wa_agent.process_job(job2)
        check(2, r2["status"] == "draft", f"kanal tidak resmi -> hanya draf (status={r2['status']})")
        try:
            await drafts.dispatch(ORG_ID, conv2["id"], "tes", actor="ai-auto")
            refused = False
        except drafts.DraftError:
            refused = True
        check(2, refused and not calls, "dispatch(actor=ai-auto) pada kanal tidak resmi ditolak")
        blocked = await wa_channels.send_unofficial(ORG_ID, job2["phone"], "tes", actor="ai-auto", ai_generated=True,
                                                    conversation_id=conv2["id"])
        check(2, not calls, "tidak ada permintaan HTTP ke gateway tidak resmi dari jalur AI otomatis")
        check(2, blocked.get("status") in ("blocked", "rate_limited", "failed"), "send_unofficial(ai_generated) ditolak")
        human = await wa_channels.send_unofficial(ORG_ID, job2["phone"], "halo", actor="sales@sipro.co.id", ai_generated=False,
                                                  conversation_id=conv2["id"])
        check(2, human.get("status") == "sent" and len(calls) == 1, "kontrol: balasan MANUSIA lewat kanal tidak resmi tetap bisa (gate tidak hampa)")
        wa_channels.TRANSPORT = None
        bad = await db.messages.count_documents({"channel": "unofficial", "direction": "out",
                                                 "$or": [{"sender": "ai-auto"}, {"ai_generated": True}],
                                                 "status": {"$nin": ["blocked", "rate_limited", "failed"]}})
        check(2, bad == 0, "tidak ada satu pun pesan keluar unofficial dari AI otomatis yang terkirim")
        # ------------------------------------------------ 3: anggaran stop
        print("Invarian 3 — anggaran stop -> 0 balasan otomatis")
        await auto_ready()
        real = budget.budget_state

        async def stop(org_id=None):
            return {"state": "stop", "spent_idr": 2, "limit_idr": 1, "pct": 200}
        budget.budget_state = stop
        try:
            conv3, job3 = await wa_job()
            fake = FakeClaude([tri("stok_harga"), txt("x")])
            set_override(fake)
            r3 = await wa_agent.process_job(job3)
            ok_allowed, _why = await wa_agent._auto_allowed(ORG_ID, conv3["id"], "stok_harga", "auto", [], [])
        finally:
            budget.budget_state = real
        check(3, r3["status"] == "budget_stop" and not fake.calls, "tugas dihentikan tanpa memanggil model")
        check(3, await db.messages.count_documents({"conversation_id": conv3["id"], "direction": "out"}) == 0, "0 pesan keluar")
        check(3, ok_allowed is False, "pintu auto menolak saat anggaran stop")

        # ------------------------------------------------ 4: wa_self tidak lintas kontak
        print("Invarian 4 — data wa_self hanya milik kontak terverifikasi")
        wa_ctx = ToolContext(org_id=ORG_ID, user={}, token="x", channel="wa", verified=True,
                             contact={"phone": "0811", "lead_id": None, "buyer_customer_id": "cA"})
        for tool in ("tagihan_pembeli", "status_kpr_kontrak", "progres_unit", "daftar_komplain"):
            rr = await registry.run(wa_ctx, tool, {"customer_id": "cB"})
            check(4, rr["ok"] is False, f"{tool}: customer_id pembeli lain ditolak")
        un = ToolContext(org_id=ORG_ID, user={}, token="x", channel="wa", verified=False,
                         contact={"phone": "0811", "buyer_customer_id": "cA"})
        names = {t.name for t in registry.tools_for(un)}
        check(4, not ({"tagihan_pembeli", "progres_unit", "status_kpr_kontrak", "api_get", "cari_endpoint"} & names),
              "kontak tak terverifikasi tidak diberi alat data pribadi/umum")
        rr = await registry.run(un, "tagihan_pembeli", {})
        check(4, rr["ok"] is False, "alat wa_self ditolak saat belum terverifikasi")

        check(1, await fingerprint(BUSINESS) == wa_before, "alur agen WA (draf/otomatis/anggaran) tidak mengubah koleksi bisnis")
        # ------------------------------------------------ 6-8: agen portal (Tanya Estora)
        print("Invarian 6-8 — agen portal: aksi oleh pemilik, saklar mati = tanpa biaya, tiket chat di luar statistik")
        from portal_security import create_portal_token
        phone = "+628139990001"
        lead_id, cust_id, deal_id, unit_id = new_id(), new_id(), new_id(), new_id()
        await db.leads.insert_one({"id": lead_id, "org_id": ORG_ID, "name": "Pembeli Gate", "phone": phone, "created_at": now_iso()})
        await db.customers.insert_one({"id": cust_id, "org_id": ORG_ID, "name": "Pembeli Gate", "phone": phone, "lead_id": lead_id,
                                       "created_at": now_iso()})
        await db.units.insert_one({"id": unit_id, "org_id": ORG_ID, "code": "GATE-1", "type": "36", "project_id": "proj-gate",
                                   "status": "sold", "price": 500_000_000})
        await db.deals.insert_one({"id": deal_id, "org_id": ORG_ID, "lead_id": lead_id, "customer_id": cust_id, "unit_id": unit_id,
                                   "project_id": "proj-gate", "status": "booked", "price": 500_000_000,
                                   "assigned_to": "sales@sipro.co.id", "created_at": now_iso()})
        pu = {"id": new_id(), "org_id": ORG_ID, "is_active": True, "customer_id": cust_id, "lead_id": None,
              "name": "Pembeli Gate", "phone": phone, "email": None, "created_at": now_iso()}
        await db.portal_users.insert_one(dict(pu))
        ptok = create_portal_token(pu)
        phdr = {"Authorization": f"Bearer {ptok}"}
        portal_usage = {"org_id": ORG_ID, "context.channel": "portal"}
        from ai import budget as ai_budget

        class MeteredFake(FakeClaude):
            """FakeClaude yang mencatat biaya seperti LiveClaude (`budget.record_usage` per panggilan)."""
            async def turn(self, **kw):
                resp = await super().turn(**kw)
                await ai_budget.record_usage(ORG_ID, model=kw["model"], usage={"input_tokens": 100, "output_tokens": 20},
                                             context=kw.get("context") or {})
                return resp

        await ss.set_value("ai.portal_enabled", False, actor="gate", reason="gate", org_id=ORG_ID)
        rr = await http.post("/api/portal/ai/conversations", headers=phdr)
        check(7, rr.status_code == 403, "saklar portal mati -> percakapan baru ditolak (403)")
        set_override(MeteredFake([]))
        check(7, await db.ai_usage.count_documents(portal_usage) == 0, "saklar mati -> 0 baris ai_usage kanal portal")

        await ss.set_value("ai.portal_enabled", True, actor="gate", reason="gate", org_id=ORG_ID)
        pc = (await http.post("/api/portal/ai/conversations", headers=phdr)).json()["data"]["id"]
        on_fake = MeteredFake([tri("lainnya_tidak_yakin"), txt("Halo, ada yang bisa dibantu?")])
        set_override(on_fake)
        await http.post(f"/api/portal/ai/conversations/{pc}/messages", headers=phdr, json={"text": "Halo apa kabar hari ini"})
        check(7, len(on_fake.calls) > 0 and await db.ai_usage.count_documents(portal_usage) > 0,
              "kontrol: saklar menyala -> model dipanggil dan biayanya tercatat di ai_usage kanal portal (gate tidak hampa)")
        await ss.set_value("ai.portal_enabled", False, actor="gate", reason="gate", org_id=ORG_ID)
        n_usage = await db.ai_usage.count_documents(portal_usage)
        off_fake = MeteredFake([tri("lainnya_tidak_yakin"), txt("tidak boleh")])
        set_override(off_fake)
        rr = await http.post(f"/api/portal/ai/conversations/{pc}/messages", headers=phdr, json={"text": "Halo lagi"})
        check(7, rr.status_code == 403 and not off_fake.calls and await db.ai_usage.count_documents(portal_usage) == n_usage,
              "saklar dimatikan lagi -> pesan ditolak, 0 panggilan model, tidak ada baris ai_usage portal baru")
        await ss.set_value("ai.portal_enabled", True, actor="gate", reason="gate", org_id=ORG_ID)

        pctx = ToolContext(org_id=ORG_ID, user=pu, token=ptok, channel="portal", conversation_id=pc, verified=True, role="buyer_cs")
        prop = await registry.run(pctx, "buat_komplain", {"deal_id": deal_id, "kategori": "konstruksi", "subjek": "Atap bocor gate",
                                                          "pesan": "Atap bocor saat hujan deras."})
        aid = prop["data"]["action_id"]
        cf = await http.post(f"/api/portal/ai/actions/{aid}/confirm", headers=phdr)
        check(6, cf.status_code == 200, "pembeli mengonfirmasi usulan komplain miliknya")
        staff_ids = {u["id"] for u in await db.users.find({"org_id": ORG_ID}, {"id": 1}).to_list(500)}
        pexec = await db.ai_actions.find({"channel": "portal", "status": "executed"}, {"_id": 0}).to_list(500)
        check(6, len(pexec) >= 1, "ada aksi portal executed untuk diperiksa")
        for a in pexec:
            audit = await db.audit_logs.find_one({"action": "ai_action_executed", "meta.action_id": a["id"]}) or {}
            meta = audit.get("meta", {})
            check(6, a.get("owner_id") == a.get("executed_by") and a["executed_by"] not in staff_ids
                  and meta.get("portal_user_id") == a.get("owner_id"),
                  f"aksi portal {a['id'][:8]} dieksekusi pemiliknya (bukan staf), audit mencatat pembeli")

        chat_before = await db.complaints.count_documents({"org_id": ORG_ID, "kind": "pertanyaan_chat"})
        set_override(FakeClaude([]))
        await http.post(f"/api/portal/ai/conversations/{pc}/messages", headers=phdr, json={"text": "Bicara dengan CS"})
        chat_after = await db.complaints.count_documents({"org_id": ORG_ID, "kind": "pertanyaan_chat"})
        non_chat = await db.complaints.count_documents({"org_id": ORG_ID, "kind": {"$ne": "pertanyaan_chat"}})
        check(8, chat_after > chat_before, "kontrol: serah ke CS melahirkan tiket pertanyaan_chat (gate tidak hampa)")
        st = (await http.get("/api/complaints/stats", headers=hdr)).json()["data"]
        lst = (await http.get("/api/complaints", headers=hdr, params={"limit": 200})).json()
        check(8, st["total"] == non_chat and lst["counts"]["total"] == non_chat,
              f"statistik komplain ({st['total']}) hanya menghitung komplain asli ({non_chat}), bukan {chat_after} tiket chat")
        await ss.set_value("ai.portal_enabled", False, actor="gate", reason="gate", org_id=ORG_ID)
        set_override(None)

        # ------------------------------------------------ 9-11: operasi AI (tahap 2b-2e)
        print("Invarian 9 — berkas KPR dari WA hanya diperiksa bila kontak memberi opt-in documents")
        import storage
        from ai import briefing, budget_guard, consent, photo_progress
        PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
        await ss.set_value("ai.kpr_precheck_enabled", True, actor="gate", reason="gate", org_id=ORG_ID)

        async def image_job(conv_, phone_):
            f = await storage.save_file(data=PNG, filename="ktp-contoh.png", content_type="image/png", org_id=ORG_ID,
                                        owner_type="kpr_precheck", owner_id="gate", uploaded_by="gate", tag="kpr_precheck",
                                        optimize=False)
            m = {"id": new_id(), "org_id": ORG_ID, "conversation_id": conv_["id"], "direction": "in", "body": "Berkas KPR: KTP saya",
                 "mtype": "image", "media": {"type": "image", "mime_type": "image/png", "file_id": f["id"]},
                 "sender": "contact", "channel": "cloud", "created_at": now_iso()}
            await db.messages.insert_one(dict(m))
            return {"id": new_id(), "org_id": ORG_ID, "conversation_id": conv_["id"], "message_id": m["id"], "phone": phone_}

        def kpr_reply():
            return {"content": [{"type": "text", "text": json.dumps({"documents": [
                {"berkas": 1, "jenis": "ktp", "terbaca": True, "nama": "Nama Contoh", "nik": "", "nomor_rekening": "",
                 "periode": "", "berlaku_sampai": "", "masalah": []}]})}]}

        conv9, job9 = await wa_job()
        fake9 = FakeClaude([kpr_reply()])
        set_override(fake9)
        r9 = await wa_agent.process_job(await image_job(conv9, job9["phone"]))
        check(9, r9.get("pending_optin") == "documents" and not fake9.calls,
              "tanpa opt-in: berkas tidak diproses (0 panggilan model), AI hanya meminta izin")
        check(9, await db.ai_kpr_prechecks.count_documents({"conversation_id": conv9["id"]}) == 0,
              "tanpa opt-in: 0 baris ai_kpr_prechecks untuk percakapan itu")
        await db.ai_consents.update_one({"org_id": ORG_ID, "phone": job9["phone"]},
                                        {"$set": {"optins": {"documents": True}}}, upsert=True)
        r9b = await wa_agent.process_job(await image_job(conv9, job9["phone"]))
        check(9, "precheck_id" in r9b and await db.ai_kpr_prechecks.count_documents({"conversation_id": conv9["id"], "source": "wa"}) == 1,
              "kontrol: setelah opt-in berkas diperiksa dan tercatat (gate tidak hampa)")
        bad9 = []
        for pc_ in await db.ai_kpr_prechecks.find({"source": "wa"}, {"_id": 0, "id": 1, "conversation_id": 1}).to_list(1000):
            cv = await db.conversations.find_one({"id": pc_["conversation_id"]}, {"_id": 0, "contact_phone": 1}) or {}
            if not (await consent.state(ORG_ID, cv.get("contact_phone", "")))["optins"]["documents"]:
                bad9.append(pc_["id"])
        check(9, not bad9, "setiap ai_kpr_prechecks bersumber wa berasal dari kontak ber-opt-in documents")
        await ss.set_value("ai.kpr_precheck_enabled", False, actor="gate", reason="gate", org_id=ORG_ID)

        print("Invarian 10 — fase konstruksi & item anggaran tidak berubah oleh AI tanpa aksi executed")
        pid10, ph10 = new_id(), new_id()
        await db.projects.insert_one({"id": pid10, "org_id": ORG_ID, "name": "Proyek Gate 10", "code": "G10", "status": "active",
                                      "members": [], "construction_progress": 50, "created_at": now_iso()})
        await db.construction_phases.insert_one({"id": ph10, "org_id": ORG_ID, "project_id": pid10, "name": "Dinding", "weight": 10,
                                                 "progress": 20, "status": "in_progress", "work_category": None, "order": 1,
                                                 "created_at": now_iso()})
        bi = new_id()
        await db.budget_items.insert_one({"id": bi, "org_id": ORG_ID, "project_id": pid10, "code": "ALP", "name": "Item Alpha",
                                          "category": "Alpha", "match_rule": "manual", "planned_amount": 1_000_000, "active": True, "order": 1})
        await db.budget_manual_entries.insert_one({"id": new_id(), "org_id": ORG_ID, "budget_item_id": bi, "amount": 1_200_000,
                                                   "kind": "realisasi", "note": "gate", "created_by": "gate", "created_at": now_iso()})
        ops_before = await fingerprint(("construction_phases", "budget_items"))
        photo = base64.b64encode(PNG).decode()
        set_override(FakeClaude([{"content": [{"type": "text", "text": json.dumps({
            "stage_seen": "Pasangan dinding", "progress_low": 45, "progress_high": 55, "items_seen": ["bata"],
            "issues": [], "suggestion": "Lanjutkan plester."})}]}]))
        ins10 = await photo_progress.analyze(org_id=ORG_ID, project_id=pid10, phase_id=ph10, photo_b64=photo, actor="gate@x")
        set_override(FakeClaude([]))
        alerts10 = await budget_guard.scan_project(ORG_ID, pid10)
        check(10, bool(ins10.get("action_id")) and (await actions.get(ins10["action_id"]))["status"] == "pending",
              "analisis foto hanya melahirkan usulan pending")
        check(10, len(alerts10) > 0, "penjaga anggaran menemukan pelanggaran (gate tidak hampa)")
        check(10, await fingerprint(("construction_phases", "budget_items")) == ops_before,
              "fase & item anggaran tidak berubah oleh analisis foto / penjaga anggaran / usulan pending")
        res10 = await actions.approve(ins10["action_id"], owner, tok)
        ph_after = await db.construction_phases.find_one({"id": ph10}, {"_id": 0})
        check(10, res10["status"] == "executed" and ph_after["progress"] == 50,
              "kontrol: perubahan fase baru terjadi setelah aksi disetujui (executed)")
        log10 = await db.audit_logs.find_one({"action": "ai_action_executed", "meta.action_id": ins10["action_id"]})
        check(10, bool(log10), "perubahan fase beraudit sebagai aksi AI executed")

        print("Invarian 11 — briefing milik penerimanya saja, tanpa bagian yang 403 bagi penerima")
        mgr = await db.users.find_one({"email": "manager@sipro.co.id"}, {"_id": 0, "password_hash": 0})
        r = await http.post("/api/auth/login", json={"email": "manager@sipro.co.id", "password": os.environ["DEMO_USER_PASSWORD"]})
        mhdr = {"Authorization": f"Bearer {r.json()['access_token']}"}
        prev = await db.permission_settings.find_one({"key": "rbac_matrix"})
        matrix = dict((prev or {}).get("matrix") or {})
        revoked = {**matrix, "finance": {**matrix.get("finance", {}), "sales_manager": []}}  # daftar kosong = pencabutan
        await db.permission_settings.update_one({"key": "rbac_matrix"}, {"$set": {"matrix": revoked}}, upsert=True)
        try:
            set_override(FakeClaude([txt("Ringkasan pagi manajer."), txt("Ringkasan pagi pemilik.")]))
            bm = await briefing.run_for_user(mgr, kind="pagi")
            bo = await briefing.run_for_user(owner, kind="pagi")
        finally:
            if prev:
                await db.permission_settings.update_one({"key": "rbac_matrix"}, {"$set": {"matrix": matrix}})
            else:
                await db.permission_settings.delete_one({"key": "rbac_matrix"})
        first = {}
        for who, b in (("mgr", bm), ("owner", bo)):
            first[who] = await db.ai_messages.find_one({"conversation_id": b["conversation_id"], "role": "user"}, {"_id": 0})
        check(11, "penagihan" not in first["mgr"]["facts"] and "penagihan" not in first["mgr"]["content"][0]["text"].lower(),
              "briefing manajer (izin finance dicabut) tidak memuat bagian penagihan")
        check(11, "penagihan" in first["owner"]["facts"] and "penjualan" in first["mgr"]["facts"],
              "kontrol: briefing pemilik memuat penagihan; briefing manajer tetap memuat penjualan (gate tidak hampa)")
        owners_ok = True
        for c in await db.ai_conversations.find({"briefing": {"$exists": True}}, {"_id": 0, "id": 1, "owner_id": 1}).to_list(500):
            n = await db.notifications.find_one({"type": "ai_briefing", "related_entity_id": c["id"]}, {"_id": 0, "user_email": 1})
            u = await db.users.find_one({"id": c["owner_id"]}, {"_id": 0, "email": 1})
            owners_ok = owners_ok and bool(n) and bool(u) and n["user_email"] == u["email"]
        check(11, owners_ok, "setiap percakapan briefing dimiliki penerima notifikasinya")
        r_other = await http.get(f"/api/ai/conversations/{bm['conversation_id']}", headers=hdr)
        r_self = await http.get(f"/api/ai/conversations/{bm['conversation_id']}", headers=mhdr)
        check(11, r_other.status_code == 404 and r_self.status_code == 200,
              f"pengguna lain tidak bisa membuka briefing (404), pemiliknya bisa (kode {r_other.status_code}/{r_self.status_code})")
        lst = (await http.get("/api/ai/conversations", headers=hdr)).json()["data"]
        check(11, bm["conversation_id"] not in {c["id"] for c in lst} and bo["conversation_id"] in {c["id"] for c in lst},
              "daftar percakapan pemilik tidak menampilkan briefing orang lain")
        set_override(None)

        await http.aclose()
    try:
        import engine
        if engine._scheduler:
            engine._scheduler.shutdown(wait=False)
    except Exception:
        pass
    try:  # DB gate unik per proses: bersihkan di akhir
        from db import client as _mongo
        await _mongo.drop_database(DB_NAME)
    except Exception:
        pass


asyncio.run(main())
print()
if FAILS:
    print(f"verify_ai: FAILED ({len(FAILS)} pelanggaran)")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("verify_ai: PASSED")

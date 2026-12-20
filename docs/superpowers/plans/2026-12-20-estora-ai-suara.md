# Estora AI Suara: Rencana Implementasi

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Staf dan pembeli bisa berbicara ke Estora AI (mikrofon → teks di kotak ketik), pesan suara WhatsApp diubah jadi teks untuk draf agen, dan jawaban AI bisa dibacakan.

**Architecture:**
- Satu modul backend baru `backend/ai/stt.py` memegang kunci suara (terenkripsi di `channel_accounts`, `code: "stt"`), status "suara live", panggilan API transkripsi berformat OpenAI (OpenAI atau Groq), batas, dan pencatatan biaya ke `ai_usage`.
- Router legacy (`ai_router.py`, `portal_ai_router.py`) hanya menambah rute tipis yang memanggil `stt`; tidak ada pemakaian `db` baru di router (ratchet G1).
- `backend/ai/voice_wa.py` mentranskripsi pesan suara WhatsApp sekali dan menyimpannya di `messages.media.transcript`; `wa_agent.process_job` memakai transkrip itu sebagai teks, dengan balasan selalu draf.
- Frontend: blok bangunan bersama di `frontend/src/components/ai/voice/` (hook perekam, tombol mikrofon, tombol "Bacakan", utilitas suara), dipasang di Copilot, "Tanya Estora", Inbox, dan kartu Pengaturan "Suara".

**Tech Stack:** Python 3.11, FastAPI, motor, httpx 0.28 (sudah ada), React (CRA/craco), axios, jest + React Testing Library, Web API `MediaRecorder`, `getUserMedia`, `speechSynthesis`.

**Spec:** `docs/superpowers/specs/2026-12-20-estora-ai-suara-design.md` (disetujui pemilik 20 Des 2026). Baca utuh sebelum tugas pertama, bersama `AGENTS.md`.

## Global Constraints

- Tanpa dependensi Python atau JS baru. Panggilan keluar memakai `httpx`.
- Tanpa koleksi Mongo baru. Biaya di `ai_usage`, kunci di `channel_accounts`, transkrip di `messages.media`.
- Router `backend/routers/ai_router.py` dan `backend/routers/portal_ai_router.py`: jumlah pemakaian `db` tidak bertambah (G1 ratchet: 11 dan 7). Logika di `backend/ai/`.
- Tanpa nilai bawaan env bernama `*KEY*`/`*TOKEN*`/`*SECRET*` (G6). Kunci suara hanya disimpan terenkripsi per org via `wa_gateway.encrypt`, tidak pernah dikembalikan utuh, tidak pernah dicatat di log atau audit.
- Tanpa `random`/`Math.random` untuk id (G7). `*_at` memakai `core_utils.now_iso()`.
- Ukuran berkas: `.py` ≤ 800 baris; JS ≤ 500; berkas di `utils/` dan `services/` ≤ 300 (G14).
- Teks hasil suara **tidak pernah terkirim otomatis**: di Copilot/portal hanya masuk kotak ketik; di WhatsApp draf selalu mode draf.
- Tanpa transkrip palsu: suara tidak live → tombol mikrofon nonaktif (Copilot) atau tersembunyi (portal); tidak ada teks contoh.
- Rekaman mikrofon tidak disimpan di server dan isi transkrip tidak dicatat di log.
- Nilai bawaan setting (spec 5.1): `ai.voice_enabled=false`, `ai.stt_provider="openai"`, `ai.stt_model="gpt-4o-mini-transcribe"`, `ai.voice_daily_limit=30`, `ai.voice_wa_daily_limit=10`, `ai.voice_max_seconds=60`, `ai.voice_wa_max_seconds=300`.
- Penyedia: `openai` → `https://api.openai.com/v1`, model bawaan `gpt-4o-mini-transcribe`; `groq` → `https://api.groq.com/openai/v1`, model bawaan `whisper-large-v3-turbo`. Tarif: `gpt-4o-mini-transcribe` USD 0,003/menit, minimum 0 detik; `whisper-large-v3-turbo` USD 0,04/jam, minimum tagih 10 detik.
- Batas berkas 10 MB. Bahasa permintaan `language=id`. Batas waktu panggilan 30 detik.
- Semua teks yang tampil ke pengguna dalam Bahasa Indonesia, sesuai tabel pesan di Task 2.

Perintah uji (dari akar repo; `SA_URL=mongodb://127.0.0.1:27017`, mongod standalone):

```bash
cd backend && MONGO_URL="$SA_URL" python -m pytest tests_ai -q -p no:cacheprovider          # suite AI
cd backend && MONGO_URL="$SA_URL" python -m pytest tests_ai/test_stt.py -q -p no:cacheprovider
cd frontend && CI=true yarn test --watchAll=false src/components/ai                           # jest
scripts/gates/run.sh                                                                            # harus GERBANG LULUS
```

## Review Focus

1. **Jawaban verifikasi lewat suara.** Kontak yang sedang diminta 4 digit verifikasi lalu mengucapkan "satu dua tiga empat" tidak boleh terverifikasi lewat transkrip; verifikasi tetap harus diketik. Uji di Task 4.
2. **MIME dengan parameter codec.** Chrome mengirim `audio/webm;codecs=opus`, Safari `audio/mp4`, WhatsApp `audio/ogg; codecs=opus`; ketiganya harus diterima. Uji di Task 2.
3. **Pindah halaman saat merekam.** Menutup panel atau berpindah halaman saat merekam harus mematikan mikrofon (semua track `stop()`), tanpa unggahan. Uji di Task 5.
4. **Rekaman hening.** Penyedia mengembalikan teks kosong → pesan "Suara tidak terdengar…", tidak ada teks disisipkan, biaya tetap tercatat (penyedia tetap menagih). Uji di Task 2 dan Task 5.
5. **Ketuk mikrofon dua kali cepat.** Hanya satu perekaman dan satu permintaan izin mikrofon. Uji di Task 5.

---

### Task 1: Setting suara, kunci suara, dan tarif

**Files:**
- Modify: `backend/ai/settings_defs.py` (kunci baru + kalimat privasi)
- Modify: `backend/ai/config.py` (`_SIMPLE += KEYS_VOICE`)
- Modify: `backend/ai/budget.py` (tarif dan pencatatan suara)
- Create: `backend/ai/stt.py` (bagian kunci dan ketersediaan)
- Test: `backend/tests_ai/test_stt.py`

**Interfaces:**
- Produces (`ai/settings_defs.py`): `KEYS_VOICE = ("voice_enabled", "stt_provider", "stt_model", "voice_daily_limit", "voice_wa_daily_limit", "voice_max_seconds", "voice_wa_max_seconds")`; entri `ai.*` di `DEFAULTS_AI` dengan nilai bawaan Global Constraints. `ai.stt_provider` bertipe `str` dengan `options=["openai", "groq"]`. Batas: `voice_daily_limit` 1–500, `voice_wa_daily_limit` 1–200, `voice_max_seconds` 10–300, `voice_wa_max_seconds` 30–900.
- Produces (`ai/budget.py`): `STT_PRICES: dict[str, tuple[float, int]]` (USD per menit, minimum detik); `stt_cost_usd(model: str, seconds: float) -> float`; `async record_stt_usage(org_id: str, *, model: str, seconds: float, context: dict) -> dict`.
- Produces (`ai/stt.py`): `ACCOUNT_CODE = "stt"`; `PROVIDERS = {"openai": "https://api.openai.com/v1", "groq": "https://api.groq.com/openai/v1"}`; `DEFAULT_MODELS = {"openai": "gpt-4o-mini-transcribe", "groq": "whisper-large-v3-turbo"}`; `async save_key(org_id: str, key: str, provider: str, actor: str) -> None`; `async key_info(org_id: str) -> dict` (`{"has_key", "key_provider", "key_last4", "last_error", "last_error_at"}`, tanpa kunci); `async record_key_error(org_id: str, message: str) -> None`; `async availability(org_id: str) -> dict`.
- `availability` mengembalikan `{"live": bool, "reason": str | None, "provider": str, "model": str, "max_seconds": int, **key_info}`; `reason` salah satu `"off"`, `"simulation"`, `"no_key"`, `"key_provider_mismatch"`, atau `None` bila live.

- [ ] **Step 1: Tulis uji yang gagal** di `backend/tests_ai/test_stt.py`. Fixture autouse mengembalikan semua kunci `ai.voice_*`/`ai.stt_*` dan `ai.mode` ke bawaan, menghapus `channel_accounts` `code` `"stt"`, dan menghapus `ai_usage` ber-`context.kind == "stt"`.

```python
async def test_voice_settings_defaults():
    s = await config.get_ai_settings(ORG)
    assert (s["voice_enabled"], s["stt_provider"], s["stt_model"]) == (False, "openai", "gpt-4o-mini-transcribe")
    assert (s["voice_daily_limit"], s["voice_wa_daily_limit"], s["voice_max_seconds"], s["voice_wa_max_seconds"]) == (30, 10, 60, 300)

async def test_save_key_encrypted_and_masked():
    await stt.save_key(ORG, "sk-uji-abcd1234", "openai", "uji@x")
    row = await db.channel_accounts.find_one({"org_id": ORG, "code": "stt"})
    assert row["api_key_enc"] != "sk-uji-abcd1234" and row["key_last4"] == "1234" and row["provider"] == "openai"
    info = await stt.key_info(ORG)
    assert info == {"has_key": True, "key_provider": "openai", "key_last4": "1234", "last_error": None, "last_error_at": None}

async def test_save_key_rejects_empty_and_unknown_provider():
    with pytest.raises(ValueError): await stt.save_key(ORG, "  ", "openai", "uji@x")
    with pytest.raises(ValueError): await stt.save_key(ORG, "sk-x", "azure", "uji@x")

async def test_availability_matrix():
    assert (await stt.availability(ORG))["reason"] == "off"
    await ss.set_value("ai.voice_enabled", True, actor="uji", org_id=ORG)
    assert (await stt.availability(ORG))["reason"] == "simulation"
    await config.save_api_key(ORG, "sk-ant-uji", "uji@x"); await ss.set_value("ai.mode", "live", actor="uji", org_id=ORG)
    assert (await stt.availability(ORG))["reason"] == "no_key"
    await stt.save_key(ORG, "sk-uji-abcd1234", "openai", "uji@x")
    a = await stt.availability(ORG)
    assert a["live"] is True and a["reason"] is None and a["provider"] == "openai" and a["max_seconds"] == 60
    await ss.set_value("ai.stt_provider", "groq", actor="uji", org_id=ORG)
    assert (await stt.availability(ORG))["reason"] == "key_provider_mismatch"

async def test_key_error_recorded_and_cleared_by_new_key():
    await stt.save_key(ORG, "sk-uji-abcd1234", "openai", "uji@x")
    await stt.record_key_error(ORG, "Kunci ditolak penyedia (401).")
    assert (await stt.key_info(ORG))["last_error"] == "Kunci ditolak penyedia (401)."
    await stt.save_key(ORG, "sk-uji-efgh5678", "openai", "uji@x")
    assert (await stt.key_info(ORG))["last_error"] is None

def test_stt_cost():
    assert budget.stt_cost_usd("gpt-4o-mini-transcribe", 30) == pytest.approx(0.0015)
    assert budget.stt_cost_usd("whisper-large-v3-turbo", 3) == pytest.approx(0.04 / 3600 * 10)   # minimum 10 detik
    assert budget.stt_cost_usd("model-baru", 60) == pytest.approx(0.003)                       # tarif termahal

async def test_record_stt_usage_counts_in_month_spend():
    before = await budget.month_spend_idr(ORG)
    doc = await budget.record_stt_usage(ORG, model="gpt-4o-mini-transcribe", seconds=120,
                                        context={"kind": "stt", "channel": "copilot", "user_id": "u1"})
    rate = await ss.get("ai.usd_idr", org_id=ORG)
    assert doc["seconds"] == 120 and doc["cost_idr"] == round(0.006 * rate)
    assert await budget.month_spend_idr(ORG) == before + doc["cost_idr"]
```

(Pakai pemanggilan `ss.set_value` dengan argumen yang sama seperti uji lain di `tests_ai`, termasuk `reason`.)

- [ ] **Step 2: Jalankan, pastikan gagal.** Run: `cd backend && MONGO_URL="$SA_URL" python -m pytest tests_ai/test_stt.py -q -p no:cacheprovider`. Expected: FAIL (`ai.stt` tidak ada / kunci setting tidak ada).

- [ ] **Step 3: Implementasi.**
  - `settings_defs.py`: blok `KEYS_VOICE` dan `DEFAULTS_AI.update(...)` mengikuti pola `KEYS_2B`; label Bahasa Indonesia ("Fitur suara", "Penyedia suara", "Model suara", "Batas mikrofon per orang per hari", "Batas pesan suara WhatsApp per kontak per hari", "Durasi maksimal rekaman mikrofon (detik)", "Durasi maksimal pesan suara WhatsApp (detik)"). Tambahkan kalimat `" Pesan suara diubah menjadi teks secara otomatis oleh penyedia layanan suara."` di akhir `PRIVACY_NOTICE` dan `PORTAL_NOTICE`.
  - `config.py`: `_SIMPLE = _SIMPLE + KEYS_VOICE`.
  - `budget.py`: `STT_PRICES = {"gpt-4o-mini-transcribe": (0.003, 0), "whisper-large-v3-turbo": (0.04 / 60, 10)}`. Model tak dikenal → tarif per menit tertinggi di tabel tanpa minimum + `logger.warning`. `record_stt_usage` menyisipkan dokumen `ai_usage` berbentuk sama dengan `record_usage` (token 0) ditambah `seconds`, lalu `_maybe_warn`.
  - `stt.py`: simpan/baca kunci meniru `config.save_api_key`/`get_api_key` (pakai `wa_gateway.encrypt/decrypt`), menulis `provider`, `key_last4`, `updated_by`, `updated_at`, dan menghapus `last_error`/`last_error_at` saat simpan. `availability` membaca `config.get_ai_settings` sekali.

- [ ] **Step 4: Jalankan, pastikan lulus.** Same command. Expected: PASS. Lalu suite penuh `tests_ai` (perubahan teks privasi tidak boleh memecah uji lain; perbarui uji yang membandingkan teks lama secara persis).

- [ ] **Step 5: Commit.** `git add -- backend/ai/settings_defs.py backend/ai/config.py backend/ai/budget.py backend/ai/stt.py backend/tests_ai/test_stt.py` lalu `git commit -m "feat(ai): setting, kunci, dan tarif fitur suara"`.

---

### Task 2: Transkripsi (panggilan penyedia, batas, biaya)

**Files:**
- Modify: `backend/ai/stt.py`
- Test: `backend/tests_ai/test_stt.py`

**Interfaces:**
- Consumes: Task 1 (`availability`, `record_key_error`, `budget.record_stt_usage`, `budget.budget_state`).
- Produces:
  - `TRANSPORT: httpx.AsyncBaseTransport | None = None` (diganti di uji).
  - `class SttError(Exception)` dengan atribut `kind: str`, `message: str`, `status: int`.
  - `normalize_mime(content_type: str | None, filename: str | None) -> str | None` → salah satu `"audio/webm"`, `"audio/ogg"`, `"audio/mp4"`, `"audio/mpeg"`, `"audio/wav"`, atau `None`.
  - `ogg_seconds(data: bytes) -> float | None` (granule halaman `OggS` terakhir / 48000).
  - `estimate_seconds(data: bytes, mime: str, client_seconds: float | None = None) -> int`.
  - `async used_today(org_id: str, *, user_id: str | None = None, contact_phone: str | None = None) -> int`.
  - `async transcribe(org_id: str, data: bytes, *, filename: str | None, content_type: str | None, context: dict, client_seconds: float | None = None) -> dict` → `{"text": str, "seconds": int, "provider": str, "model": str}`. `context["channel"]` ∈ `{"copilot", "portal", "whatsapp"}`; `user_id` untuk copilot/portal, `contact_phone` dan `message_id` untuk whatsapp.
  - `async test_key(org_id: str) -> dict` → `{"ok": bool, "message": str}`.

Tabel galat (salin persis; `{n}` diisi nilai setting):

| kind | status | message |
|---|---|---|
| `unavailable` | 409 | Fitur suara belum aktif. |
| `budget` | 409 | Anggaran AI bulan ini sudah habis. |
| `empty` | 400 | Rekaman kosong. |
| `too_large` | 413 | Rekaman terlalu besar (maksimal 10 MB). |
| `too_long` | 413 | Rekaman terlalu panjang (maksimal {n} detik). |
| `bad_type` | 415 | Format rekaman tidak didukung. |
| `limit` | 429 | Batas {n} pesan suara hari ini tercapai. Coba lagi besok. |
| `no_speech` | 422 | Suara tidak terdengar. Coba bicara lebih dekat ke mikrofon. |
| `provider_auth` | 502 | Kunci layanan suara ditolak penyedia. Periksa di Pengaturan AI. |
| `provider_rate` | 502 | Layanan suara sedang sibuk. Coba lagi sebentar lagi. |
| `provider_error` | 502 | Layanan suara sedang bermasalah. Coba lagi. |
| `timeout` | 502 | Layanan suara terlalu lama merespons. Coba lagi. |

Urutan pemeriksaan di `transcribe` (berhenti di pelanggaran pertama; penyedia tidak dipanggil): `unavailable` → `budget` (status `stop`) → `empty` → `too_large` → `bad_type` → `too_long` (detik perkiraan > batas + 2; batas = `voice_wa_max_seconds` untuk whatsapp, selain itu `voice_max_seconds`) → `limit` (`voice_daily_limit` per `user_id`, `voice_wa_daily_limit` per `contact_phone`, dihitung `used_today`).

Permintaan: `POST {base}/audio/transcriptions`, header `Authorization: Bearer <kunci>`, multipart `file=("rekaman.<ext>", data, mime)` dan field `model`, `language=id`, `prompt`, `response_format` (`"json"` bila model diawali `gpt-`, selain itu `"verbose_json"`). `prompt` = `"Percakapan tentang perumahan: KPR, IPL, BAST, uang muka, akad, serah terima, unit, blok, kavling, cicilan, Estora."` ditambah nama proyek org dari `db.projects` (maks 20 nama, total ≤ 800 karakter).

Respons 2xx: `text = body["text"].strip()`; detik = `body["usage"]["seconds"]` bila `usage.type == "duration"`, lalu `body["duration"]`, lalu `estimate_seconds`. Nilai dari penyedia dibulatkan ke bilangan bulat terdekat, minimal 1. Biaya selalu dicatat untuk 2xx (`record_stt_usage`, `context` = context masukan + `{"kind": "stt"}`); teks kosong → `SttError("no_speech")` setelah biaya dicatat. 401/403 → `record_key_error(org, "Kunci ditolak penyedia (<status>).")` lalu `provider_auth`; 429 → `provider_rate`; status lain → `provider_error`; `httpx.TimeoutException` → `timeout`; `httpx.HTTPError` lain → `provider_error`. Tanpa biaya untuk non-2xx. Isi respons penyedia tidak masuk ke `message`.

`estimate_seconds`: ogg → `ceil(ogg_seconds)` bila terbaca; selain itu `client_seconds` (floor, minimal 1) bila ada; selain itu `ceil(len(data) / 2000)`. Hasil selalu ≥ 1.

`test_key`: tanpa kunci → `{"ok": False, "message": "Kunci layanan suara belum disimpan."}`; `GET {base}/models` 200 → `{"ok": True, "message": "Koneksi ke layanan suara berhasil."}`; 401/403 → `record_key_error` + `{"ok": False, "message": "Kunci ditolak penyedia."}`; lain → `{"ok": False, "message": "Layanan suara tidak bisa dihubungi."}`.

- [ ] **Step 1: Tulis uji yang gagal** di `test_stt.py`. Helper `_live(provider="openai")` menyalakan suara live (Task 1). Helper `_mock(handler)` memasang `stt.TRANSPORT = httpx.MockTransport(handler)` dan mengembalikan daftar permintaan yang tertangkap; fixture mengembalikan `stt.TRANSPORT = None`. Helper `_ogg(seconds)` membuat satu halaman Ogg minimal (`b"OggS" + b"\x00\x00" + struct.pack("<q", int(seconds * 48000)) + ...`).

```python
async def test_openai_request_shape_and_cost():
    await _live("openai")
    seen = _mock(lambda r: httpx.Response(200, json={"text": " Halo, unit C-12 masih ada? "}))
    res = await stt.transcribe(ORG, b"x" * 4000, filename="a.webm", content_type="audio/webm;codecs=opus",
                               context={"channel": "copilot", "user_id": "u1"}, client_seconds=4.6)
    req = seen[0]
    assert str(req.url) == "https://api.openai.com/v1/audio/transcriptions"
    assert req.headers["authorization"] == "Bearer sk-uji-abcd1234"
    body = req.read().decode("latin-1")
    for f in ('name="model"', "gpt-4o-mini-transcribe", 'name="language"', "\r\n\r\nid\r\n", 'name="response_format"', "\r\n\r\njson\r\n"):
        assert f in body
    assert res == {"text": "Halo, unit C-12 masih ada?", "seconds": 4, "provider": "openai", "model": "gpt-4o-mini-transcribe"}
    u = await db.ai_usage.find_one({"context.kind": "stt", "context.user_id": "u1"})
    assert u["model"] == "gpt-4o-mini-transcribe" and u["seconds"] == 4

async def test_groq_verbose_json_duration_and_minimum():
    await _live("groq")
    seen = _mock(lambda r: httpx.Response(200, json={"text": "halo", "duration": 3.2}))
    res = await stt.transcribe(ORG, b"x" * 4000, filename=None, content_type="audio/mp4", context={"channel": "portal", "user_id": "p1"})
    assert str(seen[0].url) == "https://api.groq.com/openai/v1/audio/transcriptions"
    assert "verbose_json" in seen[0].read().decode("latin-1") and res["seconds"] == 3
    u = await db.ai_usage.find_one({"context.user_id": "p1"})
    assert u["cost_usd"] == pytest.approx(0.04 / 3600 * 10)

@pytest.mark.parametrize("ct", ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg; codecs=opus", "video/webm", "audio/x-m4a", "audio/mpeg", "audio/wav"])
def test_mime_with_codecs_accepted(ct):          # Review Focus 2
    assert stt.normalize_mime(ct, None) is not None

async def test_rejections_do_not_call_provider():
    seen = _mock(lambda r: httpx.Response(200, json={"text": "x"}))
    with pytest.raises(stt.SttError) as e: await stt.transcribe(ORG, b"x", filename=None, content_type="audio/webm", context={"channel": "copilot", "user_id": "u1"})
    assert (e.value.kind, e.value.status, e.value.message) == ("unavailable", 409, "Fitur suara belum aktif.")
    await _live("openai")
    cases = [(b"", "audio/webm", None, "empty"), (b"x" * (10 * 1024 * 1024 + 1), "audio/webm", None, "too_large"),
             (b"x" * 100, "image/png", None, "bad_type"), (b"x" * 100, "audio/webm", 70.0, "too_long")]
    for data, ct, secs, kind in cases:
        with pytest.raises(stt.SttError) as e:
            await stt.transcribe(ORG, data, filename=None, content_type=ct, context={"channel": "copilot", "user_id": "u1"}, client_seconds=secs)
        assert e.value.kind == kind
    assert seen == []

async def test_budget_stop_blocks(monkeypatch): ...   # budget_state -> "stop": kind "budget", penyedia tidak dipanggil

async def test_daily_limit_per_user():
    await _live("openai"); await ss.set_value("ai.voice_daily_limit", 2, actor="uji", org_id=ORG)
    seen = _mock(lambda r: httpx.Response(200, json={"text": "halo"}))
    for _ in range(2):
        await stt.transcribe(ORG, b"x" * 100, filename=None, content_type="audio/webm", context={"channel": "copilot", "user_id": "u9"})
    with pytest.raises(stt.SttError) as e:
        await stt.transcribe(ORG, b"x" * 100, filename=None, content_type="audio/webm", context={"channel": "copilot", "user_id": "u9"})
    assert (e.value.kind, e.value.status) == ("limit", 429) and "Batas 2 pesan suara" in e.value.message and len(seen) == 2
    await stt.transcribe(ORG, b"x" * 100, filename=None, content_type="audio/webm", context={"channel": "copilot", "user_id": "u10"})  # orang lain tetap bisa

async def test_provider_errors_map_and_cost_nothing(): ...   # 401 -> provider_auth + key_info.last_error terisi; 429 -> provider_rate;
                                                             # 500 -> provider_error; handler melempar httpx.ReadTimeout -> timeout; tidak ada ai_usage

async def test_silence_no_speech_but_cost_recorded():   # Review Focus 4
    await _live("openai")
    _mock(lambda r: httpx.Response(200, json={"text": "   "}))
    with pytest.raises(stt.SttError) as e:
        await stt.transcribe(ORG, b"x" * 100, filename=None, content_type="audio/webm", context={"channel": "copilot", "user_id": "u3"})
    assert e.value.kind == "no_speech" and await db.ai_usage.count_documents({"context.user_id": "u3"}) == 1

def test_ogg_seconds_and_estimate():
    assert stt.ogg_seconds(_ogg(12.5)) == pytest.approx(12.5)
    assert stt.estimate_seconds(_ogg(12.5), "audio/ogg") == 13
    assert stt.estimate_seconds(b"x" * 5000, "audio/webm", 7.9) == 7
    assert stt.estimate_seconds(b"x" * 5000, "audio/webm") == 3

async def test_test_key(): ...   # tanpa kunci; 200 -> ok True; 401 -> ok False + last_error
```

Bagian berisi `...` ditulis implementer dengan assert yang disebut di komentarnya.

- [ ] **Step 2: Jalankan, pastikan gagal.** `python -m pytest tests_ai/test_stt.py -q -p no:cacheprovider` → FAIL.
- [ ] **Step 3: Implementasi** fungsi di Interfaces dengan `httpx.AsyncClient(transport=TRANSPORT, timeout=30)`.
- [ ] **Step 4: Jalankan, pastikan lulus.** Same command → PASS.
- [ ] **Step 5: Commit.** `git commit -m "feat(ai): transkripsi suara OpenAI/Groq dengan batas dan biaya" -- backend/ai/stt.py backend/tests_ai/test_stt.py`.

---

### Task 3: Rute suara staf, pembeli, dan pengaturan

**Files:**
- Modify: `backend/routers/ai_router.py`
- Modify: `backend/routers/portal_ai_router.py`
- Modify: `backend/ai/portal_agent.py` (`is_stopped`, blok `voice` di `status`)
- Test: `backend/tests_ai/test_voice_routes.py`

**Interfaces:**
- Consumes: `stt.transcribe`, `stt.availability`, `stt.save_key`, `stt.test_key`, `stt.SttError`, `stt.MAX_BYTES` (konstanta `10 * 1024 * 1024`, tambahkan di `stt.py` bila belum).
- Produces (HTTP):
  - `POST /api/ai/voice/transcribe` (izin `ai_copilot:use`; multipart `file`, form opsional `duration_ms: int`) → `{"data": {"text": str, "seconds": int}}`. `SttError` → `HTTPException(e.status, e.message)`. Konteks `{"channel": "copilot", "user_id": user["id"]}`, `client_seconds = duration_ms / 1000`.
  - `PUT /api/ai/settings/stt-key` (izin `ai_settings:manage`; body `{"key": str, "provider": "openai" | "groq"}`) → `{"data": <availability>}`; `ValueError` → 400; `audit_log(user, "ai_stt_key_saved", "ai_settings", org, {"provider": provider})`.
  - `POST /api/ai/settings/stt-test` (izin `ai_settings:manage`) → `{"data": <test_key>}`.
  - `GET /api/ai/status` menambah `"voice": {"available": bool, "max_seconds": int}`; `GET/PUT /api/ai/settings` menambah `"voice": <availability>`.
  - `POST /api/portal/ai/voice/transcribe` (`get_portal_user`; multipart `file`, form `duration_ms`) → `{"data": {"text", "seconds"}}`. Urutan: `_require_enabled` (403 `DISABLED_MSG`) → `is_stopped` (403 `STOPPED_MSG`) → `transcribe` dengan konteks `{"channel": "portal", "user_id": pu["id"]}`. `SttError` dengan kind `limit`, `too_long`, `too_large`, `bad_type`, `empty`, `no_speech` → pesannya sendiri; kind lain → pesan `"Fitur suara sedang tidak tersedia. Silakan ketik pertanyaan Anda."` dengan status `e.status`.
  - `GET /api/portal/ai/status` menambah `"voice": {"available": bool, "max_seconds": int}`; `available = enabled and not stopped and availability.live`.
- Produces (`portal_agent.py`): `async is_stopped(pu: dict) -> bool`.

- [ ] **Step 1: Tulis uji yang gagal** di `test_voice_routes.py` (pakai fixture `client`, `login`, `auth`; pembeli dari pola `_buyer` di `test_portal_agent.py`; `stt.TRANSPORT` di-mock seperti Task 2):
  - `test_staff_transcribe_requires_login_and_permission`: tanpa token 401; pengguna tanpa `ai_copilot:use` 403 (pakai akun yang dipakai uji izin di `test_ai_router.py` atau `rbac.py`).
  - `test_staff_transcribe_ok_and_status_flag`: suara live + mock 200 `{"text": "halo"}` → 200 `{"data": {"text": "halo", "seconds": 2}}` untuk `duration_ms=2400`; `GET /api/ai/status` → `voice.available is True`, `voice.max_seconds == 60`.
  - `test_staff_transcribe_unavailable_409`: suara mati → 409, `detail == "Fitur suara belum aktif."`.
  - `test_stt_key_route_manage_only_audited_masked`: akun sales → 403; owner → 200, `data.key_last4 == "1234"`, tidak ada field berisi kunci utuh di respons maupun `GET /api/ai/settings`; ada `audit_logs` aksi `ai_stt_key_saved` dengan `{"provider": "openai"}` dan tanpa kunci; provider `"azure"` → 422 atau 400.
  - `test_stt_test_route`: mock `GET /models` 200 → `ok True`; 401 → `ok False` dan `GET /api/ai/settings` → `voice.last_error` terisi.
  - `test_portal_transcribe_guards`: agen portal mati → 403; pembeli STOP → 403; sukses → 200; anggaran `stop` → 409 dengan detail persis `"Fitur suara sedang tidak tersedia. Silakan ketik pertanyaan Anda."` (tanpa kata "anggaran"); `GET /api/portal/ai/status` → `voice.available` sesuai.
- [ ] **Step 2: Jalankan, pastikan gagal.**
- [ ] **Step 3: Implementasi.** Rute membaca upload dengan `await file.read(stt.MAX_BYTES + 1)`; tidak ada `db` baru di kedua router. Model body `SttKeyIn(BaseModel)` dengan `provider: Literal["openai", "groq"]`.
- [ ] **Step 4: Jalankan, pastikan lulus**, lalu `python3 scripts/gates/run.py --only G1 --files backend/routers/ai_router.py backend/routers/portal_ai_router.py` (jumlah G1 tidak naik).
- [ ] **Step 5: Commit** (`feat(ai): rute suara staf, pembeli, dan pengaturan kunci suara`) dengan path berkas di atas.

---

### Task 4: Pesan suara WhatsApp

**Files:**
- Create: `backend/ai/voice_wa.py`
- Modify: `backend/ai/wa_agent.py` (`process_job`)
- Test: `backend/tests_ai/test_voice_note.py` (uji lama tetap; tambah uji baru)

**Interfaces:**
- Consumes: `stt.transcribe`, `stt.SttError`; `storage.get_file_bytes(path, provider)`; rekaman berkas di `db.files` (`id`, `org_id`, `storage_path`, `provider`, `content_type`).
- Produces: `async transcript_for(org_id: str, conv: dict, msg: dict) -> str | None` di `ai/voice_wa.py`:
  1. `msg.media.transcript` sudah ada → kembalikan (tanpa memanggil penyedia).
  2. Tanpa `media.file_id` atau rekaman berkas tidak ditemukan → `None`.
  3. `stt.transcribe(org_id, data, filename=..., content_type=media.mime_type or rec.content_type, context={"channel": "whatsapp", "contact_phone": conv["contact_phone"], "message_id": msg["id"]})`.
  4. Sukses → `messages.update_one({"id": msg["id"]}, {"$set": {"media.transcript": text, "media.transcript_at": now_iso(), "media.transcript_model": model}})`, kembalikan teks.
  5. `SttError` → kind `unavailable`/`budget`: `None` tanpa menulis apa pun; kind lain: `$set` `media.transcript_error = kind`, `None`.
- `process_job` (urutan pemeriksaan lama tetap):
  - Cabang `mtype == "audio"`: `tx = None if budget_stop else await voice_wa.transcript_for(org, conv, msg)`; `tx` kosong → `return await _voice_note(...)` (perilaku lama). Selain itu `text = tx`, `from_voice = True`.
  - `from_voice` → cabang jawaban verifikasi (`pending and VERIFY_ANSWER.fullmatch(text)`) **dilewati** (Review Focus 1).
  - `from_voice` dan mode kategori `"auto"` → `mode = "draft"`.
  - `from_voice` → flag `"dari_pesan_suara"` ditambahkan pada setiap panggilan `_finish`.
  - Teks ke `_generate` diawali `"[Transkrip otomatis pesan suara, bisa keliru] "`; teks ke `triage.classify` tanpa awalan.
  - `messages.body` pesan suara tetap `"[audio]"` (aktivitas lead dan deteksi STOP tidak berubah; STOP yang diucapkan tidak dihitung).

- [ ] **Step 1: Tulis uji yang gagal** (pertahankan tiga uji lama untuk jalur tanpa `file_id`). Helper `_voice_live()` (kunci Anthropic + mode live + kunci suara + `voice_enabled`), `_audio_stored(conv, seconds=8)` menyimpan `_ogg(seconds)` lewat `storage.save_file` dan pesan dengan `media.file_id`. FakeClaude memakai skrip triase + jawaban seperti `test_wa_agent.py`.
  - `test_voice_note_transcribed_to_draft`: mock penyedia `{"text": "unit tipe 45 masih ada?"}`; kategori `stok_harga` diset `"auto"` → hasil `status == "draft"`, draf punya flag `dari_pesan_suara`, tidak ada pesan keluar, `messages.media.transcript == "unit tipe 45 masih ada?"`, `messages.body == "[audio]"`, pesan pengguna ke FakeClaude (giliran jawaban) diawali awalan transkrip.
  - `test_voice_note_retry_reuses_transcript`: `process_job` dua kali untuk pesan yang sama → penyedia dipanggil sekali.
  - `test_voice_note_contact_daily_limit`: `ai.voice_wa_daily_limit = 1` → pesan suara kedua dari kontak sama → perilaku lama (draf teks `TEXT` atau debounce) dan `media.transcript_error == "limit"`.
  - `test_voice_note_too_long_falls_back`: `_audio_stored(conv, seconds=400)` → perilaku lama, `transcript_error == "too_long"`, penyedia tidak dipanggil.
  - `test_voice_note_provider_error_falls_back`: penyedia 500 → perilaku lama, `transcript_error == "provider_error"`.
  - `test_voice_note_not_live_untouched`: suara mati → perilaku lama dan tidak ada `transcript_error`.
  - `test_spoken_digits_not_verification` (Review Focus 1): percakapan dengan `ai_pending_verify` aktif, transkrip `"1234"` → `identity.check` tidak dipanggil (monkeypatch penghitung) dan `ai_pending_verify` tetap ada.
- [ ] **Step 2: Jalankan, pastikan gagal.**
- [ ] **Step 3: Implementasi.** `wa_agent.py` tetap ≤ 800 baris; logika baru selain percabangan di `process_job` ada di `voice_wa.py`.
- [ ] **Step 4: Jalankan, pastikan lulus**, lalu seluruh `tests_ai`.
- [ ] **Step 5: Commit** (`feat(ai): transkripsi pesan suara WhatsApp untuk draf agen`).

---

### Task 5: Komponen suara frontend

**Files:**
- Create: `frontend/src/components/ai/voice/useVoiceRecorder.js`
- Create: `frontend/src/components/ai/voice/MicButton.js`
- Create: `frontend/src/components/ai/voice/speech.js`
- Create: `frontend/src/components/ai/voice/ReadAloudButton.js`
- Test: `frontend/src/components/ai/voice/__tests__/voice.test.js`

**Interfaces:**
- `useVoiceRecorder({ maxSeconds, onRecorded })` → `{ supported: boolean, recording: boolean, elapsedMs: number, start(): Promise<void>, stop(): void, cancel(): void }`. `supported` = ada `window.MediaRecorder` dan `navigator.mediaDevices?.getUserMedia`. `mimeType` = yang pertama didukung dari `["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"]`, atau bawaan. `stop()` memanggil `onRecorded(blob, durationMs)`; `cancel()` tidak. Berhenti otomatis di `maxSeconds`. Unmount atau `cancel` → semua track `stop()`. `start()` saat sedang mulai/merekam tidak membuka mikrofon kedua. Galat izin dilempar dari `start()`.
- `MicButton({ available, unavailableHint, maxSeconds, transcribe, onText, onError, disabled })`:
  - tidak dirender bila `!supported`, atau `!available && !unavailableHint`;
  - `!available && unavailableHint` → tombol nonaktif `aria-label="Rekam suara"` dengan `title={unavailableHint}`;
  - idle: tombol `aria-label="Rekam suara"`;
  - merekam: teks `● m:ss / m:ss`, tombol `Selesai` dan `Batal`;
  - memproses: `role="status"` dengan teks `Mengubah suara jadi teks…`;
  - sukses: `onText(text.trim())` bila tidak kosong;
  - galat izin (`NotAllowedError`) → `onError("Izin mikrofon ditolak. Aktifkan mikrofon untuk situs ini di pengaturan browser.")`; galat `transcribe` → `onError(voiceError(e))`.
- `voiceError(e)` (ekspor dari `MicButton.js`): `e.response.data.detail` bila string, selain itu `"Suara gagal diproses. Coba lagi."`; tanpa `e.response` → `"Tidak bisa terhubung ke server."`.
- `speech.js`: `stripMarkdown(md: string) -> string`; `pickIndonesianVoice(voices) -> voice | null` (`lang` diawali `id`, tidak peka huruf); `speak(text, voice, onEnd) -> () => void` (memanggil `speechSynthesis.cancel()` dulu, `utterance.lang = "id-ID"`, mengirim `window` event `"estora-tts-start"`).
- `ReadAloudButton({ text })`: tersembunyi bila tidak ada `speechSynthesis`, tidak ada suara Indonesia (cek ulang saat `voiceschanged`), atau `text` kosong. Label `Bacakan` ↔ `Berhenti`. Event `"estora-tts-start"` dari tombol lain dan unmount menghentikan status/suara tombol ini.

- [ ] **Step 1: Tulis uji yang gagal** (`MediaRecorder`, `getUserMedia`, `speechSynthesis`, `SpeechSynthesisUtterance` dipalsukan di file uji; jest fake timers untuk durasi):
  - mikrofon tidak dirender saat `supported` palsu; nonaktif dengan `title` saat `available=false` + hint; tidak dirender saat `available=false` tanpa hint;
  - alur rekam → `Selesai` → `transcribe` dipanggil dengan `(Blob, durationMs)` → `onText("halo")`;
  - `Batal` → `transcribe` tidak dipanggil, track `stop` dipanggil;
  - berhenti otomatis di `maxSeconds` (fake timers) → `transcribe` dipanggil;
  - unmount saat merekam → track `stop` dipanggil, `transcribe` tidak (Review Focus 3);
  - dua klik cepat → `getUserMedia` dipanggil sekali (Review Focus 5);
  - izin ditolak → `onError` dengan teks izin; `transcribe` menolak dengan `{response: {data: {detail: "Suara tidak terdengar. Coba bicara lebih dekat ke mikrofon."}}}` → `onError` dengan teks itu dan `onText` tidak dipanggil (Review Focus 4);
  - `stripMarkdown("**Halo** [tautan](http://x) `kode`\n- satu\n| a | b |")` tidak memuat `*`, `[`, `](`, `` ` ``, `|` dan memuat `Halo`, `tautan`, `kode`, `satu`;
  - `pickIndonesianVoice([{lang: "en-US"}, {lang: "id-ID"}]).lang === "id-ID"`, `null` bila tidak ada;
  - `ReadAloudButton` tersembunyi tanpa suara Indonesia; tampil dengan suara Indonesia; klik → `speak` dipanggil dengan utterance `lang "id-ID"` dan label menjadi `Berhenti`; klik lagi → `cancel`.
- [ ] **Step 2: Jalankan, pastikan gagal.** `cd frontend && CI=true yarn test --watchAll=false src/components/ai/voice` → FAIL.
- [ ] **Step 3: Implementasi** mengikuti gaya komponen `components/ai` (lucide-react ikon `Mic`, `Square`, `X`, `Volume2`; kelas warna yang sama dengan `AiComposer`).
- [ ] **Step 4: Jalankan, pastikan lulus.**
- [ ] **Step 5: Commit** (`feat(ai): komponen mikrofon dan bacakan`).

---

### Task 6: Pasang suara di Copilot, Tanya Estora, dan Inbox

**Files:**
- Modify: `frontend/src/components/ai/aiApi.js` (`transcribeVoice`, `saveSttKey`, `testStt`)
- Modify: `frontend/src/components/ai/AiComposer.js`, `frontend/src/components/ai/AiChat.js`, `frontend/src/components/ai/AiMessage.js`
- Modify: `frontend/src/components/portal/ai/portalAiApi.js`, `frontend/src/components/portal/ai/PortalAiPanel.js`, `frontend/src/components/portal/ai/PortalAiMessage.js`
- Modify: `frontend/src/components/omni/MessageBubble.js`
- Test: `frontend/src/components/ai/__tests__/AiComposer.test.js` (baru), `frontend/src/components/ai/__tests__/AiMessage.test.js`, `frontend/src/components/portal/ai/__tests__/portalAi.test.js`, `frontend/src/components/omni/__tests__/MessageBubble.test.js` (baru)

**Interfaces:**
- Consumes: Task 3 (`voice` di status), Task 5 (`MicButton`, `ReadAloudButton`, `voiceError`).
- Produces:
  - `aiApi.transcribeVoice(blob: Blob, durationMs: number) -> Promise<string>`: multipart `POST /ai/voice/transcribe` dengan `file` (nama `rekaman.<ext>` dari `blob.type`: webm/mp4/ogg) dan `duration_ms`; mengembalikan `data.text`.
  - `aiApi.saveSttKey(key, provider)` → `PUT /ai/settings/stt-key`; `aiApi.testStt()` → `POST /ai/settings/stt-test`.
  - `portalAiApi.transcribeVoice(blob, durationMs)` → `POST /portal/ai/voice/transcribe` lewat `portalApi`.
  - `AiComposer` prop baru `voice` (`{available, max_seconds}`); `AiChat` meneruskan `status?.voice`.
- Perilaku:
  - Composer: `MicButton` setelah tombol lampiran; `unavailableHint="Aktif setelah fitur suara dan kuncinya dipasang di Pengaturan AI"`; `onText` menambahkan teks: kosong → teks; ada isi → `isi.trimEnd() + " " + teks`; fokus ke textarea; `onError` → baris galat composer yang ada. Teks tidak terkirim.
  - Portal: `MicButton` di form chat dengan `available={status?.voice?.available}` tanpa hint (tersembunyi bila tidak tersedia); penambahan teks sama; galat ke pesan galat panel.
  - `AiMessage` dan `PortalAiMessage`: `ReadAloudButton text={message.text}` untuk jawaban asisten yang sudah selesai (bukan `streaming`).
  - `MessageBubble`: untuk `media.type === "audio"` dengan `media.transcript`, di bawah pemutar: label `Transkrip otomatis · bisa keliru` dan teks transkrip dalam tanda kutip, `data-testid="msg-transcript"`.

- [ ] **Step 1: Tulis uji yang gagal:**
  - `AiComposer.test.js`: `voice={{available:false}}` → tombol "Rekam suara" nonaktif dengan title hint; `voice={{available:true, max_seconds:60}}` + `transcribeVoice` di-mock `"halo"` + rekaman palsu → textarea berisi `"Tanya stok halo"` setelah sebelumnya diketik `"Tanya stok"`, dan `onSend` tidak dipanggil.
  - `AiMessage.test.js`: dengan suara Indonesia palsu, jawaban asisten selesai menampilkan tombol "Bacakan"; jawaban `streaming` tidak.
  - `portalAi.test.js`: status `voice.available:false` → tidak ada tombol "Rekam suara"; `true` → ada.
  - `MessageBubble.test.js`: audio dengan `transcript` → `msg-transcript` memuat label dan teks; audio tanpa transkrip → tidak ada `msg-transcript`.
- [ ] **Step 2: Jalankan, pastikan gagal.** `CI=true yarn test --watchAll=false src/components/ai src/components/portal/ai src/components/omni`.
- [ ] **Step 3: Implementasi.** `PortalAiPanel.js` tetap ≤ 500 baris.
- [ ] **Step 4: Jalankan, pastikan lulus.**
- [ ] **Step 5: Commit** (`feat(ai): mikrofon dan bacakan di Copilot, Tanya Estora, dan Inbox`).

---

### Task 7: Kartu Pengaturan "Suara"

**Files:**
- Create: `frontend/src/components/ai/settings/VoiceCard.js`
- Modify: `frontend/src/pages/AiSettingsPage.js`, `frontend/src/components/ai/settings/PrivacyCard.js`
- Test: `frontend/src/components/ai/__tests__/settings.test.js`

**Interfaces:**
- Consumes: `getSettings`/`saveSettings` (blok `voice` dan kunci `voice_*`/`stt_*`), `saveSttKey`, `testStt`.
- `VoiceCard({ settings, onSaved })`:
  - saklar "Aktifkan fitur suara" (`voice_enabled`);
  - pilihan penyedia `OpenAI`/`Groq` (`stt_provider`); mengganti penyedia mengisi `stt_model` dengan `gpt-4o-mini-transcribe`/`whisper-large-v3-turbo`;
  - isian model, empat isian angka batas (label sama dengan Task 1);
  - tombol "Simpan" → `saveSettings({voice_enabled, stt_provider, stt_model, voice_daily_limit, voice_wa_daily_limit, voice_max_seconds, voice_wa_max_seconds})`;
  - isian kunci (`type="password"`) + "Simpan kunci" → `saveSttKey(key, provider)`; menampilkan `•••• <key_last4> (<penyedia kunci>)`;
  - bila `voice.key_provider` ada dan ≠ penyedia terpilih: peringatan `Kunci tersimpan untuk <A>; simpan kunci <B> untuk mengaktifkan.`;
  - `voice.last_error` → teks galat dengan waktunya (WIB);
  - tombol "Uji" → `testStt()` dan tampilkan `message`;
  - catatan: `Bila teks pemberitahuan privasi sudah Anda ubah, tambahkan kalimat bahwa pesan suara diubah menjadi teks oleh penyedia layanan suara.`
- `AiSettingsPage`: `VoiceCard` setelah `ApiKeyCard`. `PrivacyCard`: baris `Penyedia layanan suara: <OpenAI|Groq> (<aktif|nonaktif>)` dari `settings.voice`.

- [ ] **Step 1: Tulis uji yang gagal** di `settings.test.js`: ganti penyedia ke Groq → isian model `whisper-large-v3-turbo`; "Simpan kunci" memanggil `saveSttKey("sk-x", "groq")`; `voice.key_provider: "openai"` dengan penyedia `groq` → teks peringatan persis; "Uji" menampilkan pesan dari mock; isian kunci bertipe password dan tidak pernah berisi kunci tersimpan.
- [ ] **Step 2: Jalankan, pastikan gagal.**
- [ ] **Step 3: Implementasi** meniru struktur `ApiKeyCard.js` dan `PortalAgentCard.js`.
- [ ] **Step 4: Jalankan, pastikan lulus.**
- [ ] **Step 5: Commit** (`feat(ai): kartu pengaturan suara`).

---

### Task 8: Dokumen, gerbang, dan verifikasi akhir

**Files:**
- Modify: `docs/ai/README.md` (bagian baru "15. Suara"; tambah kunci suara di "11. Ringkasan pengaturan penting")

**Isi bagian "15. Suara"** (Bahasa Indonesia, kalimat pendek):
- apa yang dilakukan (mikrofon di Copilot dan Tanya Estora, pesan suara WhatsApp, Bacakan);
- cara memasang: pilih penyedia, simpan kunci, tekan Uji, nyalakan saklar; suara live hanya di mode Live;
- biaya (tarif di Global Constraints, masuk anggaran AI bulanan, berhenti saat anggaran habis) dan batas (harian per orang, per kontak WhatsApp, durasi);
- batasan: gateway WhatsApp tidak resmi tidak didukung; balasan pesan suara selalu draf; verifikasi identitas tetap harus diketik; kata STOP yang diucapkan tidak dihitung;
- privasi: rekaman mikrofon tidak disimpan; pesan suara WhatsApp tetap tersimpan seperti sebelumnya; kalimat pemberitahuan privasi baru;
- uji manual sekali dengan kunci sungguhan (spec §6) dan risiko format ogg (spec §9).

- [ ] **Step 1: Tulis dokumen.**
- [ ] **Step 2: Gerbang dan uji penuh.**
  - `scripts/gates/run.sh` → baris terakhir `GERBANG LULUS`.
  - `ruff check` → bersih.
  - `cd backend && MONGO_URL="$SA_URL" python -m pytest tests_ai -q -p no:cacheprovider` → semua lulus.
  - `cd backend && MONGO_URL="$SA_URL" python -m pytest tests_security -q -p no:cacheprovider` → semua lulus (router legacy berubah).
  - `cd frontend && CI=true yarn test --watchAll=false src/components/ai src/components/portal/ai src/components/omni src/pages` → semua lulus.
- [ ] **Step 3: Commit** (`docs(ai): panduan fitur suara`) dan push ke `claude/gifted-planck-e3eoi2`.

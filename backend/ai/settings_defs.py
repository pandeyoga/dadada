"""Definisi setting grup `ai` — dipisah dari settings_store (batas 800 baris); digabung ke DEFAULTS."""

PRIVACY_NOTICE = (
    "Anda sedang berbicara dengan asisten AI Estora. Percakapan ini diproses otomatis untuk "
    "membantu menjawab pertanyaan Anda. Balas \"STOP\" atau \"HUBUNGI STAF\" kapan saja untuk "
    "berhenti dan dilayani oleh staf kami. Pesan suara diubah menjadi teks secara otomatis oleh penyedia layanan suara."
)
PORTAL_NOTICE = (
    "Anda sedang berbicara dengan Tanya Estora, asisten AI. Asisten hanya membaca data milik akun Anda "
    "(unit, tagihan, KPR, progres rumah, dokumen, garansi, dan komplain) untuk menjawab pertanyaan Anda; "
    "jawabannya bisa keliru dan keputusan resmi tetap dari tim kami. Tekan \"Bicara dengan CS\" kapan saja "
    "untuk diteruskan ke staf, atau pilih \"Berhenti pakai asisten\" di menu untuk berhenti. Pesan suara diubah menjadi teks secara otomatis oleh penyedia layanan suara."
)
# Kategori pesan WhatsApp yang boleh diatur modenya (kategori terkunci-ke-sales ada di ai/triage.py).
CATEGORIES = ("stok_harga", "simulasi_kpr", "lokasi_fasilitas", "jadwal_survei", "berkas_kpr",
              "tagihan_pembayaran", "progres_serah_terima", "komplain", "sapaan_umum")


def _d(key, value, type_, label, help_, *, minimum=None, maximum=None, sensitive=False, options=None):
    return {"key": key, "value": value, "type": type_, "group": "ai", "label": label,
            "help": help_, "impact": "", "sensitive": sensitive, "min": minimum, "max": maximum,
            "options": options or [], "source": "SISTEM", "ref_group": None}


DEFAULTS_AI: dict = {d["key"]: d for d in [
    _d("ai.mode", "simulation", "str", "Mode Estora AI", "off | simulation | live. Live hanya aktif bila kunci API tersimpan.",
       sensitive=True, options=["off", "simulation", "live"]),
    _d("ai.model_main", "claude-opus-5-5", "str", "Model utama", "Model untuk Copilot & agen WhatsApp."),
    _d("ai.model_triage", "claude-haiku-5-5", "str", "Model pemilah", "Model murah untuk triase/klasifikasi."),
    _d("ai.effort_copilot", "medium", "str", "Effort Copilot", "low|medium|high|xhigh|max",
       options=["low", "medium", "high", "xhigh", "max"]),
    _d("ai.effort_wa", "medium", "str", "Effort agen WhatsApp", "low|medium|high|xhigh|max",
       options=["low", "medium", "high", "xhigh", "max"]),
    _d("ai.effort_triage", "low", "str", "Effort pemilah", "low|medium|high|xhigh|max",
       options=["low", "medium", "high", "xhigh", "max"]),
    _d("ai.copilot_max_tool_rounds", 6, "int", "Batas langkah alat Copilot",
       "Jumlah putaran alat per pertanyaan Copilot sebelum AI wajib menjawab dengan data yang ada.", minimum=2, maximum=12),
    _d("ai.budget_idr_month", 1500000, "money", "Anggaran AI per bulan (Rp)",
       "Peringatan admin di 80%, berhenti di 100%.", minimum=0, sensitive=True),
    _d("ai.usd_idr", 16000, "int", "Kurs USD-IDR untuk biaya AI", "Dipakai menghitung biaya Rupiah.", minimum=1),
    _d("ai.accuracy_threshold", 0.95, "pct", "Ambang akurasi untuk mode auto", "0-1.", minimum=0, maximum=1),
    _d("ai.accuracy_min_samples", 50, "int", "Minimum sampel akurasi", "Sampel terverifikasi sebelum auto boleh aktif.", minimum=1),
    _d("ai.accuracy_window_days", 30, "int", "Jendela akurasi (hari)", "", minimum=1),
    _d("ai.auto_sample_rate", 0.10, "pct", "Laju sampel audit mode auto", "0-1.", minimum=0, maximum=1),
    _d("ai.kpr_max_installment_ratio", 0.35, "pct", "Rasio maks cicilan KPR", "Cicilan / penghasilan.", minimum=0, maximum=1),
    _d("ai.web_research_enabled", False, "bool", "Riset web", "Izinkan AI mencari di web."),
    _d("ai.privacy_notice", PRIVACY_NOTICE, "str", "Pemberitahuan privasi AI", "Dikirim pada pesan pertama."),
    _d("ai.verification_ttl_days", 30, "int", "Masa berlaku verifikasi (hari)", "", minimum=1),
    _d("ai.category_modes", {c: "draft" for c in CATEGORIES}, "obj", "Mode per kategori",
       "kategori -> auto|draft|off."),
    _d("ai.portal_enabled", False, "bool", "Agen portal (Tanya Estora)",
       "Asisten AI untuk pembeli di portal. Mati sampai pemilik menyalakan.", sensitive=True),
    _d("ai.portal_daily_limit", 30, "int", "Batas pesan per pembeli per hari", "Agen portal; dihitung per hari (WIB).",
       minimum=1, maximum=500),
    _d("ai.portal_notice", PORTAL_NOTICE, "str", "Pemberitahuan agen portal", "Ditampilkan saat pembeli pertama kali membuka chat."),

    # --- 2d: cek berkas pra-KPR ---
    _d("ai.kpr_precheck_enabled", False, "bool", "Cek berkas KPR (AI)", "Periksa foto/PDF berkas KPR dari staf dan dari WhatsApp ber-izin. Mati sampai dinyalakan."),
    _d("ai.kpr_required_docs", {"karyawan": ["ktp", "kk", "npwp", "slip_gaji", "rekening_koran", "sk_kerja"],
                                "wiraswasta": ["ktp", "kk", "npwp", "siup_nib", "rekening_koran"]}, "obj",
       "Syarat berkas KPR", "profil -> daftar jenis: ktp, kk, npwp, slip_gaji, rekening_koran, sk_kerja, surat_nikah, siup_nib."),
    # --- akhir 2d ---
    # --- 2e: progres dari foto lapangan ---
    _d("ai.photo_progress_enabled", False, "bool", "Analisis progres dari foto",
       "Claude memperkirakan progres fase dari foto lapangan. Mati sampai pemilik menyalakan."),
    _d("ai.photo_progress_daily_limit", 30, "int", "Batas analisis foto otomatis per hari",
       "Foto berlebih bisa dianalisis manual.", minimum=1, maximum=500),
    _d("ai.photo_progress_gap_points", 15, "int", "Selisih minimal untuk usulan (poin)",
       "Usulan ubah progres fase manual dibuat bila perkiraan tengah berbeda sekian poin dari progres tercatat.",
       minimum=1, maximum=100),
    # --- akhir 2e ---
]}

# ---- Tahap 2b/2c: briefing pagi, laporan mingguan, penjaga anggaran (blok terpisah; tampil di /api/ai/settings)
KEYS_2B = ("briefing_enabled", "briefing_roles", "weekly_report_enabled", "budget_guard_enabled", "budget_near_pct",
           "budget_progress_lag_pct", "budget_spike_factor")
DEFAULTS_AI.update({d["key"]: d for d in [
    _d("ai.briefing_enabled", False, "bool", "Briefing pagi AI", "Ringkasan harian 06.40 WIB per penerima (memakai izin penerima)."),
    _d("ai.briefing_roles", ["owner", "sales_manager", "finance_manager", "project_manager"], "list",
       "Peran penerima briefing", "Daftar peran yang menerima briefing pagi & laporan mingguan."),
    _d("ai.weekly_report_enabled", False, "bool", "Laporan mingguan AI", "Laporan 7 hari tiap Senin 07.10 WIB (PDF + Excel)."),
    _d("ai.budget_guard_enabled", False, "bool", "Penjaga anggaran AI", "Pemindaian harian 05.50 WIB atas item anggaran proyek."),
    _d("ai.budget_near_pct", 0.90, "pct", "Ambang hampir habis", "Realisasi / RAB item (0-1).", minimum=0, maximum=1),
    _d("ai.budget_progress_lag_pct", 0.80, "pct", "Ambang progres fisik tertinggal", "Progres fisik di bawah ini = tertinggal (0-1).",
       minimum=0, maximum=1),
    _d("ai.budget_spike_factor", 3.0, "pct", "Faktor lonjakan realisasi", "Realisasi 7 hari > faktor x rata-rata mingguan 8 minggu.",
       minimum=1),
]})

# ---- Suara: mikrofon (STT) dan pesan suara WhatsApp. Kunci penyedia ada di channel_accounts (code "stt"), bukan di sini.
# Model OpenAI yang dimatikan 26 Feb 2027 (developers.openai.com/api/docs/deprecations). Org yang terlanjur menyimpannya
# dibaca sebagai penggantinya, supaya suara tidak mati sendiri pada tanggal itu.
RETIRED_STT_MODELS = {m: "gpt-transcribe" for m in (
    "gpt-4o-mini-transcribe", "gpt-4o-mini-transcribe-2025-03-20", "gpt-4o-mini-transcribe-2025-12-15",
    "gpt-4o-transcribe", "whisper-1")}
KEYS_VOICE = ("voice_enabled", "stt_provider", "stt_model", "voice_daily_limit", "voice_wa_daily_limit",
              "voice_max_seconds", "voice_wa_max_seconds")
DEFAULTS_AI.update({d["key"]: d for d in [
    _d("ai.voice_enabled", False, "bool", "Fitur suara", "Mikrofon di Copilot/portal dan transkripsi pesan suara WhatsApp. Perlu mode live dan kunci suara."),
    _d("ai.stt_provider", "openai", "str", "Penyedia suara", "openai | groq.", options=["openai", "groq"]),
    _d("ai.stt_model", "gpt-transcribe", "str", "Model suara", "Model transkripsi penyedia (groq: whisper-large-v3-turbo)."),
    _d("ai.voice_daily_limit", 30, "int", "Batas mikrofon per orang per hari", "Jumlah rekaman mikrofon per pengguna per hari.",
       minimum=1, maximum=500),
    _d("ai.voice_wa_daily_limit", 10, "int", "Batas pesan suara WhatsApp per kontak per hari",
       "Pesan suara yang ditranskripsi per kontak per hari.", minimum=1, maximum=200),
    _d("ai.voice_max_seconds", 60, "int", "Durasi maksimal rekaman mikrofon (detik)", "Rekaman lebih lama dipotong/ditolak.",
       minimum=10, maximum=300),
    _d("ai.voice_wa_max_seconds", 300, "int", "Durasi maksimal pesan suara WhatsApp (detik)",
       "Pesan suara lebih lama tidak ditranskripsi.", minimum=30, maximum=900),
]})

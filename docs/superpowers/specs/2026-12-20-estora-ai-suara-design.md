# Estora AI: suara (ubah suara jadi teks dan bacakan jawaban)

Status: disetujui pemilik dan sudah dikerjakan (20 Des 2026).

> **Perubahan 22 Des 2026.** Model bawaan OpenAI diganti dari `gpt-4o-mini-transcribe` ke `gpt-transcribe` (USD 0,0045/menit),
> karena OpenAI mematikan model lama pada 26 Februari 2027. Permintaannya memakai `languages`, bukan `language`. Nama model
> dan tarif lama di bawah dibiarkan sebagai catatan keputusan awal; yang berlaku ada di `docs/ai/README.md` §15.

## 1. Maksud

Orang bisa berbicara ke Estora AI, bukan hanya mengetik. Ada tiga tempat:

1. **Copilot staf** (`/ai`): tombol mikrofon di kotak ketik.
2. **"Tanya Estora"** di portal pembeli: tombol mikrofon yang sama.
3. **Inbox WhatsApp**: pesan suara dari pembeli diubah jadi teks. Agen penjualan menyusun draf balasan dari teks itu.

Ditambah tombol **"Bacakan"** pada jawaban AI di Copilot dan "Tanya Estora".

Kenapa: banyak pembeli di Indonesia lebih suka mengirim pesan suara daripada mengetik. Saat ini agen WhatsApp tidak bisa memahaminya; percakapan hanya diberi label "Butuh sales · pesan suara" dan draf meminta pembeli mengetik ulang. Di ponsel, berbicara juga lebih cepat daripada mengetik.

## 2. Sasaran, bukan sasaran, dan yang harus dihindari

**Sasaran**
- Ucapan Bahasa Indonesia jadi teks dengan cukup tepat untuk istilah perumahan (KPR, IPL, BAST, uang muka, nama blok seperti C-12).
- Biaya suara masuk ke anggaran AI bulanan yang sudah ada dan berhenti bersama anggaran itu.
- Jalan di Chrome, Edge, Safari (termasuk iPhone), dan Firefox untuk tombol mikrofon.

**Bukan sasaran (tahap ini)**
- Percakapan suara penuh dua arah tanpa layar (AI menjawab dengan suara secara otomatis, terus-menerus).
- Transkripsi waktu nyata kata demi kata saat berbicara.
- Pesan suara di kanal gateway WhatsApp tidak resmi. Gateway itu tidak meneruskan file suara, jadi perilakunya tetap seperti sekarang.
- Fitur suara di aplikasi penghuni (prototipe).
- Membacakan pesan di Inbox WhatsApp.

**Yang harus dihindari** (gagal walaupun secara teknis jalan)
- **Teks hasil suara terkirim tanpa dibaca manusia.** Di Copilot dan portal, teks hanya masuk ke kotak ketik. Di WhatsApp, balasan untuk pesan suara selalu berupa draf, walaupun kategori itu disetel "auto".
- **Transkrip palsu tampil seolah sungguhan.** Tanpa kunci layanan suara, tombol mikrofon nonaktif dengan penjelasan; tidak ada teks contoh yang disisipkan.
- **Biaya lepas kendali.** Ada batas per orang per hari, batas durasi, dan semuanya berhenti saat anggaran AI habis.
- **Rekaman disimpan diam-diam.** Rekaman dari tombol mikrofon tidak disimpan; dibuang setelah diubah jadi teks. Pesan suara WhatsApp tetap disimpan seperti sekarang (sudah begitu sebelum fitur ini).

## 3. Batasan

- Claude tidak bisa mendengar audio. Pengubah suara ke teks memakai layanan terpisah.
- Aturan repo (`AGENTS.md` bagian 2) yang berlaku:
  - Router AI dan portal adalah legacy dengan ratchet G1: rute baru tidak boleh menambah pemakaian `db` di router. Logika ditaruh di modul `backend/ai/`.
  - Tanpa nilai bawaan untuk env bernama `*KEY*`, `*TOKEN*` dan sejenisnya (G6). Kunci disimpan terenkripsi per perusahaan, bukan di env.
  - Tanpa `random` untuk id (G7). Waktu `*_at` aware UTC.
  - Ukuran berkas: `.py` ≤ 800 baris, JS ≤ 500, berkas di `services/` dan `utils/` ≤ 300 (G14).
  - Tanpa koleksi Mongo baru. Biaya dicatat di `ai_usage`, transkrip di dokumen `messages` yang sudah ada.
- Tanpa dependensi Python atau JS baru. `httpx` sudah ada; unggah berkas sudah didukung.
- Uji backend di `backend/tests_ai` (Mongo lokal, `httpx.MockTransport` untuk panggilan keluar). Uji frontend jest + React Testing Library.

## 4. Pendekatan (dipilih pemilik: A)

| | Pendekatan | Biaya kira-kira | Catatan |
|---|---|---|---|
| **A (dipilih)** | API transkripsi berformat OpenAI. Penyedia dipilih di Pengaturan AI: **OpenAI** (`gpt-4o-mini-transcribe`, bawaan) atau **Groq** (`whisper-large-v3-turbo`) | OpenAI ±USD 0,003/menit. Groq ±USD 0,04/jam, minimal 10 detik per rekaman | Format API sama, satu kode untuk keduanya. Suara dikirim ke server luar negeri, sama seperti teks ke Claude sekarang |
| B | Google Cloud Speech-to-Text (Chirp) | ±USD 0,016/menit | Bisa diproses di Asia; pemasangan lebih rumit (proyek GCP, berkas kredensial) |
| C | Pengenal suara bawaan browser | Gratis | Tidak bisa untuk pesan suara WhatsApp; tidak jalan di Firefox; mutu berbeda per perangkat |

Pemilik memilih A karena biayanya kecil, pemasangannya cukup satu kunci, dan bisa beralih penyedia atau model tanpa mengubah kode. Harga per menit OpenAI hanya terkonfirmasi dari sumber pihak ketiga; dicek ulang saat memasang kunci.

"Bacakan" tidak memakai layanan luar: memakai suara bawaan perangkat (Web Speech `speechSynthesis`), gratis.

## 5. Rancangan

### 5.1 Pengaturan (halaman Pengaturan AI, kartu baru "Suara")

| Kunci setting | Bawaan | Arti |
|---|---|---|
| `ai.voice_enabled` | `false` | Saklar utama fitur suara (mikrofon dan transkripsi WhatsApp) |
| `ai.stt_provider` | `"openai"` | `openai` atau `groq` |
| `ai.stt_model` | `"gpt-4o-mini-transcribe"` | Nama model. Saat penyedia diganti di kartu, isian model diganti ke bawaan penyedia itu (`whisper-large-v3-turbo` untuk Groq) dan tetap bisa diubah |
| `ai.voice_daily_limit` | `30` | Batas transkripsi mikrofon per orang per hari (WIB), berlaku untuk staf dan pembeli |
| `ai.voice_wa_daily_limit` | `10` | Batas transkripsi pesan suara WhatsApp per nomor kontak per hari (WIB). Di atas batas: perilaku lama (5.5 langkah 5). *Keputusan pembuat rancangan*: mencegah satu kontak menghabiskan anggaran semua orang |
| `ai.voice_max_seconds` | `60` | Batas panjang rekaman mikrofon. Perekam berhenti otomatis |
| `ai.voice_wa_max_seconds` | `300` | Pesan suara WhatsApp yang lebih panjang tidak ditranskripsi (memakai perilaku lama) |

- **Kunci layanan suara** disimpan seperti kunci Claude: terenkripsi di `channel_accounts` dengan `code: "stt"`, hanya 4 karakter terakhir yang tampil. Penyedia ikut disimpan di baris yang sama (`provider`). *Keputusan pembuat rancangan*:
  - Kunci hanya berlaku untuk penyedia yang tercatat bersamanya. Bila `ai.stt_provider` diganti (lewat kartu atau `PUT /api/ai/settings`), kunci lama tidak dihapus, tetapi suara dianggap tidak live sampai kunci untuk penyedia baru disimpan. Kartu menampilkan peringatan "Kunci tersimpan untuk OpenAI; simpan kunci Groq untuk mengaktifkan".
  - Bila penyedia menolak kunci (401/403) saat dipakai, galat terakhir dan waktunya disimpan di baris kunci (`last_error`, `last_error_at`) dan tampil di kartu. Suara tidak dimatikan otomatis; transkripsi berikutnya tetap dicoba. Menyimpan kunci baru menghapus galat terakhir.
- Kartu punya tombol **"Uji"**: memanggil daftar model penyedia dengan kunci itu (tanpa biaya transkripsi) dan menampilkan berhasil atau galat. Hasil uji tidak disimpan, kecuali galat kunci yang mengikuti aturan di atas.
- Rute admin baru di `ai_router` (izin `ai_settings: manage`, dicatat di audit log seperti kunci Claude): simpan kunci suara dan uji koneksi suara. Setting biasa lewat `GET/PUT /api/ai/settings` yang sudah ada.
- **Suara "live"** hanya bila: `ai.voice_enabled` hidup, mode AI efektif `live`, dan kunci suara tersimpan untuk penyedia yang sedang dipilih. Selain itu suara dianggap tidak tersedia.

### 5.2 Layanan transkripsi (`backend/ai/stt.py`, modul baru)

- Satu fungsi utama: transkripsikan bytes audio untuk satu perusahaan, dengan konteks (siapa, dari mana). Hasil: teks, durasi detik, penyedia, model.
- Alamat API:
  - OpenAI: `https://api.openai.com/v1/audio/transcriptions`
  - Groq: `https://api.groq.com/openai/v1/audio/transcriptions`
  - Kirim `model`, `language=id`, dan `prompt` berisi kosakata perumahan (KPR, IPL, BAST, uang muka, akad, serah terima, nama proyek perusahaan) agar istilah itu dikenali.
- Klien `httpx` dengan transport yang bisa diganti di uji (pola yang sama dengan `wa_channels.TRANSPORT`). Batas waktu 30 detik.
- Batas berkas: 10 MB. Jenis yang diterima: webm, ogg, mp4/m4a, mpeg/mp3, wav.
- **Galat penyedia** (kunci salah, kuota, 5xx, waktu habis) jadi pesan Bahasa Indonesia yang ramah, tanpa membocorkan isi respons penyedia ke pembeli.
- **Biaya:** setiap transkripsi berhasil mencatat satu dokumen `ai_usage` dengan `model` = nama model suara, `context.kind = "stt"`, `context.user_id` atau `context.message_id`, `context.channel` (`copilot`, `portal`, `whatsapp`), `seconds`, `cost_usd`, `cost_idr`. Karena memakai `ai_usage`, total bulanan dan status anggaran (peringatan 80 %, berhenti 100 %) otomatis ikut.
  - Tarif di `budget.py` sebagai tabel per model: `gpt-4o-mini-transcribe` USD 0,003/menit; `whisper-large-v3-turbo` USD 0,04/jam dengan minimum tagih 10 detik. Model tak dikenal memakai tarif termahal di tabel dan mencatat peringatan log (sama seperti tarif Claude).
  - Durasi diambil dari respons penyedia bila ada. Bila tidak ada, perkirakan dari ukuran berkas dengan asumsi bitrate rendah (hasilnya cenderung lebih mahal, bukan lebih murah).
- **Batas harian** per orang dihitung dari dokumen `ai_usage` hari ini (WIB) dengan `context.kind = "stt"` dan `context.user_id` itu. Diperiksa sebelum memanggil penyedia.
- Status anggaran `stop` → tidak memanggil penyedia.

### 5.3 Tombol mikrofon (Copilot dan "Tanya Estora")

Tampilan di kotak ketik:

```
[📎] [🎤]  Tulis pertanyaan…                         [↑]

Merekam:  ● 0:12 / 1:00   [■ Selesai]  [✕ Batal]
Memproses: ⏳ Mengubah suara jadi teks…
```

- Ketuk mikrofon → browser meminta izin mikrofon → merekam dengan `MediaRecorder` (webm/opus di Chrome dan Firefox, mp4 di Safari). Selama merekam tampil titik merah, durasi, tombol Selesai dan Batal. Berhenti otomatis di `ai.voice_max_seconds`.
- Selesai → unggah ke backend → teks **ditambahkan** ke isi kotak ketik (tidak menimpa yang sudah diketik) dan kursor fokus di kotak. **Tidak terkirim otomatis.**
- Rute baru:
  - Staf: `POST /api/ai/voice/transcribe` di `ai_router`, izin `ai_copilot: use`, berkas multipart.
  - Pembeli: `POST /api/portal/ai/voice/transcribe` di `portal_ai_router`, `get_portal_user`, hanya bila agen portal aktif (`ai.portal_enabled`) dan pembeli belum menekan STOP.
  - Keduanya memanggil logika di `backend/ai/` (router tetap tipis).
- Status tombol:
  - Suara tidak live (saklar mati, simulasi, atau kunci kosong):
    - Copilot: tombol tampil nonaktif dengan keterangan "Aktif setelah fitur suara dan kuncinya dipasang di Pengaturan AI".
    - Portal: tombol tidak tampil.
  - Browser tidak punya `MediaRecorder` atau `getUserMedia`: tombol tidak tampil.
  - Galat (izin ditolak, batas harian tercapai, anggaran habis, penyedia gagal, rekaman kosong) tampil di baris galat kotak ketik, dengan teks Bahasa Indonesia.
- Status ketersediaan suara dikirim lewat respons status yang sudah dipanggil masing-masing layar (Copilot: setting atau status AI; portal: `GET /api/portal/ai/status`), sebagai satu flag `voice_available`.

### 5.4 Tombol "Bacakan" (Copilot dan "Tanya Estora")

- Tombol kecil di bawah setiap jawaban AI yang sudah selesai: "Bacakan" ↔ "Berhenti".
- Memakai `speechSynthesis` dengan suara berbahasa Indonesia (`lang` diawali `id`). Teks dibersihkan dari markdown (tanda bintang, pagar, tautan, tabel) sebelum dibaca.
- Tombol hanya tampil bila perangkat punya suara Bahasa Indonesia. Bila tidak ada, tombol disembunyikan (jangan dibaca dengan logat Inggris).
- Hanya satu jawaban dibacakan pada satu waktu. Membuka jawaban lain atau menutup panel menghentikan suara.
- Tidak butuh kunci, tidak dicatat biaya, tidak tergantung `ai.voice_enabled`.

### 5.5 Pesan suara WhatsApp

Alur di `process_job` (`backend/ai/wa_agent.py`), menggantikan cabang `mtype == "audio"`:

1. Pemeriksaan yang sudah ada tetap di depan: AI mati, STOP dari kontak, anggaran.
2. Pesan suara **ditranskripsi** bila semua ini terpenuhi:
   - suara live (5.1);
   - file suara tersimpan (`media.file_id` ada; kanal Cloud API dan Coexistence dalam mode live);
   - durasi ≤ `ai.voice_wa_max_seconds` (bila durasi belum diketahui sebelum transkripsi, pakai batas ukuran berkas setara);
   - nomor kontak ini belum melewati `ai.voice_wa_daily_limit` hari ini (dihitung dari `ai_usage` dengan `context.kind = "stt"`, `context.channel = "whatsapp"`, dan nomor kontak);
   - status anggaran bukan `stop`.
3. Bila berhasil:
   - simpan di dokumen `messages`: `media.transcript`, `media.transcript_at`, `media.transcript_model`;
   - teks transkrip dipakai sebagai teks pesan untuk alur biasa (triase, jawaban, verifikasi);
   - draf yang dibuat **selalu mode draf** (tidak pernah dikirim otomatis) dan diberi flag `dari_pesan_suara`.
4. Bila sudah ada transkrip (pekerjaan diulang), pakai yang ada; jangan transkripsi dua kali.
5. Bila tidak bisa atau gagal: perilaku lama `_voice_note` (label "Butuh sales · pesan suara", draf "mohon tuliskan" maksimal satu per 30 menit). Galat disimpan di `media.transcript_error` untuk diagnosa.

Inbox (`MessageBubble.js`), di bawah pemutar suara:

```
▶ ━━━━━━━━━ 0:18
Transkrip otomatis · bisa keliru
"Pak, unit tipe 45 di blok C masih ada? Saya mau tanya KPR-nya."
```

- `body` pesan tetap `[audio]` agar logika lain (aktivitas lead, deteksi STOP) tidak berubah. Kata STOP yang diucapkan tidak dianggap STOP (STOP tetap harus diketik).

### 5.6 Privasi

- Teks pemberitahuan bawaan WhatsApp (`PRIVACY_NOTICE`) dan portal (`PORTAL_NOTICE`) ditambah satu kalimat: "Pesan suara diubah menjadi teks secara otomatis oleh penyedia layanan suara." Perusahaan yang sudah mengganti teksnya tidak berubah; kartu Suara mengingatkan admin untuk menambahkannya sendiri.
- Kartu Privasi di Pengaturan AI menyebut penyedia suara yang aktif.
- Rekaman mikrofon tidak disimpan di server: diteruskan ke penyedia lalu dibuang. Log tidak memuat isi transkrip.

## 6. Uji

**Backend (`tests_ai`)**
- Transkripsi berhasil untuk OpenAI dan Groq (alamat, `model`, `language=id` benar), biaya tercatat di `ai_usage` termasuk minimum 10 detik Groq.
- Suara tidak live → rute mengembalikan galat "tidak tersedia", penyedia tidak dipanggil.
- Batas harian per orang, batas ukuran berkas, jenis berkas ditolak, anggaran `stop`.
- Galat penyedia (401, 429, 500, waktu habis) → pesan ramah, tanpa biaya tercatat.
- Portal: pembeli lain atau agen portal mati → ditolak; STOP → ditolak.
- WhatsApp: pesan suara dengan `file_id` → transkrip tersimpan, draf mode draf walau kategori "auto", flag `dari_pesan_suara`; pekerjaan diulang tidak mentranskripsi dua kali; tanpa `file_id` (gateway tidak resmi) atau suara tidak live → perilaku lama (uji `test_voice_note.py` lama tetap lulus untuk jalur ini); pesan terlalu panjang → perilaku lama; kontak melewati batas harian → perilaku lama.
- Simpan dan uji kunci suara: hanya `ai_settings: manage`, tercatat di audit, kunci tidak pernah dikembalikan utuh.
- Ganti penyedia tanpa kunci baru → suara tidak live; penyedia menolak kunci → `last_error` tersimpan dan tampil; simpan kunci baru menghapusnya.

**Frontend (jest)**
- Tombol mikrofon: nonaktif dengan keterangan saat suara tidak live (Copilot), tersembunyi (portal); alur merekam → selesai → teks ditambahkan ke kotak ketik tanpa terkirim; batal; galat tampil. `MediaRecorder` dan `getUserMedia` dipalsukan.
- "Bacakan": tampil hanya bila ada suara Indonesia; mulai dan berhenti; markdown dibersihkan. `speechSynthesis` dipalsukan.
- `MessageBubble`: transkrip tampil dengan label "Transkrip otomatis · bisa keliru".
- Kartu Suara: simpan kunci, ganti penyedia mengganti model bawaan, tombol Uji.

**Manual sekali dengan kunci sungguhan** (saat pemasangan, bukan di CI): rekaman Chrome (webm), Safari iPhone (mp4), dan satu pesan suara WhatsApp (ogg/opus) ke OpenAI dan ke Groq. Catat hasil dan harga di dokumen panduan.

## 7. Dokumen

- `docs/ai/README.md`: bagian "Suara" (cara pasang kunci, biaya, batasan kanal tidak resmi, privasi).
- Panduan pengguna AI yang sudah ada: langkah memakai mikrofon dan "Bacakan".

## 8. Diserahkan ke pembuat

- Pembagian kode antara modul baru dan modul yang ada, nama fungsi, dan bentuk respons rute, selama mengikuti aturan di bagian 3.
- Bentuk ikon, animasi perekaman, dan tata letak kartu Suara, mengikuti komponen UI yang sudah ada.
- Cara memperkirakan durasi dari ukuran berkas (asalkan cenderung lebih mahal).
- Penanganan izin mikrofon yang ditolak permanen (pesan cara mengaktifkan di browser).

## 9. Risiko

- **Format ogg WhatsApp.** Referensi API kedua penyedia mencantumkan ogg, tetapi belum diuji dengan kunci sungguhan di sini. Bila ditolak, pesan suara WhatsApp jatuh ke perilaku lama dan dicatat di `media.transcript_error`; perbaikan (mis. konversi format) jadi pekerjaan lanjutan.
- **Model OpenAI dihentikan.** Satu sumber pihak ketiga menyebut `gpt-4o-mini-transcribe` akan dihentikan Februari 2027. Model bisa diganti lewat setting tanpa mengubah kode; tabel tarif perlu entri model baru.
- **Salah dengar angka dan nama.** Dikurangi dengan `prompt` kosakata, teks tidak pernah terkirim otomatis, dan label "bisa keliru" di Inbox.

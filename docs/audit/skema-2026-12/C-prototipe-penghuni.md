# Audit skema data C — Prototipe aplikasi penghuni "Rumah Dalam Genggaman"

Tanggal audit: 12 Desember 2026 · Repo: `/home/user/dadada` @ `b595b36` · Sifat: baca-saja (tidak ada berkas repo yang diubah)

**Singkatan jalur** (semua bukti ditulis `berkas:baris`):

- `P/` = `frontend/src/prototype/`
- `B/` = `backend/`
- `SPEC` = `docs/superpowers/specs/2026-11-25-aplikasi-penghuni-prototype-design.md`
- `PLAN` = `docs/superpowers/plans/2026-11-25-aplikasi-penghuni-prototype.md`

**Metode.** Saya membaca spek, rencana, seluruh `P/services/**` (store, ids, clock, fixtures, api), layar yang membaca state, serta modul backend yang akan menjadi sumber data (portal, scope, keamanan portal, AR/kuitansi, booking fee, bukti transfer, BAST, garansi, komplain, notifikasi, mitra/fee, GL, indeks, kamus `reference*`). Rujukan silang antar-fixture saya periksa dengan skrip Node atas salinan fixture di scratchpad (bukan di repo). Hasilnya ada di Lampiran A.

**Batas.** Ini audit skema dan model data, bukan audit UI atau keamanan kode. Penilaian keparahan berlaku **untuk saat fitur dibangun sungguhan**. Untuk prototipe demo, banyak temuan wajar dan memang disengaja.

---

## 0. Ringkasan eksekutif

| Keparahan | Jumlah | ID |
|---|---|---|
| **Kritis** | 5 | A-01, A-02, A-03, B-01, B-02 |
| **Tinggi** | 12 | A-04, A-06, A-13, A-14, B-03, B-04, B-05, B-06, B-07, B-09, B-10, B-11 |
| **Sedang** | 13 | A-05, A-07, A-08, A-09, A-10, A-12, A-16, B-08, B-12, B-13, B-14, B-15, B-17 |
| **Rendah** | 3 | A-11, A-15, B-16 |
| **Total** | **33** | |

**Lima temuan teratas**

1. **A-01 (Kritis):** pembayaran berubah "lunas" karena pengguna mengetuk "Saya sudah bayar", dan nominalnya diambil dari klien. Backend memegang prinsip sebaliknya: bukti = klaim, bukan pelunasan.
2. **B-02 (Kritis):** IPL, isi ulang (PPOB), pasar warga, sewa fasilitas, jasa rumah, poin, dan pencairan komisi tidak punya tempat di GL/AR. Backend belum punya gateway pembayaran maupun akun buku besar untuk uang tersebut.
3. **B-01 (Kritis):** penghuni yang bukan pembeli (keluarga, penyewa, ART) tidak bisa dimodelkan di `portal_users`. Jalan pintas "beri mereka `customer_id` pemilik" akan membocorkan AR, KYC, dokumen, dan pembatalan milik pemilik.
4. **A-02 (Kritis):** BAST hanyalah bendera di klien (`mode='resident'`). Riwayat warga, IPL, dan garansi tidak terikat pada `unit_handovers`, dan BAST yang dibatalkan tidak dimodelkan.
5. **A-03 (Kritis):** hampir semua entitas warga tidak punya kunci kepemilikan (org/kawasan/unit/rumah tangga). Begitu ada lebih dari satu rumah, data bocor antarwarga dan kueri pengelola tidak mungkin disusun.

**Tiga keputusan pemilik terpenting** (rincian di §5)

1. **Siapa pemilik uang IPL dan kas kawasan.** Pilihannya: developer sebagai pengelola (di GL Estora), badan pengelola terpisah (org/ledger sendiri), atau RT/paguyuban (Estora hanya mencatat). Pilihan ini menentukan `org_id`, akun GL, pajak, dan rekening.
2. **Model identitas dan hak.** Perlu diputuskan: rumah tangga dengan anggota berperan; siapa yang boleh masuk aplikasi, siapa membayar IPL, siapa memilih di polling; perlakuan penyewa/ART; persetujuan CCTV; serta batas "kawasan" (proyek atau cluster).
3. **Jalur bayar dan cakupan fitur uang di MVP.** Gateway VA/QRIS atau unggah bukti (pola `payment_intake`)? Apakah pasar warga, PPOB, poin, dan dompet masuk MVP? Saran: dompet bersaldo tidak masuk tanpa izin uang elektronik BI.

---

## 1. Peta entitas prototipe (ringkas)

Semua state hidup dalam satu objek `ProtoState` di `localStorage` (`P/services/initialState.js:14-32`). Layar membacanya lewat fungsi `api/*` atau langsung lewat `useProto` (lihat A-13).

| Entitas | Letak di state | Kunci/field utama | Dibentuk di |
|---|---|---|---|
| Sesi/persona | `session`, `mode`, `onboarding`, `location` | `persona`, `loggedIn`, `phone` (lokal `08…`), `demoClock` | `api/session.js` |
| Proyek, unit milik, tetangga, satpam | `world.project/unit/resident/neighbors/guards` | unit = **kode blok** `C-12`, tanpa id | `fixtures/world.js:12-26` |
| Perjalanan pembeli | `buyer.journey` | `steps[]`, `current` (indeks), `progress` | `fixtures/buyer.js:7-11` |
| Cicilan/DP | `buyer.installments[]` | `id` semantik (`dp-3`), `amount`, `dueDate`, `status`, `receiptId` | `fixtures/buyer.js:13-18` |
| KPR, dokumen, promo, referral | `buyer.kpr/documents/promos/referral` | nilai tersimpan (`monthly`), status berupa teks | `fixtures/buyer.js:28-43` |
| Pintu, kode akses, tamu, log | `security.door/accessCodes/guestPasses/doorLog/gateLog` | `pin` polos, `code` 6 huruf, `who`/`name` teks | `fixtures/resident.js:19-38` |
| SOS, patroli, kontak darurat | `security.sos/patrols/contacts` | `unit:'C-12'`, `acceptedBy:'Joko'` | `api/sos.js`, `fixtures/resident.js:40-49` |
| Energi | `security.energy` (salah domain) | `kwh`, `lastKwh`, `deltaPct` tersimpan | `fixtures/resident.js:18` |
| Tagihan IPL | `bills.ipl[]` | `id: ipl-YYYY-MM`, `period` berupa label, `status` | `fixtures/resident.js:55-65` |
| Pembayaran & kuitansi | `bills.payments[]`, `bills.receipts[]` | satu daftar untuk semua jenis uang | `api/payments.js`, `fixtures/resident.js:86-93` |
| Kas kawasan | `bills.cashOpening/cashReport[]` | `in/out` tersimpan + `items[]` | `fixtures/resident.js:66-95` |
| PPOB | `bills.ppobCatalog/ppobTx` | `price` = nominal + biaya admin | `fixtures/resident.js:97-103`, `api/bills.js` |
| Komunitas | `community.announcements/events/groups/polls/chats` | penghitung tersimpan (`going`, `members`, `votes`) | `fixtures/community.js` |
| Pasar, jasa, fasilitas | `community.market/services/facilities/cart/orders/bookings` | penjual/penyedia = teks, harga jasa = teks | `fixtures/community.js:30-67` |
| Tiket, garansi, renovasi, booking fasilitas, keluarga, perangkat | `care.*` | tiket tanpa unit; garansi tanpa BAST | `fixtures/ops.js:5-48` |
| Pengelola | `manager.units/iplPeriods/vendors/announcements/occupancy` | unit dikunci kode blok; status IPL kosakata lain | `fixtures/ops.js:52-68` |
| Mitra | `partner.*` | `code`, `points`, komisi `title`, `leaderboard` per nama | `fixtures/partner.js` |
| Notifikasi | `notifications[]` | `audience` buyer/resident, `tier`, `link` rute UI, `about` | `fixtures/ops.js:73-85` |

---

## 2. Bagian 1 — Konsistensi internal skema prototipe

### A-01 · Kritis · Pembayaran "lunas" ditentukan klien, dan nominalnya dari klien

- **Bukti:**
  - `P/services/api/payments.js:66-94`: `startPayment` menerima `amount` dari pemanggil dan menyimpannya (`:83`) tanpa membandingkan dengan `target.amount`.
  - `P/services/api/payments.js:101-132`: `confirmPayment(paymentId)` langsung menulis `status:'paid'` ke target dan menerbitkan kuitansi.
  - `P/components/PayFlow.js:89` memanggilnya dari tombol "Saya sudah bayar".
  - `SPEC:240`: "tombol 'Saya sudah bayar' … mengubah status ke lunas".
  - `startPayment` mengizinkan pembayaran kedua untuk target yang masih `pending` (hanya status `paid` yang ditolak, `:73`), sehingga satu tagihan bisa punya banyak VA aktif.
- **AKIBAT:** bila bentuk API ini dipertahankan (`confirmPayment` bisa dipanggil klien), siapa pun dapat menandai tagihan lunas atau membayar Rp1 untuk tagihan Rp150.000. Kuitansi terbit tanpa uang masuk, dan laporan kas serta tingkat bayar IPL menjadi fiktif.
- **PENYEBAB:** simulasi pembayaran dirancang sebagai aksi klien, dan spek §9 tidak menulis kontrak "siapa yang berwenang menyatakan lunas".
- **Rekomendasi:**
  - Status lunas hanya boleh diubah oleh webhook gateway yang tertandatangani (idempoten per `provider_ref`) atau oleh verifikasi finance. Pola ini sudah ada di `B/payment_intake.py:1-20` ("Bukti = KLAIM, bukan pelunasan").
  - Nominal selalu dihitung server dari tagihan.
  - Hanya boleh ada satu niat bayar `pending` per target (indeks unik parsial, lihat §4 `payment_intents`).
  - Tombol "Saya sudah bayar" diganti dengan "Kirim bukti" atau "Cek status".

### A-02 · Kritis · Transisi pembeli → warga (BAST) hanya bendera klien; data warga tidak berjangkar pada BAST

- **Bukti:**
  - `P/services/api/session.js:43-60` (`simulateBast`) hanya mengubah `mode`, `journey.current=5`, `progress=100`. Tidak ada catatan BAST, nomor, tanggal, atau unit.
  - `P/services/api/session.js:29-36`: `setPersona('resident')` menjadikan warga **tanpa** BAST, sementara journey tetap "Bangun 72 %".
  - `P/services/api/care.js:106`: `handed = journey.current >= 5 || mode === 'resident'`, yaitu dua sumber kebenaran.
  - Setelah BAST:
    - `dp-3..dp-5` tetap `unpaid` (`P/services/fixtures/buyer.js:16-18`).
    - KPR tetap "menunggu rumah siap" (`:28`).
    - Dokumen BAST tetap tertulis "menunggu rumah siap" (`P/services/api/buyer.js:97-100`), padahal layar dokumen rumah menulis "Tersedia" (`P/services/api/care.js:109`).
  - Data warga sudah ada sebelum BAST:
    - IPL Sep–Nov 2026 lunas (`P/services/fixtures/resident.js:60-65`).
    - Log pintu (`:27-32`).
    - Tiket "atap dapur merembes" pada rumah yang masih 72 % (`P/services/fixtures/ops.js:11`).
    - Garansi mulai 30–200 hari lalu (`P/services/fixtures/ops.js:29-36`). Garansi struktur mulai 200 hari lalu, padahal foto "Pembersihan lahan" baru 140 hari lalu (`P/services/fixtures/buyer.js:21`).
- **AKIBAT:** akses ke pintu, CCTV, dan gerbang bisa diberikan sebelum serah terima sah. Garansi dihitung dari tanggal yang salah, padahal backend menghitungnya dari tanggal BAST (`B/handover_engine.py:327-332`). IPL ditagih sebelum rumah diterima. BAST yang dibatalkan (`B/handover_engine.py:383-417`) tidak mencabut akses warga. Terakhir, `handover_check` di backend menahan BAST bila ada kewajiban bayar (kode `pelunasan_belum`), sedangkan prototipe melompatinya.
- **PENYEBAB:** spek §5.4/§8.4 menjadikan BAST tombol demo (`SPEC:65`, `SPEC:224`). Fixture disusun per layar, bukan per garis waktu satu rumah.
- **Rekomendasi:**
  - Mode aplikasi diturunkan di server: warga ⇔ ada `unit_handovers` berstatus `issued` untuk deal aktif pengguna (`B/portal_scope.py:61-67`).
  - Tambahkan event `handover.issued` dan `handover.cancelled` (saat ini `issue()` tidak memanggil `emit`, lihat `B/handover_engine.py:299-381`). Event pertama membuat `households`, yang kedua menangguhkannya.
  - Garansi dibaca dari `handover.warranties`.
  - IPL mulai menurut aturan yang diputuskan (§5).
  - Fixture prototipe sebaiknya dibangun dari satu tanggal BAST.

### A-03 · Kritis · Tidak ada kunci kepemilikan (org/kawasan/unit/rumah tangga) di sebagian besar entitas

- **Bukti:**
  - Tiket tanpa unit (`P/services/api/tickets.js:10-15`). Layar pengelola menempelkan `world.unit.block` ke **semua** tiket (`P/surfaces/manager/TicketsAdmin.js:68,89`).
  - Undangan tamu tanpa unit (`P/services/api/security.js:88`).
  - Log gerbang tanpa unit (`P/services/fixtures/resident.js:33-38`, `P/services/api/guard.js:35`).
  - Tagihan IPL tanpa unit (`P/services/fixtures/resident.js:55-59`).
  - Notifikasi tanpa penerima (`P/services/fixtures/ops.js:73-85`).
  - Kontak darurat, keluarga, perangkat, booking, pesanan: semuanya tanpa unit.
  - `world.unit` tunggal (`P/services/fixtures/world.js:13`).
  - Pengelola memperlakukan C-12 sebagai kasus khusus (`P/services/api/manager.js:2,42`).
  - Tidak ada `org_id`/`project_id` di mana pun.
- **AKIBAT:** saat multi-rumah, kueri "tiket unit X", "tamu rumah saya", atau "tagihan unit Y" tidak mungkin dibuat. Bila layar tetap membaca daftar global (mis. `Gate.js:15` menampilkan seluruh log gerbang), nama dan plat tamu rumah lain bocor ke warga.
- **PENYEBAB:** dunia contoh satu rumah (`SPEC:236`). `ProtoState` (`PLAN:82-93`) tidak mencantumkan kunci pemilik.
- **Rekomendasi:**
  - Setiap dokumen domain warga wajib membawa `org_id`, `project_id`, (`cluster_id`), `unit_id`, `household_id`. Aktor ditulis sebagai `member_id`/`user_id`, bukan teks.
  - Saringan pemilik diterapkan di server (pola `B/portal_scope.py`), bukan di layar.

### A-04 · Tinggi · Rujukan antar-entitas lewat nama/teks, bukan id

- **Bukti:**
  - SOS `acceptedBy:'Joko'` (`P/services/api/sos.js:57-67`) dicocokkan kembali dengan nama secara longgar (`P/surfaces/manager/SecurityAdmin.js:17-21`).
  - Pelaku di log pintu tidak konsisten: "Rina" vs "Rina Ayu" (`P/services/api/security.js:7,27,43`).
  - Penjual pasar `seller: "Bu Ratna · D-10"` (`P/services/fixtures/community.js:30-41`), disalin ke pesanan (`P/services/api/community.js:139`).
  - Penyedia jasa berupa teks (`P/services/api/community.js:185`).
  - Teknisi/assignee berupa teks (`P/services/fixtures/ops.js:63`, `P/services/api/manager.js:121`).
  - Peringkat mitra dicari lewat `name` (`P/services/api/partner.js:63`).
  - Komisi tanpa `deal_id`/`referral_id`; nama hanya ada di `title` (`P/services/fixtures/partner.js:9-13`).
  - Katalog mitra `project: "Estora Residence"` (`:29-38`).
- **AKIBAT:** mengganti nama memutus hubungan. Dua orang bernama sama tercampur. Uang pasar tidak bisa disetorkan ke penjual yang benar. Komisi tidak bisa ditelusuri ke deal (backend mensyaratkan satu fee per mitra × deal × pemicu, `B/partner_engine.py:9-11`).
- **PENYEBAB:** fixture ditulis untuk tampilan, bukan untuk relasi.
- **Rekomendasi:** gunakan id untuk setiap rujukan dan simpan nama hanya sebagai *snapshot* (pola `B/vendor_engine.py:5-7`).

### A-05 · Sedang · Rujukan antar-fixture yang tidak cocok

- **Bukti** (diperiksa dengan skrip, Lampiran A):
  - 7 dari 9 penjual "warga" menyebut blok milik orang lain. Contoh: "Bu Ratna · D-10", padahal D-10 milik Bambang Irawan dan Ratna Dewi ada di E-12 (`P/services/fixtures/community.js:30-38` vs `P/services/fixtures/world.js:1-8`).
  - 8 dari 12 penyedia jasa tidak cocok. Blok D-03, A-02, dan E-08 tidak ada di daftar tetangga, dan nomor telepon tidak cocok dengan daftar (`P/services/fixtures/community.js:44-55`).
  - Tetangga ke-20 (Ratna Dewi, E-12) tidak masuk daftar unit IPL (`P/services/fixtures/ops.js:53`, `slice(0, 19)`), padahal kavlingnya "terjual" di siteplan.
  - Katalog mitra menjual F-02…G-07, padahal siteplan hanya punya blok A–E (`P/services/fixtures/partner.js:29-38` vs `P/services/api/buyer.js:8-10`). Komentar "5 blok × 6 kavling" juga bertentangan dengan `PER_BLOCK = 12`.
  - Bentuk satpam `g-4` berbeda (punya `post`, tanpa `shift`, `P/services/fixtures/world.js:25`). Nama "Pak Joko" dipakai untuk satpam, tetangga (Joko Susilo, D-02), dan penjual (C-15).
  - "Bu Siti · ART" di kode akses (`P/services/fixtures/resident.js:25`), jasa ART "Bu Siti" (`community.js:47`), dan tetangga "Siti Aminah" tidak saling terhubung.
  - Dimas Pratama sekaligus suami (`P/services/fixtures/ops.js:40`) dan mitra (`P/services/fixtures/partner.js:7`) dengan nomor yang sama, tanpa relasi.
- **AKIBAT:** kredibilitas demo turun. Saat dibangun, ini menjadi kelas cacat "rujukan menggantung" yang harus dicegah dengan validasi FK di seed, impor, dan API.
- **PENYEBAB:** data contoh dibuat per berkas tanpa pemeriksa referensial.
- **Rekomendasi:** tambahkan uji referensial pada fixture (blok penjual ∈ daftar tetangga, unit katalog ∈ siteplan, unit IPL = unit terjual). Di backend, gunakan id dengan indeks dan validasi keberadaan.

### A-06 · Tinggi · IPL: dua representasi, dua kosakata status, id semantik, "terlambat" disimpan

- **Bukti:**
  - Rumah tangga memakai `bills.ipl[].status ∈ {unpaid, pending, paid}` (`P/services/fixtures/resident.js:55-59`).
  - Pengelola memakai `iplPeriods[].statuses{blok: 'lunas'|'belum'|'terlambat'}` (`P/services/fixtures/ops.js:54,60-62`).
  - Pemetaan `paid → lunas`, sisanya `belum` (`P/services/api/manager.js:42`) membuat `pending` dan tagihan lewat tempo menjadi "belum".
  - "terlambat" hanya ada di fixture dan tidak pernah dihitung dari `dueDate`.
  - Id tagihan = `ipl-${period}` (`P/services/api/manager.js:85,90`; `resident.js:61`), sehingga bertabrakan antarunit.
  - `period` berupa label "Desember 2026" di tagihan, tetapi `"2026-12"` di pengelola.
  - Tarif diambil dari `units[0].amount` untuk semua unit (`P/services/api/manager.js:89`).
- **AKIBAT:** tingkat bayar dan daftar tunggakan salah, tagihan ganda atau tertimpa saat multi-unit, dan tarif per tipe/cluster tidak bisa dibedakan.
- **PENYEBAB:** status C-12 dibaca dari satu tempat dan unit lain dari tempat lain (komentar `P/services/api/manager.js:2`).
- **Rekomendasi:**
  - Satu buku tagihan `resident_bills` dengan unik `(org_id, unit_id, kind, period)`.
  - Status `unpaid/partial/paid/void` dari `paid_amount`. "Terlambat" dihitung dari `due_date` (atau ditandai penyapu dengan `overdue_since`).
  - Tarif dari `ipl_tariffs`. Rekap pengelola adalah agregasi, bukan peta status tersendiri.

### A-07 · Sedang · Nilai turunan disimpan, berisiko menyimpang

- **Bukti:**
  - `manager.occupancy {18, 20}` tetap (`P/services/fixtures/ops.js:58`), dipakai K1 (`P/services/api/manager.js:64`).
  - `energy.deltaPct: 8`, padahal hitungannya 8,4 dari `kwh/lastKwh`, dan dua angka itu menduplikasi `months` (`P/services/fixtures/resident.js:18`).
  - `cameras.home: 2` menduplikasi `care.devices` jenis kamera (`resident.js:20-24` vs `ops.js:43-48`).
  - Penghitung yang disimpan berdampingan dengan bendera satu pengguna: `events.going` + `rsvp`, `groups.members` + `joined`, `polls.votes` + `voted` (`P/services/api/community.js:36,61,82`).
  - `cashReport[].in/out` menduplikasi `items[]`. Pemasukan IPL 3,12–3,60 juta/bulan melebihi batas logis 20 × Rp150.000 = 3,00 juta, tidak bergerak saat warga membayar, dan tidak sesuai tingkat bayar ±70 % di K2 (`P/services/fixtures/resident.js:66-81`).
  - `kpr.monthly` disimpan padahal bisa dihitung (`P/services/fixtures/buyer.js:28`).
  - `manager.announcements` adalah salinan yang ditulis tetapi tidak pernah dibaca (`P/services/api/manager.js:139`).
- **AKIBAT:** angka dasbor dan laporan kas tidak bisa dipertanggungjawabkan, terutama laporan kas yang dijanjikan "transparan" (`SPEC:171`).
- **PENYEBAB:** angka dipilih supaya tampil rapi, bukan diturunkan.
- **Rekomendasi:**
  - Hunian dihitung dari `households` aktif.
  - Kas dihitung dari `estate_cash_entries` (saldo = pembuka + Σ).
  - Penghitung dihitung dari koleksi keanggotaan, atau dipelihara dengan `$inc` atomik bersama dokumen keanggotaan unik.
  - Angsuran KPR dibaca dari `kpr_engine.schedule_of` (`B/routers/portal_router.py:187-203`).

### A-08 · Sedang · Konvensi tanggal dan zona waktu bercampur

- **Bukti:**
  - Dalam satu larik `installments`, `dueDate` bercampur antara stempel ISO relatif (`P/services/fixtures/buyer.js:13`) dan tanggal tetap "2026-12-10" (`:16`). `dpDue` membentuk tanggal dari tabel tetap (`:5`).
  - Bulan energi tanpa tahun ("Jun", `P/services/fixtures/resident.js:13`), bulan kas "Juni 2026", periode IPL berupa label.
  - "Hari ini/besok" dihitung dalam **UTC** (`P/surfaces/resident/community/HomeServices.js:15`, `P/surfaces/resident/care/Facilities.js:17`, `P/surfaces/resident/care/Renovation.js:14`), sehingga meleset satu hari antara 00.00 dan 07.00 WIB.
  - Jam undangan tamu dikunci ke `+07:00` (`P/services/api/security.js:96`, `P/services/api/guard.js:38`), sehingga salah untuk kawasan WITA/WIT.
  - Dunia contoh mencampur tanggal tetap dengan tanggal relatif `now` (`P/services/clock.js:1-5`). Mode jam `real` menghasilkan keadaan yang bertentangan (mis. DP-3 lewat tempo tetapi tidak berstatus terlambat).
  - Backend menulis `now().isoformat()` (`+00:00`, `B/core_utils.py:14-15`) dan membandingkan string secara leksikal (`B/routers/portal_router.py:135-136`). Prototipe menulis `toISOString()` (`Z`, milidetik). Bila dua format bercampur di satu koleksi, perbandingan string menjadi salah.
- **AKIBAT:** jatuh tempo, masa berlaku undangan, slot fasilitas, dan rekap bulanan bisa salah hari atau salah zona.
- **PENYEBAB:** konvensi tidak ditulis di spek.
- **Rekomendasi:**
  - Stempel waktu: UTC ISO dalam satu format (`now_iso()`).
  - Tanggal kalender lokal: `YYYY-MM-DD` dan periode `YYYY-MM`, ditafsirkan dengan `projects.timezone` (bawaan `Asia/Jakarta`, `B/core_utils.py:54`).
  - Jangan pernah menyimpan label bulan.

### A-09 · Sedang · Konvensi uang tidak seragam

- **Bukti:**
  - Harga jasa berupa string "Mulai Rp75.000" (`P/services/fixtures/community.js:44-55`). Tarif fasilitas berupa string "Rp50.000/jam" dan "Rp250.000/acara" (`:58-61`), lalu disalin apa adanya ke booking (`P/services/api/care.js:158`).
  - Baris kas keluar bernilai negatif **dan** bertanda `type:'out'` (`P/services/fixtures/resident.js:76`).
  - PPOB: `price = nominal + 1.500/2.500` tanpa field biaya admin terpisah (`:97-101`).
  - Paket internet tanpa `nominal` dan tidak terjangkau API. Produk `pln` dipetakan ke katalog `listrik` (`P/services/api/bills.js:42`).
  - Booking Rp500.000 + DP 5 × Rp1.000.000 + pokok KPR Rp161.000.000 = Rp166,5 juta ≠ harga Rp166 juta (`P/services/fixtures/buyer.js:13-18,28`; `world.js:13`).
- **AKIBAT:** jasa dan fasilitas tidak bisa ditagih, pendapatan biaya admin tidak terpisah dari dana titipan biller, dan jadwal AR tidak bisa merekonsiliasi harga.
- **PENYEBAB:** teks tampilan dipakai sebagai data.
- **Rekomendasi:**
  - Semua uang berupa bilangan bulat rupiah (sudah dipakai di sebagian besar fixture).
  - Arah transaksi lewat field, bukan tanda negatif.
  - Tarif terstruktur (`unit_price`, `unit: jam|acara|kg|trip`, `min_price`).
  - PPOB dengan `face_value`, `admin_fee`, `total`.
  - Booking fee mengikuti `booking_fee_invoices` → titipan → termin (`B/booking_fee.py:1-12`).

### A-10 · Sedang · Enum dan status tidak selaras antara fixture, API, dan layar

- **Bukti:**
  - `TICKET_FLOW` tidak memuat `dikonfirmasi`, padahal layar menanganinya (`P/services/api/care.js:7`).
  - Fixture `tk-2` berstatus `selesai` tetapi sudah punya `rating: 5`, padahal rating hanya boleh diberikan dari `selesai → dikonfirmasi` (`P/services/fixtures/ops.js:20-21` vs `care.js:65-75`). Riwayatnya juga melompati `diverifikasi`.
  - `BillHistory` tidak mengenal `market`, sehingga tampil "Lainnya" (`P/surfaces/resident/bills/BillHistory.js:13`).
  - `Bill.kind 'air'` ada di rencana (`PLAN:86`), tetapi target `bill` hanya `bills.ipl` (`P/services/api/payments.js:25-30`), sehingga tagihan air tidak bisa dibayar.
  - Arti `role` berbeda: di keluarga berupa enum `keluarga|penyewa|art` (`P/services/api/account.js:11`), di kontak darurat berupa label bebas "Ketua RT" (`P/services/fixtures/resident.js:45-49`). Input `relation` disimpan sebagai `role` (`P/services/api/sos.js:94`).
  - Undangan tamu memakai `status`, sedangkan kode akses memakai boolean `revoked` (`P/services/api/security.js:59,88`).
  - Status pencairan `diproses` tidak pernah berubah.
  - "SLA" dijanjikan K3 (`SPEC:204`), tetapi tiket tidak punya field SLA.
  - Migrasi `access` boolean → daftar (`P/services/api/account.js:21`) menunjukkan bentuk data sudah pernah bergeser.
- **AKIBAT:** label salah, status mustahil, transisi tidak tervalidasi.
- **PENYEBAB:** tidak ada kamus enum tunggal di prototipe.
- **Rekomendasi:** daftarkan setiap enum di kamus `reference*` backend (strict, dengan label). Mesin status di server menolak transisi yang tidak sah. Prototipe sebaiknya mengimpor konstanta yang sama.

### A-11 · Rendah · Pembangkitan id bisa bertabrakan dan tidak seragam

- **Bukti:**
  - `newId` = `${prefix}-${t}-${seq}` dengan `seq` per modul yang mulai dari 0 di setiap tab atau muat ulang (`P/services/ids.js:1-7`). Dua tab (warga + satpam) berbagi satu state, jadi id identik mungkin terjadi pada milidetik yang sama.
  - Pembangkit kedua ada di `P/services/api/payments.js:33-34`.
  - Id keluarga/kontak dibentuk dengan dua cara: `fm-${t}-${i}` / `ct-${t}-${i}` (`P/services/api/resident.js:80-81`) vs `fm-${now}-${length}` (`P/services/api/account.js:42`) vs `newId('ct', t)` = `ct-<t>-<seq>`. Format sama, sumber berbeda.
  - `inv-${t}` tanpa penghitung (`P/services/api/buyer.js:117`).
  - Awalan `ct` dipakai untuk kontak (`ct-1`) dan kontrak (`ct-ppjb`).
  - Id semantik (`dp-3`, `ipl-2026-12`, `C-14`) dipakai di URL dan sebagai kunci.
- **AKIBAT:** kecil di demo. Saat dibangun, id semantik membocorkan struktur dan bertabrakan antarunit.
- **PENYEBAB:** id dibuat di klien.
- **Rekomendasi:** id dibuat server dengan `new_id()` (UUID). Nomor yang dibaca manusia dibuat lewat `sequences.next_number` (pola KWT/KG/BAST yang sudah ada).

### A-12 · Sedang · Sinkron antartab menulis seluruh state (*last-writer-wins*); transisi tanpa prasyarat atomik

- **Bukti:** `setState` menyimpan seluruh objek (`P/services/store.js:81-85`). Event `storage` mengganti seluruh state (`:116-125`). `acceptSos` dan `checkInGuest` membaca, memeriksa, lalu menulis di klien (`P/services/api/sos.js:40-48`, `P/services/api/guard.js:28-47`).
- **AKIBAT:** dalam sistem nyata, dua satpam bisa "menerima" SOS yang sama, dan satu kode tamu bisa dipakai dua kali di dua gerbang. Pada prototipe, perubahan satu tab bisa menimpa tab lain.
- **PENYEBAB:** store demo tanpa konkurensi (memang di luar sasaran, `SPEC:238`).
- **Rekomendasi:** setiap transisi status di server berbentuk `update_one({id, status: {$in: asal}}, {$set: …})` dan memeriksa `matched_count`, dengan `version` untuk konkurensi optimistik. Tambahkan indeks unik parsial "satu SOS aktif per rumah tangga" dan "kode tamu aktif unik per kawasan".

### A-13 · Tinggi · Bentuk store menjadi kontrak API de facto (57 pembacaan langsung di 30 berkas)

- **Bukti:**
  - Ada 57 panggilan `useProto(…)` di 30 berkas layar/komponen yang membaca state mentah. Contoh: `security.gateLog` (`P/surfaces/resident/security/Gate.js:15`), `world.unit.block` (`P/surfaces/satpam/GuestScan.js:14`), seluruh state (`P/surfaces/manager/SecurityAdmin.js:25`).
  - Field memakai camelCase (`dueDate`, `paidAt`, `targetType`), sedangkan backend memakai snake_case (`due_date`, `paid_amount`, `deal_id`).
  - Spek menyatakan "Layar tidak membaca fixture secara langsung" (`SPEC:235`) dan "backend tinggal disambungkan" (`SPEC:14`).
- **AKIBAT:** menyambung backend berarti mengubah sekitar 30 layar, bukan hanya `api/*`. Layar yang membaca daftar global (log gerbang, semua undangan) juga membawa asumsi "boleh melihat semuanya" ke produksi.
- **PENYEBAB:** lapisan layanan hanya untuk aksi. Pembacaan memakai jalan pintas `useProto`.
- **Rekomendasi:**
  - Definisikan DTO per layar (kontrak API) dan adaptor di `api/*`.
  - Semua pembacaan lewat fungsi `api/*` yang nanti memanggil endpoint terscope.
  - Petakan nama field sekali, di adaptor.

### A-14 · Tinggi · Kredensial fisik disimpan dan ditampilkan polos

- **Bukti:**
  - PIN pintu 4 digit disimpan polos (`P/services/fixtures/resident.js:25`; `P/services/api/security.js:49,59`) dan ditampilkan (`P/surfaces/resident/security/DoorLock.js:96`).
  - Kode undangan tamu adalah token pembawa yang dicari polos (`P/services/api/guard.js:28`).
  - Rekening bank mitra disimpan utuh di profil (`P/services/api/partner.js:49`). Kata sandi mitra memang tidak disimpan (baik).
- **AKIBAT:** bila ditiru ke Mongo, siapa pun dengan akses baca DB, ekspor, cadangan, atau log bisa membuka pintu rumah atau masuk gerbang.
- **PENYEBAB:** simulasi IoT.
- **Rekomendasi:**
  - PIN dikelola vendor kunci. Estora hanya menyimpan `vendor_code_ref`, `label`, masa berlaku, dan pemilik, tanpa PIN.
  - Kode tamu disimpan sebagai HMAC plus dua karakter terakhir, dengan QR bertanda tangan dan masa berlaku pendek.
  - Rekening disimpan termasking di respons dan dienkripsi saat disimpan bila kebijakan mengharuskan.

### A-15 · Rendah · Data mati, duplikat, atau salah domain

- **Bukti:**
  - `community.chats` tidak pernah dibaca (`P/services/fixtures/community.js:63-66`).
  - `manager.announcements` hanya ditulis (`P/services/api/manager.js:139`).
  - `world.resident.plate` dirujuk tetapi tidak ada (`P/services/api/security.js:115`).
  - `onboarding.connectDevices` hanya ditulis (`P/services/api/resident.js:84`).
  - Katalog `internet` tidak terjangkau (`P/services/fixtures/resident.js:102`).
  - Nama `bookings` dipakai untuk dua entitas berbeda: booking jasa (`community.js:67`) dan booking fasilitas (`ops.js:38`).
  - Energi diletakkan di `security` (`P/services/fixtures/resident.js:18`, dibaca `P/services/api/account.js:55`).
- **AKIBAT:** kebingungan pemetaan dan risiko koleksi ganda.
- **PENYEBAB:** iterasi cepat.
- **Rekomendasi:** bersihkan sebelum DTO dibekukan, dan gunakan nama koleksi yang spesifik (§4).

### A-16 · Sedang · Siklus pesanan pasar dipecah di klien; stok tidak direservasi; pesanan tanpa pembeli/penjual

- **Bukti:**
  - `checkout` membuat pesanan tanpa reservasi stok dan tanpa pembeli/rumah tangga (`P/services/api/community.js:130-147`).
  - Pengurangan stok dan pengosongan keranjang terjadi di panggilan terpisah `completeOrder` yang dipanggil layar setelah `onPaid` (`P/surfaces/resident/community/Market.js:110`; `community.js:150-163`).
  - Item pesanan hanya menyimpan nama penjual (`:139`).
- **AKIBAT:** stok terjual melebihi persediaan. Pesanan lunas bisa tanpa pengurangan stok bila aplikasi ditutup. Tidak ada tujuan setoran ke penjual.
- **PENYEBAB:** alur demo.
- **Rekomendasi:** penyelesaian pesanan dikerjakan di server saat webhook lunas (stok, status, setoran). Reservasi stok saat *checkout* memakai TTL. Item menyimpan `merchant_id` beserta *snapshot*.

---

## 3. Bagian 2 — Kecocokan dengan sistem yang ada

### 3.1 Pemetaan entitas prototipe ke sumber atau koleksi backend

| Entitas prototipe | Sumber di backend | Tindakan | Konflik utama |
|---|---|---|---|
| `session` (persona pembeli/warga) | `portal_users` + JWT `type:'portal'` (`B/portal_security.py:14-22`) | **Perluas** | Telepon lokal vs E.164; tidak ada peran warga (B-01, B-12) |
| `session` (satpam/pengelola) | `users` + peran kustom (`B/reference_groups.py:324-338`), JWT staf | **Pakai ulang** | Satpam berupa teks di `world.guards` (B-14) |
| `session` (mitra) | `agents.portal{enabled,user_id}` (`B/routers/partners_router.py:100-113`) | **Pakai ulang/perluas** | Kode `MITRA-DP01` vs `AGN-xxxx` (B-09) |
| `world.project` | `projects` (+ `clusters`, `blocks`; `B/data_mgmt_schema.py:52-120`) | Pakai ulang | Tidak ada id; domain `estora.id` di-*hardcode* (`P/services/api/partner.js:84`) |
| `world.unit`, plot, `manager.units`, katalog mitra | `units` (unik `org+project+code`, `B/indexes.py:23`), `unit_types`, `deals.price` | Pakai ulang | Kode blok sebagai id; tipe/status beda kosakata (B-05) |
| `world.resident` | `portal_users` + `customers` | Pakai ulang | — |
| `world.neighbors`, `care.family` | — | **Baru**: `households`, `household_members` | B-01 |
| `world.guards` | `users` (peran satpam) | Perluas + **baru** `security_shifts` | B-14 |
| `buyer.journey` | Turunan dari `deals.status`, `financing_apps`, `units.construction_*`, tahap legal `contracts` (`B/contracts_engine.py:48`), `unit_handovers` | **Read-model** | Indeks tersimpan (B-07) |
| `buyer.installments` | `ar_invoices.items` (`unpaid/partial/paid`) + `booking_fee_invoices` | Pakai ulang | `pending` bukan status AR (B-04) |
| `buyer.progressPhotos` | `/portal/progress` (`B/routers/portal_router.py:324-356`) | Pakai ulang | — |
| `buyer.kpr` | `contracts` + `kpr_engine.schedule_of` (`B/routers/portal_router.py:187-203`) | Pakai ulang | `monthly` tersimpan |
| `buyer.documents` | `doc_submissions` (KYC) + `documents` (SPR/PPJB) + `unit_handovers` (BAST) + `permits` (PBG) | Pakai ulang | Satu daftar campur; SHM vs SHGB (B-07) |
| `buyer.promos` | Pengumuman (baru) atau `coupons`/skema diskon bila bernilai uang | Baru/pakai ulang | Promo "potongan Rp1,5 jt" harus ditegakkan di pricing |
| `buyer.referral` | `agents` (`agent_type: referral_pembeli`, `B/reference_p27.py:163-175`) + `leads.partner_id` | Pakai ulang | "Poin 500" tanpa buku (B-09) |
| `security.door/accessCodes/doorLog`, `care.devices` | — | **Baru (P2)**: `iot_devices`, `door_access_codes`, `door_events` | A-14 |
| `security.guestPasses`, `gateLog` | — | **Baru**: `guest_passes`, `gate_events` | A-03, B-11 |
| `security.sos`, `patrols`, `contacts` | — | **Baru**: `sos_events`, `patrol_logs`, `households.emergency_contacts` | A-12 |
| `bills.ipl/air` | — | **Baru**: `resident_bills`, `ipl_tariffs` | A-06, B-02 |
| `bills.payments` | — (tidak ada gateway) | **Baru**: `payment_intents`, `payment_webhook_events` | A-01, B-02 |
| `bills.receipts` (cicilan) | `receipts` (KWT, `deal_id`, GL; `B/finance_engine.py:563-580`) | Pakai ulang | Dicampur dengan IPL/PPOB/pasar (B-03) |
| `bills.receipts` (IPL dll.) | — | **Baru**: `estate_receipts` | B-03 |
| `bills.cashReport` | — | **Baru**: `estate_cash_entries` (+ saldo pembuka) | A-07, B-02 |
| `bills.ppob*` | — | **Baru (P2)**: `ppob_transactions` | B-02 |
| `care.tickets` (`tanya`, pra-BAST) | `complaints` (`B/complaint_intake.py:33-61`) | Pakai ulang | Status/kategori beda (B-06) |
| `care.tickets` (`rusak`) | `complaints` (perluas `kind`, `responsible`) atau klaim garansi | Perluas | B-06 |
| `care.warranty`, klaim | `unit_handovers.warranties` + `warranty_claims` | Pakai ulang | Bagian/masa/status beda (B-06) |
| `care.renovations`, `care.bookings`, `community.facilities` | — | **Baru (P1)**: `renovation_permits`, `facilities`, `facility_bookings` | B-17 |
| `community.announcements`, `manager.announcements` | (`broadcasts` = siaran WA pemasaran, bukan ini) | **Baru**: `estate_announcements` | — |
| `community.events/groups/polls` | — (nama `events` sudah dipakai bus event, `B/engine.py:17`) | **Baru (P1)**: `estate_events`, `event_rsvps`, `polls`, `poll_votes`, `resident_groups` | B-17 |
| `community.market/services/orders`, `manager.vendors` | — (`vendors` = pemasok procurement, `B/vendor_engine.py:1-8`) | **Baru (P2)**: `estate_merchants`, `merchant_products`, `market_orders`, `service_bookings` | B-15 |
| `notifications` | `notifications` milik staf (per `user_email`, `B/engine.py:25-43`) | **Baru**: `resident_notifications` | B-08 |
| `partner.*` | `agents`, `leads.partner_id`, `marketing_fees`, `partner_fee_rules`, `partner_attribution_conflicts` | Pakai ulang/perluas | B-09 |

### 3.2 Temuan kecocokan

#### B-01 · Kritis · Penghuni bukan pembeli (keluarga, penyewa, ART) tidak bisa dimodelkan di akun portal

- **Bukti:**
  - Akun portal hanya dibuat otomatis dari `customers`, atau dari `leads` yang punya deal `reserved/booked` (`B/routers/portal_router.py:50-71`).
  - Saringan pemilik = `customer_id` atau deal milik akun (`B/portal_scope.py:22-35`). Token membawa `cid` (`B/portal_security.py:14-22`).
  - Unik `(org_id, phone)` (`B/indexes.py:60`).
  - Prototipe: anggota keluarga/penyewa/ART punya nomor dan hak `pintu/cctv/tagihan` (`P/services/api/account.js:6-11,42`; `P/services/fixtures/ops.js:39-42`). Spek W28 meminta "anggota keluarga & penyewa (hak akses)" (`SPEC:187`).
  - Dimas = suami **dan** mitra dengan nomor yang sama (`ops.js:40`, `partner.js:7`).
- **AKIBAT:** keluarga dan penyewa tidak bisa masuk aplikasi. Jalan pintas memberi mereka `customer_id` pemilik membuka `/portal/payments`, `/portal/documents`, `/portal/me` (NIK, NPWP), dan `/portal/cancellations` milik pemilik, sehingga data keuangan dan KYC bocor. Satu nomor yang berperan sebagai warga sekaligus mitra juga belum punya model.
- **PENYEBAB:** portal dibangun untuk pembeli. Prototipe menyimpan keluarga sebagai daftar lokal tanpa identitas login.
- **Rekomendasi:**
  - Buat `households` dan `household_members` (peran + izin).
  - `portal_users` tetap satu identitas login per nomor per org, ditambah `roles` (`buyer|resident|partner`).
  - Tambahkan *scope* terpisah:
    - endpoint `/portal/*` (pembeli) tetap memakai `portal_scope.owner`;
    - endpoint warga baru memakai `resident_scope` (keanggotaan aktif + izin);
    - endpoint mitra memakai `agent_id`.
  - Jangan pernah mengisi `customer_id` untuk anggota yang bukan pemilik.

#### B-02 · Kritis · Arus uang di luar GL/AR; tidak ada gateway dan tidak ada akun

- **Bukti:**
  - Semua jenis uang lewat satu `bills.payments/receipts` (`P/services/api/payments.js:25-30`; `P/services/fixtures/resident.js:86-93`; `PLAN:87-88`).
  - Backend:
    - Kuitansi wajib `deal_id`, bukti, nomor KWT, dan memicu `payment.received` ke GL (`B/finance_engine.py:513,563-580`; `B/models.py:373-382`).
    - Booking fee = titipan 2-1450 (`B/booking_fee.py:1-12`).
    - Fee mitra = 2-1500 (`B/partner_engine.py:1-15`).
    - Bagan akun hanya punya pendapatan penjualan, lain-lain, laba aset, dan denda (`B/gl_engine.py:49,59,69-76`). Tidak ada IPL, PPOB, utang ke penjual, atau kliring gateway.
  - Tidak ada modul gateway (pencarian xendit/midtrans/qris tidak menemukan apa pun).
- **AKIBAT:** uang IPL, pasar, dan PPOB masuk rekening tanpa jurnal. Rekonsiliasi bank gagal (`bank_recon`). Dana warga bercampur dengan pendapatan developer. Ada eksposur pajak (PPN jasa pengelolaan, PMSE) dan tanggung jawab hukum atas dana titipan.
- **PENYEBAB:** spek menjadikan pembayaran simulasi (`SPEC:30,240`). Model bisnis (komisi marketplace, layanan) belum diterjemahkan menjadi desain akuntansi.
- **Rekomendasi:** rancang per arus (tabel §4.6). Gunakan akun kliring gateway, ledger kas kawasan terpisah (bahkan `org_id` terpisah bila pengelola badan lain), utang ke penjual/biller, dan pendapatan komisi/biaya admin. Validasi dengan akuntan dan konsultan pajak sebelum membangun.

#### B-03 · Tinggi · Kuitansi semua pemilik uang dicampur di satu daftar

- **Bukti:**
  - `bills.receipts` berisi kuitansi cicilan developer, IPL, PPOB, dan pasar (`P/services/fixtures/resident.js:86-93`; `P/services/api/payments.js:113-130`).
  - Pembeli memfilter berdasarkan `targetType` (`P/services/api/buyer.js:101`). W11 menampilkan semuanya (`P/surfaces/resident/bills/BillHistory.js:13`).
  - `PLAN:88` menetapkan "semua kuitansi disimpan di satu daftar".
- **AKIBAT:** memasukkan kuitansi IPL/PPOB ke `receipts` akan mencemari AR, `contract_liabilities`, dan GL developer, dan melanggar asumsi `deal_id` wajib. Menyimpannya terpisah tanpa *read-model* gabungan memecah riwayat di layar.
- **PENYEBAB:** penyederhanaan demo.
- **Rekomendasi:** `receipts` hanya untuk developer. Tambahkan `estate_receipts` (KWT-IPL) dan struk PPOB/pesanan di koleksinya masing-masing. Endpoint `GET /resident/payments/history` menyatukan semuanya sebagai *read-model*.

#### B-04 · Tinggi · Metode dan status pembayaran tidak selaras dengan kamus backend

- **Bukti:**
  - Prototipe memakai `va_bri…va_permata, qris, ewallet, wa_link` (`P/services/api/payments.js:11-20`).
  - Kamus `payment_method` strict: `transfer, cash, virtual_account, cheque, kpr` (`B/reference_groups.py:214-220`). Tidak ada QRIS atau e-wallet.
  - Status item AR adalah `unpaid/partial/paid` (`B/finance_engine.py:455-495`), sedangkan prototipe memakai `unpaid/pending/paid` tanpa pembayaran sebagian.
  - Booking fee berada di larik cicilan (`P/services/fixtures/buyer.js:13`), padahal di backend punya tagihan sendiri (`B/booking_fee.py`).
- **AKIBAT:** validasi Pydantic menolak metode baru. Status `pending` di tagihan bertabrakan dengan konsep klaim. `wa_link` (saluran berbagi, bukan metode) tercatat sebagai metode.
- **PENYEBAB:** metode dimodelkan dari sudut tampilan.
- **Rekomendasi:**
  - Simpan `channel` (`va|qris|ewallet`) + `provider` + `bank_code` di `payment_intents`.
  - Tambahkan opsi `qris` dan `ewallet` ke kamus `payment_method` saat dibukukan.
  - Status `pending` hanya ada di niat bayar.
  - Tautan WA adalah cara berbagi niat bayar (pembayar bisa orang lain; catat `payer_name` dari gateway).

#### B-05 · Tinggi · Identitas unit: kode blok dipakai sebagai id; hierarki dan kosakata berbeda

- **Bukti:**
  - `C-12` dipakai sebagai kunci di `world.unit`, `manager.units`, siteplan, katalog (`id: "C-14"`), dan `sendIplReminders(unitIds=blok)` (`P/services/fixtures/world.js:13`; `P/services/fixtures/partner.js:30`; `P/services/api/manager.js:103-113`).
  - Backend: `units.id` UUID; `code` unik hanya per `(org, project)` (`B/indexes.py:23`); hierarki proyek → cluster → blok → unit (`B/data_mgmt_schema.py:52-120`).
  - Tipe: "36/72" vs "Tipe 36/72" / `unit_types.code` (`B/reference_groups.py:105-109`).
  - Status plot `tersedia/dipesan/terjual/milik-anda` (`P/services/api/buyer.js:6`) vs `available/reserved/booked/sold` (+ `handed_over` yang ditulis BAST, `B/handover_engine.py:365`) (`B/reference_groups.py:111-116`).
- **AKIBAT:** tabrakan antarproyek (setiap proyek punya C-12), pemetaan gagal, dan status "milik-anda" bocor sebagai status unit.
- **PENYEBAB:** dunia satu proyek.
- **Rekomendasi:** semua rujukan memakai `unit_id`, dan `unit_code` hanya *snapshot*. Status siteplan pembeli diturunkan dari `units.status` + "milik saya" (berdasarkan deal) di server, sebagaimana `/portal/site-plan` sekarang.

#### B-06 · Tinggi · Tiket vs komplain vs klaim garansi: alur, status, kategori, dan garansi tidak selaras

- **Bukti:**
  - **Prototipe** (`P/services/api/care.js:7`, `P/services/api/tickets.js:10-15`, `P/surfaces/resident/care/ReportForm.js:7`):
    - `kind rusak/tanya/garansi`;
    - status `dibuat → diverifikasi → dikerjakan → selesai → dikonfirmasi` + `rating`;
    - kategori bebas ("Kebocoran", "Air dan pipa", …).
  - **`complaints`** (`B/complaint_intake.py:50-59`; `B/reference_groups.py:188-200`):
    - status `open/in_progress/resolved/closed`;
    - kategori `konstruksi/pembayaran/dokumen/fasilitas/layanan/lainnya`;
    - `subject`, `message`, `sla_due_at`, `responses[]`;
    - tanpa rating.
  - **`warranty_claims`** (`B/warranty_engine.py:95-117`; `B/reference_p50.py:64-107`):
    - nomor `KG`;
    - kategori `struktur/atap_plafon/dinding_lantai/plumbing/listrik/kusen/finishing`;
    - state `diajukan → dikerjakan → selesai → diverifikasi → ditutup` (+ `ditolak`).
  - **Kata yang sama, makna terbalik:** di prototipe `diverifikasi` = sebelum dikerjakan, di backend = sesudah selesai.
  - **Garansi prototipe:** bagian dan masa tertulis di fixture (`P/services/fixtures/ops.js:29-36`), dan klaim kedaluwarsa dibuang dengan `throw` (`P/services/api/care.js:96`). Backend: masa per kategori dari setelan, mulai tanggal BAST (`B/handover_engine.py:41-52,327-332`), dan klaim kedaluwarsa **dicatat** sebagai `ditolak` beralasan (`B/routers/portal_router.py:563-592`).
  - Pertanyaan pra-BAST (`tanya`) dan kerusakan pasca-BAST masuk satu antrean pengelola (`P/surfaces/manager/TicketsAdmin.js`), padahal penanggung jawabnya berbeda (CS developer vs pengelola kawasan).
- **AKIBAT:** label menyesatkan bagi warga dan staf, statistik SLA tidak bisa digabung, hak garansi salah hitung, dan warga tidak mendapat jawaban tertulis atas klaim yang ditolak.
- **PENYEBAB:** prototipe tidak membaca kamus `reference_p50`.
- **Rekomendasi:**
  - Kerusakan bagian rumah dalam masa garansi → `warranty_claims` (sumber `portal_pembeli`/`aplikasi_warga`).
  - Pertanyaan/keluhan administratif → `complaints`.
  - Fasum/lingkungan → `complaints` dengan `responsible:'pengelola'` (atau koleksi tiket kawasan, lihat §5).
  - UI memakai label dari `/portal/reference`.
  - Rating ditambahkan sebagai field baru `rating`/`rated_at` di kedua koleksi, diisi saat pengakuan pembeli (`/warranty/claims/{cid}/ack`).

#### B-07 · Tinggi · Perjalanan pembeli dan status dokumen disimpan atau di-*hardcode*, bukan diturunkan

- **Bukti:**
  - `journey {steps, current: 2, progress: 72}` (`P/services/fixtures/buyer.js:7-11`).
  - Daftar kontrak PPJB/BAST di-*hardcode* (`P/services/api/buyer.js:97-100`).
  - Dokumen rumah di-*hardcode* (`P/services/api/care.js:101-117`), termasuk "Sertifikat hak milik (SHM)" (`:110`), padahal backend melacak sertifikat **SHGB** sebagai tahap legal terakhir (`B/reference_p53.py:58-72`; `B/contracts_engine.py:48`).
  - Backend sudah punya sumbernya: `deals.status`, `financing_apps.slik_status/status`, `units.construction_progress`, tahap legal kontrak, `unit_handovers`, `documents`, `doc_submissions`, `permits`.
- **AKIBAT:** dua versi kebenaran (portal lama vs aplikasi baru), langkah "Cek kredit" atau "Akad" tidak sinkron dengan kenyataan, dan klaim jenis sertifikat bisa keliru secara hukum.
- **PENYEBAB:** kartu perjalanan didesain lebih dulu dari datanya.
- **Rekomendasi:**
  - Buat *read-model* `GET /resident-app/journey` yang menurunkan langkah dari sumber di atas. Label dari `ref`.
  - Jenis sertifikat dari data unit/kontrak, bukan teks tetap.
  - Dokumen: gabungan baca-saja dari koleksi yang ada.

#### B-08 · Sedang · Notifikasi warga tidak cocok dengan koleksi notifikasi staf

- **Bukti:**
  - `notifications` backend ditujukan per `user_email` staf, punya preferensi kanal dan *push* WebSocket (`B/engine.py:25-43`). Pembeli hanya menerima WA.
  - Prototipe memakai daftar global dengan `audience: buyer|resident`, `tier`, `link` (rute UI), dan `about` (`P/services/fixtures/ops.js:73-85`). Notifikasi ditandai dibaca berdasarkan `about === targetId` (`P/services/api/payments.js:128`).
- **AKIBAT:** menyimpan notifikasi warga di koleksi staf akan merusak hitungan "belum dibaca" staf dan preferensinya. Tanpa model penerima per anggota, anggota tanpa izin `tagihan` ikut menerima tagihan, dan rute UI yang tersimpan akan basi.
- **PENYEBAB:** satu pengguna demo.
- **Rekomendasi:** buat koleksi baru `resident_notifications` (per `portal_user_id`, `tier`, `entity{type,id}`, `read_at`, TTL) dengan *fan-out* sesuai izin anggota. WA lewat `wa_outbox` dengan templat resmi.

#### B-09 · Tinggi · Portal mitra dan referral menduplikasi `agents`/`marketing_fees` dengan kosakata lain

- **Bukti:**
  - Prototipe (`P/services/fixtures/partner.js`; `P/services/api/partner.js:19,36-53,63,137`):
    - `profile.code: MITRA-DP01`, `tier`;
    - `points: 1250`;
    - komisi `cair/diproses` tanpa deal;
    - rujukan `lead/booking/akad`;
    - `payouts`;
    - `leaderboard` per nama;
    - `registerPartner` daftar mandiri dengan rekening;
    - saldo = komisi "cair" − pencairan, padahal arti "cair" adalah sudah dibayar.
  - Referral pembeli `RINA-C12` + "Poin 500" (`P/services/fixtures/buyer.js:43`).
  - Backend:
    - `agents` dengan `code` dari *sequence* AGN, `agent_type` termasuk `referral_pembeli`, `portal{enabled,user_id}`, unik `(org_id, name)` (`B/routers/partners_router.py:100-113`; `B/reference_p27.py:163-175`; `B/indexes.py:68`);
    - fee dari peristiwa nyata (`spr_signed`, `booking_fee_verified`, `ppjb_signed`, `akad_kredit`, `ajb_signed`, `full_payment`) dengan status `draft/submitted/approved/paid/rejected` dan jurnal 2-1500 (`B/partner_engine.py:1-35`; `B/reference_p27.py:176-181`);
    - atribusi lewat `leads.partner_id`.
- **AKIBAT:** dua sistem komisi yang angkanya berbeda. Mitra yang daftar mandiri dengan nama umum ditolak oleh indeks unik nama. "Poin" adalah kewajiban tanpa buku. Rujukan tanpa tahap batal membuat komisi tidak bisa ditarik kembali.
- **PENYEBAB:** portal mitra didesain tanpa membaca modul mitra Fase 41–42.
- **Rekomendasi:**
  - Portal mitra membaca `agents`, `leads` (atribusi), dan `marketing_fees` (status asli).
  - Kode ajak = `agents.code`. Referral pembeli = `agents` dengan `agent_type: referral_pembeli` yang ditautkan ke `customer_id`.
  - Daftar mandiri = `agents.status: pending_review`.
  - Ganti unik nama menjadi unik `(org_id, phone)` atau NIK.
  - Peringkat dihitung (*read-model*).
  - Poin hanya ada bila diputuskan, dengan buku `partner_point_ledger` (§5).

#### B-10 · Tinggi · Multi-tenancy dan lingkup kawasan tidak ada

- **Bukti:**
  - Tidak ada `org_id`/`project_id` di state. Proyek hanya nama (`P/services/fixtures/world.js:12`). Tautan berbagi memakai domain tetap (`P/services/api/partner.js:84`).
  - Backend: setiap dokumen ber-`org_id` (`B/db.py:20-21`), setelan berlapis org → proyek → cluster (`B/settings_store.py:25,631-646`), dan token portal membawa `org_id`.
  - Satpam, kamera, gerbang, tarif IPL, dan kas pada kenyataannya bisa per cluster.
- **AKIBAT:** data antarproyek atau antar-developer bercampur. Bila pengelola kawasan adalah perusahaan lain yang melayani beberapa developer, batas `org_id` sekarang tidak cukup.
- **PENYEBAB:** dunia satu proyek.
- **Rekomendasi:**
  - Lingkup kawasan = `project_id` (MVP), dengan `cluster_id` opsional pada pos/gerbang/tarif/pengumuman.
  - Setelan kawasan (auto-lock, retensi log, jatuh tempo IPL) lewat `settings_store` scope proyek/cluster.
  - Tetapkan sejak awal apakah pengelola = org yang sama (§5).

#### B-11 · Tinggi · Data pribadi dan persetujuan (UU PDP No. 27/2022) belum dimodelkan

- **Bukti:**
  - Kamera **ruang tamu** (interior) (`P/services/fixtures/ops.js:46`). Izin `cctv` bisa diberikan ke peran `penyewa`/`art` (`P/services/api/account.js:6-11,42`), sehingga pemilik bisa memantau bagian dalam rumah penyewa.
  - Grid kamera kawasan terbuka untuk semua warga (`P/surfaces/resident/security/AreaCameras.js:23,42`).
  - Log gerbang berisi nama dan plat pihak ketiga ditampilkan ke warga (`P/surfaces/resident/security/Gate.js:15,63-70`; `P/services/fixtures/resident.js:33-38`).
  - Penjual pasar dipublikasikan dengan nama + blok (`P/services/fixtures/community.js:30-41`).
  - Data anak (`P/services/fixtures/ops.js:41`).
  - Berkas KYC (KTP/KK/NPWP/slip gaji, `P/services/fixtures/buyer.js:30-35`).
  - SOS "medis" adalah informasi kesehatan.
  - Status lokasi `inside/outside` untuk gerbang (`P/services/api/security.js:112`).
  - Tidak ada satu pun field persetujuan, tujuan, atau retensi.
- **AKIBAT:** risiko pelanggaran UU PDP (dasar pemrosesan, data anak, data kesehatan, hak subjek data), sengketa privasi penyewa, dan kebocoran pola keluar-masuk rumah.
- **PENYEBAB:** fitur keamanan diprioritaskan untuk demo.
- **Rekomendasi:**
  - Field `consents[]` (kode, versi, waktu, pemberi) di anggota rumah tangga.
  - Kamera interior hanya untuk pemilik akun perangkat. Izin `cctv_rumah` untuk penyewa/ART dilarang secara bawaan.
  - Kamera kawasan: visibilitas per kamera (`guards_only|residents`).
  - `gate_events`/`guest_passes`: saringan per rumah tangga + TTL `purge_after` (retensi diputuskan).
  - Anak: tanpa telepon/tanggal lahir kecuali perlu.
  - Tidak menyimpan video atau lokasi kontinu. Log akses CCTV (siapa melihat apa, kapan).

#### B-12 · Sedang · Format nomor telepon berlawanan arah

- **Bukti:** prototipe menormalkan `62… → 0…` dan menyimpan "0812-3456-7890" (`P/services/api/session.js:7-10`; `P/services/api/resident.js:51-56`). Backend menormalkan ke E.164 `+62…` (`B/core_utils.py:77-83`) dengan unik `(org_id, phone)` (`B/indexes.py:60`).
- **AKIBAT:** akun ganda, OTP tidak menemukan pengguna, dan dedup anggota gagal.
- **PENYEBAB:** format tampilan dipakai untuk penyimpanan.
- **Rekomendasi:** simpan E.164 dan format hanya saat tampil.

#### B-13 · Sedang · Penamaan field dan nilai label vs kode enum

- **Bukti:**
  - Prototipe memakai camelCase dan menyimpan **label** Indonesia sebagai nilai ("terverifikasi", "menunggu rumah siap", "Dalam proses"; `P/services/fixtures/buyer.js:28-35`; `P/services/api/care.js:109-115`).
  - Backend memakai snake_case dan kode enum + label dari kamus. Portal secara eksplisit menambahkan label supaya layar tidak menampilkan enum mentah (`B/routers/portal_router.py:173-176`).
- **AKIBAT:** pemetaan dua arah rawan salah, dan label tidak bisa diganti tanpa migrasi data.
- **PENYEBAB:** data berorientasi tampilan.
- **Rekomendasi:** simpan kode, tampilkan label dari `/portal/reference` (perluas daftar `allowed`). Pemetaan nama field di adaptor (A-13).

#### B-14 · Sedang · Satpam, pengelola, dan teknisi sebagai teks, bukan pengguna

- **Bukti:**
  - `world.guards` dengan shift berupa teks "Pagi 06.00-14.00" (`P/services/fixtures/world.js:21-26`).
  - `GUARD_NAME = "Joko"` di-*hardcode* (`P/services/api/guard.js:9`).
  - Penjaga pos dianggap selalu bertugas (`P/services/api/resident.js:17`).
  - Teknisi berupa teks (`P/services/fixtures/ops.js:63`).
  - Backend: peran dinamis (`B/reference_groups.py:324-338`), penugasan per email/pengguna, dan JWT staf `type:'access'`.
- **AKIBAT:** jejak audit SOS, tamu, dan patroli tidak menunjuk orang. Jadwal jaga tidak bisa dihitung. Pemakaian token portal untuk satpam akan mencampur dua dunia token.
- **PENYEBAB:** persona demo.
- **Rekomendasi:** satpam, pengelola, dan teknisi adalah `users` dengan peran kustom (`satpam`, `pengelola_kawasan`, `teknisi_kawasan`) dan keanggotaan proyek. Tambahkan `security_shifts`. Aksi menyimpan `user_id`.

#### B-15 · Sedang · Nama koleksi `vendors` sudah dipakai; penjual warga tanpa entitas

- **Bukti:**
  - `manager.vendors` (tenant ruko + penyedia jasa; `P/services/fixtures/vendors.js:1-28`) vs `vendors` backend = pemasok procurement dengan evaluasi harga dan GRN (`B/vendor_engine.py:1-15`).
  - Sembilan penjual "warga" tidak punya entri vendor sama sekali (hanya `itemIds` tenant). Penangguhan hanya menyembunyikan produk tenant/jasa (`P/services/api/community.js:13`).
- **AKIBAT:** memakai koleksi `vendors` mencampur pemasok AP dengan merchant kawasan. Penjual warga tidak bisa dikurasi, ditangguhkan, atau menerima setoran.
- **PENYEBAB:** "mitra kawasan" dimodelkan sebagai daftar tampilan.
- **Rekomendasi:** buat koleksi baru `estate_merchants` (`kind: warga|tenant|jasa`, `household_id` atau badan, status kurasi, rekening setoran, persetujuan publikasi).

#### B-16 · Rendah · Pengingat IPL via WA tanpa model templat atau opt-in

- **Bukti:** `sendIplReminders` hanya membuat notifikasi dalam aplikasi untuk C-12 (`P/services/api/manager.js:103-113`), padahal spek K2 menjanjikan "kirim pengingat WA" (`SPEC:203`). Backend punya `wa_templates`, `wa_outbox`, dan tata kelola templat.
- **AKIBAT:** pengingat WA massal tanpa templat yang disetujui ditolak penyedia, dan tidak ada catatan persetujuan kontak.
- **PENYEBAB:** simulasi.
- **Rekomendasi:** pengingat lewat `wa_outbox` dengan `template_code` (mis. `ipl_reminder`), satu baris per tagihan, dan catatan `sent_at`.

#### B-17 · Sedang · Fitur komunitas tanpa model kelayakan dan tanpa padanan

- **Bukti:**
  - Polling satu suara per *pengguna demo* (`voted`) dengan total tersimpan (`P/services/api/community.js:71-85`).
  - Polling `po-2` memutuskan **iuran** sekali Rp20.000 (`P/services/fixtures/community.js:27`).
  - Booking fasilitas langsung "dikonfirmasi" walau bertarif (`P/services/api/care.js:158`).
  - Izin renovasi tanpa unit, tanpa dokumen, tanpa deposit (`:131`).
  - Nama `events` sudah dipakai bus event backend (`B/engine.py:17`).
- **AKIBAT:** keputusan pungutan bisa digugat (siapa berhak memilih: per unit, pemilik, atau penghuni?). Pendapatan sewa fasilitas tidak tertagih. Bila nama koleksi bertabrakan, bus event bisa rusak.
- **PENYEBAB:** fitur L (lengkap tapi dangkal).
- **Rekomendasi:**
  - `polls.eligibility` (`per_unit|per_member`, peran yang berhak) + `poll_votes` unik `(poll_id, unit_id)` atau `(poll_id, member_id)`.
  - Booking bertarif menerbitkan `resident_bills kind:'fasilitas'`.
  - `renovation_permits` per unit dengan berkas dan deposit opsional.
  - Nama koleksi berawalan `estate_`.

---

## 4. Bagian 3 — Skema target yang direkomendasikan

### 4.1 Konvensi (berlaku untuk semua koleksi baru)

1. **Id:** `new_id()` (UUID) dibuat server. Nomor yang dibaca manusia lewat `sequences.next_number` (mis. `TGH-IPL`, `KWT-IPL`, `SOS`, `TMU`).
2. **Kunci lingkup wajib:** `org_id`, `project_id` (+ `cluster_id` opsional). Untuk data rumah tangga juga `unit_id` dan `household_id`.
3. **Aktor:** `created_by: {type: 'portal_user'|'user'|'system', id}`. Nama hanya sebagai *snapshot*.
4. **Uang:** bilangan bulat rupiah. Arah transaksi lewat field `direction`, bukan tanda.
5. **Waktu:** stempel UTC ISO satu format (`now_iso()`). Tanggal kalender lokal `YYYY-MM-DD`, periode `YYYY-MM`, ditafsirkan dengan `projects.timezone` (bawaan `Asia/Jakarta`).
6. **Telepon:** E.164.
7. **Enum:** kode snake_case di `reference*` (strict), label dari kamus. Jangan menyimpan label.
8. **Transisi status:** `update_one` dengan prasyarat status + `version`. Riwayat di `history[]` atau `activities`.
9. **Nilai turunan** (perjalanan, hunian, tingkat bayar, saldo kas, penghitung) dihitung, tidak disimpan. Bila perlu cache, beri `computed_at`.
10. **PII:** setiap koleksi log punya `purge_after` (indeks TTL) sesuai keputusan retensi.

### 4.2 Koleksi yang **diperluas** (jangan diduplikasi)

| Koleksi | Perluasan | Catatan |
|---|---|---|
| `portal_users` | `roles: ['buyer','resident','partner']`, `agent_id?`, `consents[]`, `last_mode` | Tetap unik `(org_id, phone)`. `_find_portal_user` juga membuat akun dari undangan `household_members` aktif dan `agents.portal.enabled`. Token membawa `roles`. |
| `unit_handovers` | Tambah `emit('handover.issued'/'handover.cancelled')` di `issue()`/`cancel()` | Pemicu pembuatan dan penangguhan `households`, serta awal IPL |
| `complaints` | `kind` (`pertanyaan`, `kerusakan`, `fasum`, `layanan`), `responsible` (`developer`, `pengelola`), `household_id`, `reporter_member_id`, `photo_file_ids[]`, `rating` (1–5), `rated_at`, `confirmed_at` | Status tetap kamus `complaint_status`. Indeks `(org_id, project_id, responsible, status)` |
| `warranty_claims` | Sumber baru `aplikasi_warga`, `reporter_member_id`, `rating` | Pengakuan lewat endpoint ack yang ada |
| `agents` | `status: pending_review` (daftar mandiri), `portal.user_id`, `customer_id?` (referral pembeli), rekening termasking | Ganti `uq_agent_name` dengan unik `(org_id, phone)` (keputusan) |
| `leads` | `attribution: {ref_code, unit_id, link_id, at}` | Mengisi `partner_id` lewat aturan atribusi yang ada |
| `payment_method` (kamus) | Opsi `qris`, `ewallet` | Untuk kuitansi developer yang dibayar via gateway |
| `receipts` | Tetap khusus developer. Jalur gateway → `apply_receipt(method='virtual_account'/'qris')` dengan bukti = dokumen settlement | Keputusan: `proof_file_ids` wajib (`B/models.py:381`) dipenuhi berkas settlement otomatis |
| `users`/`roles` | Peran kustom `satpam`, `pengelola_kawasan`, `teknisi_kawasan` + keanggotaan proyek | Satpam memakai JWT staf |
| `settings_store` | Kunci `estate.*`: `ipl_due_day`, `ipl_start_rule`, `door_autolock_seconds`, `guest_pass_max_hours`, `gate_log_retention_days`, `default_member_permissions` | Scope org → proyek → cluster |
| `files` | `owner_type` baru: `complaint_photo`, `estate_expense`, `unit_drawing`, `renovation_doc` | Foto tiket = id berkas, bukan kunci gambar statis |

### 4.3 Koleksi baru — **MVP (P0)**

**`households`** (rumah tangga per unit; lahir dari BAST)

| Field | Tipe | Keterangan |
|---|---|---|
| `id`, `org_id`, `project_id`, `cluster_id` | str | |
| `unit_id`, `unit_code` | str | `unit_code` = *snapshot* |
| `handover_id`, `deal_id`, `owner_customer_id` | str | dari BAST |
| `status` | enum `aktif`/`ditangguhkan`/`selesai` | |
| `occupancy` | enum `dihuni_pemilik`/`disewakan`/`kosong` | sumber hitung hunian |
| `started_on`, `ended_on` | date | `started_on` = `handed_over_at` |
| `end_reason` | enum `bast_batal`/`jual_kembali`/`pindah` | |
| `bill_to` | `{type: 'customer'|'member', id}` | pembayar IPL (keputusan) |
| `emergency_contacts[]` | `{id, name, phone_e164, relation(enum), added_by_member_id, created_at}` | maks ±10 |
| `created_at`, `updated_at`, `created_by` | | |

Indeks: unik parsial `(org_id, unit_id)` bila `status ∈ {aktif, ditangguhkan}`; `(org_id, project_id, status)`; `(org_id, owner_customer_id)`.

**`household_members`**

| Field | Tipe | Keterangan |
|---|---|---|
| `id`, `org_id`, `project_id`, `household_id`, `unit_id` | str | |
| `portal_user_id` | str? | terisi saat undangan diterima |
| `customer_id` | str? | **hanya** pemilik/pemilik bersama |
| `name`, `phone_e164` | str | telepon boleh kosong (anak) |
| `relation` | enum `pemilik`/`pasangan`/`anak`/`orang_tua`/`kerabat`/`penyewa`/`art`/`lainnya` | |
| `role` | enum `owner`/`co_owner`/`member`/`tenant`/`helper` | |
| `permissions[]` | enum `pintu`/`cctv_rumah`/`tagihan`/`tamu`/`komunitas`/`suara`/`garansi`/`dokumen` | bawaan per peran dari setelan |
| `is_minor` | bool | |
| `invite` | `{status: diundang|aktif|dicabut|kedaluwarsa, token_hash, sent_at, accepted_at, expires_at, invited_by_member_id}` | |
| `valid_from`, `valid_until` | date | penyewa/ART |
| `consents[]` | `{code, version, given_at, given_by}` | `cctv_rumah`, `data_pribadi`, `wa` |
| `revoked_at`, `revoked_by` | | |

Indeks: unik parsial `(org_id, household_id, phone_e164)` bila undangan `diundang|aktif` dan telepon ada; `(org_id, portal_user_id, invite.status)`.

**`resident_bills`** (buku tagihan warga: IPL, air, denda, fasilitas)

| Field | Tipe | Keterangan |
|---|---|---|
| `id`, `org_id`, `project_id`, `cluster_id`, `unit_id`, `household_id` | str | |
| `number` | str | *sequence* `TGH-IPL` |
| `kind` | enum `ipl`/`air`/`denda`/`fasilitas`/`renovasi_deposit`/`lainnya` | |
| `period` | `YYYY-MM`? | untuk tagihan periodik |
| `bill_to` | `{type, id, name_snapshot}` | |
| `tariff_id`, `batch_id` | str | |
| `lines[]` | `{code, label, amount}` | |
| `amount`, `discount_amount`, `late_fee_amount`, `total` | int | |
| `paid_amount` | int | |
| `status` | enum `unpaid`/`partial`/`paid`/`void` | lewat tempo dihitung dari `due_date` |
| `due_date` | date | |
| `issued_at`, `issued_by`, `void_reason`, `voided_by` | | |

Indeks: unik parsial `(org_id, unit_id, kind, period)` untuk `kind ∈ {ipl, air}` dan `status ≠ void`; `(org_id, project_id, period, status)`; `(org_id, household_id, status, due_date)`.

**`ipl_tariffs`**: `id`, `org_id`, `project_id`, `cluster_id?`, `unit_type_code?`, `basis` (`flat`/`per_m2_tanah`/`per_m2_bangunan`), `rate` (int), `effective_from`/`effective_to` (`YYYY-MM`), `approval_ref` (notulen/poll), `approved_by`. Indeks `(org_id, project_id, effective_from)`.
**`ipl_bill_batches`**: `id`, `org_id`, `project_id`, `period`, `kind`, `unit_count`, `total`, `issued_by`, `issued_at`. Unik `(org_id, project_id, kind, period)`, menggantikan pemeriksaan "periode sudah terbit" di klien.

**`payment_intents`** (niat bayar gateway; satu-satunya jalan menuju lunas selain verifikasi finance)

| Field | Tipe | Keterangan |
|---|---|---|
| `id`, `org_id`, `project_id?` | str | |
| `payer_portal_user_id`, `household_id?`, `deal_id?` | str | |
| `target_type` | enum `resident_bill`/`ar_item`/`booking_fee`/`market_order`/`service_booking`/`facility_booking`/`ppob` | |
| `target_ids[]`, `target_key` | str | `target_key` = hash id terurut |
| `amount` | int | **dihitung server** |
| `fee_amount`, `fee_bearer` | int, enum | MDR gateway |
| `channel`, `provider`, `bank_code` | enum/str | |
| `va_number` / `qr_string` / `checkout_url`, `expires_at` | | |
| `status` | enum `pending`/`paid`/`expired`/`failed`/`cancelled` | |
| `paid_at`, `provider_ref`, `settlement_ref`, `receipt_ref {collection, id}` | | |
| `idempotency_key` | str | |

Indeks: unik `(provider, provider_ref)` *sparse*; unik parsial `(org_id, target_type, target_key)` bila `status = pending`; `(org_id, payer_portal_user_id, created_at)`.
**`payment_webhook_events`**: `id`, `provider`, `event_id` (unik), `payload_hash`, `received_at`, `processed_at`, `result`. Untuk idempotensi dan audit.

**`estate_receipts`** (kwitansi tagihan warga): `id`, `org_id`, `project_id`, `number` (KWT-IPL, unik per org), `household_id`, `unit_id`, `payer_name`, `amount`, `allocations[{bill_id, amount}]`, `channel`, `payment_intent_id` atau `proof_submission_id`, `ledger_account`, `created_at`, `actor`.

**`estate_cash_entries`** (buku kas kawasan; laporan W12/K5 = turunan):

- Field: `id`, `org_id`, `project_id`, `entry_date`, `period`, `direction` (`in`/`out`), `category` (enum: `iuran_ipl`, `gaji_satpam`, `listrik_pju`, `kebersihan`, `taman`, `perbaikan_fasum`, `lainnya`), `amount` (int > 0), `source {type: estate_receipt|manual, id}`, `description`, `file_ids[]`, `approved_by`, `approved_at`, `locked`.
- Saldo pembuka per proyek: `estate_cash_openings {project_id, as_of, amount}`.
- Indeks `(org_id, project_id, entry_date)`.

**`resident_notifications`**: `id`, `org_id`, `project_id`, `recipient_portal_user_id`, `household_id`, `tier` (`darurat`/`keamanan`/`info`), `category`, `title`, `body`, `entity {type, id}`, `created_at`, `read_at`, `expires_at`, `deliveries[{channel, status, at}]`. Indeks `(org_id, recipient_portal_user_id, read_at, created_at)`, TTL `expires_at`.

**`guest_passes`**:

- Field: `id`, `org_id`, `project_id`, `unit_id`, `household_id`, `created_by_member_id`, `guest_name`, `guest_phone_e164?`, `plate?`, `purpose`, `code_hmac`, `code_last2`, `valid_from`/`valid_until` (UTC, dihitung dari tanggal + jam lokal + zona proyek), `max_uses` (1), `use_count`, `status` (`active`/`used`/`revoked`; kedaluwarsa dihitung), `used_at`, `used_by_user_id`, `gate_event_id`, `revoked_at`, `purge_after`.
- Indeks: unik parsial `(org_id, project_id, code_hmac)` bila `status = active`; `(org_id, household_id, valid_until)`; TTL `purge_after`.

**`gate_events`**:

- Field: `id`, `org_id`, `project_id`, `gate_code`, `direction`, `subject_type` (`penghuni`/`tamu`/`kurir`/`vendor`/`lainnya`), `unit_id?`, `household_id?`, `member_id?`, `guest_pass_id?`, `name`, `plate`, `purpose`, `method` (`qr`/`manual`/`aplikasi`), `recorded_by_user_id`, `at`, `purge_after`.
- Indeks `(org_id, project_id, at)`, `(org_id, household_id, at)`, TTL.
- Warga hanya melihat baris `household_id` miliknya.

**`sos_events`**:

- Field: `id`, `org_id`, `project_id`, `unit_id`, `household_id`, `reporter_member_id`, `number`, `type` (enum), `status` (`sent`/`accepted`/`resolved`/`cancelled`/`false_alarm`), `created_at`, `accepted_by_user_id`, `accepted_at`, `resolved_by_user_id`, `resolved_at`, `resolution_note`, `cancelled_at`, `version`.
- Indeks: unik parsial `(org_id, household_id)` bila `status ∈ {sent, accepted}`; `(org_id, project_id, status, created_at)`.
- Transisi dengan prasyarat atomik (A-12).

**`security_posts`** (`id`, `org_id`, `project_id`, `cluster_id?`, `code`, `name`, `gate_codes[]`) dan **`security_shifts`** (`id`, `org_id`, `project_id`, `post_id`, `user_id`, `starts_at`, `ends_at`, `status`). Indeks `(org_id, project_id, starts_at)`. "Satpam bertugas" = shift yang mencakup waktu sekarang.

**`estate_announcements`**: `id`, `org_id`, `project_id`, `cluster_ids[]?`, `audience` (`buyer`/`resident`/`all`), `title`, `body`, `tier`, `pinned_until`, `author_user_id`, `author_role` (`pengelola`/`rt`/`developer`), `published_at`. Indeks `(org_id, project_id, published_at)`.

### 4.4 Koleksi baru — **P1** (setelah MVP stabil)

- `estate_events` + `event_rsvps` (unik `(event_id, member_id)`).
- `polls` (`eligibility`: `per_unit|per_member`, `eligible_roles[]`, `opens_at`, `closes_at`, `options[{id, label}]`, `binding`) + `poll_votes` (unik `(poll_id, unit_id)` atau `(poll_id, member_id)` sesuai `eligibility`). Hasil dihitung.
- `facilities` (`rate`, `rate_unit`, `slots[]`, `capacity`, `cluster_id?`) + `facility_bookings` (unik parsial `(facility_id, date, slot)` bila aktif; `bill_id` bila bertarif).
- `renovation_permits` (`unit_id`, `household_id`, `type`, `start_date`, `end_date`, `contractor{name, phone}`, `file_ids[]`, `deposit_bill_id?`, `status`, `decided_by`, `decision_note`).
- `patrol_checkpoints` + `patrol_logs` (`user_id`, `checkpoint_id`, `note`, `photo_file_ids`, `at`).
- Portal mitra di atas `agents`/`leads`/`marketing_fees` (B-09) dan peringkat sebagai *read-model*.

### 4.5 Koleksi baru — **P2** (setelah keputusan bisnis dan regulasi)

- **IoT:**
  - `iot_devices` (`unit_id`, `household_id`, `kind`: `lock`/`camera`/`hub`, `vendor`, `vendor_device_id`, `location`, `privacy_zone`: `indoor`/`outdoor`, `status_cache`, `battery_cache`, `last_seen_at`);
  - `door_events` (`device_id`, `action`: `unlock`/`lock`/`auto_lock`, `actor_member_id?`, `access_code_id?`, `method`, `at`, `purge_after`);
  - `door_access_codes` (`device_id`, `household_id`, `member_id?`, `label`, `valid_from`, `valid_until`, `revoked_at`, `vendor_code_ref`, **tanpa PIN**);
  - `area_cameras` (`project_id`, `name`, `location`, `stream_ref`, `visibility`);
  - `camera_access_log`.
- **Energi:** `energy_readings` hanya bila ada meter atau integrasi PLN.
- **Pasar dan jasa:**
  - `estate_merchants` (`kind`: `warga`/`tenant`/`jasa`, `household_id?`, `legal_name`, `status` kurasi, `payout_account` termasking, `publish_consent_at`);
  - `merchant_products` (`price` int, `stock`, `reserved`);
  - `market_orders` (`buyer_member_id`, `household_id`, `items[{product_id, merchant_id, name_snapshot, price, qty}]`, `amount`, `commission_amount`, `status`, `payment_intent_id`);
  - `merchant_settlements`;
  - `service_bookings` (`merchant_id`, `quote_amount`, `status`).
- **PPOB:** `ppob_transactions` (`product`, `customer_no`, `face_value`, `admin_fee`, `total`, `biller`, `biller_ref`, `token_encrypted?`, `status`).
- **Poin** (bila diputuskan): `partner_point_ledger` / `resident_point_ledger` (*append-only*: `delta`, `reason`, `ref`).

### 4.6 Desain akuntansi per arus uang (usulan; wajib divalidasi akuntan dan pajak)

| Arus | Pemilik uang | Saat lunas (usulan jurnal) | Akun yang ada | Akun/komponen baru |
|---|---|---|---|---|
| Cicilan/DP developer via gateway | Developer | `apply_receipt` (AR → kontrak, GL `payment.received`) dengan kas = **kliring gateway** lalu settlement ke bank | 1-1200, AR, `contract_liabilities` | Kliring gateway (aset); beban MDR |
| Booking fee via gateway | Developer | Jalur titipan yang ada | 2-1450 | Kliring gateway |
| IPL | **Keputusan §5-1** | Bila developer mengelola: Dr kliring/bank kawasan, Cr pendapatan jasa pengelolaan **atau** Cr dana titipan IPL warga (bila dana amanah). Bila badan lain: ledger terpisah (`estate_cash_entries`), bukan GL developer | — | Pendapatan pengelolaan / utang dana IPL; rekening kawasan terpisah |
| Sewa fasilitas, denda IPL | Sama dengan IPL | Ditagih lewat `resident_bills` | — | Ikut keputusan IPL |
| Pasar warga | Penjual (Estora/pengelola sebagai perantara) | Dr kliring; Cr utang ke penjual (neto) + Cr pendapatan komisi | — | Utang merchant, pendapatan komisi, aspek PMSE |
| Jasa rumah | Penyedia | MVP: di luar aplikasi (bayar langsung). Bila di aplikasi: seperti pasar | — | — |
| PPOB | Biller/agregator | Dr kliring; Cr utang biller (`face_value`) + Cr pendapatan biaya admin | — | Deposit agregator, utang biller |
| Komisi mitra | Mitra | Mesin `marketing_fees` yang ada | 2-1500 | — |
| Poin | Penerbit poin | Bila bisa ditukar uang/barang: provisi kewajiban | — | Provisi poin (keputusan) |
| Dompet bersaldo | — | **Tidak disarankan** (uang elektronik butuh izin BI) | — | — |

---

## 5. Keputusan pemilik yang masih terbuka (urut prioritas)

1. **Pemilik dana IPL dan kas kawasan (MVP-blocking).** Developer sebagai pengelola sementara sampai serah terima PSU, badan pengelola terpisah, atau RT/paguyuban (fixture sendiri menulis penulis IPL "Bendahara RT", `P/services/fixtures/community.js:10`, sementara IPL diterbitkan pengelola di K2). Keputusan ini menentukan `org_id`, GL vs ledger terpisah, PPN, rekening, dan siapa yang menandatangani kwitansi.
2. **Model identitas dan hak (MVP-blocking).**
   - Rumah tangga dan peran anggota, siapa yang bisa masuk aplikasi.
   - Pembayar IPL (pemilik atau penyewa).
   - Hak suara polling per unit atau per orang.
   - Masa berlaku penyewa/ART.
   - Satu nomor untuk banyak peran (warga + mitra + staf?).
3. **Jalur bayar MVP.** Gateway mana (VA/QRIS) atau mulai dengan unggah bukti (`payment_intake`) untuk IPL. Apakah kuitansi developer dari gateway boleh memakai berkas settlement sebagai bukti wajib.
4. **Batas "kawasan".** Proyek atau cluster untuk gerbang, satpam, tarif, kas, dan pengumuman.
5. **Aturan mulai IPL.** Dari tanggal BAST (prorata?) atau bulan berikutnya. Perlakuan unit terjual yang belum diserahterimakan. Denda IPL (pakai `late_fee_engine` atau tidak).
6. **Perutean tiket.** Garansi (developer), fasum (pengelola), dan jasa berbayar (merchant). Pakai `complaints` yang diperluas atau koleksi tiket kawasan terpisah.
7. **Retensi dan visibilitas data keamanan.** Lama simpan log gerbang, tamu, dan pintu. Apakah CCTV kawasan terlihat warga. Larangan izin CCTV interior bagi penyewa/ART. Teks persetujuan (UU PDP).
8. **Cakupan fitur uang non-inti.** Pasar warga, PPOB, poin, dan dompet: masuk atau tidak, dan siapa *merchant of record*. Saran: P2, tanpa dompet bersaldo.
9. **Mitra mandiri.** Boleh daftar sendiri (`pending_review`)? Kunci unik mitra (telepon/NIK, bukan nama)? Pengganti "poin": tetap ada atau cukup fee?
10. **Dampak BAST batal dan jual kembali.** Rumah tangga ditangguhkan atau diarsipkan. Pemindahan ke pemilik baru (pasar sekunder).

**Urutan pembangunan yang disarankan:**

1. Keputusan 1–4.
2. `portal_users` + `households` + `household_members` + *scope* warga.
3. *Read-model* perjalanan pembeli dari endpoint portal yang ada.
4. Event BAST → rumah tangga.
5. `resident_bills` + `ipl_tariffs` + unggah bukti, atau `payment_intents`.
6. `estate_cash_entries`.
7. `guest_passes`, `gate_events`, `sos_events`, shift satpam.
8. `resident_notifications`.
9. Perluasan `complaints`/`warranty_claims`.
10. Setelah itu P1, lalu P2.

---

## Lampiran A — Hasil pemeriksaan rujukan antar-fixture (skrip di scratchpad)

| Fixture | Teks di fixture | Pemilik blok menurut `world.neighbors` | Nama itu di daftar tetangga |
|---|---|---|---|
| mk-1 | Bu Ratna · D-10 | Bambang Irawan | Ratna Dewi @ E-12 |
| mk-2 | Bu Maya · B-09 | Yuni Kartika | Maya Sari @ C-01 |
| mk-3 | Bu Wati · E-05 | Nur Hasanah | Wati Susanti @ D-13 |
| mk-4 | Pak Andi · E-12 | Ratna Dewi | Andi Saputra @ E-09 |
| mk-5 | Pak Joko · C-15 | Eko Prasetyo | Joko Susilo @ D-02 |
| mk-6 | Pak Eko · C-04 | Dedi Kurniawan | Eko Prasetyo @ C-15 |
| mk-7 | Bu Lina · C-17 | Lina Marlina ✓ | ✓ |
| mk-8 | Pak Slamet · E-01 | Slamet Riyadi ✓ | ✓ |
| mk-9 | Bu Fitri · B-14 | Rudi Hartono | Fitri Handayani @ C-08 |
| sv-2/3/5/6/7/12 | Dedi C-08, Yuni B-02, Dewi A-07, Bambang D-13, Rudi A-11, Eko C-04 | blok milik orang lain | — |
| sv-9/10/11 | D-03, A-02, E-08 | blok tidak ada di daftar | — |
| sv-1..sv-12 | nomor telepon | tidak ada satu pun yang cocok dengan nomor tetangga bernama sama | — |

Temuan lain dari skrip yang sama:

- Tetangga yang tidak masuk daftar IPL: Ratna Dewi @ E-12.
- `occupancy` = 18/20 (tetap).
- Katalog mitra: C-14, F-02, F-03, F-05, F-06, G-01, G-04, G-07 (blok F dan G tidak ada di siteplan).
- Pemasukan kas Jun–Nov: 3,00 / 3,12 / 3,24 / 3,36 / 3,48 / 3,60 juta, sedangkan batas 20 × Rp150.000 = 3,00 juta.
- `deltaPct` tersimpan 8, hitungan 8,40.

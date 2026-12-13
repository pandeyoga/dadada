# Tindak lanjut F1

Temuan F1 yang ditunda. Sumbernya tinjauan akhir F1 dan tinjauan per tugas. Daftar ini berdiri sendiri.

Format tiap butir: **apa**, lalu di mana, kenapa, dan saran.
Nomor baris mengacu ke kode saat daftar ini dibuat. Cek ulang sebelum mengerjakan.
Hapus butirnya di PR yang menyelesaikannya.

## Sebelum F2

- **Rute tulis estate terbuka untuk CSRF.** `backend/db.py:23-24` (cookie `SameSite=None` bila `COOKIE_SECURE=true`), `backend/estate/api/deps.py`. POST lintas situs berbekal cookie saja diterima. Terbukti: `POST /api/manager/v1/instance/estate-disable` berbentuk form dengan `Origin` asing menjawab 200 dan flag berubah. Legacy juga tanpa pertahanan CSRF, jadi bukan regresi. Saran: periksa `Origin` terhadap daftar izin per instance, atau wajibkan header khusus, di dependensi estate sebelum rute tulis F2.
- **Uji properti alokasi tidak menangkap alokasi kurang.** `backend/tests_estate/test_pd_money.py:65-74`. Uji hanya memeriksa jumlah baris + sisa = amount, dan oracle urutan memakai kunci yang sama dengan implementasi. Saran: tambah `jumlah baris == min(amount, total outstanding positif)` dan `sisa == 0` atau semua item terisi; strategi boleh memuat outstanding ≤ 0; tulis oracle urutan sendiri. Sebelum kode uang F2.
- **`OpenItem` tidak divalidasi.** `backend/platform_data/money.py:38-42`. `outstanding` float menghasilkan alokasi float. Id ganda diterima. Saran: validasi `outstanding` int (bukan bool) dan id unik di `allocate_oldest_first`. Sebelum kode uang F2.
- **`apply_bp` tanpa batas `bp` dan bergantung konteks Decimal global.** `backend/platform_data/money.py:30-34`. Nilai sangat besar bisa `InvalidOperation`. `bp` negatif atau berlebihan diterima. Saran: batasi rentang `bp` dan hitung di `decimal.localcontext()` dengan presisi cukup. Sebelum kode uang F2.
- **Tidak ada indeks pada `id` kunci idempotensi.** `backend/platform_data/idempotency.py:81-114` (ambil alih, `complete`, `abandon` memfilter `id`), `backend/platform_data/specs.py:55-61` (hanya `uq_idem`). Setiap `complete`/`abandon` memindai koleksi di dalam transaksi bisnis. Saran: bawa kunci `uq_idem` di `Begun` dan filter dengannya, atau tambah indeks `(org_id, id)`. Putuskan sebelum rute uang F2.
- **Belum ada status awal per koleksi.** `backend/platform_data/repo.py:83` (`insert`), `backend/platform_data/schema.py:55` (`transitions`). `insert` menulis status apa pun yang lolos model, jadi transisi bisa dilompati saat dokumen dibuat. Kasus khusus sudah ada: `create_estate` hanya menerima `setup`. Saran: tambah `initial_states` di `CollectionSpec` dan tolak di `repo.insert`, sebelum koleksi F2 punya field status.
- **`scoped()` tidak memeriksa tipe `estate_id` dan `actor`.** `backend/platform_data/repo.py:29-35`. `estate_id` truthy yang bukan string (mis. `{"$ne": None}`) masuk filter dan memperlebar baca. Saran: wajibkan `estate_id` string dan `actor` berupa `ActorRef`.
- **`global_scope` tanpa daftar izin.** `backend/platform_data/schema.py:130-131`. Spec mana pun bisa memakai `global_scope=True` untuk lolos aturan "indeks diawali `org_id`". Yang sah hanya `uq_outbox_dedup` dan `ix_outbox_claim`. Saran: daftar izin nama indeks di validasi spec.
- **Penanda `x-money`/`x-scope` gagal-terbuka.** `backend/platform_data/testing/route_walker.py:46-47`. Rute tanpa `x-money` dianggap bukan rute uang, jadi G9 tidak memeriksanya. Rute tanpa `x-scope: estate` tidak diuji bocor lintas org oleh G10. Saran: wajibkan kedua penanda secara eksplisit di setiap rute estate; penanda hilang = pelanggaran.
- **G1 tidak menangkap alias dan impor dinamis.** `scripts/gates/g01_router_no_db.py:25-37`. Lolos: `from db import db as _db`, `import platform_data` lalu atributnya, `importlib`/`__import__`. Belum ada tes untuk `db["x"]` dan impor pymongo/motor. Saran: perkuat pencocok dan tambah tesnya sebelum router F2.

## Sebelum produksi multi-org

- **Satu org gagal menghentikan job untuk org lain.** `backend/estate/jobs.py:30-47`. `outbox_alerts_job` dan `invariants_nightly_job` membungkus seluruh loop org dalam satu `try`. Galat di satu org melewatkan org sisanya. Saran: `try/except` per org, log dengan org_id.
- **Tes hook `server.py` terlalu longgar.** `backend/tests_estate/test_estate_boot.py:91-103`. Tes tetap lolos bila handler me-raise ulang, atau ada panggilan `estate_public_api` di luar `try`. Saran: tolak `ast.Raise` di handler, wajibkan `logger.exception`, dan pastikan semua panggilan `estate_public_api` ada di `Try` yang terjaga.

## Sebelum restore produksi pertama

- **Satu instance gagal menghentikan backup instance berikutnya.** `deploy/backup.sh:62-67`, `deploy/backup.sh:12-23`. Di bawah `set -e`, `mongodump` yang gagal menghentikan loop dan meninggalkan arsip terpotong. Instance replset yang salah konfigurasi juga menghentikan seluruh loop. Saran: jalankan tiap instance di subshell, hapus arsip rusak, lanjutkan, lalu keluar non-nol di akhir bila ada yang gagal.
- **Pesan restore menyebut DB yang salah untuk replset.** `deploy/backup.sh:29`. Cabang replset memulihkan semua DB di arsip, bukan hanya DB yang disebut. Saran: pesan berbeda per topologi.
- **Deteksi topologi peka format nilai env.** `deploy/lib.sh:43`, `deploy/backup.sh:15,30`. `MONGO_TOPOLOGY` berkutip atau berakhiran CRLF dibaca sebagai standalone, jadi backup dan restore memakai mode yang salah. Saran: normalisasi nilai di `envget` (buang kutip dan `\r`) atau tolak nilai asing.
- **Tes deploy hanya mencocokkan substring.** `backend/tests_estate_standalone/test_deploy_t0.py`. Perilaku backup dan restore per topologi tidak teruji. Saran: tes perilaku dengan `docker` tiruan di PATH.
- **Restore `replace` legacy menghapus dulu tanpa transaksi.** `backend/data_mgmt_backup.py:381-384`. Penolakan selain indeks unik (nesting lebih dari 180, int melewati int64) terjadi setelah `delete_many`. Data org bisa hilang, termasuk yang dirujuk estate. Perilaku lama. Saran: verifikasi setelah insert, atau transaksi bila replica set tersedia.

## Tanggal

- **2027-03-13: 185 pengecualian G13 habis.** `quality/audit-exceptions.json`. Semuanya berlaku sampai 2027-03-13; mulai 2027-03-14 G13 gagal di CI. Paket terbanyak: pillow (42), filelock (39), aiohttp (17), pyjwt (15). Saran: naikkan versi paket sebelum tanggal itu. Perpanjangan maksimal 90 hari dan butuh penjaga data.

## Lainnya

### Legacy dan alat data

- **`delete-check` legacy bilang boleh hapus, lalu DELETE menolak 409.** `backend/routers/customers_router.py:321`, `backend/routers/leads_router.py:330`, `backend/routers/deals_router.py:366`, `backend/routers/projects_router.py:159,257`. Endpoint ini tidak memeriksa rujukan estate, jadi dialog hapus menawarkan hapus yang pasti gagal. Saran: ikutkan rujukan estate (tanpa melempar) ke `blockers`.
- **Panel purge tidak menampilkan blokir estate.** `frontend/src/components/datamgmt/PurgePanel.js`. `purge/preview` mengirim `blocked` dan `estate_refs`, tetapi panel tidak memakainya. Pemakai baru tahu setelah 409. Saran: tampilkan rujukannya dan nonaktifkan tombol bila `blocked`.
- **Pratinjau purge memblokir seluruh org, bukan per grup.** `backend/data_mgmt_purge.py:94-96`. `blocked` bernilai true walau grup yang dipilih tidak memuat koleksi rujukan (mis. hanya `mitra`). Saran: hitung blokir per grup.
- **Celah tes G20.** `backend/tests_estate/test_g20_legacy_tools.py`. Belum ada tes `DELETE /api/leads/{id}` (`backend/routers/leads_router.py:302-315`) dan varian `handover_filter` khusus BAST. Saran: tambah keduanya dengan data milik fixture.
- **Tes G20 yang bisa merusak memakai data dunia sesi.** `backend/tests_estate/test_g20_legacy_tools.py:38-47,74-80`. Bila penjaga regresi, restore `replace` dan hapus paksa mengenai proyek dan data org A milik sesi. Saran: arahkan ke proyek milik fixture.
- **Hapus non-paksa kini lebih ketat dari spesifikasi.** `backend/routers/customers_router.py:301`, `backend/routers/projects_router.py:135`. Baris yang dirujuk estate ditolak juga tanpa `force` (disengaja, ADR 0012). Saran: tulis di komentar router.
- **Restore/impor `replace` melaporkan satu jenis rujukan per percobaan.** `backend/data_mgmt_backup.py:340-349`, `backend/data_mgmt_full_session.py:162-172`. Pemakai memperbaiki satu jenis, lalu ditolak lagi untuk jenis berikutnya. Saran: kumpulkan semua jenis sebelum melempar.
- **Log `tenant_data` berulang dengan traceback.** `backend/tenant_data.py:39`. Setiap panggilan saat `owned_collections()` gagal mencatat peringatan dengan `exc_info`. Saran: catat sekali per proses atau per interval.
- **`data_mgmt_backup.py` membengkak.** `backend/data_mgmt_backup.py:241-337` (simulasi penyintas sekitar 95 baris; berkas 408 baris). Saran: pindahkan simulasi ke modul sendiri.
- **Kondisi parsial kosong `{f: {}}` dianggap cocok semua.** `backend/data_mgmt_backup.py:269-274`. Mongo memaknainya "sama dengan `{}`". Belum terjangkau karena tak ada indeks seperti itu. Saran: `if not cond: return None` (tak dimodelkan).
- **Naive `now()` legacy lewat alias tidak dihitung ratchet.** `backend/routers/ar_router.py:337`, `backend/routers/booking_fee_router.py:161`; pencocok legacy di `scripts/gates/g11_time_money_hygiene.py:55-58`. `_dt.now()` memberi tanggal zona server, bukan zona bisnis. Saran: perbaiki kedua baris, lalu turunkan baseline G11.

### platform_data

- **Job mengandalkan `tx.available()` yang di-cache.** `backend/estate/jobs.py:15-18`, `backend/platform_data/tx.py:24-40`. Nilainya hanya diperbarui `tx.detect()` (startup dan `readiness.check()`). Setelah pemilihan primary sesaat saat startup, dispatcher diam sampai `readiness.check()` berjalan. Saran: `_active_orgs` memanggil `tx.detect()` (dengan jeda) bila `available()` False.
- **Job: konstanta ganda dan cron tanpa zona.** `backend/estate/jobs.py:12,57-59`. `LAG_WARN_SECONDS` menduplikasi konstanta readiness. Cron tidak memberi `timezone=utc` eksplisit. Log INFO APScheduler muncul tiap 2 detik. Saran: impor konstanta, set zona, turunkan level log scheduler.
- **`register()` memanggil `list(ROUTERS)` di luar `try`.** `backend/estate/public_api.py:40`. Galat di situ melanggar kontrak `public_api` yang tidak pernah melempar; kini hanya `try` di `server.py` yang menahannya. Saran: pindahkan ke dalam `try`.
- **Adapter staf dan dependensi estate tanpa tes unit.** `backend/estate/adapters/staff_auth.py`, `backend/estate/api/deps.py`. `has_org_role`, `require_org_owner`, `gate`, dan `require_idempotency` hanya teruji lewat rute. Saran: tes unit per fungsi.
- **`ctx_of` tinggal di adapter.** `backend/estate/adapters/staff_auth.py:22`, diekspor ulang `backend/estate/api/deps.py:11`. Opsional: pindahkan ke `backend/estate/context.py`.
- **Galat audit setelah commit bisa jadi 500.** `backend/estate/api/manager_v1.py:59-60,69-70`. Audit ditulis setelah transaksi commit; galatnya menjawab 500 padahal perubahan sudah tersimpan. Saran: tangkap dan log galat audit, atau tulis audit di transaksi.
- **Zona waktu asing melempar `KeyError`.** `backend/platform_data/bizdate.py:23`. `ZoneInfoNotFoundError` turunan `KeyError`, bukan `ValueError`. Saran: tangkap dan lempar `ValueError`.
- **`Rupiah` tanpa batas int64.** `backend/platform_data/money.py:19`. Nilai di atas int64 lolos model tetapi gagal di Mongo. Saran: batas `le=2**63-1` dan `ge` yang sepadan.
- **G5 membebaskan seluruh `platform_data/testing/`.** `scripts/gates/g05_collection_registry.py:19`. `register(dataclasses.replace(...))` tidak diperiksa, dan kode produksi bisa mengimpor `platform_data.testing`. Saran: bebaskan hanya modul yang perlu dan larang impor `platform_data.testing` di luar tes.
- **G5 dan registri masih bisa diakali.** `scripts/gates/g05_collection_registry.py`, `backend/platform_data/registry.py`. Akses mentah lewat variabel `database()`, `get_collection`, atau atribut lolos G5. `transitions`/`legacy_refs` bisa diubah setelah `register`. Saran: perluas G5 dan bekukan mapping saat registrasi.
- **Kunci indeks tidak dicek terhadap field model.** `backend/platform_data/schema.py:123-131`. Kunci indeks bisa menyebut field yang tidak ada. Kunci TTL tidak dicek bertipe tanggal. Saran: kunci ⊆ field model ∪ field dasar ∪ `estate_id`; kunci TTL wajib `datetime`.
- **Field non-nullable berdefault ikut `required`.** `backend/platform_data/schema.py:219-228`. Menambah field seperti itu nanti butuh backfill, kalau tidak validator menolak dokumen lama. Saran: tulis di pesan G16 (`backend/tests_estate/test_g16_schema_snapshot.py:24`) dan di `docs/engineering/data-layer.md`.
- **Tipe dan validasi skema longgar.** `backend/platform_data/specs.py` (`*_at` berupa `datetime` biasa), `backend/platform_data/schema.py:352-358` (`TypeAdapter` dibuat tiap panggilan). Saran: `AwareDatetime` untuk menegakkan zona; cache adapter per field.
- **Kartu desain tidak akurat.** `backend/platform_data/design_card.md:37` (klaim `response_body` tanpa PII tidak ditegakkan), `:51` dan `:56` (`retry_dead` mengembalikan `attempts` ke 0, padahal invarian bilang hanya naik saat klaim), `:57` (invarian `lease_until` tidak menyebut event `dead`). Saran: perbaiki teks kartu.
- **`scoped()` menerima spec `base_fields=False`.** `backend/platform_data/repo.py:29,108`. Tulis lewat repo akan menempel field dasar dan bisa menimpa `id`; hanya validator yang menolak. `patch` tidak menolak `estate_id`/`history` untuk spec ini. Saran: tolak spec `base_fields=False` di `scoped()`.
- **Filter pemanggil tanpa daftar tolak operator.** `backend/platform_data/repo.py:62-80`. `$where`/`$function` di filter pemanggil diteruskan apa adanya. Komentar `# noqa: A002` di sana tidak berefek. Saran: tolak operator itu dan buang `noqa` mati.
- **Pemasangan indeks: cek-lalu-buat berbalapan.** `backend/platform_data/indexes.py:42-45`. `NamespaceExists` jadi `install_failed`. Indeks pertama yang gagal menghentikan indeks sisanya, tanpa dokumentasi. Saran: tangkap `CollectionInvalid` lalu `collMod`, dan lanjutkan indeks lain.
- **Cache kesiapan dibagi ke semua pemanggil.** `backend/platform_data/readiness.py:27-77`. Objek `Readiness` yang di-cache bisa diubah pemanggil. `flags` dan `readiness` saling impor. Saran: kembalikan salinan atau bekukan; rapikan impor.
- **Validasi kunci idempotensi longgar.** `backend/platform_data/idempotency.py:23,49` (`KEY_RE.match` menerima `\n` di akhir), `:27` (`RecursionError` pada JSON sangat bersarang lolos dari cadangan sha mentah), `:132` (`assert` di kode produksi). Saran: `fullmatch`, tangkap `RecursionError`, ganti `assert` dengan galat eksplisit.
- **`rate.hit` tanpa penjaga argumen.** `backend/platform_data/rate.py:14-33`. `window_seconds <= 0` atau `limit < 1` tidak ditolak. Saran: `ValueError` untuk keduanya.
- **Log kegagalan handler outbox tanpa traceback.** `backend/platform_data/outbox.py:181-183`. `log.warning` tanpa `exc_info`. `last_error` hanya menyimpan galat handler terakhir. Saran: `exc_info=True` dan gabungkan galat semua handler (tetap ≤ 2000 karakter).
- **Invarian: satu galat menghentikan pemeriksaan lain.** `backend/platform_data/invariants.py:72-89`. Tidak ada `try` di sekitar `_upsert`, jadi galat DB satu cek membatalkan cek berikutnya. Kode cek yang tidak terdaftar dibuang diam-diam. Saran: `try` per cek dengan temuan "pemeriksa gagal"; tolak kode asing.
- **Default `DEFAULT_ORG_ID` ditulis dua kali.** `backend/platform_data/t0_check.py:22`, `backend/platform_data/migrations.py:36`. Saran: satu konstanta.
- **Awalan `dedup_key` outbox ambigu bila org_id memuat `:`.** `backend/platform_data/outbox.py:79-81`. `org_id` tidak dibatasi polanya, jadi `a:b` + `c` dan `a` + `b:c` menghasilkan kunci yang sama. Saran: batasi pola `org_id` (tanpa `:`) atau tolak di `publish`.
- **Tipe `Any` alih-alih tipe motor.** `backend/platform_data/collections.py:14-26`, `backend/platform_data/tx.py:43`. Saran: impor tipe motor di bawah `TYPE_CHECKING`.

### Tes

- **Celah tes transaksi.** `backend/tests_estate/test_pd_tx.py:54` (tidak membuktikan tanpa ulang; tambah penghitung == 1), `:90` (gerbang env `PD_TEST_FAILPOINTS` tidak dites saat env kosong). Belum ada tes gagal sementara saat commit (`UnknownTransactionCommitResult`) untuk `on_commit` (`backend/platform_data/tx.py:43`). Saran: tambah ketiganya.
- **Tes transisi tanpa uji batal dan cakupan.** `backend/tests_estate/test_pd_transitions.py`. Belum ada tes batal (riwayat `pd_state_transitions` ganda → status, versi, dan riwayat tidak berubah) dan tes cakupan org/estate pada filter update. Saran: tambah keduanya.
- **Tes `set_fields` dan riwayat dangkal.** `backend/tests_estate/test_pd_transitions.py:29,128`, `backend/platform_data/transitions.py:63`. Uji penyelundupan belum mencoba `estate_id`, `history`, `version`, `org_id`, dan kunci asing. Tes transisi sah hanya memeriksa `history[-1].to_state`. `$push history` mengandaikan spec ber-field dasar. Saran: lengkapi tes dan `assert spec.base_fields` di `transition`.
- **Tes repo kurang asersi.** `backend/tests_estate/test_pd_repo.py`. Belum dicek: tanpa `_id` di hasil get/find/patch, cap `estate_id`, `updated_at` naik dan tersimpan, jalur `sort`. Saran: tambah asersi.
- **Tes skema hanya memeriksa jenis galat.** `backend/tests_estate/test_pd_schema.py`. Tes penolakan hanya `pytest.raises(ValueError)` tanpa `match=`. Dialek `_wide_spec` tidak dipasang di server sungguhan. Saran: tambah `match=` dan pasang sekali di server.
- **Kebersihan tes pemasangan.** `backend/tests_estate/test_pd_install.py:51,66,74,87`. `drop_index` di `finally` menutupi galat asli (`IndexNotFound`). Ada `assert SYSTEM` tiruan. `enable` belum dites dengan sesi non-transaksi. Saran: rapikan.
- **Tes membocorkan status bersama.** `backend/tests_estate/test_pd_flags.py:8-13` (`org-f` tetap menyala), `backend/tests_estate/helpers.py:38` (event dead dan temuan terbuka `org-w`), `backend/tests_estate/test_pd_readiness.py:94-98` (`org-r7-enabled` tetap menyala; impor lokal berlebih). Saran: org unik per tes dan bersihkan di akhir. Tes yang menghitung wajib memakai org sendiri atau selisih.
- **Isolasi tes outbox rapuh.** `backend/tests_estate/test_pd_outbox.py:50-72`. Org `org-o` dipakai bersama, `dispatch_once()` tanpa `org_ids`, dan kunci tetap `d1`..`d11`. Event satu tes bisa terambil tes lain. Saran: org dan kunci unik per tes, selalu `org_ids`.
- **Celah tes dispatcher outbox.** `backend/tests_estate/test_pd_outbox.py`. `test_concurrent_dispatch_effect_once` lolos tanpa mekanisme konsumsi. Belum ada tes klaim ulang saat handler berjalan, hasil campuran, `TxRequired` dengan sesi non-transaksi, dan nilai jeda backoff. Saran: tambah.
- **Tes rate dan idempotensi rapuh atau kurang.** `backend/tests_estate/test_pd_rate.py:7`, `backend/tests_estate/test_pd_idempotency.py`. Tes rate bisa gagal di batas jendela waktu. Belum ada asersi hitungan lewat batas, `window_start`, `expires_at`, 409 bagi pemegang yang kalah ambil alih, pemegang lama selesai lebih dulu, dan panjang kunci 8/128/7. Saran: bekukan `rate.now_utc` dan tambah asersi.
- **Tes invarian kurang.** `backend/tests_estate/test_pd_invariants.py`. Ulang `DuplicateKey`, buka ulang lewat `$nin`, dan jalur gagal `tx_probe`/CLI belum dites. Saran: tambah, sebagian di suite standalone.
- **Celah tes rute manager.** `backend/tests_estate/test_estate_manager.py`. Jalur kode ganda dan pesan `NotFound` persis belum dites. Belum ada tes staf tanpa kunci idempotensi yang harus 403 lebih dulu. Pemulihan dunia uji tidak di `try/finally`. Saran: tambah tes dan `try/finally`.
- **Koleksi penanda G9 lewat `session.items`.** `backend/tests_estate/test_g09_money_idempotency.py:9`. Menjalankan satu berkas atau `-k` memberi pelanggaran palsu; tes skip/xfail ikut terhitung. Saran: kumpulkan penanda dari modul, bukan dari sesi.
- **Pencocok awalan rute tanpa batas `/`.** `backend/platform_data/testing/route_walker.py:36`. `/api/estatex` ikut cocok dengan `/api/estate`. Rute bukan `APIRoute` dilewati diam-diam. Saran: cocokkan `p` atau `p + "/"`, dan laporkan rute asing.
- **Tes standalone dangkal.** `backend/tests_estate_standalone/test_standalone_boot.py:66` (flag tidak dibaca ulang setelah `estate-disable` 200), `:78` (tidak ada asersi setelah job), `backend/tests_estate_standalone/conftest.py:90` (`except Exception: pass`). Saran: tambah asersi dan log galat teardown.
- **Tes dokumen belum mematok butir penting.** `scripts/gates/tests/test_docs_present.py:40-47`. Belum dipatok: `restore.md` (`--oplogReplay`, "Hasil gladi terakhir", jebakan 3 `--drop`, `MONGO_TOPOLOGY`), tujuh subjudul kartu desain, ADR 0013 (R3/R6/R7/R14), catatan `node_modules`. `docs/engineering/testing.md:37` tidak menyebut `drop_property`, `add_optional_property`, `_ok_schemas`. Langkah 4 runbook T0 (mongo sementara) belum pernah dites. Saran: patok teksnya, lengkapi daftar helper, uji langkah 4 sekali.

### Gerbang statis

- **G14 hilang saat `--files`.** `scripts/gates/g14_file_size.py:22`. Pelanggaran dilaporkan di `scripts/validate_compliance.py:0`, jadi tersaring oleh `--files`. Aman selama G14 tidak masuk hook `--only`. Saran: laporkan per berkas.
- **G19 terlalu banyak menandai.** `scripts/gates/g19_adapter_allowlist.py:40-55`. Setiap `db.<attr>` (termasuk `db.command` dan `list_collection_names`) dianggap koleksi. Referensi `db.get_collection` tanpa panggilan lolos. Saran: daftar atribut bukan koleksi; tandai referensi telanjang.
- **G19 mengizinkan adapter mengimpor pymongo/motor/bson.** `scripts/gates/common.py:30` (`THIRD_PARTY_PLATFORM`). Mungkin memang dimaksud, tetapi belum tertulis. Saran: putuskan, lalu tulis di `backend/estate/adapters/ALLOWLIST`.
- **Ratchet kurang tes.** `scripts/gates/ratchet.py:37-68`. Belum dites: baris log "turun", dan baseline tetap setelah kenaikan ditolak. Ada fixture sisa di `scripts/gates/tests/test_gate_g19.py`. Saran: tambah tes, buang sisa.
- **Ergonomi `--write-baseline`.** `scripts/gates/run.py:58-90`, `scripts/gates/common.py:52-60`. `--write-baseline` tetap mencetak pelanggaran pemblokir dan keluar 1. `legacy_py` tidak mengecualikan `venv`/`node_modules` di bawah `backend/`. Saran: pisahkan keluaran tulis baseline; kecualikan direktori itu.
- **`PARSE_ERRORS` global modul.** `scripts/gates/run.py:78-86`. `--write-baseline` dengan berkas yang gagal di-parse mencatat 0 untuknya; jalan berikutnya baru gagal keras. Saran: tolak `--write-baseline` bila ada galat parse.
- **G8 melewatkan bentuk handler lain.** `scripts/gates/g08_no_raw_body_set.py:26-33`. Tidak menangkap `@router.api_route`, dekorator rantai atribut, websocket, dan anotasi string. Handler bersarang terhitung dua kali. Saran: perluas pencocok.
- **G6 positif palsu substring.** `scripts/gates/g06_secret_defaults.py:22-23`. `KEYWORD` dan `TOKEN_TTL` ikut tertangkap, tanpa jalan keluar. Pemindaian compose hanya `deploy/*.yml` tingkat atas dan bentuk `:-`. Saran: cocokkan per segmen nama dan perluas cakupan compose.
- **Impor dinamis lolos G7 dan G15.** `scripts/gates/g07_no_insecure_random.py:13`, `scripts/gates/g15_prototype_quarantine.py:15`. `__import__`/`importlib`, `import()` dinamis, dan `export … from` tidak terdeteksi. Saran: tambah pola.
- **G11 tidak menandai penerima yang tak terurai.** `scripts/gates/g11_time_money_hygiene.py:40`. `self.datetime.now()` lolos pemeriksaan kode baru. Komentar baris di `scripts/gates/tests/test_gate_g06.py` meleset satu. Saran: tandai `.now()` tanpa zona pada penerima apa pun bernama `datetime`; betulkan komentar.
- **Docstring gerbang terpotong saat diformat.** `scripts/gates/run.py:1` (pemakaian tanpa `--write-baseline`), `scripts/gates/common.py` (contoh alias `getenv`). Saran: pulihkan.
- **ESLint karantina hanya `*.js`.** `frontend/eslint.config.js:5`. `.jsx`/`.ts`, `require()`, dan `import()` dinamis tidak dibatasi. Saran: perluas glob dan aturan.
- **`mongo_rs_init` mengulang semua `OperationFailure`.** `scripts/dev/mongo_rs_init.py:25`. `NoReplicationEnabled`/`InvalidReplicaSetConfig` menghabiskan seluruh batas waktu. Saran: ulang hanya galat sementara.

### Pembanding OpenAPI (G17)

- **`enum` dan `additionalProperties` tidak dibandingkan.** `backend/platform_data/testing/openapi_diff.py`. Nilai enum yang hilang dari respons tidak dilaporkan. Saran: bandingkan keduanya.
- **Anggota union bukan objek dipasangkan berdasarkan nama tipe.** `backend/platform_data/testing/openapi_diff.py:147-160`. Array sejenis tidak dibandingkan silang. Anggota `$cycle` atau tanpa tipe dilewati diam-diam. Saran: pasangkan berdasarkan isi dan laporkan yang dilewati.
- **Celah penggabungan `allOf`.** `backend/platform_data/testing/openapi_diff.py:83-98`. `allOf` bersaudara dengan `anyOf` kehilangan separuh `allOf`. Properti senama yang digabung menyembunyikan konflik tipe. Tipe anggota pertama menang (`setdefault`). `allOf` yang merujuk diri dibandingkan kosong diam-diam. Saran: tangani keempatnya; semua hanya negatif palsu yang jarang.
- **Pesan perbandingan kurang jelas.** `backend/platform_data/testing/openapi_diff.py:129,207`. Penyempitan union request tampil `tipe berubah null -> ['string']`; `-> ['any']` tidak informatif. Pelebaran nullable di request dilaporkan sebagai perubahan tipe (aman, tetapi bising). Saran: pesan khusus per kasus.

### CI dan deploy

- **Job CI tanpa `timeout-minutes`.** `.github/workflows/ci.yml:13-131`. Job yang macet memakan batas bawaan 6 jam. Saran: set `timeout-minutes` per job.
- **Blok `docker run` mongo terduplikasi.** `.github/workflows/ci.yml:42,141`. Jumlahnya dipatok tes. Saran: satu aksi komposit, lalu sesuaikan tes.
- **Cek satu suite per proses tidak membaca lanjutan baris.** `scripts/gates/tests/test_ci_config.py:20-21`. Perintah pytest yang dipecah dengan `\` lolos cek. Saran: gabungkan baris lanjutan sebelum dicek.
- **`compose-ci.env` cocok dengan pola `*.env` di `.gitignore`.** `deploy/ci/compose-ci.env`, `.gitignore`. Berkas ini di-commit dengan `-f`; berkas serupa yang baru akan diam-diam tidak ter-add. Saran: tambah negasi `!deploy/ci/compose-ci.env`.

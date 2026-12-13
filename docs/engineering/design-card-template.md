# Templat kartu desain

Setiap paket konteks punya satu `design_card.md` (R9). Setiap koleksi di paket itu punya satu bagian dengan
tujuh subjudul tetap. G18 menolak subjudul yang hilang atau kosong. G5 menolak berkas kartu yang hilang.

Contoh nyata: `backend/estate/identity/design_card.md` dan `backend/platform_data/design_card.md`.

Salin blok di bawah ke `backend/estate/<konteks>/design_card.md`. Ganti `<nama>` dengan nama koleksi persis
seperti di `CollectionSpec`. Hapus teks panduan setelah diisi.

```markdown
# Kartu desain: konteks <konteks>

Kartu ini milik paket `backend/estate/<konteks>`. Sumber kebenaran skema adalah model di
`backend/estate/<konteks>/models.py`; snapshotnya ada di `quality/schema-snapshot.json` (G16).

## Koleksi `<nama>`

### Pemilik
Modul mana yang menjadi satu-satunya penulis (`owner` di spec)? Siapa yang boleh membaca, dan lewat
modul apa (`queries.py`)? Apakah ada adapter legacy yang terlibat?

### Penulis status
Field status apa, dengan nilai apa? Tulis tabel transisinya (dari → ke). Siapa yang memicu setiap
transisi? Semua lewat `platform_data.transitions`? Transisi mana yang menyusul di fase lain?

### Invarian
Apa yang selalu benar untuk koleksi ini? Contoh: unik per org, jumlah = jumlah baris, tidak pernah
negatif. Invarian mana yang diperiksa `platform_data.invariants` (kode I-xx)?

### Indeks
Sebut setiap indeks: nama, kunci, `unique`, `partial`, TTL. Mana kunci bisnisnya? Kueri apa yang
dilayani setiap indeks? Semua diawali `org_id`, kecuali TTL satu field atau `global_scope`?

### Retensi
Berapa lama data disimpan? Permanen, TTL, atau *legal hold* (dokumen uang)? Apa yang terjadi saat
rumah tangga atau org dihapus?

### PII
Field mana yang berisi data pribadi (nama, nomor HP, rekening, foto)? Mana yang dienkripsi
(`*_enc`)? Audiens mana yang boleh melihatnya di DTO? Apa dampaknya di insiden data pribadi?

### Uji wajib
Sebut berkas dan nama uji yang memenuhi spec §10.8 untuk koleksi ini: validator menolak field liar,
indeks unik menolak duplikat, transisi sah/tidak sah, konkurensi, lintas tenant.
```

## Daftar periksa sebelum PR

- Nama bagian persis ``## Koleksi `<nama>` ``, dengan backtick.
- Ketujuh subjudul `###` ada dan berisi: `Pemilik`, `Penulis status`, `Invarian`, `Indeks`, `Retensi`,
  `PII`, `Uji wajib`.
- `design_card` di `CollectionSpec` menunjuk ke berkas ini.
- `python3 scripts/gates/run.py --only G5,G18` lulus.
- Penjaga data sudah diminta mengulas (koleksi baru, AGENTS.md bagian 6).

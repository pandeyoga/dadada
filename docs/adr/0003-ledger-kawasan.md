# 0003. Ledger kawasan double-entry, hanya pembalikan; buku terpisah per operator

## Status

Diterima — 2026-12-12

## Konteks

- Uang IPL milik kawasan dan operatornya, bukan developer. GL legacy milik keuangan developer.
- PK-05: buku IPL terpisah apa pun operatornya (R5 D-01/D-02). Tanpa dompet; lebih bayar menjadi kredit yang
  bisa direfund (D-04).
- Koreksi uang harus terlacak. Mengedit nominal menghapus jejak audit.
- DD-01: nama koleksi uang yang bisa disangka milik developer diberi awalan `estate_` (mis.
  `estate_payments`).

## Keputusan

- Ledger kawasan double-entry sendiri, terpisah dari GL legacy. Setiap buku milik satu operator. Setelan
  pajak per buku (DD-32).
- Entri jurnal tidak pernah diedit atau dihapus. Koreksi = pembalikan (entri lawan) atau nota kredit dengan
  *maker-checker* (DD-12). Tagihan tidak pernah bernilai negatif.
- Pendapatan IPL diakui saat tagihan terbit (akrual): Dr Piutang / Cr Pendapatan (DD-09). Persetujuan tertulis
  akuntan adalah bagian dari definisi selesai F3.
- `estate_payments.status` hanya `recorded`/`reversal_requested`/`reversed`. Rincian alokasi, kredit, dan
  refund disimpan sebagai jumlah (DD-10).
- Alokasi selalu tertua-dulu (DD-11), lewat `platform_data.money.allocate_oldest_first`.
- Nomor dokumen tanpa celah lewat `pd_doc_counters` di dalam transaksi (DD-04,
  `platform_data.numbering.next_number`).
- Saldo awal masuk lewat impor CSV: *dry-run*, *maker-checker*, lalu posting `opening_balance` (DD-28).
- Posting ke periode terkunci memakai `entry_date` di periode terbuka ditambah `original_date` (M-11).

## Akibat

- F1 belum punya kode ledger. ADR ini mengikat F3. Primitif yang sudah ada: `money.py`, `numbering.py`,
  `transitions.py`, `idempotency.py`, `outbox.py`, `invariants.py`.
- Setiap koleksi ledger dan pembayaran bertanda `money=True` dan butuh persetujuan penjaga data.
- Invarian I-06..I-10 dan uji property-based (hypothesis) wajib saat ledger dibangun (spec §10.8). Temuan kritis
  uang (I-07, I-09, I-10) mengirim peringatan ke pengelola keuangan.
- Laporan kas dan saldo dihitung dari entri, bukan disimpan sebagai angka yang diedit.

## Gerbang

- G11: `float` dan `round(` dilarang di `backend/estate/ledger/`, `backend/estate/billing/`,
  `backend/estate/payments/` (`MONEY_PATHS` di `scripts/gates/g11_time_money_hygiene.py`).
- G4 (status lewat `transitions`), G9 (rute uang idempoten + uji konkurensi), G16 (snapshot skema).
- Pemeriksa invarian di `platform_data.invariants` (I-xx, menyusul bersama ledger).

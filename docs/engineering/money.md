# Uang

ADR 0005. Kode: `backend/platform_data/money.py`. Gerbang: G9, G11.

## Aturan

- Uang selalu `int` rupiah. Tidak ada sen, tidak ada `float`, tidak ada `Decimal` pecahan di data.
- Persen disimpan dalam basis poin (bp). 1% = 100 bp. 11% = 1100 bp. 100% = 10000 bp.
- Pembulatan selalu `ROUND_HALF_UP` (setengah menjauhi nol), hanya lewat `apply_bp`.
- `round(` dan `float` dilarang di jalur uang (G11): `backend/estate/billing/`, `backend/estate/payments/`,
  `backend/estate/ledger/`, dan `backend/platform_data/money.py`.
- Model spec `money=True` tidak boleh punya field `float`, termasuk di model bersarang (G11).
- Koleksi uang ditulis di dalam transaksi, seperti semua tulis estate (R2).
- Rute yang mengubah uang ditandai `x-money: true`. Rute itu wajib `require_idempotency` dan uji
  `@pytest.mark.concurrency(route)` (G9).
- Uang tidak pernah dihitung di klien live. Klien hanya menampilkan angka dari server (G15, spec §8).

## Tipe

| Tipe | Isi |
|---|---|
| `Rupiah` | `int` ketat. `bool`, `float`, dan string ditolak validasi pydantic |
| `NonNegRupiah` | `Rupiah` ≥ 0 |
| `BasisPoints` | `int` ketat 0..10000 |

Contoh model:

```python
from platform_data.money import BasisPoints, NonNegRupiah

class Tarif(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    nominal: NonNegRupiah
    ppn_bp: BasisPoints
```

## Fungsi

- `apply_bp(amount, bp) -> int`: `amount × bp / 10000`, dibulatkan `ROUND_HALF_UP`. Argumen bukan `int`
  ditolak `TypeError`.
- `allocate_oldest_first(amount, items) -> Allocation`: alokasi tertua-dulu (DD-11, D-05).
  - `items` berupa `OpenItem(id, due_date, period, outstanding)`.
  - Urutan: `due_date`, lalu `period`, lalu `id`. Item dengan `outstanding ≤ 0` dilewati.
  - Hasil: `Allocation(lines=((id, jumlah), ...), remainder=sisa)`. Sisa menjadi kredit (N-06).
  - Fungsi murni; diuji property-based (`tests_estate/test_pd_money.py::test_allocate_properties`).

## Saat menambah logika uang

1. Pakai tipe di atas pada model. Tandai spec dengan `money=True`.
2. Simpan di koleksi ber-awalan `estate_` bila namanya bisa disangka milik keuangan developer (DD-01).
3. Tulis di `service.py`, di dalam `tx.run_in_transaction`, dengan `Idempotency-Key`.
4. Koreksi tidak pernah mengedit nominal. Pakai pembalikan atau nota kredit (ADR 0003, DD-12).
5. Uji wajib: idempotensi, konkurensi, injeksi kegagalan di tengah transaksi, dan invarian (spec §10.8).
6. Minta persetujuan penjaga data (AGENTS.md bagian 6).

## Batas di F1

F1 baru menyediakan primitifnya. Belum ada koleksi uang, rute uang, ledger, atau pemeriksa invarian uang
(I-06..I-10). Semua itu masuk F3.

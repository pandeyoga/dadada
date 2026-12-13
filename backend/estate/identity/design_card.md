# Kartu desain: konteks identitas kawasan

Kartu ini milik paket `backend/estate/identity`. Sumber kebenaran skema adalah model di
`backend/estate/identity/models.py`; snapshotnya ada di `quality/schema-snapshot.json` (G16).

## Koleksi `estates`

### Pemilik
`estate.identity.service`.

### Penulis status
`platform_data.transitions`. Transisi `setup → active` dibuka di F2 setelah syarat DD-30 terpenuhi;
`active → archived` menyusul.

### Invarian
- Kode kawasan unik per org.
- Satu kawasan per proyek.
- `settings` dan `escalation_contacts` tervalidasi oleh model (field liar ditolak validator).

### Indeks
- `uq_estates_code` (org_id, code), unik, kunci bisnis.
- `uq_estates_project` (org_id, project_id), unik.

### Retensi
Permanen.

### PII
`escalation_contacts.phone_e164` (nomor telepon petugas).

### Uji wajib
Sesuai §10.8 "Koleksi baru" dan "Endpoint baru": `tests_estate/test_estate_manager.py`,
`test_g10_cross_tenant.py`, `test_g09_money_idempotency.py`.

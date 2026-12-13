@AGENTS.md

# Catatan alat

Aturan lengkap ada di `AGENTS.md`. Bagian ini hanya ringkasan perintah.

- CI memakai Python 3.11. Hindari sintaks atau API yang baru ada di 3.12+.
- Tidak perlu mongosh. Alat dev memakai pymongo (`scripts/dev/mongo_rs_init.py`).
- Pasang dependensi: `bash scripts/dev/install_backend_deps.sh`.

Pytest, satu proses per direktori suite (jangan digabung):

```bash
cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate -q -p no:cacheprovider
cd backend && MONGO_URL="$SA_URL" python -m pytest tests_estate_standalone -q -p no:cacheprovider
cd backend && MONGO_URL="$SA_URL" python -m pytest tests_security -q -p no:cacheprovider
cd backend && MONGO_URL="$SA_URL" python -m pytest tests_ai -q -p no:cacheprovider
python3 -m pytest scripts/gates/tests -q
```

- `RS_URL` = replica set (`mongodb://127.0.0.1:27018/?replicaSet=rs0`), `SA_URL` = mongod standalone (`mongodb://127.0.0.1:27017`).
- Exit 3 dari suite estate berarti topologi Mongo salah, bukan tes gagal.

Lint dan gerbang dari akar repo:

```bash
ruff check                  # hanya direktori kode baru (lihat include di ruff.toml)
scripts/gates/run.sh        # harus berakhir GERBANG LULUS
```

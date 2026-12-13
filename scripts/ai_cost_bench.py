#!/usr/bin/env python3
"""ai_cost_bench.py — benchmark biaya Copilot staf dengan Claude live (Task 5, rencana gap biaya Copilot).

Menjalankan 10 pertanyaan tetap in-process (pola `backend/tests_ai/conftest.py`), lalu mencetak tabel
pertanyaan · langkah · detik · Rp · jawaban ringkas, ditambah rata-rata dan cek target
(rata-rata ≤ Rp1.500, tidak ada pertanyaan > Rp3.000).

Biaya per pertanyaan = jumlah `cost_idr` di `ai_usage` yang tercatat selama pertanyaan itu. Koleksi ini ada
sebelum dan sesudah Task 1, jadi cara hitungnya sama untuk kedua run.

Kebutuhan:
  - `MONGO_URL` ke mongod lokal (DB `estora_ai_bench_<pid>` di-drop di awal dan akhir).
  - `ANTHROPIC_API_KEY` di env. Kunci tidak dicetak dan tidak ditulis ke berkas. Kunci hanya disimpan
    terenkripsi di DB sementara di atas, yang dihapus di akhir.

Sebelum/sesudah:
  git worktree add <scratch>/bench-sebelum 7b4e7ad^
  python3 scripts/ai_cost_bench.py --backend <scratch>/bench-sebelum/backend --label sebelum --out <berkas>
  python3 scripts/ai_cost_bench.py --label sesudah --out <berkas>

`--simulasi` menjalankan alur yang sama dengan mode `simulation` (tanpa kunci, tanpa jaringan). Gunanya hanya
memeriksa skrip ini; angka Rp-nya bukan biaya nyata.

Exit: 0 = semua pertanyaan selesai tanpa galat · 1 = ada pertanyaan galat · 3 = dilewati (env kurang).
Exit 0 tidak berarti target tercapai; baris "Target" di keluaran yang menyatakannya.
"""
import argparse
import asyncio
import json
import os
import secrets
import sys
import time
from pathlib import Path

SKIP_EXIT = 3
ROOT = Path(__file__).resolve().parent.parent
TARGET_AVG_IDR, TARGET_MAX_IDR = 1500, 3000
BINDING_BETA = "thinking-binding-controls-2026-08-01"

# (percakapan, teks, harapan). Percakapan yang sama = giliran lanjutan. Q1–Q6 = pertanyaan uji live 29 Nov
# (Q4 dijalankan penuh, tidak dihentikan). Q7–Q10 = pertanyaan analitis.
QUESTIONS = [
    ("A", "Berapa jumlah lead per tahap saat ini? Jawab singkat dalam daftar.", "done"),
    ("A", "Dari angka itu, tahap mana yang paling banyak? Jawab satu kalimat.", "done"),
    ("A", "Buat laporan funnel penjualan singkat (PDF/Excel) dari data tersebut.", "done"),
    ("B", "Cari 3 lead dengan skor tertinggi beserta tahapnya.", "done"),
    ("B", "Lanjutkan: sebutkan saja jumlah unit yang tersedia.", "done"),
    ("C", "Catat catatan 'Follow up minggu depan' pada lead dengan skor tertinggi.", "action_proposed"),
    ("D", "Bandingkan jumlah lead masuk per sumber bulan ini dengan bulan lalu. "
          "Jawab dalam tabel singkat.", "done"),
    ("E", "Berapa unit tersedia per tipe, dan tipe mana yang paling lambat terjual?", "done"),
    ("F", "Berapa total tagihan yang sudah jatuh tempo dan belum dibayar? Sebutkan 5 pembeli dengan "
          "tunggakan terbesar.", "done"),
    ("G", "Ringkas progres pembangunan per proyek dan sebutkan yang terlambat dari jadwal.", "done"),
]


def _env(backend: Path) -> None:
    """Env harus diset SEBELUM `server`/`db` diimpor (sama seperti tests_ai/conftest.py)."""
    os.environ["DB_NAME"] = f"estora_ai_bench_{os.getpid()}"
    os.environ.setdefault("JWT_SECRET", secrets.token_urlsafe(48))
    os.environ.setdefault("SUPERADMIN_PASSWORD", secrets.token_urlsafe(18))
    os.environ.setdefault("DEMO_USER_PASSWORD", secrets.token_urlsafe(18))
    os.environ["SEED_DEMO_USERS"] = "true"
    os.environ["AI_WORKER"] = "off"
    os.environ.setdefault("STORAGE_PROVIDER", "mongo")
    sys.path.insert(0, str(backend))


def _strict_binding() -> None:
    """Mode ketat preserved thinking: thinking terikat ke prefiks berbeda -> 400, bukan dibuang diam-diam."""
    from ai import client as aic
    orig = aic.LiveClaude.build_request

    def strict(self, **kw):
        req = orig(self, **kw)
        req["betas"] = [*(req.get("betas") or []), BINDING_BETA]
        req["thinking"] = {**req["thinking"], "block_binding": {"prefix_mismatch_behavior": "error"}}
        return req
    aic.LiveClaude.build_request = strict


async def _sse(c, path: str, headers: dict, body: dict) -> list:
    events = []
    async with c.stream("POST", path, headers=headers, json=body, timeout=600) as r:
        if r.status_code != 200:
            return [{"type": "http", "status": r.status_code, "body": (await r.aread()).decode()[:300]}]
        buf = ""
        async for chunk in r.aiter_text():
            buf += chunk
            while "\n\n" in buf:
                raw, buf = buf.split("\n\n", 1)
                if raw.startswith("data: "):
                    events.append(json.loads(raw[6:]))
    return events


async def _usage_idr(db, since_ids: set) -> tuple:
    rows = await db.ai_usage.find({}, {"_id": 0, "id": 1, "cost_idr": 1}).to_list(None)
    new = [x for x in rows if x["id"] not in since_ids]
    return sum(int(x.get("cost_idr") or 0) for x in new), {x["id"] for x in rows}


async def _funnel_ref(c, h: dict) -> str:
    """Jumlah lead per tahap dari endpoint funnel aplikasi, untuk mencocokkan jawaban Q1 dengan data."""
    r = await c.get("/api/analytics/sales/funnel", headers=h)
    if r.status_code != 200:
        return f"tidak tersedia (HTTP {r.status_code})"
    ms = {m.get("code"): m for m in (r.json().get("data") or {}).get("metrics") or [] if isinstance(m, dict)}
    per = ((ms.get("LED-02") or {}).get("inputs") or {}).get("per_tahap") or {}
    return ", ".join(f"{k} {v}" for k, v in per.items()) or "per_tahap kosong"


def _short(text: str, n: int = 140) -> str:
    t = " ".join((text or "").split()).replace("|", "/")
    return t if len(t) <= n else t[: n - 1] + "…"


async def _run(label: str, live: bool) -> tuple:
    import seed
    import server
    from db import client as mongo
    from db import db

    app, name = server.app, os.environ["DB_NAME"]
    await mongo.drop_database(name)
    rows, failed = [], 0
    async with app.router.lifespan_context(app):
        try:  # drop sebelum lifespan menutup klien Mongo
            import httpx
            c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://bench")
            r = await c.post("/api/auth/login", json={"email": seed.SUPERADMIN_EMAIL,
                                                      "password": os.environ["SUPERADMIN_PASSWORD"]})
            body = r.json()
            tok = body.get("access_token") or (body.get("data") or {}).get("access_token")
            if not tok:
                raise SystemExit(f"login superadmin gagal: HTTP {r.status_code}")
            h = {"Authorization": f"Bearer {tok}"}
            if live:
                r = await c.put("/api/ai/settings/api-key", headers=h,
                                json={"key": os.environ["ANTHROPIC_API_KEY"]})
                if r.status_code != 200:
                    raise SystemExit(f"simpan kunci gagal: HTTP {r.status_code}")  # isi respons tidak dicetak
            mode = "live" if live else "simulation"
            await c.put("/api/ai/settings", headers=h, json={"mode": mode})
            s = (await c.get("/api/ai/settings", headers=h)).json().get("data") or {}
            if s.get("effective_mode") != mode:
                raise SystemExit(f"mode efektif {s.get('effective_mode')}, bukan {mode}")
            effort = s.get("effort_copilot")
            ref = await _funnel_ref(c, h)
            print(f"[{label}] mode {mode} · effort Copilot: {effort or '?'} · acuan Q1: {ref}", flush=True)

            convs, seen = {}, set()
            _, seen = await _usage_idr(db, seen)
            for i, (key, text, expect) in enumerate(QUESTIONS, 1):
                if key not in convs:
                    cr = await c.post("/api/ai/conversations", headers=h, json={"role": "copilot"})
                    convs[key] = cr.json()["data"]["id"]
                t0 = time.monotonic()
                evs = await _sse(c, f"/api/ai/conversations/{convs[key]}/messages", h, {"text": text})
                secs = round(time.monotonic() - t0, 1)
                idr, seen = await _usage_idr(db, seen)
                types = [e.get("type") for e in evs]
                errs = [e.get("message") or e.get("body") for e in evs if e.get("type") in ("error", "http")]
                answer = "".join(e.get("text", "") for e in evs if e.get("type") == "text_delta")
                steps = sum(1 for t in types if t == "step_started")
                ok = (expect if live else "done") in types and not errs  # simulasi tidak mengusulkan aksi
                failed += 0 if ok else 1
                rows.append({"no": i, "q": text, "steps": steps, "secs": secs, "idr": idr, "ok": ok,
                             "answer": _short(answer) if ok else _short(str(errs or types[-3:]))})
                verdict = "ok" if ok else "GALAT"
                print(f"[{label}] Q{i}: {steps} langkah · {secs}s · {_rp(idr)} · {verdict}", flush=True)
            await c.aclose()
        finally:
            await mongo.drop_database(name)
    return rows, failed, effort


def _rp(n: int) -> str:
    return "Rp" + f"{n:,}".replace(",", ".")


def _table(label: str, rows: list, effort, live: bool) -> str:
    out = [f"### {label} (effort Copilot: {effort or '?'})", "",
           "| # | Pertanyaan | Langkah | Detik | Rp | Jawaban (ringkas) |", "|---|---|---|---|---|---|"]
    for r in rows:
        mark = "" if r["ok"] else " **GALAT**"
        out.append(f"| {r['no']} | {_short(r['q'], 70)} | {r['steps']} | {r['secs']} | {_rp(r['idr'])} |"
                   f" {r['answer']}{mark} |")
    costs = [r["idr"] for r in rows] or [0]
    avg, mx = round(sum(costs) / len(costs)), max(costs)
    hit = avg <= TARGET_AVG_IDR and mx <= TARGET_MAX_IDR
    verdict = ("TERCAPAI" if hit else "BELUM") if live else "tidak dinilai (simulasi, bukan biaya nyata)"
    out += ["", f"Total {_rp(sum(costs))} · rata-rata {_rp(avg)} · tertinggi {_rp(mx)}.",
            f"Target (rata-rata ≤ {_rp(TARGET_AVG_IDR)}, tidak ada > {_rp(TARGET_MAX_IDR)}): {verdict}.", ""]
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--backend", default=str(ROOT / "backend"), help="direktori backend yang diuji")
    ap.add_argument("--label", default="sesudah", help="judul tabel, mis. sebelum / sesudah")
    ap.add_argument("--out", help="tambahkan tabel markdown ke berkas ini")
    ap.add_argument("--simulasi", action="store_true", help="cek skrip tanpa kunci (mode simulation)")
    a = ap.parse_args(argv)
    need = ("MONGO_URL",) if a.simulasi else ("MONGO_URL", "ANTHROPIC_API_KEY")
    missing = [n for n in need if not os.environ.get(n)]
    if missing:
        print(f"ai_cost_bench: SKIPPED, env belum diset: {', '.join(missing)}. Tidak ada yang diukur.")
        return SKIP_EXIT
    _env(Path(a.backend).resolve())
    _strict_binding()
    rows, failed, effort = asyncio.run(_run(a.label, live=not a.simulasi))
    table = _table(a.label, rows, effort, live=not a.simulasi)
    print("\n" + table)
    if a.out:
        with open(a.out, "a", encoding="utf-8") as f:
            f.write(table + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

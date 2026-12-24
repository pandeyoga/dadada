"""Task 8 (D11): compose dan skrip deploy tidak membawa nilai rahasia bawaan; mode demo mati.

Literal lemah dicocokkan lewat digest sha256 (`rc.KNOWN_WEAK_SHA256`); nilai aslinya tidak
pernah ditulis di repo atau dicetak uji.
"""
import hashlib
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ("deploy/compose.instance.yml", "deploy/docker-compose.yml")
OPS_DOCS = ("docs/DEPLOY_VPS.md", "docs/DOMAIN_ESTORA.md", "docs/RUNBOOK_KEAMANAN_P0.md")
SECRET_VARS = ("JWT_SECRET", "SUPERADMIN_PASSWORD", "SA_PASSWORD", "DEMO_USER_PASSWORD", "PORTAL_MASTER_OTP",
               "PORTAL_OTP_PEPPER", "WHATSAPP_VERIFY_TOKEN", "WHATSAPP_APP_SECRET", "WHATSAPP_TOKEN",
               "EMERGENT_LLM_KEY")


def _deploy_files():
    return sorted(p for p in (ROOT / "deploy").rglob("*") if p.is_file() and "instances" not in p.parts)


def _lacks(rel: str, present=(), absent=()) -> list:
    """Jarum yang hilang/terlarang. Disimpan ke variabel dulu supaya pytest tidak mencetak isi berkas."""
    t = (ROOT / rel).read_text()
    return [n for n in present if n not in t] + [f"!{n}" for n in absent if n in t]


def _weak(value: str) -> bool:
    import runtime_config as rc
    return hashlib.sha256(value.encode()).hexdigest() in rc.KNOWN_WEAK_SHA256


def test_compose_demo_off_and_no_secret_defaults():
    kosong = ("DEMO_USER_PASSWORD", "PORTAL_MASTER_OTP", "PORTAL_OTP_PEPPER", "WHATSAPP_VERIFY_TOKEN",
              "WHATSAPP_APP_SECRET")
    for f in COMPOSE:
        miss = _lacks(f, present=["SEED_DEMO_USERS: ${SEED_DEMO_USERS:-false}", "DEMO_MODE: ${DEMO_MODE:-false}",
                                  "BACKUP_RETENTION_DAYS: ${BACKUP_RETENTION_DAYS:-30}"]
                      + [f"{v}: ${{{v}:-}}" for v in kosong],
                      absent=["SUPERADMIN_PASSWORD:-", "JWT_SECRET:-"])
        assert not miss, f


# Pelanggaran dikumpulkan sebagai berkas:baris saja: assert pytest tidak boleh mencetak nilainya.
def test_deploy_scripts_have_no_known_weak_defaults():
    bad = []
    for f in sorted((ROOT / "deploy").glob("*.sh")) + sorted((ROOT / "deploy").glob("*.yml")):
        for tok in re.findall(r'\$\{[A-Z_]+:-([^}$]+)\}|"([^"$]{6,})"', f.read_text()):
            if _weak(next(x for x in tok if x)):
                bad.append(f.name)
    assert not bad


def test_no_weak_literal_token_anywhere_in_deploy_or_ops_docs():
    """Setiap token (dipisah spasi/kutip/tanda baca) di deploy/ dan dokumen operasional."""
    split = re.compile(r"[\s\"'`=:,;()\[\]{}<>|/\\*]+")
    bad = []
    for f in _deploy_files() + [ROOT / d for d in OPS_DOCS]:
        for n, line in enumerate(f.read_text(errors="ignore").splitlines(), 1):
            toks = set(split.split(line)) | set(re.findall(r":-([^}]*)\}", line))
            if any(c and _weak(c) for t in toks for c in (t, t.strip(".-!?"), t.lstrip("-"))):
                bad.append(f"{f.relative_to(ROOT)}:{n}")
    assert not bad


def test_secret_variables_have_no_default_values():
    """`${VAR:-x}` / `${VAR-x}` untuk variabel rahasia hanya boleh kosong atau dibangkitkan openssl."""
    pat = re.compile(r"\$\{(" + "|".join(SECRET_VARS) + r"):?-([^}]*)\}")
    bad = [(f.name, var) for f in _deploy_files() for var, default in pat.findall(f.read_text(errors="ignore"))
           if default and not default.startswith("$(openssl rand ")]
    assert not bad


def test_add_instance_demo_off_by_default_and_scripts_parse():
    miss = (_lacks("deploy/add_instance.sh", ["DEMO_USERS=false", "--demo-users)", "--no-demo-users)",
                                              "chmod 600", "PORTAL_OTP_PEPPER=$(openssl rand",
                                              "WHATSAPP_VERIFY_TOKEN=$(openssl rand"])
            + _lacks("deploy/set_superadmin.sh", ["read -rs", "manage_security.py set-password"], ["SA_PASSWORD:-"])
            + _lacks("deploy/rotate_jwt_secret.sh", ["manage_security.py rekey-secrets", "openssl rand"])
            + _lacks("deploy/migrate_estora.sh", ["--demo-users"]))
    assert not miss
    up = _lacks("deploy/update.sh", ["rc.validate_startup()",
                                     'docker compose run --rm --no-deps -T backend python -c "$PREFLIGHT_PY"',
                                     'dc "$inst" run --rm --no-deps -T backend python -c "$PREFLIGHT_PY"'])
    assert not up
    t = (ROOT / "deploy/update.sh").read_text()
    assert t.index("$PREFLIGHT_PY\" \\\n    || die") < t.index("docker compose up -d")  # preflight sebelum up
    assert t.index('dc "$inst" run --rm') < t.index('dc "$inst" up -d')
    for f in (ROOT / "deploy").glob("*.sh"):
        assert subprocess.run(["bash", "-n", str(f)]).returncode == 0, f.name


def test_scripts_never_echo_secret_values():
    """Tidak ada echo/printf yang mencetak nilai sandi atau rahasia dari env ke layar."""
    bocor = (re.compile(r"(echo|printf|say|ok|warn)\b[^\n|]*\$\(envget [^)]*(PASSWORD|SECRET|OTP|TOKEN|PEPPER)"),
             re.compile(r"(echo|say|ok|warn)\b[^\n|]*\$\{?(SA_PASSWORD|OLD)\b"))
    bad = [f.name for f in (ROOT / "deploy").glob("*.sh") for b in bocor if b.search(f.read_text())]
    assert not bad


# ---- Uji logika skrip dengan `dc`/`wait_healthy` palsu (tidak pernah menyentuh docker/host) ----
# Nilai uji dibangkitkan saat uji berjalan; hasil diperiksa sebagai boolean supaya pytest tidak
# mencetaknya.

_STUB_LIB = r'''
source "$REAL_DEPLOY/lib.sh"
INST_DIR="$STUB_DIR/instances"
dc() {  # catat argv saja (stdin tidak); jalankan python -c sungguhan dari direktori backend
  local inst="$1"; shift
  printf '%s %s\n' "$inst" "$*" >> "$STUB_DIR/dc.log"
  case "$*" in
    "run "*) (cd "$BACKEND_DIR" && "$STUB_PY" -c "${!#}") ;;
    *"rekey-secrets"*) cat > "$STUB_DIR/rekey.stdin"; return "${STUB_REKEY_RC:-0}" ;;
    *"set-password"*) cat > /dev/null; echo "OK: sandi uji (peran super_admin) diperbarui." ;;
    *"up -d"*)  # STUB_UP_FAIL: `up` pertama gagal (mis. dependensi/jaringan), berikutnya berhasil
      if [ -n "${STUB_UP_FAIL:-}" ] && [ ! -f "$STUB_DIR/up.gagal" ]; then : > "$STUB_DIR/up.gagal"; return 1; fi ;;
    *) return 0 ;;
  esac
}
wait_healthy() { return "${STUB_HEALTHY:-0}"; }
'''


def _stub_run(tmp_path, script: str, args=(), env_text="", **env):
    import os
    import sys
    d = tmp_path / "deploy"
    (d / "instances").mkdir(parents=True)
    (d / script).write_text((ROOT / "deploy" / script).read_text())
    (d / "lib.sh").write_text(_STUB_LIB)
    inst = d / "instances" / "uji.env"
    inst.write_text(env_text)
    full = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "REAL_DEPLOY": str(ROOT / "deploy"),
            "STUB_DIR": str(d), "BACKEND_DIR": str(ROOT / "backend"), "STUB_PY": sys.executable, **env}
    p = subprocess.run(["bash", str(d / script), *args], env=full, stdin=subprocess.DEVNULL,
                       capture_output=True, text=True)
    log = d / "dc.log"
    return p, inst, (log.read_text() if log.exists() else ""), d


def _envval(path, key):
    return [ln.split("=", 1)[1] for ln in path.read_text().splitlines() if ln.startswith(key + "=")]


def test_envset_keeps_value_verbatim_and_out_of_awk_argv(tmp_path):
    import os
    import secrets
    import shutil
    real_awk = shutil.which("awk")
    stub = tmp_path / "bin"
    stub.mkdir()
    (stub / "awk").write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" >> "$AWK_ARGV_LOG"\nexec {real_awk} "$@"\n')
    (stub / "awk").chmod(0o755)
    nilai = "uji\\n\"kutip'$HOME" + secrets.token_hex(4)  # backslash-n harfiah, kutip, dan $
    f = tmp_path / "x.env"
    f.write_text("A=1\nSUPERADMIN_PASSWORD=lama\n# komentar\nB=x=y")  # tanpa newline akhir
    env = {"PATH": f"{stub}:{os.environ['PATH']}", "AWK_ARGV_LOG": str(tmp_path / "awk.argv"),
           "F": str(f), "V": nilai, "HOME": str(tmp_path)}
    p = subprocess.run(["bash", "-c", f'source "{ROOT}/deploy/lib.sh"; envset "$F" SUPERADMIN_PASSWORD "$V"; '
                        'envset "$F" BARU "$V"; [ "$(envget "$F" BARU)" = "$V" ] && echo SAMA'],
                       env=env, capture_output=True, text=True)
    sesuai = f.read_text() == f"A=1\nSUPERADMIN_PASSWORD={nilai}\n# komentar\nB=x=y\nBARU={nilai}\n"
    argv = (tmp_path / "awk.argv").read_text()
    lewat_awk, bocor_argv = "ENVIRON" in argv, nilai in argv or "uji\\n" in argv
    assert p.returncode == 0 and p.stdout.strip() == "SAMA"
    assert sesuai and lewat_awk and not bocor_argv


def test_set_superadmin_rejects_weak_or_bad_chars_before_touching_env(tmp_path):
    awal = "SUPERADMIN_EMAIL=superadmin@sipro.co.id\nDOMAIN=uji.example.com\n"
    for i, (nilai, tanda) in enumerate((("aaaabbbbcccc", "ditolak"), ("Abcd\\efgh1234", "tanda kutip"))):
        p, inst, log, d = _stub_run(tmp_path / str(i), "set_superadmin.sh", ["uji"], awal, SA_PASSWORD=nilai)
        utuh = inst.read_text() == awal and not list((d / "instances").glob("*.bak-*"))
        di_argv = nilai in log or nilai in p.stdout + p.stderr
        assert p.returncode != 0 and tanda in p.stderr and utuh and "up -d" not in log and not di_argv


def test_set_superadmin_restores_env_when_backend_unhealthy_and_sets_password_otherwise(tmp_path):
    import secrets
    nilai = "Uji" + secrets.token_hex(10)
    awal = "SUPERADMIN_EMAIL=superadmin@sipro.co.id\nDOMAIN=uji.example.com\n"
    p, inst, log, _ = _stub_run(tmp_path / "sakit", "set_superadmin.sh", ["uji"], awal,
                                SA_PASSWORD=nilai, STUB_HEALTHY="1")
    dipulihkan = inst.read_text() == awal
    assert p.returncode != 0 and dipulihkan and log.count("up -d --no-build backend") == 2
    assert "set-password" not in log and nilai not in log

    p, inst, log, _ = _stub_run(tmp_path / "sehat", "set_superadmin.sh", ["uji"], awal, SA_PASSWORD=nilai)
    disetel = _envval(inst, "SUPERADMIN_PASSWORD") == [nilai]
    bocor = nilai in log or nilai in p.stdout + p.stderr
    assert p.returncode == 0 and disetel and not bocor and "set-password" in log
    assert _envval(inst, "SUPERADMIN_EMAIL") == ["superadmin@estora.id"]


def test_rotate_jwt_secret_keeps_or_restores_keys_by_rekey_exit_code(tmp_path):
    import secrets
    import manage_security as ms
    assert "REKEY_NOTHING_WRITTEN=3 " in (ROOT / "deploy/rotate_jwt_secret.sh").read_text()
    assert ms.EXIT_REKEY_NOTHING_WRITTEN == 3 and ms.EXIT_REKEY_INCOMPLETE != 3
    for rc in (0, ms.EXIT_REKEY_NOTHING_WRITTEN, ms.EXIT_REKEY_INCOMPLETE):
        lama = secrets.token_hex(24)
        p, inst, log, d = _stub_run(tmp_path / str(rc), "rotate_jwt_secret.sh", ["uji"],
                                    f"JWT_SECRET={lama}\nDOMAIN=uji.example.com\n", STUB_REKEY_RC=str(rc))
        kini = _envval(inst, "JWT_SECRET")
        baru_bak = list((d / "instances").glob("uji.env.jwt-baru-*"))
        lama_bak = list((d / "instances").glob("uji.env.bak-*"))
        keluaran = p.stdout + p.stderr
        stdin_lama = (d / "rekey.stdin").read_text() == lama
        lama_aman = len(lama_bak) == 1 and _envval(lama_bak[0], "JWT_SECRET") == [lama]
        lama_aman = lama_aman and oct(lama_bak[0].stat().st_mode & 0o777) == "0o600"
        bocor = lama in keluaran or lama in log or any(k and k in keluaran for k in kini)
        assert stdin_lama and lama_aman and not bocor, rc
        if rc == ms.EXIT_REKEY_NOTHING_WRITTEN:
            assert p.returncode != 0 and kini == [lama] and not baru_bak, rc
            continue
        baru_ok = (len(baru_bak) == 1 and _envval(baru_bak[0], "JWT_SECRET") == kini and kini != [lama]
                   and oct(baru_bak[0].stat().st_mode & 0o777) == "0o600")
        assert baru_ok, rc
        if rc == 0:
            assert p.returncode == 0, rc
        else:
            assert p.returncode != 0 and "JANGAN pulihkan" in keluaran and "rekey-secrets" in keluaran, rc


def test_rotate_jwt_secret_restores_old_key_when_compose_up_fails(tmp_path):
    """`dc up` yang gagal di bawah `set -e` dulu menghentikan skrip dengan rahasia BARU di .env."""
    import secrets
    lama = secrets.token_hex(24)
    p, inst, log, d = _stub_run(tmp_path, "rotate_jwt_secret.sh", ["uji"],
                                f"JWT_SECRET={lama}\nDOMAIN=uji.example.com\n", STUB_UP_FAIL="1")
    keluaran = p.stdout + p.stderr
    dipulihkan = _envval(inst, "JWT_SECRET") == [lama]
    baru_bak = list((d / "instances").glob("uji.env.jwt-baru-*"))
    baru_disimpan = (len(baru_bak) == 1 and _envval(baru_bak[0], "JWT_SECRET") not in ([], [lama])
                     and oct(baru_bak[0].stat().st_mode & 0o777) == "0o600")
    bocor = lama in keluaran or lama in log or any(v in keluaran for v in _envval(baru_bak[0], "JWT_SECRET"))
    assert p.returncode != 0 and dipulihkan and baru_disimpan and not bocor
    assert log.count("up -d --no-build backend") == 2 and not (d / "rekey.stdin").exists()
    assert "dipulihkan" in keluaran and baru_bak[0].name in keluaran


def test_runbook_covers_final_review_items():
    """Runbook: pembersihan akun demo/sandi bawaan tepat setelah update (I4), org demo (I3), .bak tidak
    dihapus saat rekey belum tuntas, saran XFF yang cocok dengan uvicorn 0.25, jalur lama deploy/.env,
    dan WHATSAPP_APP_SECRET wajib untuk WA resmi."""
    from routers.auth_router import WEAK_DEFAULT_PASSWORD_MSG
    rb = "docs/RUNBOOK_KEAMANAN_P0.md"
    miss = _lacks(rb, present=["changed_meanwhile", "failed_fields", "deploy/.env", "WHATSAPP_APP_SECRET",
                               "demo_org_present", "org-nusa", "Super Admin › Organisasi", "orgs_active",
                               WEAK_DEFAULT_PASSWORD_MSG, "set-password", "## 3. Segera setelah update"],
                  absent=["batasi `--forwarded-allow-ips`", "&& shred -u"])
    assert not miss
    t = (ROOT / rb).read_text()
    assert t.index("## 2. Update") < t.index("## 3. Segera setelah update") < t.index("Setel sandi Super Admin")


def test_runbook_org_demo_after_superadmin_password_and_otp_three_conditions():
    """Urutan runbook: menonaktifkan org-nusa lewat Super Admin › Organisasi butuh login super admin,
    jadi baru dikerjakan SETELAH sandinya disetel di langkah 4 (sandi bawaan lama kini 403). Langkah 3
    tetap memuat akun demo dan menunjuk ke tempat item org. Langkah 8: OTP otomatis butuh tiga syarat."""
    t = (ROOT / "docs/RUNBOOK_KEAMANAN_P0.md").read_text()
    i3, i4 = t.index("## 3. Segera setelah update"), t.index("## 4. Setel sandi Super Admin")
    i5, i8, i9 = t.index("## 5. "), t.index("## 8. "), t.index("## 9. ")
    s3, s4, s8 = t[i3:i4], t[i4:i5], t[i8:i9]
    # Langkah 3: akun demo tetap di sini; org demo hanya ditunjuk, tanpa instruksi masuk Super Admin.
    assert "demo_accounts_active" in s3 and "org-nusa" in s3 and "akhir langkah 4" in s3
    assert "Super Admin › Organisasi" not in s3 and "**Nonaktifkan**" not in s3
    # Langkah 4: sandi Super Admin disetel dulu, baru org demo dinonaktifkan.
    assert s4.index("set_superadmin.sh") < s4.index("Super Admin › Organisasi") < s4.index("**Nonaktifkan**")
    assert "org-nusa" in s4[s4.index("set_superadmin.sh"):]
    # Langkah 8: tiga syarat, dan jalur kode staf bila salah satunya belum terpenuhi.
    assert "tiga syarat" in s8 and "**live**" in s8 and "Channel aktif" in s8 and "**approved**" in s8
    assert "dua syarat" not in s8 and "Kode masuk portal" in s8


# ---- Pintu masuk bersama (Caddy). `docker` palsu: tidak pernah menyentuh docker/host ----

_STUB_DOCKER = r'''#!/usr/bin/env bash
printf '%s\n' "$*" >> "$STUB_LOG"
case "$*" in
  *" ps "*) [ -z "${STUB_CADDY_MATI:-}" ] && echo caddy-uji ;;
  *"caddy validate"*) exit "${STUB_VALID_RC:-0}" ;;
esac
exit 0
'''


def _edge_up(tmp_path, **env):
    """Jalankan `edge_up` dari salinan lib.sh dengan satu instance. Kembalikan (proses, folder caddy, catatan docker)."""
    import os
    deploy, stub, log = tmp_path / "deploy", tmp_path / "bin", tmp_path / "docker.log"
    caddy = deploy / "edge" / "caddy"
    for d in (deploy / "instances", caddy, stub):
        d.mkdir(parents=True)
    (deploy / "lib.sh").write_text((ROOT / "deploy" / "lib.sh").read_text())
    (deploy / "edge" / "edge.env").write_text("ACME_EMAIL=uji@example.com\n")
    (deploy / "instances" / "uji.env").write_text("DOMAIN=uji.example.com\nREDIRECT_FROM=lama.example.com\n")
    (caddy / "Caddyfile").write_text("aturan lama\n")
    (stub / "docker").write_text(_STUB_DOCKER)
    (stub / "docker").chmod(0o755)
    full = {"PATH": f"{stub}:{os.environ['PATH']}", "HOME": str(tmp_path), "STUB_LOG": str(log), **env}
    p = subprocess.run(["bash", "-c", f'set -euo pipefail; source "{deploy}/lib.sh"; edge_up'],
                       env=full, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    return p, caddy, log.read_text()


def test_edge_up_checks_new_rules_then_reloads_and_admits_extra_sites(tmp_path):
    p, caddy, log = _edge_up(tmp_path)
    aturan = (caddy / "Caddyfile").read_text()
    assert p.returncode == 0, p.stderr
    assert "uji.example.com {" in aturan and "lama.example.com {" in aturan
    assert aturan.rstrip().splitlines()[-1] == "import situs/*.caddy"
    assert log.index("caddy validate --config /etc/caddy/Caddyfile.baru") < log.index("caddy reload")
    assert [f.name for f in caddy.iterdir()] == ["Caddyfile"]


def test_edge_up_keeps_serving_old_rules_when_new_ones_are_invalid(tmp_path):
    p, caddy, log = _edge_up(tmp_path, STUB_VALID_RC="1")
    assert p.returncode != 0 and "aturan lama tetap dipakai" in p.stderr
    assert (caddy / "Caddyfile").read_text() == "aturan lama\n"
    assert "caddy reload" not in log and "restart" not in log
    assert [f.name for f in caddy.iterdir()] == ["Caddyfile"]


def test_edge_up_starts_caddy_when_it_is_not_running(tmp_path):
    p, caddy, log = _edge_up(tmp_path, STUB_CADDY_MATI="1")
    assert p.returncode == 0, p.stderr
    assert "uji.example.com {" in (caddy / "Caddyfile").read_text()
    assert "ps -q --status running caddy" in log  # yang sedang restart berulang tidak dihitung berjalan
    assert "up -d" in log and "caddy validate" not in log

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

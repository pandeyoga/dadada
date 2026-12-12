"""RBAC + tenant scope. Enforced from Fase 0 (fix #1 of old SIPRO).

- permission_settings.matrix is the SSOT (admin-overridable); DEFAULT_PERMISSIONS is fallback.
- require_permission(resource, action) is a FastAPI dependency.
- scope_query applies org_id + row-level scope (sales = own; pm/site = assigned project).
"""
from fastapi import Depends, HTTPException

from db import db, ORG_ID
from core_utils import new_id, now_iso
from security import get_current_user

# Roles that see everything within their org.
FULL_ACCESS_ROLES = {"super_admin", "owner"}
# Peran tingkat platform: hanya diberikan/dicabut lewat CLI server, tidak lewat API.
PLATFORM_ROLES = frozenset({"super_admin"})
PLATFORM_ROLE_MSG = "Peran Super Admin hanya bisa diatur lewat CLI server."
# Roles limited to their own assigned rows.
SALES_SCOPED_ROLES = {"sales"}
# Roles limited to their assigned projects.
PROJECT_SCOPED_ROLES = {"project_manager", "site_engineer"}

ALL_ROLES = [
    "super_admin", "owner", "sales_manager", "marketing_admin",
    "sales", "finance", "project_manager", "site_engineer",
    # Fase 29 — divisi Digital Marketing (baru) & supervisor Keuangan
    "dm_supervisor", "dm_staff", "finance_manager",
    # Legal & kepatuhan: halaman legal publik, permintaan penghapusan data (UU PDP / Meta).
    "legal_admin",
    # Estora AI: akun layanan agen (tidak bisa login lewat form; dipakai backend saja).
    "ai_agent",
]

# Fase 29: peran baru MEWARISI matriks peran yang paling dekat supaya tidak perlu
# menulis ulang seluruh matriks (dan supaya izin lama tidak berubah diam-diam).
ROLE_INHERITS = {
    "dm_supervisor": "marketing_admin",
    "dm_staff": "marketing_admin",
    "finance_manager": "finance",
}
# Aksi yang DICABUT dari peran turunan (staf digital marketing tidak boleh menghapus
# atau membagi ulang lead milik sales, dan tidak boleh menyetujui apa pun).
ROLE_DENY = {
    "dm_staff": {"delete", "assign", "approve", "sign", "manage"},
}
# Tambahan izin khusus peran baru (supervisor keuangan boleh menyetujui, supervisor
# digital marketing mengelola otomasi/template/showroom).
ROLE_GRANTS = {
    # Estora AI: agen layanan hanya MEMBACA data bisnis + membuat janji temu & catatan (activities).
    # Tidak ada delete/approve/manage — semua aksi berisiko lewat antrean persetujuan manusia.
    "ai_agent": {
        "leads": ["view_all"], "deals": ["view_all"], "projects": ["view_all"],
        "units": ["view_all"], "pricing": ["view_all"], "financing": ["view_all"],
        "complaints": ["view_all"], "appointments": ["view_all", "create"],
        "activities": ["view", "create"],
        # Alat baca pembeli terverifikasi di WA (tagihan, KPR, progres) — hanya BACA, dibatasi ke satu kontak.
        "customers": ["view_all"], "contracts": ["view_all"], "finance": ["view_all"],
        "construction": ["view_all"], "payment_scheme": ["view_all"],
    },
    # Fase 39b: verifikasi dokumen syarat. Ditulis sebagai grant eksplisit (bukan hanya di
    # DEFAULT_PERMISSIONS) karena matriks RBAC organisasi yang sudah tersimpan di DB
    # MENIMPA daftar izin per peran — tanpa ini, aksi `verify` tidak akan pernah aktif pada
    # organisasi yang matriksnya dibuat sebelum fase ini, dan tombol Verifikasi jadi 403.
    # Fase 99: override harga add-on Rp 0 saat reservasi (Fase 77E) = `pricing:approve`, satu
    # definisi untuk backend (deals_router) dan layar (ReserveDialog) — bukan daftar peran disalin.
    "sales_manager": {"documents": ["verify"], "pricing": ["approve"]},
    "marketing_admin": {"documents": ["verify"]},
    "finance": {"documents": ["verify"]},
    # Fase 31: Manajer Proyek adalah VERIFIKATOR pekerjaan unit (approve pada
    # `construction`). Ditulis sebagai grant eksplisit, bukan hanya di
    # DEFAULT_PERMISSIONS, supaya izin baru tetap berlaku pada organisasi yang
    # dokumen matriks RBAC-nya sudah tersimpan sebelum fase ini.
    "project_manager": {
        "construction": ["approve"],
    },
    "finance_manager": {
        "finance": ["approve", "manage"], "commissions": ["approve"], "marketing_fee": ["approve"],
        "pricing": ["approve"],
        "petty_cash": ["approve"], "fund_request": ["view_all", "approve"], "gl": ["manage"], "coa": ["manage"], "work_tasks": ["view_all", "create", "update"],
        "documents": ["verify"],   # Fase 39b — supervisor keuangan ikut memverifikasi berkas
        # Fase 47: supervisor keuangan adalah satu-satunya yang boleh MEMBATALKAN
        # pencocokan bank (membalik pembukuan) dan menyetujui/membayar upah harian.
        "bank": ["view_all", "create", "update", "approve"],
        "labor": ["view_all", "approve"],
        # Fase 50A: MENEROBOS daftar periksa serah terima & MEMBATALKAN BAST yang salah
        # terbit adalah keputusan manajerial (kunci diserahkan walau ada yang belum beres,
        # atau dokumen resmi ditarik kembali). Tim proyek/keuangan tetap yang menerbitkan.
        "handover": ["view_all", "create", "override", "cancel"],
        "warranty": ["view_all"],
        # Fase 56C: keputusan pembatalan & pengabaian penahanan refund adalah wewenang
        # Manajer Keuangan. Ditulis sebagai grant eksplisit (bukan hanya di
        # DEFAULT_PERMISSIONS) karena matriks RBAC yang sudah tersimpan di DB MENIMPA
        # daftar izin per peran \u2014 tanpa ini aksinya 403 pada organisasi lama.
        "cancellation": ["view_all", "create", "update", "approve", "override"],
        # Fase 57A: menyusun skema pembayaran & menetapkannya pada kontrak (jadwal kewajiban
        # pembeli) adalah wewenang manajerial — alasan sama dengan di atas: matriks RBAC di
        # DB menimpa daftar izin per peran.
        "payment_scheme": ["view_all", "create", "update", "assign"],
        # Fase 58: KERINGANAN denda (`late_fee:override`) = wewenang Manajer Keuangan, bukan
        # penagihnya. Eksplisit karena matriks RBAC di DB menimpa izin bawaan peran.
        "late_fee": ["view_all", "create", "override"],
    },
    "dm_supervisor": {
        "automation_rules": ["manage"], "wa_templates": ["manage"], "channels": ["manage"],
        "broadcasts": ["manage"], "showroom": ["view_all", "update"],
        "work_tasks": ["view_all", "create", "update"],
        # Fase 43: supervisor DM adalah pemilik anggaran iklan \u2014 hanya dia yang boleh
        # MENARIK data dari platform & MENGIRIM ULANG event konversi ke sistem luar.
        "ads": ["manage"],
    },
    "dm_staff": {
        "automation_rules": ["view_all"], "wa_templates": ["view_all", "create", "update"],
        "broadcasts": ["view_all", "create"], "inbox": ["view_all", "create"],
        "work_tasks": ["view_own", "create", "update"],
    },
    # Admin Legal & Kepatuhan: mengelola halaman legal publik + menangani permintaan
    # penghapusan data; boleh MELIHAT pembeli/dokumen/jejak audit untuk verifikasi identitas.
    "legal_admin": {
        "legal": ["manage"], "settings": ["view_all"], "customers": ["view_all"],
        "leads": ["view_all"], "documents": ["view_all"], "audit_logs": ["view_all"],
        "work_tasks": ["view_own", "create", "update"],
    },
}

from rbac_matrix import DEFAULT_PERMISSIONS  # noqa: E402  (matriks izin bawaan)

# ---------------------------------------------------------------------------------------
# Peran DINAMIS (koleksi `roles`): admin membuat peran baru dari layar Hak Akses tanpa
# menyentuh kode. Setiap peran kustom punya:
#   * `inherits` — peran bawaan yang matriksnya diwarisi (bisa kosong = mulai dari nol),
#   * `scope`    — "all" (seluruh data organisasi), "own" (hanya baris yang ditugaskan
#                  kepadanya, seperti sales), "project" (hanya proyek yang ia jadi anggota).
# Snapshot disimpan di memori dan disegarkan setiap `get_matrix()` (TTL pendek) supaya
# fungsi sinkron (`is_scoped_sales`, `scope_query`) tetap bisa dipakai di ratusan router.
import time as _time  # noqa: E402

ROLE_SCOPES = ("all", "own", "project")
_CUSTOM = {"at": 0.0, "roles": {}, "scope_overrides": {}}
_CUSTOM_TTL = 5.0
SCOPE_OVERRIDES_KEY = "role_scope_overrides"


async def load_custom_roles(force: bool = False) -> dict:
    if force or _time.monotonic() - _CUSTOM["at"] > _CUSTOM_TTL:
        rows = await db.roles.find({"is_active": {"$ne": False}}, {"_id": 0}).to_list(500)
        _CUSTOM["roles"] = {r["code"]: r for r in rows if r.get("code")}
        # Lingkup data peran BAWAAN yang ditimpa admin (mis. Sales → "all"); disimpan terpisah
        # dari koleksi `roles` supaya peran bawaan tidak pernah tampak sebagai peran kustom.
        doc = await db.permission_settings.find_one({"key": SCOPE_OVERRIDES_KEY}, {"_id": 0})
        _CUSTOM["scope_overrides"] = {k: v for k, v in ((doc or {}).get("scopes") or {}).items()
                                      if k in ALL_ROLES and v in ROLE_SCOPES}
        _CUSTOM["at"] = _time.monotonic()
    return _CUSTOM["roles"]


def scope_overrides() -> dict:
    return _CUSTOM["scope_overrides"]


def default_role_scope(role: str) -> str:
    """Lingkup bawaan dari kode (tanpa timpaan admin)."""
    if role in SALES_SCOPED_ROLES:
        return "own"
    if role in PROJECT_SCOPED_ROLES:
        return "project"
    return "all"


def custom_roles() -> dict:
    return _CUSTOM["roles"]


def all_roles() -> list:
    return ALL_ROLES + [c for c in custom_roles() if c not in ALL_ROLES]


def is_known_role(role) -> bool:
    return role in ALL_ROLES or role in custom_roles()


def inherits_of(role: str):
    if role in ROLE_INHERITS:
        return ROLE_INHERITS[role]
    return (custom_roles().get(role) or {}).get("inherits") or None


def role_scope(role: str) -> str:
    """Lingkup baris satu peran: all / own / project (peran kustom ikut pengaturannya)."""
    if role in FULL_ACCESS_ROLES:
        return "all"
    if role in ALL_ROLES:
        return scope_overrides().get(role) or default_role_scope(role)
    c = custom_roles().get(role)
    if c:
        return c.get("scope") if c.get("scope") in ROLE_SCOPES else role_scope(c.get("inherits") or "")
    return "all"


def nav_role(role: str):
    """Peran bawaan yang dipakai peta menu: peran kustom memakai peran induknya."""
    if role in ALL_ROLES:
        return role
    return inherits_of(role)


def has_role(user: dict, *roles) -> bool:
    """Pengecekan nama peran yang SADAR peran kustom: cocok bila peran pengguna ATAU peran
    induknya (`inherits`) ada di daftar. Pengganti `user.get("role") in (...)` di router."""
    role = (user or {}).get("role")
    if role in roles:
        return True
    base = inherits_of(role) if role not in ALL_ROLES else None
    return bool(base) and base in roles


def role_label(role: str) -> str:
    c = custom_roles().get(role)
    if c:
        return c.get("label") or role
    from reference import label_of
    return label_of("user_role", role)



def _permitted(perms, action) -> bool:
    if "all" in perms or "manage" in perms:
        return True
    if action in perms:
        return True
    if action == "view" and any(a in perms for a in ("view", "view_all", "view_own")):
        return True
    # view_all mencakup view_own (peran yang boleh melihat semua otomatis boleh melihat miliknya)
    if action == "view_own" and any(a in perms for a in ("view", "view_all")):
        return True
    return False


# Izin BARU dari kode yang harus ikut masuk ke baris matriks yang SUDAH tersimpan di DB.
# Baris tersimpan menang total atas bawaan (agar admin bisa mencabut izin), sehingga tanpa
# migrasi ini peran yang barisnya pernah disimpan tidak akan pernah mendapat aksi baru.
# Idempoten: kunci migrasi dicatat di dokumen matriks (`migrations`).
MATRIX_MIGRATIONS = {
    # Estora AI: resource baru sudah ikut dari DEFAULT_PERMISSIONS (get_matrix menggabungkan);
    # migrasi ini menambah aksi `use` pada baris tersimpan bila peran sudah punya barisnya.
    "2026-11-ai-use": [("ai_copilot", "sales_manager", "use"), ("ai_copilot", "marketing_admin", "use"),
                       ("ai_copilot", "sales", "use"), ("ai_copilot", "finance", "use"),
                       ("ai_inbox", "sales_manager", "use"), ("ai_inbox", "marketing_admin", "use"),
                       ("ai_inbox", "sales", "use")],
    # Estora AI 2b-2e: PM menerima briefing (butuh Copilot); usulan foto disetujui dengan izin konstruksi.
    "2026-11-ai-pm-use": [("ai_copilot", "project_manager", "use")],
    "2026-09-delete-master": [("projects", "project_manager", "delete"),
                              ("units", "project_manager", "delete"),
                              ("units", "project_manager", "create"),
                              ("customers", "sales_manager", "delete")],
}


async def ensure_matrix_migrations() -> list:
    doc = await db.permission_settings.find_one({"key": "rbac_matrix"}, {"_id": 0})
    if not doc:
        return []
    done = set(doc.get("migrations") or [])
    matrix = doc.get("matrix") or {}
    applied = []
    for key, grants in MATRIX_MIGRATIONS.items():
        if key in done:
            continue
        for res, role, action in grants:
            row = (matrix.get(res) or {}).get(role)
            if row is not None and action not in row:
                matrix.setdefault(res, {})[role] = sorted({*row, action})
        applied.append(key)
    if applied:
        await db.permission_settings.update_one(
            {"key": "rbac_matrix"},
            {"$set": {"matrix": matrix, "migrations": sorted(done | set(applied))}})
    return applied



async def get_matrix() -> dict:
    """Matriks efektif = DEFAULT_PERMISSIONS + override tersimpan di DB.

    Digabung (bukan diganti) supaya resource/peran BARU dari kode langsung berlaku
    walau dokumen matriks di DB dibuat sebelum fase ini (dulu: matriks DB menang total,
    sehingga resource baru tak pernah aktif sampai admin menyimpan ulang).
    """
    merged = {res: dict(roles) for res, roles in DEFAULT_PERMISSIONS.items()}
    await load_custom_roles()
    doc = await db.permission_settings.find_one({"key": "rbac_matrix"}, {"_id": 0})
    for res, roles in ((doc or {}).get("matrix") or {}).items():
        merged.setdefault(res, {}).update(roles or {})
    return merged


def _role_perms(matrix: dict, resource: str, role: str) -> list:
    """Izin efektif satu peran: matriks langsung → warisan peran → tambahan khusus."""
    return _role_perms_detail(matrix, resource, role)["perms"]


# Aksi yang dikenal mesin RBAC. Dipakai layar Hak Akses untuk menawarkan pilihan yang
# BENAR-BENAR berarti (bukan kotak centang karangan) dan untuk menolak aksi asing.
KNOWN_ACTIONS = ["view", "view_all", "view_own", "create", "update", "delete", "assign",
                 "approve", "verify", "sign", "override", "cancel", "manage", "use", "all"]


def _role_perms_detail(matrix: dict, resource: str, role: str) -> dict:
    """Izin efektif + ASAL-USULNYA, supaya layar Hak Akses bisa jujur.

    Asal-usul (`sources`) penting karena tiga lapis aturan bertumpuk:
      * `matrix`    — matriks tersimpan/bawaan (bisa diubah admin),
      * `inherited` — peran baru mewarisi peran terdekat (`ROLE_INHERITS`),
      * `granted`   — tambahan yang dipasang di kode (`ROLE_GRANTS`).

    Tanpa ini layar Hak Akses menampilkan sel KOSONG untuk peran turunan (dm_staff,
    dm_supervisor, finance_manager) padahal API-nya menjawab 200 — layar keamanan yang
    berbohong, tepatnya jenis kebohongan yang paling berbahaya.

    **Daftar KOSONG yang tertulis eksplisit = PENCABUTAN.** Sebelum ini `[]` dianggap
    "belum diatur" sehingga warisan peran dan grant kode menghidupkannya kembali: admin
    mencabut izin di layar, sistem menjawab "tersimpan", dan aksesnya tetap ada. Sekarang
    kunci yang ADA tetapi kosong berarti tidak boleh — warisan & grant tidak dipakai.
    """
    res_map = matrix.get(resource) or {}
    sources, inherited_from = [], None
    if role in res_map:
        perms = list(res_map[role] or [])
        if not perms:
            return {"perms": [], "sources": ["revoked"], "inherited_from": None,
                    "revoked": True}
        sources.append("matrix")
    elif inherits_of(role):
        inherited_from = inherits_of(role)
        perms = list(res_map.get(inherited_from) or [])
        if perms:
            sources.append("inherited")
        else:
            inherited_from = None
    else:
        perms = []
    grants = list((ROLE_GRANTS.get(role) or {}).get(resource) or [])
    if grants:
        perms += grants
        sources.append("granted")
    deny = ROLE_DENY.get(role)
    dicabut_kode = []
    if deny:
        dicabut_kode = sorted({p for p in perms if p in deny})
        perms = [p for p in perms if p not in deny]
    return {"perms": sorted(set(perms)), "sources": sources,
            "inherited_from": inherited_from, "revoked": False,
            "denied_by_code": dicabut_kode}


def effective_matrix(matrix: dict) -> dict:
    """Matriks EFEKTIF untuk semua peran × resource (dengan asal-usulnya).

    Inilah yang harus dilihat admin: hasil akhir yang ditegakkan `require_permission`,
    bukan hanya baris yang kebetulan tertulis di dokumen matriks.
    """
    out = {}
    for resource in matrix:
        out[resource] = {}
        for role in all_roles():
            if role in FULL_ACCESS_ROLES:
                out[resource][role] = {"perms": ["all"], "sources": ["full_access"],
                                       "inherited_from": None, "revoked": False,
                                       "denied_by_code": []}
                continue
            out[resource][role] = _role_perms_detail(matrix, resource, role)
    return out


def validate_matrix(candidate: dict) -> list:
    """Periksa matriks kiriman admin. Mengembalikan daftar galat berbahasa manusia.

    Menolak lebih baik daripada menyimpan diam-diam sesuatu yang tidak akan pernah
    berlaku: resource/peran/aksi yang tidak dikenal mesin RBAC hanya akan jadi baris mati
    di database dan membuat layar Hak Akses menjanjikan hal yang tidak ditegakkan.
    """
    errors = []
    if not isinstance(candidate, dict) or not candidate:
        return ["Matriks izin kosong atau bukan objek."]
    for resource, roles in candidate.items():
        if resource not in DEFAULT_PERMISSIONS:
            errors.append(f"Resource '{resource}' tidak dikenal mesin RBAC.")
            continue
        if not isinstance(roles, dict):
            errors.append(f"Isi resource '{resource}' harus objek peran → daftar aksi.")
            continue
        for role, perms in roles.items():
            if not is_known_role(role):
                errors.append(f"Peran '{role}' (resource '{resource}') tidak dikenal.")
                continue
            if role in FULL_ACCESS_ROLES:
                # Baris bawaan yang dikirim balik apa adanya (mis. organizations.owner) bukan
                # pembatasan — GET dan PUT harus saling menerima.
                if perms == (DEFAULT_PERMISSIONS.get(resource) or {}).get(role):
                    continue
                errors.append(
                    f"Peran '{role}' selalu berakses penuh dan tidak bisa dibatasi dari "
                    "layar ini — mencabutnya akan mengunci semua orang keluar.")
                continue
            if perms is None:
                continue
            if not isinstance(perms, list):
                errors.append(f"Aksi untuk '{role}' pada '{resource}' harus berupa daftar.")
                continue
            asing = [p for p in perms if p not in KNOWN_ACTIONS]
            if asing:
                errors.append(f"Aksi tidak dikenal pada '{resource}' → '{role}': "
                              + ", ".join(map(str, asing)))
    return errors



async def can(role: str, resource: str, action: str) -> bool:
    if role in FULL_ACCESS_ROLES:
        return True
    matrix = await get_matrix()
    return _permitted(_role_perms(matrix, resource, role), action)


async def effective_permissions(role: str) -> dict:
    """Izin efektif satu peran untuk SELURUH resource — dipakai `GET /auth/me`.

    Tujuannya agar frontend bisa menyembunyikan aksi yang pasti ditolak backend tanpa
    menyalin aturan RBAC (dulu satu-satunya cara adalah menebak dari nama peran, yang
    membuat aturan punya dua versi). Peran FULL_ACCESS ditandai `"*": ["*"]`.
    """
    if role in FULL_ACCESS_ROLES:
        return {"*": ["*"]}
    matrix = await get_matrix()
    out = {}
    for resource in matrix:
        perms = _role_perms(matrix, resource, role)
        if perms:
            out[resource] = sorted(set(perms))
    return out


def require_permission(resource: str, action: str):
    async def dep(user: dict = Depends(get_current_user)):
        if not await can(user.get("role"), resource, action):
            raise HTTPException(
                status_code=403,
                detail=f"Akses ditolak: tidak memiliki izin '{action}' pada '{resource}'",
            )
        return user
    return dep


def require_super_admin():
    """Cross-tenant operations (org management/onboarding/switch) are super_admin-only.
    Note: owner is FULL_ACCESS *within its own tenant* but must NOT manage other tenants."""
    async def dep(user: dict = Depends(get_current_user)):
        if user.get("role") != "super_admin":
            raise HTTPException(status_code=403, detail="Akses ditolak: khusus super admin.")
        return user
    return dep


def assert_can_assign_role(actor: dict, new_role: str, target: dict = None) -> None:
    """Tolak eskalasi peran lewat API (D5). Dipanggil sebelum menulis peran ke pengguna."""
    t_role = (target or {}).get("role")
    if target is not None and t_role == new_role:
        return
    if new_role in PLATFORM_ROLES or t_role in PLATFORM_ROLES:
        raise HTTPException(status_code=403, detail=PLATFORM_ROLE_MSG)
    if target is not None and target.get("id") == actor.get("id"):
        raise HTTPException(status_code=403, detail="Tidak bisa mengubah peran akun sendiri.")
    if (new_role in FULL_ACCESS_ROLES or t_role in FULL_ACCESS_ROLES) \
            and actor.get("role") not in FULL_ACCESS_ROLES:
        raise HTTPException(status_code=403,
                            detail="Hanya Owner yang bisa memberi atau mengubah peran Owner.")


def assert_can_edit_user(actor: dict, target: dict, fields: set) -> None:
    """Batasi siapa yang boleh menyunting akun tertentu (D5/D6)."""
    a_platform = actor.get("role") in PLATFORM_ROLES
    if target.get("role") in PLATFORM_ROLES:
        if not a_platform:
            raise HTTPException(status_code=404, detail="Pengguna tidak ditemukan")
        if target.get("id") != actor.get("id") and fields & {"password", "is_active"}:
            raise HTTPException(status_code=403, detail=PLATFORM_ROLE_MSG)
    if fields & {"password", "is_active"} and target.get("role") in FULL_ACCESS_ROLES \
            and actor.get("role") not in FULL_ACCESS_ROLES:
        raise HTTPException(status_code=403,
                            detail="Hanya Owner yang bisa mengatur sandi atau status aktif akun Owner.")


async def require_global_rbac_writer(user: dict) -> None:
    """Matriks izin & peran bersifat global (D7): saat multi-org hanya peran platform yang boleh.
    Org yang disuspend tidak dihitung: penggunanya tidak bisa masuk maupun memperpanjang sesi."""
    if user.get("role") in PLATFORM_ROLES:
        return
    active = {"status": {"$ne": "suspended"}}
    if await db.orgs.count_documents(active) == 1:
        only = await db.orgs.find_one(active, {"_id": 0, "id": 1})
        if only and only.get("id") == user.get("org_id"):
            return
    raise HTTPException(status_code=403, detail=(
        "Matriks izin dan peran berlaku untuk semua organisasi di server ini; saat ada lebih dari "
        "satu organisasi hanya Super Admin yang boleh mengubahnya."))


def is_scoped_sales(user: dict) -> bool:
    return role_scope(user.get("role")) == "own"


def is_project_scoped(user: dict) -> bool:
    return role_scope(user.get("role")) == "project"


def project_query(user: dict, query: dict = None) -> dict:
    """org_id + project membership scope (pm/site_engineer -> assigned projects)."""
    q = dict(query or {})
    q["org_id"] = user.get("org_id", ORG_ID)
    if is_project_scoped(user):
        q["members"] = user.get("email")
    return q


async def assert_project_access(project_id: str, user: dict):
    """Raise 404/403 if project missing or not accessible to a project-scoped user."""
    proj = await db.projects.find_one({"id": project_id, "org_id": user.get("org_id", ORG_ID)}, {"_id": 0})
    if not proj:
        raise HTTPException(status_code=404, detail="Proyek tidak ditemukan")
    if is_project_scoped(user) and user.get("email") not in (proj.get("members") or []):
        raise HTTPException(status_code=403, detail="Akses ditolak: bukan anggota proyek ini")
    return proj


def scope_query(user: dict, query: dict = None, own_field: str = "assigned_to") -> dict:
    """Add org_id + row-level scope to a Mongo query."""
    q = dict(query or {})
    q["org_id"] = user.get("org_id", ORG_ID)
    if is_scoped_sales(user):
        q[own_field] = user.get("email")
    return q


async def audit_log(user: dict, action: str, resource: str, entity_id: str = None, meta: dict = None):
    await db.audit_logs.insert_one({
        "id": new_id(), "org_id": user.get("org_id", ORG_ID),
        "actor": user.get("email"), "actor_role": user.get("role"),
        "action": action, "resource": resource, "entity_id": entity_id,
        "meta": meta or {}, "created_at": now_iso(),
    })

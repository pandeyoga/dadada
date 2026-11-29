import { useCallback, useEffect, useMemo, useState } from "react";
import { ShieldCheck, Info, Save, RotateCcw, Search, Lock } from "lucide-react";
import { toast } from "sonner";
import { LoadingCards, ErrorState } from "@/components/patterns/StateViews";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { roleLabel as baseRoleLabel } from "@/utils/formatters";
import RolesManager from "@/components/admin/RolesManager";
import RolePermissionEditor from "@/components/admin/RolePermissionEditor";
import ActionLegend from "@/components/admin/permissions/ActionLegend";
import PendingChanges from "@/components/admin/permissions/PendingChanges";
import PermissionsMatrix from "@/components/admin/permissions/PermissionsMatrix";
import { ACTION_LABEL, sortActions, sameSet } from "@/components/admin/permissionsMeta";
import { useAuth } from "@/context/AuthContext";
import api from "@/services/apiClient";
import { ADMIN } from "@/constants/testIds";

/**
 * Layar Hak Akses (RBAC).
 *
 * Dua cacat nyata yang ditutup berkas ini:
 *
 * 1. **Layar keamanan yang berbohong.** Versi lama membaca `matrix[resource][role]`
 *    langsung, sehingga peran turunan (Supervisor/Staf Digital Marketing, Supervisor
 *    Keuangan) tampil "—" alias tanpa izin — padahal API-nya menjawab 200 karena izinnya
 *    datang dari warisan peran (`ROLE_INHERITS`) atau tambahan di kode (`ROLE_GRANTS`).
 *    Admin yang membaca layar itu akan menyimpulkan hal yang salah tentang siapa boleh
 *    melihat apa. Sekarang yang ditampilkan adalah izin EFEKTIF beserta ASAL-USULNYA.
 *
 * 2. **Janji fase yang tidak pernah datang.** Layar lama menulis "Penyuntingan matriks
 *    tersedia di fase berikut" padahal `PUT /api/admin/permissions` SUDAH ADA dan bekerja.
 *    Kemampuan backend tanpa pintu di layar sama saja dengan tidak ada.
 */

export default function AdminPermissions() {
  const { can } = useAuth();
  const editable = can("permissions", "manage");

  const [server, setServer] = useState(null);      // jawaban backend apa adanya
  const [draft, setDraft] = useState(null);        // matriks yang sedang disunting
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [q, setQ] = useState("");
  const [openCell, setOpenCell] = useState(null);  // "resource::role" yang sedang dibuka
  const [mode, setMode] = useState("role");        // "role" (ramah) | "matrix" (tabel penuh)
  const [selectedRole, setSelectedRole] = useState("");
  const [rabDraft, setRabDraft] = useState({});     // {role: [sections]} yang MEMBATASI

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await api.get("/admin/permissions");
      setServer(res.data.data);
      setDraft(JSON.parse(JSON.stringify(res.data.data.matrix || {})));
      setRabDraft(JSON.parse(JSON.stringify(res.data.data.rab_sections?.map || {})));
      setOpenCell(null);
    } catch (e) {
      setError(e?.response?.data?.detail || "Gagal memuat hak akses.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const roles = useMemo(
    () => (server?.roles || []).filter((r) => !(server?.full_access_roles || []).includes(r)),
    [server],
  );
  useEffect(() => {
    if (roles.length && !roles.includes(selectedRole)) setSelectedRole(roles[0]);
  }, [roles, selectedRole]);

  // ---- Akses BAGIAN RAB (granular). Peran tanpa entri = semua bagian (bawaan). ----
  const rabMeta = useMemo(() => server?.rab_sections?.meta || [], [server]);
  const allSections = useMemo(() => rabMeta.map((m) => m.code), [rabMeta]);
  const rabServerMap = useMemo(() => server?.rab_sections?.map || {}, [server]);
  const rabAllowed = useCallback((role) => (
    Object.prototype.hasOwnProperty.call(rabDraft, role) ? (rabDraft[role] || []) : allSections
  ), [rabDraft, allSections]);
  const onRabToggle = useCallback((role, code, on) => {
    setRabDraft((prev) => {
      const cur = Object.prototype.hasOwnProperty.call(prev, role) ? (prev[role] || []) : allSections;
      const next = on ? sortActions([...cur, code]) : cur.filter((c) => c !== code);
      return { ...prev, [role]: next };
    });
  }, [allSections]);
  const rabChanges = useMemo(() => {
    const out = [];
    const roleset = new Set([...Object.keys(rabServerMap), ...Object.keys(rabDraft)]);
    roleset.forEach((role) => {
      const a = Object.prototype.hasOwnProperty.call(rabServerMap, role) ? rabServerMap[role] : allSections;
      const b = Object.prototype.hasOwnProperty.call(rabDraft, role) ? rabDraft[role] : allSections;
      if (!sameSet(a, b)) out.push(role);
    });
    return out;
  }, [rabServerMap, rabDraft, allSections]);
  const roleLabel = useCallback((r) => server?.role_meta?.[r]?.label || baseRoleLabel(r), [server]);
  const resources = useMemo(() => {
    const all = server?.resources || [];
    const meta = server?.resource_meta || {};
    const needle = q.trim().toLowerCase();
    return needle
      ? all.filter((r) => r.toLowerCase().includes(needle)
        || (meta[r]?.label || "").toLowerCase().includes(needle)
        || (meta[r]?.group || "").toLowerCase().includes(needle))
      : all;
  }, [server, q]);

  /** Baris dikelompokkan per modul (CRM, Keuangan, Akuntansi…) mengikuti urutan backend. */
  const grouped = useMemo(() => {
    const meta = server?.resource_meta || {};
    const order = server?.group_order || [];
    const map = new Map();
    resources.forEach((r) => {
      const g = meta[r]?.group || "Lainnya";
      if (!map.has(g)) map.set(g, []);
      map.get(g).push(r);
    });
    return [...map.entries()].sort((a, b) => {
      const ia = order.indexOf(a[0]); const ib = order.indexOf(b[0]);
      return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
    });
  }, [resources, server]);
  const labelOf = (r) => server?.resource_meta?.[r]?.label || r;
  const actionLabel = (a) => server?.action_meta?.[a]?.label || ACTION_LABEL[a] || a;
  const actionHelp = (a) => server?.action_meta?.[a]?.help || "";
  const actionWeight = (a) => server?.action_meta?.[a]?.weight || 2;
  const listActions = (arr) => arr.map(actionLabel).join(", ");

  /** Izin efektif hasil SUNTINGAN (bukan hanya jawaban server) — meniru `rbac._role_perms`
   *  supaya pratinjau di layar sama dengan yang akan ditegakkan backend setelah disimpan. */
  const effective = useCallback((resource, role) => {
    if (!server) return { perms: [], sources: [] };
    const res = draft?.[resource] || {};
    const grants = (server.code_grants?.[role] || {})[resource] || [];
    const denied = server.denied_actions?.[role] || [];
    const inheritFrom = server.inherits?.[role];
    let perms = [];
    const sources = [];
    if (Object.prototype.hasOwnProperty.call(res, role)) {
      perms = res[role] || [];
      if (!perms.length) {
        return { perms: [], sources: ["revoked"], inheritedFrom: null, deniedByCode: [] };
      }
      sources.push("matrix");
    } else if (inheritFrom && (res[inheritFrom] || []).length) {
      perms = res[inheritFrom] || [];
      sources.push("inherited");
    }
    let out = [...perms];
    if (grants.length) { out = out.concat(grants); sources.push("granted"); }
    const blocked = sortActions(out.filter((p) => denied.includes(p)));
    out = out.filter((p) => !denied.includes(p));
    return {
      perms: sortActions(out),
      sources,
      inheritedFrom: sources.includes("inherited") ? inheritFrom : null,
      deniedByCode: blocked,
    };
  }, [draft, server]);

  const written = (resource, role) => {
    const res = draft?.[resource] || {};
    return Object.prototype.hasOwnProperty.call(res, role) ? (res[role] || []) : null;
  };

  const toggle = (resource, role, action) => {
    setDraft((prev) => {
      const next = { ...prev, [resource]: { ...(prev[resource] || {}) } };
      const base = written(resource, role);
      const eff = effective(resource, role);
      // Saat baris belum pernah ditulis, titik awal penyuntingan adalah izin EFEKTIF —
      // kalau dimulai dari kosong, mencentang satu aksi malah MENCABUT sisanya tanpa
      // admin menyadarinya (warisan peran ikut hilang).
      const current = base === null ? eff.perms : base;
      const has = current.includes(action);
      next[resource][role] = has
        ? current.filter((a) => a !== action)
        : sortActions([...current, action]);
      return next;
    });
  };

  const resetCell = (resource, role) => {
    setDraft((prev) => {
      const next = { ...prev, [resource]: { ...(prev[resource] || {}) } };
      const original = (server?.matrix?.[resource] || {});
      if (Object.prototype.hasOwnProperty.call(original, role)) {
        next[resource][role] = [...(original[role] || [])];
      } else {
        delete next[resource][role];
      }
      return next;
    });
  };

  /** Kembalikan sel ke NILAI BAWAAN KODE (bukan ke nilai tersimpan). Tanpa ini pencabutan
   *  yang SUDAH disimpan tidak bisa dibatalkan dari layar: `resetCell` hanya menyalin
   *  `server.matrix` yang kini justru berisi pencabutan itu, sehingga tombol Simpan tidak
   *  pernah aktif dan admin terpaksa mencentang ulang satu-satu. */
  const restoreDefault = (resource, role) => {
    setDraft((prev) => {
      const next = { ...prev, [resource]: { ...(prev[resource] || {}) } };
      const def = server?.defaults?.[resource] || {};
      if (Object.prototype.hasOwnProperty.call(def, role)) {
        next[resource][role] = [...(def[role] || [])];
      } else {
        // Bawaan tidak menulis baris untuk peran ini — hapus kuncinya supaya warisan
        // peran / tambahan kode hidup kembali.
        delete next[resource][role];
      }
      return next;
    });
  };

  const changes = useMemo(() => {
    if (!server || !draft) return [];
    const out = [];
    const seen = new Set([...Object.keys(server.matrix || {}), ...Object.keys(draft || {})]);
    seen.forEach((res) => {
      const a = server.matrix?.[res] || {};
      const b = draft?.[res] || {};
      new Set([...Object.keys(a), ...Object.keys(b)]).forEach((role) => {
        if ((server.full_access_roles || []).includes(role)) return;
        const av = Object.prototype.hasOwnProperty.call(a, role) ? (a[role] || []) : null;
        const bv = Object.prototype.hasOwnProperty.call(b, role) ? (b[role] || []) : null;
        if (av === null && bv === null) return;
        if (av !== null && bv !== null && sameSet(av, bv)) return;
        if (av === null || bv === null || !sameSet(av, bv)) {
          out.push({ resource: res, role, from: av, to: bv });
        }
      });
    });
    return out;
  }, [server, draft]);

  const save = async () => {
    if (!changes.length && !rabChanges.length) { toast.info("Tidak ada perubahan untuk disimpan."); return; }
    setSaving(true);
    try {
      let n = 0;
      if (changes.length) {
        const res = await api.put("/admin/permissions", { matrix: draft });
        n = (res.data.data.changes || []).length;
        setServer((prev) => ({ ...prev, matrix: res.data.data.matrix,
          effective: res.data.data.effective }));
        setDraft(JSON.parse(JSON.stringify(res.data.data.matrix || {})));
      }
      if (rabChanges.length) {
        const rr = await api.put("/admin/rab-sections", { sections: rabDraft });
        const savedMap = rr.data.data.map || {};
        setServer((prev) => ({ ...prev,
          rab_sections: { ...(prev.rab_sections || {}), map: savedMap } }));
        setRabDraft(JSON.parse(JSON.stringify(savedMap)));
      }
      const parts = [];
      if (n) parts.push(`${n} izin modul`);
      if (rabChanges.length) parts.push(`${rabChanges.length} akses bagian RAB`);
      toast.success(parts.length
        ? `Tersimpan: ${parts.join(" & ")} — langsung berlaku.`
        : "Perubahan tersimpan.");
      setOpenCell(null);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Gagal menyimpan hak akses.");
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <LoadingCards count={6} />;
  if (error) return <ErrorState message={error} onRetry={load} />;

  return (
    <div data-testid={ADMIN.permsPage} className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-5 w-5 text-primary" />
          <h1 className="page-title">Hak Akses (RBAC)</h1>
        </div>
        <div className="flex items-center gap-2">
          <div className="mr-1 inline-flex overflow-hidden rounded-lg border">
            <button type="button" data-testid={ADMIN.permsModeRole}
              onClick={() => setMode("role")}
              className={`px-3 py-1.5 text-xs font-medium transition ${mode === "role"
                ? "bg-primary text-primary-foreground" : "bg-card hover:bg-secondary"}`}>
              Per Peran
            </button>
            <button type="button" data-testid={ADMIN.permsModeMatrix}
              onClick={() => setMode("matrix")}
              className={`px-3 py-1.5 text-xs font-medium transition ${mode === "matrix"
                ? "bg-primary text-primary-foreground" : "bg-card hover:bg-secondary"}`}>
              Matriks
            </button>
          </div>
          {mode === "matrix" ? (
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
              <Input data-testid={ADMIN.permsSearch} value={q} onChange={(e) => setQ(e.target.value)}
                placeholder="Cari resource (mis. Bagan Akun, coa)…" className="search-field h-9 w-64 pl-9" />
            </div>
          ) : null}
          {editable ? (
            <>
              <Button data-testid={ADMIN.permsReset} variant="outline" size="sm"
                disabled={(!changes.length && !rabChanges.length) || saving}
                onClick={() => { setDraft(JSON.parse(JSON.stringify(server.matrix || {})));
                  setRabDraft(JSON.parse(JSON.stringify(server.rab_sections?.map || {})));
                  setOpenCell(null); }}>
                <RotateCcw className="mr-1.5 h-4 w-4" /> Kembalikan
              </Button>
              <Button data-testid={ADMIN.permsSave} size="sm"
                disabled={(!changes.length && !rabChanges.length) || saving}
                onClick={save}>
                <Save className="mr-1.5 h-4 w-4" />
                {saving ? "Menyimpan…" : `Simpan${changes.length + rabChanges.length ? ` (${changes.length + rabChanges.length})` : ""}`}
              </Button>
            </>
          ) : null}
        </div>
      </div>

      <div className="flex items-start gap-2 rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-sm text-sky-900">
        <Info className="mt-0.5 h-4 w-4 shrink-0" />
        <div className="space-y-1">
          <p>
            Yang ditampilkan adalah izin <b>efektif</b> — hasil akhir yang ditegakkan backend
            lewat <span className="font-mono text-xs">require_permission</span>, termasuk{" "}
            <b>warisan peran</b> dan <b>tambahan dari kode</b>, bukan hanya baris yang tertulis
            di matriks.
          </p>
          <p>{server?.notes?.revoke}</p>
          <p className="text-sky-800/80">{server?.notes?.full_access}</p>
          {!editable ? (
            <p data-testid={ADMIN.permsReadonly} className="font-medium">
              Peran Anda hanya boleh MELIHAT matriks ini; penyuntingan butuh izin
              “kelola hak akses”.
            </p>
          ) : null}
        </div>
      </div>

      <RolesManager editable={editable} onChanged={load} />

      {server?.action_meta ? (
        <ActionLegend actionMeta={server.action_meta} />
      ) : null}

      {(server?.full_access_roles || []).length ? (
        <div data-testid={ADMIN.permsFullAccess}
          className="flex items-start gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-900">
          <Lock className="mt-0.5 h-4 w-4 shrink-0" />
          <p>
            <b>{(server.full_access_roles || []).map(roleLabel).join(" & ")}</b> selalu
            berakses penuh dan sengaja tidak ditampilkan sebagai kolom — membatasi mereka dari
            layar ini bisa mengunci semua orang keluar.
          </p>
        </div>
      ) : null}

      {changes.length ? (
        <PendingChanges changes={changes} labelOf={labelOf} roleLabel={roleLabel} listActions={listActions} />
      ) : null}

      {mode === "role" ? (
        <RolePermissionEditor
          editable={editable} server={server} roles={roles}
          role={selectedRole} onRole={setSelectedRole}
          roleLabel={roleLabel} labelOf={labelOf}
          actionLabel={actionLabel} actionHelp={actionHelp} actionWeight={actionWeight}
          effective={effective} written={written} toggle={toggle} restoreDefault={restoreDefault}
          rabMeta={rabMeta} rabAllowed={rabAllowed(selectedRole)} onRabToggle={onRabToggle} />
      ) : !resources.length ? (
        <div data-testid={ADMIN.permsEmpty}
          className="rounded-xl border bg-card p-6 text-center text-sm text-muted-foreground shadow-[var(--shadow-card)]">
          Tidak ada resource yang cocok dengan “{q}”. Kosongkan pencarian untuk melihat
          seluruh {server?.resources?.length || 0} resource.
        </div>
      ) : (
        <PermissionsMatrix
          server={server} roles={roles} grouped={grouped} editable={editable}
          openCell={openCell} setOpenCell={setOpenCell}
          roleLabel={roleLabel} labelOf={labelOf} actionLabel={actionLabel}
          actionHelp={actionHelp} actionWeight={actionWeight} listActions={listActions}
          effective={effective} written={written} toggle={toggle}
          resetCell={resetCell} restoreDefault={restoreDefault} />
      )}
    </div>
  );
}

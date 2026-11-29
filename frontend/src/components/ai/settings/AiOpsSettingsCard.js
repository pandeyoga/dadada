import React, { useEffect, useState } from "react";
import { saveSettings, friendlyError } from "../aiApi";

const ROLES = [["owner", "Pemilik"], ["sales_manager", "Manajer Penjualan"], ["finance_manager", "Manajer Keuangan"], ["project_manager", "Manajer Proyek"]];
const TOGGLES = [
  ["briefing_enabled", "Briefing pagi"], ["weekly_report_enabled", "Laporan mingguan"], ["budget_guard_enabled", "Penjaga anggaran"],
  ["kpr_precheck_enabled", "Cek berkas pra-KPR"], ["photo_progress_enabled", "Analisis foto progres"],
];
const NUMS = [
  ["budget_near_pct", "Ambang RAB hampir habis (0-1)", 0.01], ["budget_progress_lag_pct", "Batas progres tertinggal (0-1)", 0.01],
  ["budget_spike_factor", "Faktor lonjakan (kali rata-rata)", 0.1], ["photo_progress_daily_limit", "Batas analisis foto per hari", 1],
  ["photo_progress_gap_points", "Selisih progres minimal (poin)", 1],
];
const DEFAULTS = {
  briefing_enabled: false, briefing_roles: ["owner", "sales_manager", "finance_manager", "project_manager"], weekly_report_enabled: false,
  budget_guard_enabled: false, budget_near_pct: 0.9, budget_progress_lag_pct: 0.8, budget_spike_factor: 3.0,
  kpr_precheck_enabled: false,
  kpr_required_docs: { karyawan: ["ktp", "kk", "npwp", "slip_gaji", "rekening_koran", "sk_kerja"], wiraswasta: ["ktp", "kk", "npwp", "siup_nib", "rekening_koran"] },
  photo_progress_enabled: false, photo_progress_daily_limit: 30, photo_progress_gap_points: 15,
};
const pick = (s) => Object.fromEntries(Object.keys(DEFAULTS).map((k) => [k, s?.[k] ?? DEFAULTS[k]]));
const csv = (a) => (a || []).join(", ");
const unCsv = (t) => String(t).split(",").map((x) => x.trim()).filter(Boolean);

export default function AiOpsSettingsCard({ settings, onChanged }) {
  const [v, setV] = useState(() => pick(settings));
  const [docs, setDocs] = useState({ karyawan: "", wiraswasta: "" });
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  useEffect(() => {
    const p = pick(settings);
    setV(p);
    setDocs({ karyawan: csv(p.kpr_required_docs.karyawan), wiraswasta: csv(p.kpr_required_docs.wiraswasta) });
  }, [settings]);

  const set = (k, x) => setV((s) => ({ ...s, [k]: x }));
  const toggleRole = (r) => set("briefing_roles", v.briefing_roles.includes(r) ? v.briefing_roles.filter((x) => x !== r) : [...v.briefing_roles, r]);

  const save = async () => {
    setBusy(true); setMsg(null);
    try {
      const body = { ...v, kpr_required_docs: { karyawan: unCsv(docs.karyawan), wiraswasta: unCsv(docs.wiraswasta) } };
      NUMS.forEach(([k]) => { body[k] = Number(body[k]); });
      await saveSettings(body);
      setMsg({ ok: true, text: "Pengaturan operasi AI disimpan." }); onChanged?.();
    } catch (e) { setMsg({ ok: false, text: friendlyError(e, "Pengaturan gagal disimpan.") }); }
    finally { setBusy(false); }
  };

  const mock = settings && settings.effective_mode && settings.effective_mode !== "live";
  return (
    <section id="operasi" aria-labelledby="h-operasi" data-testid="ai-ops-settings" className="rounded-2xl border border-[#D5E0DC] bg-white p-5">
      <h2 id="h-operasi" className="m-0 font-['Space_Grotesk',Inter,sans-serif] text-xl">Operasi AI</h2>
      {mock ? <p role="status" className="mt-2 rounded-lg bg-[#FFF4E5] px-3 py-2 text-[13px] text-[#7A3E00]"><b>Mode simulasi.</b> Hasil fitur ini berasal dari data contoh.</p> : null}
      <div className="mt-3 grid gap-2 sm:grid-cols-2">
        {TOGGLES.map(([k, l]) => (
          <label key={k} className="flex min-h-[44px] items-center gap-2 text-sm">
            <input type="checkbox" checked={!!v[k]} onChange={(e) => set(k, e.target.checked)} aria-label={l} /> {l}
          </label>
        ))}
      </div>
      <fieldset className="mt-3"><legend className="text-[13px] font-semibold">Peran penerima briefing</legend>
        <div className="flex flex-wrap gap-3">
          {ROLES.map(([r, l]) => (
            <label key={r} className="flex min-h-[40px] items-center gap-2 text-sm">
              <input type="checkbox" checked={v.briefing_roles.includes(r)} onChange={() => toggleRole(r)} /> {l}
            </label>
          ))}
        </div>
        <p className="m-0 mt-1 text-xs text-[#3E5653]">Briefing hanya dikirim ke pengguna yang juga punya izin Copilot AI (ai_copilot · use) di Hak Akses; peran tanpa izin itu dilewati.</p>
      </fieldset>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        {NUMS.map(([k, l, step]) => (
          <label key={k} className="flex flex-col gap-1 text-[13px] text-[#2B4744]">{l}
            <input type="number" step={step} value={v[k]} onChange={(e) => set(k, e.target.value)}
              className="min-h-[44px] rounded-[10px] border border-[#C9D8D3] px-3 text-sm text-[#12312F]" />
          </label>
        ))}
      </div>
      <div className="mt-3 grid gap-3">
        {["karyawan", "wiraswasta"].map((p) => (
          <label key={p} className="flex flex-col gap-1 text-[13px] text-[#2B4744]">Dokumen wajib KPR ({p}), pisahkan dengan koma
            <input value={docs[p]} onChange={(e) => setDocs((d) => ({ ...d, [p]: e.target.value }))}
              className="min-h-[44px] rounded-[10px] border border-[#C9D8D3] px-3 text-sm text-[#12312F]" />
          </label>
        ))}
      </div>
      <button type="button" onClick={save} disabled={busy}
        className="mt-4 min-h-[44px] rounded-[10px] bg-[#006284] px-4 text-sm font-semibold text-white hover:bg-[#00454D] disabled:opacity-60">Simpan pengaturan</button>
      {msg ? <p role={msg.ok ? "status" : "alert"} className={`mt-2 text-[13px] ${msg.ok ? "text-[#14532D]" : "text-[#9B1C1C]"}`}>{msg.text}</p> : null}
    </section>
  );
}

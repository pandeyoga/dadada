import React, { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { friendlyError } from "../aiApi";
import { ackBudgetAlert, isUnavailable, listBudgetAlerts, resolveBudgetAlert } from "./opsApi";

const RULE = { over_rab: "Melebihi RAB", near_exhausted: "RAB hampir habis", spike: "Lonjakan pengeluaran", category_over: "Kategori melebihi RAB" };
const rp = (n) => `Rp${Math.round(Number(n) || 0).toLocaleString("id-ID")}`;

function AlertRow({ alert, onAck, onResolve, busy, canEdit }) {
  const n = alert.numbers || {};
  const high = alert.severity === "tinggi";
  return (
    <li data-testid={`budget-alert-${alert.id}`} className="rounded-xl border bg-card p-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${high ? "bg-[#FDF2F1] text-[#9B1C1C]" : "bg-[#FFF4E5] text-[#7A3E00]"}`}>
          {high ? "Tinggi" : "Sedang"}
        </span>
        <b>{alert.item_name || alert.category}</b>
        <span className="text-muted-foreground">{RULE[alert.rule] || alert.rule}</span>
        {alert.status === "ack" ? <span className="text-xs text-muted-foreground">Sudah ditandai</span> : null}
      </div>
      <p className="mt-1 text-[13px]">RAB {rp(n.rab)} · realisasi {rp(n.realisasi)}
        {n.komitmen != null ? ` · komitmen ${rp(n.komitmen)} · total ${rp(n.eksposur)}` : ""} ({Math.round(n.pct ?? 0)}%)
        {n.progress_pct != null ? ` · progres ${Math.round(n.progress_pct)}%` : ""}</p>
      {alert.explanation ? <p className="mt-1 text-[13px]">{alert.explanation}</p> : null}
      {alert.suggestion ? <p className="mt-1 text-[13px] text-muted-foreground">Saran: {alert.suggestion}</p> : null}
      {canEdit ? <div className="mt-2 flex gap-2">
        {alert.status !== "ack" ? (
          <button type="button" disabled={busy} onClick={() => onAck(alert.id)}
            className="min-h-[40px] rounded-lg border border-[#B9CFC8] bg-white px-3 text-[13px] font-semibold text-[#006284] disabled:opacity-60">Tandai ditangani</button>
        ) : null}
        <button type="button" disabled={busy} onClick={() => onResolve(alert.id)}
          className="min-h-[40px] rounded-lg bg-[#006284] px-3 text-[13px] font-semibold text-white disabled:opacity-60">Selesai</button>
      </div> : null}
    </li>
  );
}

/** Peringatan anggaran AI; tersembunyi bila fitur mati / belum ada peringatan. */
export default function BudgetAlertsPanel({ projectId }) {
  const { can } = useAuth();
  const canEdit = can("budget", "update"); // ack/selesai butuh budget.update (tanpanya tombol hanya 403)
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const inflight = useRef(false);

  const load = useCallback(async () => {
    if (!projectId) return;
    try { setRows(await listBudgetAlerts(projectId)); setErr(""); }
    catch (e) { if (isUnavailable(e)) setRows([]); else setErr(friendlyError(e, "Gagal memuat peringatan anggaran.")); }
  }, [projectId]);
  useEffect(() => { load(); }, [load]);

  const act = async (fn, id) => {
    if (inflight.current) return;
    inflight.current = true; setBusy(true);
    try { await fn(id); await load(); } catch (e) { setErr(friendlyError(e, "Aksi gagal.")); }
    finally { inflight.current = false; setBusy(false); }
  };

  if (!err && !(rows && rows.length)) return null;
  return (
    <section aria-label="Peringatan anggaran AI" data-testid="budget-alerts-panel" className="space-y-2 rounded-xl border border-[#F2D7A6] bg-[#FFFBF2] p-3">
      <h3 className="m-0 flex items-center gap-2 text-sm font-semibold"><AlertTriangle className="h-4 w-4 text-[#B45309]" aria-hidden="true" /> Peringatan anggaran (AI)</h3>
      {err ? <p role="alert" className="text-[13px] text-[#9B1C1C]">{err}</p> : null}
      <ul className="m-0 list-none space-y-2 p-0">
        {(rows || []).map((a) => (
          <AlertRow key={a.id} alert={a} busy={busy} canEdit={canEdit} onAck={(id) => act(ackBudgetAlert, id)} onResolve={(id) => act(resolveBudgetAlert, id)} />
        ))}
      </ul>
    </section>
  );
}

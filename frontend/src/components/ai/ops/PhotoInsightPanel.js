import React, { useEffect, useState } from "react";
import { Camera } from "lucide-react";
import AiActionCard from "../AiActionCard";
import { friendlyError } from "../aiApi";
import { isUnavailable, listPhotoInsights } from "./opsApi";

const SOURCE = { site_diary: "Foto buku harian", build_step: "Bukti langkah jadwal unit" };

/** Kartu persetujuan dari aksi NYATA server (`insight.action` = {id, status, progress, recorded_at_proposal}):
 * angka target & status selalu milik aksi yang akan dijalankan, bukan rentang insight ini. */
const toCard = (a) => ({
  id: a.id, status: a.status,
  preview: { changes: [`Progres: ${a.recorded_at_proposal ?? "-"}% -> ${a.progress ?? "-"}%`] },
});
export default function PhotoInsightPanel({ insight, onChanged }) {
  const [lo, hi] = insight.progress_range || [];
  const issues = insight.issues || [];
  const action = insight.action;
  return (
    <article data-testid="photo-insight" className="space-y-1 rounded-xl border bg-card p-3 text-sm">
      <h4 className="m-0 flex items-center gap-2 font-semibold"><Camera className="h-4 w-4" aria-hidden="true" /> Analisis AI{insight.mode && insight.mode !== "live" ? " (Mode simulasi)" : ""}</h4>
      {SOURCE[insight.source] ? <p className="m-0 text-xs text-muted-foreground">{SOURCE[insight.source]} · hanya saran, tanpa perubahan progres</p> : null}
      <p className="m-0">Tahap terlihat: <b>{insight.stage_seen || "-"}</b></p>
      <p className="m-0">Perkiraan progres: <b>{lo}-{hi}%</b> · progres tercatat: <b>{insight.recorded_progress ?? "-"}%</b></p>
      {issues.length ? (
        <ul className="m-0 list-disc pl-5">{issues.map((i, k) => <li key={k}>{i.type === "k3" ? "K3" : "Mutu"}: {i.text}</li>)}</ul>
      ) : <p className="m-0 text-muted-foreground">Tidak ada temuan mutu/K3.</p>}
      {insight.suggestion ? <p className="m-0 text-[13px] text-muted-foreground">{insight.suggestion}</p> : null}
      {action?.id ? (
        <div className="pt-1">
          <AiActionCard key={`${action.id}:${action.status}`} action={toCard(action)} onChanged={onChanged} />
        </div>
      ) : null}
    </article>
  );
}

/** Daftar analisis foto proyek; tersembunyi bila fitur belum aktif. */
export function PhotoInsightFeed({ projectId }) {
  const [rows, setRows] = useState([]);
  const [err, setErr] = useState("");
  useEffect(() => {
    let live = true;
    listPhotoInsights({ project_id: projectId }).then((r) => live && setRows(r))
      .catch((e) => { if (live && !isUnavailable(e)) setErr(friendlyError(e, "Gagal memuat analisis foto.")); });
    return () => { live = false; };
  }, [projectId]);
  if (!rows.length && !err) return null;
  return (
    <section aria-label="Analisis AI foto lapangan" className="space-y-2">
      {err ? <p role="alert" className="text-[13px] text-[#9B1C1C]">{err}</p> : null}
      {rows.slice(0, 10).map((r) => <PhotoInsightPanel key={r.id} insight={r} />)}
    </section>
  );
}

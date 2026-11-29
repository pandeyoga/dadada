import React, { useEffect, useState } from "react";
import { Camera } from "lucide-react";
import { friendlyError } from "../aiApi";
import { analyzePhoto, getPhotoStatus } from "./opsApi";
import PhotoInsightPanel from "./PhotoInsightPanel";

/**
 * Tombol "Analisis AI" pada foto lapangan (analisis sesuai permintaan, spec 2e). Tersembunyi bila fitur mati.
 * `source` = { log_id } (log fase) | { diary_id } | { build_item_id }; `logId` = bentuk lama untuk log fase.
 * Status fitur dibaca dari endpoint berizin konstruksi (PM/site engineer tanpa Copilot tetap melihatnya), sekali per halaman.
 */
export default function PhotoAnalyzeButton({ logId, source, onChanged }) {
  const [on, setOn] = useState(false);
  const [busy, setBusy] = useState(false);
  const [insight, setInsight] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    let live = true;
    getPhotoStatus().then((s) => live && setOn(!!s?.enabled)).catch(() => {});
    return () => { live = false; };
  }, []);
  if (!on) return null;
  const run = async () => {
    setBusy(true); setErr("");
    try { setInsight(await analyzePhoto(source || { log_id: logId })); onChanged?.(); }
    catch (e) { setErr(friendlyError(e, "Analisis foto gagal.")); }
    finally { setBusy(false); }
  };
  return (
    <div className="mt-2 space-y-2">
      {!insight ? (
        <button type="button" data-testid="photo-analyze-btn" disabled={busy} onClick={run}
          className="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-[#B9CFC8] bg-white px-3 text-[13px] font-semibold text-[#006284] disabled:opacity-60">
          <Camera className="h-4 w-4" aria-hidden="true" /> {busy ? "Menganalisis…" : "Analisis AI"}
        </button>
      ) : null}
      {err ? <p role="alert" className="text-[13px] text-[#9B1C1C]">{err}</p> : null}
      {insight ? <PhotoInsightPanel insight={insight} onChanged={onChanged} /> : null}
    </div>
  );
}

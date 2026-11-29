import React, { useEffect, useState } from "react";
import { FileSearch } from "lucide-react";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { friendlyError } from "../aiApi";
import { getKprPrecheckState, isUnavailable, runKprPrecheck, NOT_READY } from "./opsApi";
import KprPrecheckResult from "./KprPrecheckResult";

export const MAX_FILES = 10;
export const MAX_BYTES = 8 * 1024 * 1024;

export function validateFiles(files) {
  if (!files.length) return "Pilih minimal satu berkas.";
  if (files.length > MAX_FILES) return `Maksimal ${MAX_FILES} berkas.`;
  if (files.reduce((s, f) => s + (f.size || 0), 0) > MAX_BYTES) return "Total ukuran berkas maksimal 8 MB.";
  return "";
}

export default function KprPrecheckDialog({ open, onOpenChange, leadId, customerId, onResult }) {
  const [profile, setProfile] = useState("karyawan");
  const [files, setFiles] = useState([]);
  const [result, setResult] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    const v = validateFiles(files);
    if (v) { setErr(v); return; }
    setBusy(true); setErr("");
    try { const r = await runKprPrecheck({ files, profile, leadId, customerId }); setResult(r); onResult?.(r); }
    catch (e) { setErr(isUnavailable(e) ? NOT_READY : friendlyError(e, "Pemeriksaan gagal.")); }
    finally { setBusy(false); }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] max-w-2xl overflow-y-auto">
        <DialogHeader><DialogTitle>Cek berkas KPR (AI)</DialogTitle></DialogHeader>
        <div className="space-y-3 text-sm">
          <fieldset className="flex gap-4">
            <legend className="mb-1 text-[13px] font-semibold">Profil pemohon</legend>
            {[["karyawan", "Karyawan"], ["wiraswasta", "Wiraswasta"]].map(([v, l]) => (
              <label key={v} className="flex min-h-[40px] items-center gap-2">
                <input type="radio" name="kpr-profile" value={v} checked={profile === v} onChange={() => setProfile(v)} /> {l}
              </label>
            ))}
          </fieldset>
          <label className="flex flex-col gap-1 text-[13px] font-semibold">Foto/scan berkas (maks. 10 berkas, total 8 MB)
            <input type="file" multiple accept="image/*,application/pdf" aria-label="Berkas KPR"
              onChange={(e) => setFiles(Array.from(e.target.files || []))} className="text-sm font-normal" />
          </label>
          {err ? <p role="alert" className="m-0 text-[13px] text-[#9B1C1C]">{err}</p> : null}
          <button type="button" onClick={submit} disabled={busy}
            className="inline-flex min-h-[44px] items-center gap-2 rounded-lg bg-[#006284] px-4 font-semibold text-white disabled:opacity-60">
            <FileSearch className="h-4 w-4" aria-hidden="true" /> {busy ? "Memeriksa..." : "Periksa berkas"}
          </button>
          <KprPrecheckResult result={result} />
        </div>
      </DialogContent>
    </Dialog>
  );
}

/** Tombol + dialog + hasil terbaru (dipasang di profil lead/pelanggan). Tombol tersembunyi bila fitur mati / tanpa akses. */
export function KprPrecheckButton({ leadId, customerId }) {
  const [open, setOpen] = useState(false);
  const [latest, setLatest] = useState(null);
  const [enabled, setEnabled] = useState(false);
  useEffect(() => {
    let live = true;
    getKprPrecheckState(leadId ? { lead_id: leadId } : { customer_id: customerId })
      .then((r) => { if (live) { setLatest(r.rows[0] || null); setEnabled(r.enabled); } }).catch(() => {});
    return () => { live = false; };
  }, [leadId, customerId]);
  if (!enabled && !latest) return null;
  return (
    <div className="space-y-2">
      {enabled ? (
        <button type="button" onClick={() => setOpen(true)} data-testid="kpr-precheck-open"
          className="inline-flex min-h-[40px] items-center gap-2 rounded-lg border border-[#B9CFC8] bg-white px-3 text-[13px] font-semibold text-[#006284]">
          <FileSearch className="h-4 w-4" aria-hidden="true" /> Cek berkas KPR (AI)
        </button>
      ) : null}
      {latest ? <div className="rounded-lg border bg-card p-3"><KprPrecheckResult result={latest} /></div> : null}
      <KprPrecheckDialog open={open} onOpenChange={setOpen} leadId={leadId} customerId={customerId} onResult={setLatest} />
    </div>
  );
}

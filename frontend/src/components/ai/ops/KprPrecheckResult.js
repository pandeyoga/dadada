import React from "react";

export const PRECHECK_NOTE = "Pemeriksaan awal, bukan keputusan bank";

export default function KprPrecheckResult({ result }) {
  if (!result) return null;
  const lengkap = result.status === "lengkap";
  const missing = result.missing || [];
  return (
    <div data-testid="kpr-precheck-result" className="space-y-3 text-sm">
      <p className="m-0 text-xs font-semibold text-[#7A3E00]">{PRECHECK_NOTE}</p>
      {result.mode && result.mode !== "live" ? <p className="m-0 text-xs text-[#7A3E00]"><b>Mode simulasi.</b></p> : null}
      <p className={`m-0 font-semibold ${lengkap ? "text-[#14532D]" : "text-[#9B1C1C]"}`}>Status: {lengkap ? "Lengkap" : "Kurang"}</p>
      {result.name_mismatch ? <p role="alert" className="m-0 text-[13px] text-[#9B1C1C]">Nama pada dokumen tidak sama.</p> : null}
      {(result.documents || []).length ? (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-[13px]">
            <thead><tr className="border-b"><th className="py-1 pr-2">Dokumen</th><th className="pr-2">Terbaca</th><th className="pr-2">Periode</th><th className="pr-2">Berlaku</th><th>Masalah</th></tr></thead>
            <tbody>
              {result.documents.map((d, i) => (
                <tr key={d.file_id || i} className="border-b align-top">
                  <td className="py-1 pr-2">{d.label || d.jenis}</td>
                  <td className="pr-2">{d.terbaca ? "Ya" : "Tidak"}</td>
                  <td className="pr-2">{d.periode || "-"}</td>
                  <td className="pr-2">{d.berlaku === false ? "Tidak" : "Ya"}</td>
                  <td>{(d.masalah || []).join("; ") || "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      <div data-testid="kpr-missing">
        <b>Dokumen yang masih kurang</b>
        {missing.length ? <ul className="m-0 list-disc pl-5">{missing.map((m) => <li key={m}>{m}</li>)}</ul> : <p className="m-0 text-muted-foreground">Tidak ada.</p>}
      </div>
    </div>
  );
}

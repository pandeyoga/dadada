import React from "react";

export const PRECHECK_NOTE = "Pemeriksaan awal, bukan keputusan bank";
const EXPIRED = "Masa berlaku sudah lewat";
// `berlaku`: true | false | null (null = tanpa info masa berlaku); data lama menyimpan tanggal (string).
const validity = (d) => {
  const until = d.berlaku_sampai || (typeof d.berlaku === "string" ? d.berlaku : "");
  if (d.berlaku === false || (d.masalah || []).includes(EXPIRED)) {
    return <b className="text-[#9B1C1C]">{`Tidak (lewat${until ? ` ${until}` : ""})`}</b>;
  }
  if (d.berlaku === true || until) return `Ya${until ? ` s.d. ${until}` : ""}`;
  return "-";
};

export default function KprPrecheckResult({ result }) {
  if (!result) return null;
  const lengkap = result.status === "lengkap";
  const missing = result.missing || [];
  const needsFix = result.needs_fix || [];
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
                  <td className="pr-2">{validity(d)}</td>
                  <td>{(d.masalah || []).join("; ") || "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {needsFix.length ? (
        <p role="alert" data-testid="kpr-needs-fix" className="m-0 text-[13px] text-[#9B1C1C]">Perlu diperbarui (kedaluwarsa/terlalu lama): {needsFix.join(", ")}</p>
      ) : null}
      <div data-testid="kpr-missing">
        <b>Dokumen yang masih kurang</b>
        {missing.length ? <ul className="m-0 list-disc pl-5">{missing.map((m) => <li key={m}>{m}</li>)}</ul> : <p className="m-0 text-muted-foreground">Tidak ada.</p>}
      </div>
    </div>
  );
}

import React, { useId, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Send } from "lucide-react";
import { FIELD, Field, Msg } from "../resident/security/ui";
import { inviteMember } from "../../services/live/household";
import { messageFor } from "../../services/live/errors";
import { useActionKey, useOnline } from "../../lib/useLive";
import { useStepUp } from "./StepUpSheet";
import { PERMISSIONS, TIME_BOUND_ROLES, invitableBy, roleCeiling, roleLabel } from "./memberRoles";
import { OfflineNote } from "./ui";

const NAME_MAX = 80; // MemberInviteIn.full_name
const PERM_LABEL = Object.fromEntries(PERMISSIONS);

/** Hari ini di zona kawasan F2 (WIB), "YYYY-MM-DD": batas bawah pemilih tanggal. Server tetap memeriksa. */
const todayWib = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Jakarta" }).format(new Date());

function initial(roles) {
  const role = roles.includes("adult_member") ? "adult_member" : roles[0];
  return { name: "", phone: "", role, resides: true, validUntil: "", perms: roleCeiling(role, { resides: true }) };
}

/**
 * Undang anggota (`POST /households/{hid}/members`). Peran dibatasi wewenang pelaku, izin dibatasi
 * batas peran (dicentang semua secara bawaan), `valid_until` wajib untuk penyewa dan ART. Satu kunci
 * idempotensi per aksi; *step-up* mengulang dengan kunci yang sama.
 */
export default function InviteForm({ household, onDone }) {
  const roles = invitableBy(household.role);
  const [v, setV] = useState(() => initial(roles));
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const online = useOnline();
  const stepUp = useStepUp();
  const action = useActionKey();
  const qc = useQueryClient();
  const ids = useId();
  const offId = `${ids}-off`;
  const timeBound = TIME_BOUND_ROLES.has(v.role);
  const ceiling = roleCeiling(v.role, { resides: v.resides });
  const missingDate = timeBound && !v.validUntil;
  const ready = v.name.trim() && v.phone.trim() && !missingDate;

  const set = (patch) => setV((x) => ({ ...x, ...patch }));
  // Ganti peran atau status tinggal: izin kembali ke batas peran yang baru.
  const reshape = (patch) => setV((x) => {
    const next = { ...x, ...patch };
    return { ...next, perms: roleCeiling(next.role, { resides: next.resides }) };
  });
  const togglePerm = (p) => set({ perms: v.perms.includes(p) ? v.perms.filter((x) => x !== p) : [...v.perms, p] });

  const submit = async (e) => {
    e.preventDefault();
    if (!ready || busy || !online) return;
    const body = {
      full_name: v.name.trim(),
      phone: v.phone.trim(),
      role: v.role,
      resides: v.resides,
      permissions: v.perms.filter((p) => ceiling.includes(p)).sort(),
      ...(v.validUntil ? { valid_until: v.validUntil } : {}),
    };
    const key = action.keyFor({ hid: household.id, body });
    setBusy(true);
    setError("");
    try {
      await stepUp(() => inviteMember(household.id, body, key));
      action.settle();
      qc.invalidateQueries({ queryKey: ["members", household.id] });
      onDone(`Undangan terkirim ke ${body.full_name}.`);
    } catch (err) {
      action.settle(err);
      setBusy(false);
      if (!err.cancelled) setError(messageFor(err));
    }
  };

  return (
    <form onSubmit={submit} className="space-y-3" noValidate>
      <Field id={`${ids}-name`} label="Nama">
        <input id={`${ids}-name`} className={FIELD} value={v.name} maxLength={NAME_MAX} autoComplete="off" onChange={(e) => set({ name: e.target.value })} />
      </Field>
      <Field id={`${ids}-phone`} label="Nomor WhatsApp">
        <input id={`${ids}-phone`} className={FIELD} type="tel" inputMode="tel" placeholder="0812-3456-7890" value={v.phone} autoComplete="off" onChange={(e) => set({ phone: e.target.value })} />
      </Field>
      <Field id={`${ids}-role`} label="Peran">
        <select id={`${ids}-role`} className={FIELD} value={v.role} onChange={(e) => reshape({ role: e.target.value })}>
          {roles.map((r) => <option key={r} value={r}>{roleLabel(r)}</option>)}
        </select>
      </Field>
      <label className="flex min-h-[44px] items-center gap-3 text-[14px] font-semibold">
        <input type="checkbox" className="h-5 w-5 accent-[color:var(--rdg-forest)]" checked={v.resides} onChange={(e) => reshape({ resides: e.target.checked })} />
        <span>Tinggal di rumah ini</span>
      </label>
      <Field id={`${ids}-until`} label={timeBound ? "Berlaku sampai (wajib)" : "Berlaku sampai (opsional)"}>
        <input
          id={`${ids}-until`}
          type="date"
          className={FIELD}
          min={todayWib()}
          value={v.validUntil}
          aria-describedby={missingDate ? `${ids}-until-hint` : undefined}
          onChange={(e) => set({ validUntil: e.target.value })}
        />
      </Field>
      {missingDate && (
        <p id={`${ids}-until-hint`} className="m-0 text-[13px] font-semibold text-[color:var(--rdg-sos-ink)]">Penyewa dan ART wajib punya tanggal akhir.</p>
      )}
      <fieldset className="m-0 border-0 p-0">
        <legend className="mb-1 text-[13.5px] font-semibold text-[color:var(--rdg-muted)]">Izin</legend>
        {ceiling.map((p) => (
          <label key={p} className="flex min-h-[40px] items-center gap-3 text-[14px]">
            <input type="checkbox" className="h-5 w-5 accent-[color:var(--rdg-forest)]" checked={v.perms.includes(p)} onChange={() => togglePerm(p)} />
            <span>{PERM_LABEL[p]}</span>
          </label>
        ))}
      </fieldset>
      <Msg error={error} />
      <button type="submit" className="rdg-btn-primary w-full" disabled={!ready || busy || !online} aria-describedby={online ? undefined : offId}>
        <Send size={17} aria-hidden="true" /> Kirim undangan
      </button>
      <OfflineNote id={offId} online={online} />
    </form>
  );
}

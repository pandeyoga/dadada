import React, { useState } from "react";
import { v4 as uuidv4 } from "uuid";
import { CalendarCheck, Trash2, UserPlus } from "lucide-react";
import { patchEstate } from "../../../services/live/manager";
import { HINT, Input, ManagerError, Step, SubmitButton, useManagerAction } from "./managerUi";

const PERIOD_RE = /^\d{4}-(0[1-9]|1[0-2])$/;
const PHONE_RE = /^\+62[0-9]{8,13}$/;
const CONTACT_KINDS = [["on_call_manager", "Pengelola siaga"], ["estate_emergency", "Darurat kawasan"]];
const KIND_LABEL = Object.fromEntries(CONTACT_KINDS);
const MAX_CONTACTS = 10;
const MAX_ORDER = 99;

/** "0812-3456-7890", "62812…", "+62 812 …" -> "+62812…" (bentuk E.164 yang diminta server). */
export function toE164(input) {
  const d = String(input || "").replace(/\D/g, "");
  if (!d) return "";
  const local = d.startsWith("62") ? d.slice(2) : d.startsWith("0") ? d.slice(1) : d;
  return `+62${local}`;
}

/** `PATCH /estates/{eid}` `go_live_period` (DD-28): tidak ada tagihan IPL sebelum bulan ini. */
export function GoLiveStep({ estate, done }) {
  const [period, setPeriod] = useState(estate.go_live_period || "");
  const act = useManagerAction();
  const ready = PERIOD_RE.test(period) && period !== estate.go_live_period;

  const submit = async (e) => {
    e.preventDefault();
    if (!ready) return;
    const body = { version: estate.version, go_live_period: period };
    await act.run({ eid: estate.id, go_live_period: period }, body, (b, key) => patchEstate(estate.id, b, key));
  };

  return (
    <Step title="Periode mulai tagihan" done={done}>
      <p className={HINT}>
        {estate.go_live_period ? `Saat ini: ${estate.go_live_period}.` : "Belum diatur."} Rumah tangga dari BAST lama tidak ditagih sebelum bulan ini.
      </p>
      <form onSubmit={submit} className="space-y-3" noValidate>
        <Input type="month" label="Bulan mulai tagihan" hint="Format TTTT-BB, mis. 2027-01." value={period} onChange={setPeriod} />
        <ManagerError error={act.error} />
        <SubmitButton act={act} ready={ready}>
          <CalendarCheck size={17} aria-hidden="true" /> Simpan periode
        </SubmitButton>
      </form>
    </Step>
  );
}

const blankContact = () => ({ id: uuidv4(), name: "", phone: "", kind: "on_call_manager" });

/**
 * Daftar eskalasi (≥ 1 untuk aktivasi, ≤ 10): setiap tambah/hapus langsung `PATCH` seluruh daftar.
 * Aksi dikenali dari isian (kontak baru, atau id yang dihapus), bukan dari daftar yang dimuat: badan
 * (daftar + `version`) dipotret saat diketuk, jadi coba lagi sesudah jawaban hilang mengirim badan yang
 * sama dengan kunci yang sama walau daftar sudah dimuat ulang dan memuat kontak itu (T15-I2).
 */
export function ContactsStep({ estate, done }) {
  const contacts = [...(estate.escalation_contacts || [])].sort((a, b) => a.order - b.order);
  const [draft, setDraft] = useState(blankContact);
  const add = useManagerAction();
  const remove = useManagerAction();
  const set = (patch) => setDraft((x) => ({ ...x, ...patch }));
  const phone = toE164(draft.phone);
  const name = draft.name.trim();
  const full = contacts.length >= MAX_CONTACTS;
  const ready = name && PHONE_RE.test(phone) && !full;
  const lastOfActive = estate.status === "active" && contacts.length <= 1;

  const save = (act, sig, list) => {
    const body = { version: estate.version, escalation_contacts: list };
    return act.run({ eid: estate.id, ...sig }, body, (b, key) => patchEstate(estate.id, b, key));
  };

  const submit = async (e) => {
    e.preventDefault();
    if (!ready) return;
    const order = Math.min(MAX_ORDER, contacts.reduce((m, c) => Math.max(m, c.order + 1), 0));
    const contact = { id: draft.id, name, phone_e164: phone, kind: draft.kind };
    const out = await save(add, { add: contact }, [...contacts, { ...contact, order }]);
    if (out) setDraft(blankContact());
  };

  return (
    <Step title="Daftar eskalasi" done={done}>
      <p className={HINT}>Siapa yang dihubungi saat ada kejadian di kawasan. Minimal satu kontak sebelum aktivasi.</p>
      {contacts.length > 0 ? (
        <ul aria-label="Kontak eskalasi" className="m-0 list-none space-y-2 p-0">
          {contacts.map((c) => (
            <li key={c.id} className="flex items-center gap-3">
              <div className="min-w-0 flex-1">
                <p className="m-0 text-[14.5px] font-semibold">{c.name}</p>
                <p className={HINT}>{`${KIND_LABEL[c.kind] || c.kind} · ${c.phone_e164}`}</p>
              </div>
              <button
                type="button"
                className="rdg-icon-btn rdg-icon-btn--light flex-none"
                aria-label={`Hapus ${c.name}`}
                disabled={remove.busy || !remove.online || lastOfActive}
                onClick={() => save(remove, { remove: c.id }, contacts.filter((x) => x.id !== c.id))}
              >
                <Trash2 size={18} aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className={HINT}>Belum ada kontak.</p>
      )}
      {lastOfActive && <p className={HINT}>Kawasan aktif wajib punya minimal satu kontak eskalasi.</p>}
      <ManagerError error={remove.error} />
      <form onSubmit={submit} className="space-y-3" noValidate>
        <Input label="Nama kontak" value={draft.name} maxLength={80} onChange={(x) => set({ name: x })} />
        <Input
          label="Nomor HP kontak"
          hint={draft.phone && !PHONE_RE.test(phone) ? "Nomor HP Indonesia tidak valid." : "Mis. 0812-3456-7890."}
          type="tel"
          inputMode="tel"
          value={draft.phone}
          autoComplete="off"
          onChange={(x) => set({ phone: x })}
        />
        <Input as="select" label="Jenis kontak" value={draft.kind} onChange={(x) => set({ kind: x })}>
          {CONTACT_KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </Input>
        {full && <p className={HINT}>Daftar eskalasi maksimal 10 kontak.</p>}
        <ManagerError error={add.error} />
        <SubmitButton act={add} ready={Boolean(ready)}>
          <UserPlus size={17} aria-hidden="true" /> Tambah kontak
        </SubmitButton>
      </form>
    </Step>
  );
}

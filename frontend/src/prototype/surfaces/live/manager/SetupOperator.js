import React, { useState } from "react";
import { Landmark, Save } from "lucide-react";
import StatusChip from "../../../components/StatusChip";
import { Msg } from "../../resident/security/ui";
import { addBankAccount, createOperator, listOperators } from "../../../services/live/manager";
import {
  Check, HINT, Input, ManagerError, QueryState, Step, SubmitButton, useManagerAction, useManagerQuery,
} from "./managerUi";

export const OPERATOR_KINDS = [
  ["badan_pengelola", "Badan pengelola"],
  ["developer", "Pengembang"],
  ["ppprs", "PPPSRS"],
  ["paguyuban", "Paguyuban warga"],
  ["vendor", "Vendor"],
];
const KIND_LABEL = Object.fromEntries(OPERATOR_KINDS);
const PURPOSES = [["collection", "Penerimaan iuran"], ["refund_payout", "Pengembalian dana warga"], ["expense", "Pengeluaran"]];
const PURPOSE_LABEL = Object.fromEntries(PURPOSES);
const NAME_MAX = 160;
const NPWP_RE = /^\d{15,16}$/;
const ACCOUNT_RE = /^\d{5,20}$/;
const digits = (s) => s.replace(/\D/g, "");

export const operatorsQuery = () => ["operators"];

/**
 * Formulir dengan nilai sensitif (nomor rekening, NPWP): nilai polos hanya ada di state input ini
 * sampai POST berhasil, lalu dikosongkan (T15-b). Kunci idempotensi diikat ke penghitung ubah, bukan
 * ke isinya, sehingga nilai polos tidak disalin ke tempat lain; mengubah kolom apa pun = aksi baru.
 */
function useSensitiveForm(initial) {
  const [v, setV] = useState(initial);
  const [edits, setEdits] = useState(0);
  const set = (patch) => {
    setV((x) => ({ ...x, ...patch }));
    setEdits((n) => n + 1);
  };
  const reset = () => {
    setV(initial);
    setEdits((n) => n + 1);
  };
  return { v, set, reset, edits };
}

function OperatorCard({ op }) {
  const tax = op.tax_profile || {};
  const accounts = op.bank_accounts || [];
  return (
    <div className="space-y-1.5 rounded-xl border border-[color:var(--rdg-line)] p-3">
      <p className="m-0 text-[15px] font-semibold">{op.legal_name}</p>
      <p className={HINT}>{KIND_LABEL[op.kind] || op.kind}</p>
      <div className="flex flex-wrap gap-2">
        <StatusChip tone={tax.is_pkp ? "info" : "neutral"}>{tax.is_pkp ? "PKP" : "Bukan PKP"}</StatusChip>
        {tax.npwp_masked && <StatusChip tone="neutral" icon={null}>{`NPWP ${tax.npwp_masked}`}</StatusChip>}
      </div>
      {accounts.length ? (
        <ul aria-label={`Rekening ${op.legal_name}`} className="m-0 list-none space-y-1 p-0 text-[14px]">
          {accounts.map((a) => (
            <li key={a.id}>
              <span className="font-semibold">{`${a.bank_code} ${a.number_masked}`}</span>
              <span className="block text-[13px] text-[color:var(--rdg-muted)]">{`${a.holder_name} · ${PURPOSE_LABEL[a.purpose] || a.purpose}`}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className={HINT}>Belum ada rekening.</p>
      )}
    </div>
  );
}

const BLANK_OPERATOR = { kind: "badan_pengelola", legal_name: "", is_pkp: false, pkp_since: "", npwp: "" };

/** `POST /operators` dengan profil pajak (PKP, NPWP opsional). */
function OperatorForm({ onDone }) {
  const f = useSensitiveForm(BLANK_OPERATOR);
  const act = useManagerAction();
  const { v } = f;
  const name = v.legal_name.trim();
  const npwpOk = !v.npwp || NPWP_RE.test(v.npwp);
  const ready = name && name.length <= NAME_MAX && npwpOk;

  const submit = async (e) => {
    e.preventDefault();
    if (!ready) return;
    const tax = { is_pkp: v.is_pkp };
    if (v.is_pkp && v.pkp_since) tax.pkp_since = v.pkp_since;
    if (v.npwp) tax.npwp = v.npwp;
    const body = { kind: v.kind, legal_name: name, tax_profile: tax };
    const out = await act.run({ create: "operator", edits: f.edits }, body, (b, key) => createOperator(b, key));
    if (out) {
      f.reset();
      onDone();
    }
  };

  return (
    <form onSubmit={submit} className="space-y-3" noValidate>
      <Input as="select" label="Jenis operator" value={v.kind} onChange={(x) => f.set({ kind: x })}>
        {OPERATOR_KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
      </Input>
      <Input label="Nama badan hukum" value={v.legal_name} maxLength={NAME_MAX} onChange={(x) => f.set({ legal_name: x })} />
      <Check label="Operator PKP" checked={v.is_pkp} onChange={(x) => f.set({ is_pkp: x })} />
      {v.is_pkp && <Input type="date" label="PKP sejak (opsional)" value={v.pkp_since} onChange={(x) => f.set({ pkp_since: x })} />}
      <Input
        label="NPWP (opsional)"
        hint={npwpOk ? "15–16 angka. Disimpan terenkripsi; layar hanya menampilkan versi tersamar." : "NPWP harus 15–16 angka."}
        value={v.npwp}
        inputMode="numeric"
        autoComplete="off"
        maxLength={16}
        onChange={(x) => f.set({ npwp: digits(x) })}
      />
      <ManagerError error={act.error} />
      <SubmitButton act={act} ready={Boolean(ready)}>
        <Save size={17} aria-hidden="true" /> Simpan operator
      </SubmitButton>
    </form>
  );
}

const BLANK_ACCOUNT = { oid: "", bank_code: "", number: "", holder_name: "", purpose: "collection" };

/**
 * `POST /operators/{oid}/bank-accounts`. Nomor polos dikirim sekali; sesudah berhasil formulir
 * dikosongkan dan layar hanya menampilkan `number_masked` dari server (T15-b).
 */
function BankForm({ operators }) {
  const f = useSensitiveForm(BLANK_ACCOUNT);
  const act = useManagerAction();
  const [notice, setNotice] = useState("");
  const { v } = f;
  const op = operators.find((o) => o.id === v.oid) || operators[0];
  const bank = v.bank_code.trim();
  const holder = v.holder_name.trim();
  const numberOk = !v.number || ACCOUNT_RE.test(v.number);
  const ready = op && bank.length >= 2 && ACCOUNT_RE.test(v.number) && holder;
  const edit = (patch) => {
    setNotice("");
    f.set(patch);
  };

  const submit = async (e) => {
    e.preventDefault();
    if (!ready) return;
    // `version` operator dipotret saat diketuk; coba lagi mengirim badan yang sama walau operator dimuat ulang.
    const body = { bank_code: bank, number: v.number, holder_name: holder, purpose: v.purpose, version: op.version };
    const out = await act.run({ bank: op.id, edits: f.edits }, body, (b, key) => addBankAccount(op.id, b, key));
    if (out) {
      f.reset();
      setNotice("Rekening disimpan.");
    }
  };

  return (
    <form onSubmit={submit} className="space-y-3 border-t border-[color:var(--rdg-line)] pt-3" noValidate>
      <p className="m-0 text-[14px] font-bold">Tambah rekening</p>
      {operators.length > 1 && (
        <Input as="select" label="Operator" value={op ? op.id : ""} onChange={(x) => edit({ oid: x })}>
          {operators.map((o) => <option key={o.id} value={o.id}>{o.legal_name}</option>)}
        </Input>
      )}
      <Input label="Kode bank" hint="Mis. BCA, BRI, MANDIRI." value={v.bank_code} maxLength={12} autoComplete="off" onChange={(x) => edit({ bank_code: x.toUpperCase() })} />
      <Input
        label="Nomor rekening"
        hint={numberOk ? "5–20 angka. Setelah disimpan hanya 4 angka terakhir yang tampil." : "Nomor rekening harus 5–20 angka."}
        value={v.number}
        inputMode="numeric"
        autoComplete="off"
        maxLength={20}
        onChange={(x) => edit({ number: digits(x) })}
      />
      <Input label="Nama pemilik rekening" value={v.holder_name} maxLength={120} onChange={(x) => edit({ holder_name: x })} />
      <Input as="select" label="Kegunaan" value={v.purpose} onChange={(x) => edit({ purpose: x })}>
        {PURPOSES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
      </Input>
      <ManagerError error={act.error} />
      <Msg ok={notice} />
      <SubmitButton act={act} ready={Boolean(ready)}>
        <Landmark size={17} aria-hidden="true" /> Simpan rekening
      </SubmitButton>
    </form>
  );
}

/** Langkah operator: daftar operator org, formulir operator baru, dan rekening. */
export default function OperatorStep() {
  const operators = useManagerQuery(operatorsQuery(), listOperators);
  const [adding, setAdding] = useState(false);
  const items = (operators.data && operators.data.items) || [];
  return (
    <Step title="Operator, rekening, dan PKP" done={operators.data ? items.length > 0 : undefined}>
      <p className={HINT}>Operator adalah badan yang menagih iuran kawasan. Status PKP menentukan pajak bawaan buku.</p>
      {!operators.data && <QueryState query={operators} />}
      {items.map((op) => <OperatorCard key={op.id} op={op} />)}
      {operators.data && (items.length === 0 || adding) && <OperatorForm onDone={() => setAdding(false)} />}
      {items.length > 0 && !adding && (
        <button type="button" className="rdg-btn-ghost w-full" onClick={() => setAdding(true)}>Tambah operator lain</button>
      )}
      {items.length > 0 && <BankForm operators={items} />}
    </Step>
  );
}

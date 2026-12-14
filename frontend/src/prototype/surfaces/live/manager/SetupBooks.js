import React, { useState } from "react";
import { BookOpen, FileSignature } from "lucide-react";
import { Msg } from "../../resident/security/ui";
import { createBook, createTerm, listBooks, listOperators } from "../../../services/live/manager";
import {
  Check, HINT, Input, ManagerError, QueryState, Step, SubmitButton, useManagerAction, useManagerQuery,
} from "./managerUi";
import { operatorsQuery } from "./SetupOperator";

const PPN_BP = 1200; // tarif PPN bawaan server (basis poin) untuk operator PKP
const DPP = [["nilai_lain_11_12", "Nilai lain 11/12"], ["harga_jual", "Harga jual"]];
const PERIOD_RE = /^\d{4}-(0[1-9]|1[0-2])$/;
const DATE_RE = /^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$/;
const BP_RE = /^\d{1,5}$/;

/** Bulan berjalan "YYYY-MM" di zona kawasan. */
function thisMonth(timezone) {
  return new Intl.DateTimeFormat("en-CA", { timeZone: timezone || "Asia/Jakarta", year: "numeric", month: "2-digit" }).format(new Date());
}

/** Pajak bawaan buku dari profil PKP operator (sama dengan bawaan server bila `tax_settings` kosong). */
export function defaultTax(operator, estate) {
  const pkp = Boolean(operator && operator.tax_profile && operator.tax_profile.is_pkp);
  return {
    is_pkp: pkp,
    price_includes_ppn: false,
    ppn_rate_bp: pkp ? PPN_BP : 0,
    dpp_method: "nilai_lain_11_12",
    effective_from: estate.go_live_period || thisMonth(estate.timezone),
  };
}

const taxText = (t) =>
  t.is_pkp
    ? `PKP · PPN ${t.ppn_rate_bp} bp · ${t.price_includes_ppn ? "harga sudah termasuk PPN" : "harga belum termasuk PPN"} · mulai ${t.effective_from}`
    : `Bukan PKP · tanpa PPN · mulai ${t.effective_from}`;

function useOperatorsAndBooks(estate) {
  const operators = useManagerQuery(operatorsQuery(), listOperators);
  const books = useManagerQuery(["books", estate.id], () => listBooks(estate.id));
  return {
    operators,
    books,
    ops: (operators.data && operators.data.items) || [],
    bookItems: (books.data && books.data.items) || [],
  };
}

/** Pengaturan pajak buku yang diubah sendiri (basis poin, tanpa pecahan). */
function TaxFields({ tax, onChange }) {
  const set = (patch) => onChange({ ...tax, ...patch });
  return (
    <fieldset className="m-0 space-y-2 border-0 p-0">
      <legend className="mb-1 text-[13.5px] font-semibold text-[color:var(--rdg-muted)]">Pajak buku</legend>
      <Check label="PKP (menagih PPN)" checked={tax.is_pkp} onChange={(x) => set({ is_pkp: x, ppn_rate_bp: x ? String(PPN_BP) : "0" })} />
      <Input label="Tarif PPN (basis poin)" hint="1200 = 12%." value={tax.ppn_rate_bp} inputMode="numeric" maxLength={5} onChange={(x) => set({ ppn_rate_bp: x.replace(/\D/g, "") })} />
      <Check label="Harga sudah termasuk PPN" checked={tax.price_includes_ppn} onChange={(x) => set({ price_includes_ppn: x })} />
      <Input as="select" label="Metode DPP" value={tax.dpp_method} onChange={(x) => set({ dpp_method: x })}>
        {DPP.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
      </Input>
      <Input type="month" label="Pajak berlaku mulai" value={tax.effective_from} onChange={(x) => set({ effective_from: x })} />
    </fieldset>
  );
}

const taxValid = (t) =>
  BP_RE.test(String(t.ppn_rate_bp)) && Number.parseInt(t.ppn_rate_bp, 10) <= 10000 && PERIOD_RE.test(t.effective_from);

/** `POST /estates/{eid}/books`. Pajak bawaan dari PKP operator; bisa diubah sebelum disimpan. */
export function BookStep({ estate, done }) {
  const { operators, books, ops, bookItems } = useOperatorsAndBooks(estate);
  const act = useManagerAction();
  const [oid, setOid] = useState("");
  const [code, setCode] = useState("");
  const [custom, setCustom] = useState(null); // null = pajak bawaan server
  const op = ops.find((o) => o.id === oid) || ops[0];
  const base = op ? defaultTax(op, estate) : null;
  const ready = op && code.trim() && (!custom || taxValid(custom));
  const opName = (id) => (ops.find((o) => o.id === id) || {}).legal_name || "Operator";

  const pickOperator = (id) => {
    setOid(id);
    if (custom) setCustom(null); // pajak kembali ke bawaan operator yang baru
  };

  const submit = async (e) => {
    e.preventDefault();
    if (!ready) return;
    const body = { operator_id: op.id, code: code.trim() };
    if (custom) body.tax_settings = { ...custom, ppn_rate_bp: Number.parseInt(custom.ppn_rate_bp, 10) };
    const out = await act.run({ eid: estate.id, body }, body, (b, key) => createBook(estate.id, b, key));
    if (out) {
      setCode("");
      setCustom(null);
    }
  };

  return (
    <Step title="Buku keuangan" done={done}>
      {(!operators.data || !books.data) && <QueryState query={operators.data ? books : operators} />}
      {bookItems.length > 0 && (
        <ul aria-label="Buku kawasan" className="m-0 list-none space-y-1.5 p-0 text-[14px]">
          {bookItems.map((b) => (
            <li key={b.id}>
              <span className="font-semibold">{`${b.code} · ${opName(b.operator_id)}`}</span>
              <span className="block text-[13px] text-[color:var(--rdg-muted)]">{taxText(b.tax_settings)}</span>
            </li>
          ))}
        </ul>
      )}
      {operators.data && !ops.length && <p className={HINT}>Buat operator lebih dulu.</p>}
      {op && (
        <form onSubmit={submit} className="space-y-3" noValidate>
          {ops.length > 1 && (
            <Input as="select" label="Operator" value={op.id} onChange={pickOperator}>
              {ops.map((o) => <option key={o.id} value={o.id}>{o.legal_name}</option>)}
            </Input>
          )}
          <Input label="Kode buku" hint="Mis. IPL." value={code} maxLength={24} autoComplete="off" onChange={setCode} />
          {!custom && <p className={HINT}>{`Pajak bawaan dari profil operator: ${taxText(base)}.`}</p>}
          <Check
            label="Atur pajak sendiri"
            checked={Boolean(custom)}
            onChange={(x) => setCustom(x ? { ...base, ppn_rate_bp: String(base.ppn_rate_bp) } : null)}
          />
          {custom && <TaxFields tax={custom} onChange={setCustom} />}
          <ManagerError error={act.error} />
          <SubmitButton act={act} ready={Boolean(ready)}>
            <BookOpen size={17} aria-hidden="true" /> Simpan buku
          </SubmitButton>
        </form>
      )}
    </Step>
  );
}

const BLANK_TERM = { oid: "", bid: "", valid_from: "", valid_to: "", doc_type: "", doc_ref: "" };

/** `POST /estates/{eid}/terms`: ketentuan operator (operator + buku + masa berlaku + dokumen dasar). */
export function TermStep({ estate, done }) {
  const { ops, bookItems } = useOperatorsAndBooks(estate);
  const act = useManagerAction();
  const [v, setV] = useState(BLANK_TERM);
  const [notice, setNotice] = useState("");
  const set = (patch) => {
    setNotice("");
    setV((x) => ({ ...x, ...patch }));
  };
  const op = ops.find((o) => o.id === v.oid) || ops[0];
  const books = op ? bookItems.filter((b) => b.operator_id === op.id) : [];
  const book = books.find((b) => b.id === v.bid) || books[0];
  const datesOk = DATE_RE.test(v.valid_from) && (!v.valid_to || (DATE_RE.test(v.valid_to) && v.valid_to >= v.valid_from));
  const ready = op && book && datesOk && v.doc_type.trim() && v.doc_ref.trim();

  const submit = async (e) => {
    e.preventDefault();
    if (!ready) return;
    const body = {
      operator_id: op.id,
      book_id: book.id,
      valid_from: v.valid_from,
      basis_doc: { type: v.doc_type.trim(), ref: v.doc_ref.trim() },
      ...(v.valid_to ? { valid_to: v.valid_to } : {}),
    };
    const out = await act.run({ eid: estate.id, body }, body, (b, key) => createTerm(estate.id, b, key));
    if (out) {
      setV(BLANK_TERM);
      setNotice("Ketentuan operator disimpan.");
    }
  };

  return (
    <Step title="Ketentuan operator" done={done}>
      <p className={HINT}>Operator mana yang menagih kawasan ini, dengan buku apa, sejak kapan, dan berdasarkan dokumen apa.</p>
      {!books.length && <p className={HINT}>Buat buku untuk operator lebih dulu.</p>}
      {op && books.length > 0 && (
        <form onSubmit={submit} className="space-y-3" noValidate>
          {ops.length > 1 && (
            <Input as="select" label="Operator" value={op.id} onChange={(x) => set({ oid: x, bid: "" })}>
              {ops.map((o) => <option key={o.id} value={o.id}>{o.legal_name}</option>)}
            </Input>
          )}
          <Input as="select" label="Buku" value={book.id} onChange={(x) => set({ bid: x })}>
            {books.map((b) => <option key={b.id} value={b.id}>{b.code}</option>)}
          </Input>
          <Input type="date" label="Berlaku mulai" value={v.valid_from} onChange={(x) => set({ valid_from: x })} />
          <Input
            type="date"
            label="Berlaku sampai (opsional)"
            hint={v.valid_to && !datesOk ? "Tanggal berakhir tidak boleh sebelum tanggal mulai." : undefined}
            min={v.valid_from || undefined}
            value={v.valid_to}
            onChange={(x) => set({ valid_to: x })}
          />
          <Input label="Jenis dokumen dasar" hint="Mis. SK pengelola, perjanjian kerja sama." value={v.doc_type} maxLength={40} onChange={(x) => set({ doc_type: x })} />
          <Input label="Nomor dokumen dasar" value={v.doc_ref} maxLength={120} onChange={(x) => set({ doc_ref: x })} />
          <ManagerError error={act.error} />
          <Msg ok={notice} />
          <SubmitButton act={act} ready={Boolean(ready)}>
            <FileSignature size={17} aria-hidden="true" /> Simpan ketentuan
          </SubmitButton>
        </form>
      )}
    </Step>
  );
}

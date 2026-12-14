import React, { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useInfiniteQuery } from "@tanstack/react-query";
import { ChevronRight, Send, UsersRound } from "lucide-react";
import { FrostCard } from "../../../components/GlassCard";
import StatusChip from "../../../components/StatusChip";
import EmptyState from "../../../components/EmptyState";
import { tanggal } from "../../../lib/format";
import { STALE_MS } from "../../../lib/useLive";
import {
  createInviteBatch, listHouseholds, listInviteBatches, listPendingLinks, sendInviteBatch,
} from "../../../services/live/manager";
import { HOUSEHOLD_STATUS, statusOf } from "../ui";
import {
  EstatePicker, HINT, HOUSEHOLDS_PATH, Input, MGR, ManagerError, ManagerPage, QueryState, Step, SubmitButton,
  useChosenEstate, useManagerAction, useManagerQuery,
} from "./managerUi";
import HouseholdDetail, { SOURCE_LABELS } from "./HouseholdDetail";

const FILTERS = [
  ["", "Semua"],
  ["pending_activation", "Menunggu aktivasi"],
  ["active", "Aktif"],
  ["suspended", "Ditangguhkan"],
  ["ended", "Berakhir"],
];
const BATCH_STATUS = { draft: ["warn", "Draf"], sending: ["info", "Sedang dikirim"], sent: ["ok", "Terkirim"] };
const BATCH_OPEN = ["sending", "draft"];
const LINK_REASONS = {
  no_scope: "Unit belum masuk cakupan kawasan",
  no_party_phone: "Nomor HP pembeli kosong",
  conflict: "Bentrok dengan rumah tangga yang ada",
};

/**
 * Syarat `POST /invite-batches` (I-1): menunggu aktivasi dan tanpa undangan pemilik yang masih terbuka. Termasuk
 * rumah tangga backfill yang belum diundang dan rumah tangga yang undangan pemiliknya kedaluwarsa (72 jam).
 */
const invitable = (h) => h.status === "pending_activation" && !h.owner_invite_open;

/** Keterangan undangan pemilik rumah tangga yang menunggu aktivasi. */
function inviteNote(h) {
  if (h.status !== "pending_activation") return null;
  if (h.owner_invite_open) return "Undangan pemilik terkirim, menunggu diterima.";
  if (h.onboarding.source !== "bast_backfill" || h.onboarding.invite_batch_id) {
    return "Undangan pemilik sebelumnya tidak berlaku lagi.";
  }
  return null;
}

function HouseholdRow({ estate, h, checked, onToggle }) {
  const [tone, label] = statusOf(HOUSEHOLD_STATUS, h.status);
  return (
    <li className="flex items-start gap-3 p-3">
      <span className="flex h-[44px] w-6 flex-none items-center">
        {invitable(h) && (
          <input type="checkbox" className="h-5 w-5 accent-[color:var(--rdg-forest)]" aria-label={`Pilih ${h.unit_code}`} checked={checked} onChange={() => onToggle(h.id)} />
        )}
      </span>
      <div className="min-w-0 flex-1">
        <p className="m-0 text-[15px] font-semibold">{h.unit_code}</p>
        <p className={HINT}>{`${SOURCE_LABELS[h.onboarding.source] || h.onboarding.source} · IPL mulai ${h.ipl_start_period}`}</p>
        {inviteNote(h) && <p className={HINT}>{inviteNote(h)}</p>}
        <div className="mt-1.5"><StatusChip tone={tone}>{label}</StatusChip></div>
      </div>
      <Link
        to={`${HOUSEHOLDS_PATH}?kawasan=${encodeURIComponent(estate.id)}&rumah=${encodeURIComponent(h.id)}`}
        className="rdg-icon-btn rdg-icon-btn--light flex-none"
        aria-label={`Detail ${h.unit_code}`}
      >
        <ChevronRight size={18} aria-hidden="true" />
      </Link>
    </li>
  );
}

/**
 * Batch yang belum selesai (`sending` dulu, lalu `draft`) dibaca dari server, jadi tetap ada sesudah layar
 * ditinggal (T15-I1).
 */
async function openBatches(eid) {
  const pages = await Promise.all(BATCH_OPEN.map((status) => listInviteBatches(eid, { status })));
  return pages.flatMap((p) => p.items);
}

/** Jawaban aksi di kunjungan ini lebih dulu, lalu batch dari server; per id, `version` tertinggi menang. */
function mergeBatches(local, server) {
  const byId = new Map();
  [...local, ...server].forEach((b) => {
    const cur = byId.get(b.id);
    if (!cur || b.version > cur.version) byId.set(b.id, b);
  });
  return [...byId.values()];
}

/**
 * Satu batch undangan. Kirim dapat dilanjutkan: server mengundang rumah tangga yang belum diundang saja
 * (T9), jadi melanjutkan batch dari kunjungan lain memakai kunci baru. Coba lagi sesudah jawaban hilang
 * memakai kunci yang sama (`useManagerAction`).
 */
function BatchCard({ estate, batch, fresh, onSent }) {
  const act = useManagerAction();
  const [tone, label] = statusOf(BATCH_STATUS, batch.status);
  const send = async () => {
    const out = await act.run({ eid: estate.id, send: batch.id }, {}, (_b, key) => sendInviteBatch(estate.id, batch.id, key));
    if (out) onSent(out);
  };
  return (
    <Step title="Batch undangan">
      <StatusChip tone={tone}>{label}</StatusChip>
      <p className="m-0 text-[14px]">{`${batch.household_ids.length} rumah tangga`}</p>
      {batch.status === "sent" && <p className="m-0 text-[14px] font-semibold">{`${batch.sent_count} undangan terkirim`}</p>}
      <ManagerError error={act.error} />
      {batch.status !== "sent" && (
        <SubmitButton act={act} type="button" onClick={send}>
          <Send size={17} aria-hidden="true" /> {fresh ? "Kirim undangan" : "Lanjutkan kirim"}
        </SubmitButton>
      )}
    </Step>
  );
}

function PendingLinks({ estate }) {
  const links = useManagerQuery(["pending", estate.id], () => listPendingLinks(estate.id));
  const items = (links.data && links.data.items) || [];
  return (
    <Step title="Tautan tertunda">
      <p className={HINT}>BAST yang belum bisa menjadi rumah tangga. Lengkapi datanya di aplikasi staf; tautan diproses lagi saat cakupan baru dibuat.</p>
      {!links.data && <QueryState query={links} />}
      {links.data && !items.length && <p className={HINT}>Tidak ada tautan tertunda.</p>}
      {items.length > 0 && (
        <ul aria-label="Daftar tautan tertunda" className="m-0 list-none space-y-2 p-0 text-[14px]">
          {items.map((l) => (
            <li key={l.id}>
              <span className="font-semibold">{l.unit_code || "Unit tanpa kode"}</span>
              <span className="block text-[13px] text-[color:var(--rdg-muted)]">
                {[LINK_REASONS[l.reason] || l.reason, l.detail, tanggal(l.created_at)].filter(Boolean).join(" · ")}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Step>
  );
}

/** Daftar rumah tangga kawasan (filter status, kursor), pilihan backfill, dan batch undangan. */
function EstateHouseholds({ estate }) {
  const [status, setStatus] = useState("");
  const [selected, setSelected] = useState([]);
  const [mine, setMine] = useState([]); // jawaban buat/kirim di kunjungan ini
  const open = useManagerQuery(["batches", estate.id], () => openBatches(estate.id));
  const batches = mergeBatches(mine, open.data || []);
  const remember = (b) => setMine((xs) => [b, ...xs.filter((x) => x.id !== b.id)]);
  const create = useManagerAction();
  const page = useInfiniteQuery({
    queryKey: [MGR, "households", estate.id, status],
    queryFn: ({ pageParam }) => listHouseholds(estate.id, { status, cursor: pageParam }),
    initialPageParam: null,
    getNextPageParam: (last) => last.next_cursor || undefined,
    staleTime: STALE_MS,
  });
  const items = page.data ? page.data.pages.flatMap((p) => p.items) : [];
  const chosen = items.filter((h) => invitable(h) && selected.includes(h.id)).map((h) => h.id);
  const toggle = (id) => setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));

  const makeBatch = async () => {
    if (!chosen.length) return;
    const body = { household_ids: chosen };
    const out = await create.run({ eid: estate.id, body }, body, (b, key) => createInviteBatch(estate.id, b, key));
    if (out) {
      remember({ ...out, fresh: true });
      setSelected([]);
    }
  };

  return (
    <>
      <Step title="Daftar rumah tangga">
        <Input as="select" label="Status" value={status} onChange={(x) => { setStatus(x); setSelected([]); }}>
          {FILTERS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </Input>
        {!page.data && <QueryState query={{ error: page.error, refetch: page.refetch }} />}
        {page.data && !items.length && <EmptyState icon={UsersRound} title="Belum ada rumah tangga" />}
        {items.length > 0 && (
          <ul aria-label="Rumah tangga" className="m-0 list-none divide-y divide-[color:var(--rdg-line)] p-0">
            {items.map((h) => (
              <HouseholdRow key={h.id} estate={estate} h={h} checked={chosen.includes(h.id)} onToggle={toggle} />
            ))}
          </ul>
        )}
        {page.hasNextPage && (
          <button type="button" className="rdg-btn-ghost w-full" disabled={page.isFetchingNextPage} onClick={() => page.fetchNextPage()}>
            Muat lagi
          </button>
        )}
      </Step>
      <Step title="Undang rumah tangga data lama">
        <p className={HINT}>
          Rumah tangga dari BAST lama tidak diundang otomatis, dan undangan pemilik berlaku 72 jam. Centang rumah tangga
          yang belum punya undangan berlaku (termasuk yang undangannya kedaluwarsa), buat batch, lalu kirim.
        </p>
        <p className="m-0 text-[14px] font-semibold" aria-live="polite">{`${chosen.length} rumah tangga dipilih`}</p>
        <ManagerError error={create.error} />
        <SubmitButton act={create} ready={chosen.length > 0} type="button" onClick={makeBatch}>
          <Send size={17} aria-hidden="true" /> Buat batch undangan
        </SubmitButton>
        {open.error && <QueryState query={open} />}
      </Step>
      {batches.map((b) => (
        <BatchCard key={b.id} estate={estate} batch={b} fresh={Boolean(b.fresh) && b.status === "draft"} onSent={remember} />
      ))}
      <PendingLinks estate={estate} />
    </>
  );
}

/**
 * Admin kawasan yang bukan pemilik org tidak boleh membaca daftar kawasan (403, T15-I3). Kawasan diambil
 * dari `?kawasan=` pada tautan yang dibagikan pemilik org, atau dari ID yang ditempel di sini.
 */
function EstateById({ wanted, onOpen }) {
  const [eid, setEid] = useState(wanted || "");
  const id = eid.trim();
  const submit = (e) => {
    e.preventDefault();
    if (id) onOpen(id);
  };
  return (
    <Step title="Buka kawasan">
      <p className={HINT}>
        Daftar kawasan hanya untuk pemilik organisasi. Buka tautan kawasan dari pemilik organisasi, atau tempel ID kawasan di bawah.
      </p>
      <form onSubmit={submit} className="space-y-3" noValidate>
        <Input label="ID kawasan" value={eid} autoComplete="off" onChange={setEid} />
        <button type="submit" className="rdg-btn-primary w-full" disabled={!id || id === wanted}>Buka kawasan</button>
      </form>
    </Step>
  );
}

function HouseholdList() {
  const { estates, items, estate, choose, wanted, restricted } = useChosenEstate();
  const target = estate || (restricted && wanted ? { id: wanted } : null);
  return (
    <ManagerPage id="live-manager-households" title="Rumah tangga" estateId={target && target.id}>
      {!estates.data && !restricted && <QueryState query={estates} />}
      {restricted && <EstateById key={wanted || ""} wanted={wanted} onOpen={choose} />}
      {estates.data && items.length === 0 && (
        <FrostCard>
          <EmptyState title="Belum ada kawasan" body="Buat kawasan lebih dulu di Setup kawasan." />
        </FrostCard>
      )}
      <EstatePicker items={items} estate={estate} onChoose={choose} />
      {target && <EstateHouseholds key={target.id} estate={target} />}
    </ManagerPage>
  );
}

/** `/app/pengelola/rumah-tangga` (daftar) dan `?rumah={hid}` (detail). */
export default function HouseholdsAdmin() {
  const [params] = useSearchParams();
  const hid = params.get("rumah");
  return hid ? <HouseholdDetail key={hid} hid={hid} /> : <HouseholdList />;
}

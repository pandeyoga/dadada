import React from "react";
import { WifiOff } from "lucide-react";
import MobileShell from "../../components/MobileShell";
import Screen from "../../components/Screen";
import ScreenHeader from "../../components/ScreenHeader";
import Loading from "../../components/Loading";

/** Kerangka layar live: header terang, tanpa menu bawah demo. */
export function LivePage({ id, title, back, right, children }) {
  return (
    <MobileShell>
      <Screen id={id}>
        <ScreenHeader title={title} back={back} right={right} variant="light" />
        <div className="space-y-4 px-5 pb-10 pt-2">{children}</div>
      </Screen>
    </MobileShell>
  );
}

/** Memuat, atau galat kueri dengan tombol "Coba lagi". */
export function LoadState({ query }) {
  return (
    <div>
      <Loading error={query.error} />
      {query.error && (
        <button type="button" className="rdg-btn-ghost w-full" onClick={() => query.refetch()}>Coba lagi</button>
      )}
    </div>
  );
}

/**
 * Alasan tombol tulis nonaktif saat luring (§8.4). Tombol merujuknya lewat `aria-describedby={id}`.
 * Teks persis "Sedang luring": tidak ada yang diantrekan diam-diam.
 */
export function OfflineNote({ id, online }) {
  if (online) return null;
  return (
    <p id={id} role="status" className="m-0 flex items-center justify-center gap-1.5 text-[13px] font-semibold text-[color:var(--rdg-muted)]">
      <WifiOff size={15} aria-hidden="true" />
      <span>Sedang luring</span>
    </p>
  );
}

/** [nada StatusChip, label]. */
export const HOUSEHOLD_STATUS = {
  active: ["ok", "Aktif"],
  pending_activation: ["warn", "Menunggu aktivasi"],
  suspended: ["danger", "Ditangguhkan"],
  ended: ["neutral", "Berakhir"],
};

export const MEMBER_STATUS = {
  active: ["ok", "Aktif"],
  invited: ["warn", "Diundang"],
  revoked: ["neutral", "Dicabut"],
  expired: ["neutral", "Kedaluwarsa"],
};

export const statusOf = (table, status) => table[status] || ["neutral", status];

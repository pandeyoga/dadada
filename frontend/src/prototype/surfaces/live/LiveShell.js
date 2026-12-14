import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { QueryClientProvider } from "@tanstack/react-query";
import MobileShell from "../../components/MobileShell";
import Loading from "../../components/Loading";
import { getAccessToken, onSessionEnded } from "../../services/live/http";
import { DEVICE_KEY, refreshSession } from "../../services/live/auth";
import { messageFor } from "../../services/live/errors";
import { logout } from "../../services/api/session";
import { createLiveQueryClient } from "../../lib/useLive";
import { StepUpProvider } from "./StepUpSheet";

const LOGIN = "/app/masuk";
const DONE = { status: "done" };
const SessionContext = createContext(null);

const unauthenticated = (err) => Boolean(err && err.response && err.response.status === 401);

/** Perangkat ini pernah masuk (R15): hanya saat itu cookie refresh mungkin ada. */
function knownDevice() {
  try {
    return Boolean(window.localStorage.getItem(DEVICE_KEY));
  } catch (e) {
    return false;
  }
}

/**
 * Kerangka rute warga live: cache react-query sendiri, lembar *step-up*, dan sesi.
 * - Sesi berakhir (refresh ditolak, termasuk refresh awal) -> cache dibersihkan, ke `/app/masuk` (T14-a).
 * - Muat ulang halaman: token akses hanya di memori, jadi rute bersesi memulihkannya sekali lewat
 *   `POST /auth/refresh` (cookie HttpOnly) bila perangkat ini pernah masuk.
 */
export default function LiveShell({ children }) {
  const [client] = useState(createLiveQueryClient);
  const navigate = useNavigate();
  const nav = useRef(navigate);
  nav.current = navigate;
  const [boot, setBoot] = useState(() => (getAccessToken() || !knownDevice() ? DONE : { status: "pending" }));

  useEffect(
    () =>
      onSessionEnded(() => {
        client.clear();
        setBoot(DONE);
        nav.current(LOGIN, { replace: true });
      }),
    [client]
  );
  useEffect(() => () => client.clear(), [client]);

  const startBoot = useCallback(() => {
    setBoot({ status: "checking" });
    refreshSession().then(
      () => setBoot(DONE),
      (err) => setBoot(unauthenticated(err) ? DONE : { status: "error", error: messageFor(err) })
    );
  }, []);

  /**
   * Keluar. Berhasil (atau 401: sesi sudah berakhir) -> token dan cache dibuang, ke `/app/masuk`;
   * hasilnya "". Galat lain (luring, 5xx): perangkat belum dicabut, jadi tetap masuk dan hasilnya
   * pesan galat untuk ditampilkan.
   */
  const signOut = useCallback(async () => {
    try {
      await logout();
    } catch (err) {
      return messageFor(err.cause || err);
    }
    client.clear();
    setBoot(DONE);
    nav.current(LOGIN, { replace: true });
    return "";
  }, [client]);

  const session = useMemo(() => ({ boot, startBoot, signOut }), [boot, startBoot, signOut]);
  return (
    <QueryClientProvider client={client}>
      <SessionContext.Provider value={session}>
        <StepUpProvider>{children}</StepUpProvider>
      </SessionContext.Provider>
    </QueryClientProvider>
  );
}

export function useLiveSession() {
  return useContext(SessionContext);
}

/** Rute warga yang butuh sesi: token di memori, atau dipulihkan sekali; selain itu `/app/masuk`. */
export function RequireSession({ children }) {
  const { boot, startBoot } = useLiveSession();
  const token = getAccessToken();
  const needBoot = !token && boot.status === "pending";
  useEffect(() => {
    if (needBoot) startBoot();
  }, [needBoot, startBoot]);
  if (token) return children;
  if (boot.status === "done") return <Navigate to={LOGIN} replace />;
  return (
    <MobileShell>
      {boot.status === "error" ? (
        <div className="flex min-h-screen flex-col items-center justify-center gap-3 px-5 text-center">
          <p role="alert" className="m-0 text-[15px] font-semibold text-rdg-ink900">{boot.error}</p>
          <button type="button" className="rdg-btn-primary" onClick={startBoot}>Coba lagi</button>
        </div>
      ) : (
        <Loading />
      )}
    </MobileShell>
  );
}

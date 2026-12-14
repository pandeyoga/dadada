import React, { useEffect, useState } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import "@fontsource/plus-jakarta-sans/400.css";
import "@fontsource/plus-jakarta-sans/500.css";
import "@fontsource/plus-jakarta-sans/600.css";
import "@fontsource/plus-jakarta-sans/700.css";
import "@fontsource/plus-jakarta-sans/800.css";
import "./theme/rdg.css";
import "./theme/rdg-components.css";
import "./theme/rdg-controls.css";
import "./theme/rdg-security.css";
import "./theme/rdg-photo.css";
import screens from "./screens.json";
import { isPrototypeHost } from "./lib/host";
import { scrollToTop } from "./lib/scrollTop";
import { usePwaManifest } from "./lib/usePwaManifest";
import Placeholder from "./surfaces/Placeholder";
import Launcher from "./surfaces/demo/Launcher";
import Login from "./surfaces/demo/Login";
import BuyerHome from "./surfaces/buyer/BuyerHome";
import Progress from "./surfaces/buyer/Progress";
import PlotMap from "./surfaces/buyer/PlotMap";
import Payments from "./surfaces/buyer/Payments";
import PayItem from "./surfaces/buyer/PayItem";
import Kpr from "./surfaces/buyer/Kpr";
import Cancellation from "./surfaces/buyer/Cancellation";
import Documents from "./surfaces/buyer/Documents";
import BuyerAccount from "./surfaces/buyer/BuyerAccount";
import Referral from "./surfaces/buyer/Referral";
import Promo from "./surfaces/buyer/Promo";
import Welcome from "./surfaces/transition/Welcome";
import ResidentHome from "./surfaces/resident/ResidentHome";
import SecurityHome from "./surfaces/resident/security/SecurityHome";
import DoorLock from "./surfaces/resident/security/DoorLock";
import HomeCctv from "./surfaces/resident/security/HomeCctv";
import AreaSecurity from "./surfaces/resident/security/AreaSecurity";
import Gate from "./surfaces/resident/security/Gate";
import Guests from "./surfaces/resident/security/Guests";
import Sos from "./surfaces/resident/security/Sos";
import SosContacts from "./surfaces/resident/security/SosContacts";
import Bills from "./surfaces/resident/bills/Bills";
import BillHistory from "./surfaces/resident/bills/BillHistory";
import CashReport from "./surfaces/resident/bills/CashReport";
import TopUp from "./surfaces/resident/bills/TopUp";
import Community from "./surfaces/resident/community/Community";
import EventDetail from "./surfaces/resident/community/EventDetail";
import Groups from "./surfaces/resident/community/Groups";
import Polls from "./surfaces/resident/community/Polls";
import Market from "./surfaces/resident/community/Market";
import HomeServices from "./surfaces/resident/community/HomeServices";
import AllServices from "./surfaces/resident/care/AllServices";
import ReportIssue from "./surfaces/resident/care/ReportIssue";
import Warranty from "./surfaces/resident/care/Warranty";
import HomeDocuments from "./surfaces/resident/care/HomeDocuments";
import Renovation from "./surfaces/resident/care/Renovation";
import Facilities from "./surfaces/resident/care/Facilities";
import Energy from "./surfaces/resident/care/Energy";
import Notifications from "./surfaces/resident/Notifications";
import ResidentAccount from "./surfaces/resident/ResidentAccount";
import GuardHome from "./surfaces/satpam/GuardHome";
import SosAlert from "./surfaces/satpam/SosAlert";
import GuestScan from "./surfaces/satpam/GuestScan";
import GuardCctv from "./surfaces/satpam/GuardCctv";
import Patrol from "./surfaces/satpam/Patrol";
import ManagerHome from "./surfaces/manager/ManagerHome";
import IplAdmin from "./surfaces/manager/IplAdmin";
import TicketsAdmin from "./surfaces/manager/TicketsAdmin";
import AnnouncementsAdmin from "./surfaces/manager/AnnouncementsAdmin";
import CashAdmin from "./surfaces/manager/CashAdmin";
import SecurityAdmin from "./surfaces/manager/SecurityAdmin";
import VendorsAdmin from "./surfaces/manager/VendorsAdmin";
import PartnerRegister from "./surfaces/partner/PartnerRegister";
import PartnerHome from "./surfaces/partner/PartnerHome";
import PartnerCatalog from "./surfaces/partner/PartnerCatalog";
import PartnerReferrals from "./surfaces/partner/PartnerReferrals";
import PartnerCommission from "./surfaces/partner/PartnerCommission";
import ModeChooser from "./surfaces/ModeChooser";
import LiveShell, { RequireSession } from "./surfaces/live/LiveShell";
import LiveHome from "./surfaces/live/LiveHome";
import LiveMembers from "./surfaces/live/LiveMembers";
import LiveInvitations from "./surfaces/live/LiveInvitations";
import LiveUnavailable from "./surfaces/live/LiveUnavailable";
import EstateSetup from "./surfaces/live/manager/EstateSetup";
import HouseholdsAdmin from "./surfaces/live/manager/HouseholdsAdmin";
import ModeRibbon from "./components/ModeRibbon";
import Loading from "./components/Loading";
import { getState, resetState } from "./services/store";
import { createGuestPass } from "./services/api/security";
import { sendSos, acceptSos, resolveSos } from "./services/api/sos";
import { setPersona, simulateBast, setLocation, homePathFor } from "./services/demo/session";
import { getAppConfig, getMode, loadAppConfig, subscribeMode } from "./services/mode";
import { messageFor } from "./services/live/errors";

// Satu tempat pemetaan id layar -> komponen. Task berikutnya mengganti Placeholder.
const COMPONENTS = {
  U1: Launcher, U2: Login,
  P1: BuyerHome, P2: Progress, P3: PlotMap, P4: Payments, P5: PayItem, P6: Kpr,
  P7: Cancellation, P8: Documents, P9: BuyerAccount, P10: Referral, P11: Promo,
  T1: Welcome, W1: ResidentHome,
  W2: SecurityHome, W3: DoorLock, W4: HomeCctv, W5: AreaSecurity, W6: Gate, W7: Guests, W8: Sos, W9: SosContacts,
  W10: Bills, W11: BillHistory, W12: CashReport, W13: TopUp,
  W14: Community, W15: EventDetail, W16: Groups, W17: Polls, W18: Market, W19: HomeServices,
  W20: AllServices, W21: ReportIssue, W22: Warranty, W23: HomeDocuments, W24: Renovation, W25: Facilities, W26: Energy,
  W27: Notifications, W28: ResidentAccount,
  K1: ManagerHome, K2: IplAdmin, K3: TicketsAdmin, K4: AnnouncementsAdmin, K5: CashAdmin, K6: SecurityAdmin, K7: VendorsAdmin,
  M1: PartnerRegister, M2: PartnerHome, M3: PartnerCatalog, M4: PartnerReferrals, M5: PartnerCommission,
  S1: GuardHome, S2: SosAlert, S3: GuestScan, S4: GuardCctv, S5: Patrol,
};

// Rute dinamis (menggantikan path statis contoh di screens.json).
const DYNAMIC = {
  P5: "/app/pembeli/bayar/:itemId",
  P11: "/app/pembeli/promo/:id",
  W15: "/app/warga/komunitas/event/:id",
};

// Routes bersarang dicocokkan relatif terhadap induk "/app/*".
const rel = (p) => p.replace(/^\/app/, "") || "/";

function renderScreen(s) {
  const C = COMPONENTS[s.id];
  return C ? <C /> : <Placeholder id={s.id} title={s.title} />;
}

// Pemasangan yang berbarengan berbagi satu permintaan app-config. Setelah berhasil, konfigurasi
// ada di memori dan tidak dimuat lagi; setelah gagal, "Coba lagi" memuat ulang.
let configLoad = null;
function loadConfigOnce() {
  if (!configLoad) {
    configLoad = loadAppConfig().finally(() => {
      configLoad = null;
    });
  }
  return configLoad;
}

function useAppMode() {
  const [state, setState] = useState(() => ({ config: getAppConfig(), mode: getMode() }));
  const [error, setError] = useState(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let alive = true;
    const sync = () => {
      const config = getAppConfig();
      const mode = getMode();
      setState((s) => (s.config === config && s.mode === mode ? s : { config, mode }));
    };
    const off = subscribeMode(() => alive && sync());
    sync();
    if (!getAppConfig()) {
      setError(null);
      loadConfigOnce().catch((err) => alive && setError(err));
    }
    return () => {
      alive = false;
      off();
    };
  }, [attempt]);
  return { ...state, error, retry: () => setAttempt((n) => n + 1) };
}

function ConfigError({ error, onRetry }) {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-3 px-5 text-center">
      <p role="alert" className="m-0 text-[15px] font-semibold text-rdg-ink900">{messageFor(error)}</p>
      <button type="button" className="rdg-btn-primary" onClick={onRetry}>Coba lagi</button>
    </div>
  );
}

function DemoRoutes() {
  return (
    <Routes>
      {screens.map((s) => (
        <Route key={s.id} path={rel(DYNAMIC[s.id] || s.path)} element={renderScreen(s)} />
      ))}
      {/* /app (indeks) -> beranda menurut persona; belum masuk -> peluncur */}
      <Route path="/" element={<Navigate to={homePathFor(getState())} replace />} />
      <Route path="*" element={<Navigate to="/app/demo" replace />} />
    </Routes>
  );
}

// Rute live (perubahan legacy #7). Rute lain (termasuk rute demo) -> beranda live; belum masuk ->
// `/app/masuk` lewat penjaga sesi. `estate_enabled = false` -> semua rute warga "belum aktif" (§8.2).
// Layar pengelola (Task 15) memakai sesi staf (`apiClient`), bukan sesi warga: tanpa penjaga sesi warga
// dan tanpa gerbang `estate_enabled` di klien (server menjawab `estate_disabled` dengan pesannya sendiri).
function LiveRoutes({ estateEnabled }) {
  const resident = (element, { session = true } = {}) => {
    if (!estateEnabled) return <LiveUnavailable />;
    return session ? <RequireSession>{element}</RequireSession> : element;
  };
  return (
    <LiveShell>
      <Routes>
        <Route path={rel("/app/masuk")} element={resident(<Login />, { session: false })} />
        <Route path={rel("/app/warga")} element={resident(<LiveHome />)} />
        <Route path={rel("/app/warga/anggota")} element={resident(<LiveMembers />)} />
        <Route path={rel("/app/undangan")} element={resident(<LiveInvitations />)} />
        <Route path={rel("/app/pengelola/setup")} element={<EstateSetup />} />
        <Route path={rel("/app/pengelola/rumah-tangga")} element={<HouseholdsAdmin />} />
        <Route path="*" element={resident(<Navigate to="/app/warga" replace />, { session: false })} />
      </Routes>
    </LiveShell>
  );
}

export default function PrototypeApp({ hostname = window.location.hostname }) {
  const prototypeHost = isPrototypeHost(hostname);
  const { pathname } = useLocation();
  const { config, mode, error, retry } = useAppMode();
  // Demo hanya di host prototipe DAN bila server mengizinkan; selain itu live saja.
  const demoAllowed = Boolean(prototypeHost && config && config.demoAllowed);
  const view = config ? (demoAllowed ? mode : "live") : null;
  const demo = view === "demo";
  // Pindah layar → mulai dari atas.
  useEffect(() => { scrollToTop(); }, [pathname]);
  // Manifest PWA & warna tema prototipe selama terpasang (dikembalikan saat dilepas).
  usePwaManifest(prototypeHost);
  // Tuas untuk presenter/uji; hanya dalam mode demo.
  useEffect(() => {
    if (!demo) return undefined;
    const api = { reset: resetState, setPersona, simulateBast, setLocation, sendSos, createGuestPass, acceptSos, resolveSos };
    window.__rdgDemo = Object.assign(window.__rdgDemo || {}, api);
    return () => { delete window.__rdgDemo; };
  }, [demo]);
  let body;
  if (!config) body = error ? <ConfigError error={error} onRetry={retry} /> : <Loading />;
  else if (!view) body = <ModeChooser />;
  else body = demo ? <DemoRoutes /> : <LiveRoutes estateEnabled={config.estateEnabled} />;
  return (
    <div className="rdg font-rdg">
      {demoAllowed && view && <ModeRibbon mode={view} />}
      {body}
    </div>
  );
}

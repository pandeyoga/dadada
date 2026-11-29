// Klien endpoint operasi AI (peringatan anggaran, cek berkas KPR, analisis foto).
import api from "@/services/apiClient";
import { unwrap } from "../aiApi";

export const NOT_READY = "Fitur AI ini belum aktif";

/** true bila galat berarti fitur mati / backend belum tersedia. */
export const isUnavailable = (e) => {
  const st = e?.response?.status;
  return st === 404 || st === 501 || st === 502 || st === 503;
};

const listAlertsBy = async (projectId, status) =>
  unwrap(await api.get("/ai/budget-alerts", { params: { project_id: projectId, status } })) || [];
/** Peringatan aktif: status open + ack (resolved disembunyikan). */
export const listBudgetAlerts = async (projectId) => {
  const [open, ack] = await Promise.all([listAlertsBy(projectId, "open"), listAlertsBy(projectId, "ack")]);
  return [...open, ...ack];
};
export const ackBudgetAlert = async (id) => unwrap(await api.post(`/ai/budget-alerts/${id}/ack`, {}));
export const resolveBudgetAlert = async (id) => unwrap(await api.post(`/ai/budget-alerts/${id}/resolve`, {}));

export const listKprPrechecks = async (params) => unwrap(await api.get("/ai/kpr-precheck", { params })) || [];
export const runKprPrecheck = async ({ files, profile, leadId, customerId }) => {
  const fd = new FormData();
  files.forEach((f) => fd.append("files", f));
  fd.append("profile", profile);
  if (leadId) fd.append("lead_id", leadId);
  if (customerId) fd.append("customer_id", customerId);
  return unwrap(await api.post("/ai/kpr-precheck", fd, { headers: { "Content-Type": "multipart/form-data" } }));
};

export const listPhotoInsights = async (params) => unwrap(await api.get("/ai/photo-progress", { params })) || [];
export const analyzePhoto = async (logId) => unwrap(await api.post("/ai/photo-progress/analyze", { log_id: logId }));

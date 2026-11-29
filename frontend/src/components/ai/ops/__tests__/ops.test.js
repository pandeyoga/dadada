import "@testing-library/jest-dom";
import React from "react";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import BudgetAlertsPanel from "../BudgetAlertsPanel";
import KprPrecheckResult from "../KprPrecheckResult";
import PhotoInsightPanel from "../PhotoInsightPanel";
import AiCopilotPage from "@/pages/AiCopilotPage";
import * as ops from "../opsApi";
import * as aiApi from "../../aiApi";

jest.mock("../opsApi", () => ({
  listBudgetAlerts: jest.fn(), ackBudgetAlert: jest.fn(), resolveBudgetAlert: jest.fn(),
  isUnavailable: () => false, listPhotoInsights: jest.fn(),
}));
jest.mock("../../aiApi", () => ({
  friendlyError: () => "galat", getStatus: jest.fn(), getConversation: jest.fn(), listConversations: jest.fn(),
  createConversation: jest.fn(), deleteConversation: jest.fn(), approveAction: jest.fn(), rejectAction: jest.fn(),
}));
let mockCan = () => false;
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: { name: "A" }, can: (...a) => mockCan(...a) }) }));
jest.mock("@/components/ai/AiChat", () => (p) => <div data-testid="chat">{p.conversationId}</div>);
jest.mock("@/components/ai/AiSidebar", () => () => <div />);
jest.mock("@/components/ai/AiArtifactPanel", () => () => <div />);
jest.mock("sonner", () => ({ toast: { error: jest.fn() } }));

const alert = { id: "a1", item_name: "Pondasi", rule: "over_rab", severity: "tinggi", numbers: { rab: 100, realisasi: 120, pct: 120 }, explanation: "x", suggestion: "y", status: "open" };

test("BudgetAlertsPanel menyembunyikan tombol tanpa budget.update", async () => {
  mockCan = () => false;
  ops.listBudgetAlerts.mockResolvedValue([alert]);
  render(<BudgetAlertsPanel projectId="p1" />);
  expect(await screen.findByText("Pondasi")).toBeInTheDocument();
  expect(screen.queryByText("Tandai ditangani")).toBeNull();
});

test("BudgetAlertsPanel memanggil ack sekali meski diklik dua kali", async () => {
  mockCan = (res, act) => res === "budget" && act === "update";
  ops.listBudgetAlerts.mockResolvedValue([alert]);
  let resolve; ops.ackBudgetAlert.mockImplementation(() => new Promise((r) => { resolve = r; }));
  render(<BudgetAlertsPanel projectId="p1" />);
  const btn = await screen.findByText("Tandai ditangani");
  fireEvent.click(btn); fireEvent.click(btn);
  expect(ops.ackBudgetAlert).toHaveBeenCalledTimes(1);
  resolve({});
});

test("KprPrecheckResult menandai berkas kedaluwarsa", () => {
  render(<KprPrecheckResult result={{ status: "kurang", missing: [], needs_fix: ["KTP"], documents: [
    { jenis: "ktp", label: "KTP", terbaca: true, berlaku: false, berlaku_sampai: "2020-01-31", masalah: ["Masa berlaku sudah lewat"] },
    { jenis: "npwp", label: "NPWP", terbaca: true, berlaku: null, masalah: [] }] }} />);
  expect(screen.getByText("Tidak (lewat 2020-01-31)")).toBeInTheDocument();
  expect(screen.getByTestId("kpr-needs-fix")).toHaveTextContent("KTP");
  expect(screen.getByTestId("kpr-precheck-result")).toHaveTextContent("Status: Kurang");
});

test("KprPrecheckResult selalu menampilkan label tetap dan daftar kurang", () => {
  render(<KprPrecheckResult result={{ status: "kurang", missing: ["NPWP", "Slip gaji"], documents: [] }} />);
  expect(screen.getByText("Pemeriksaan awal, bukan keputusan bank")).toBeInTheDocument();
  expect(screen.getByTestId("kpr-missing")).toHaveTextContent("NPWP");
  expect(screen.getByTestId("kpr-missing")).toHaveTextContent("Slip gaji");
});

test("PhotoInsightPanel memakai aksi nyata: angka & status dari server", () => {
  const base = { stage_seen: "Dinding", progress_range: [45, 55], recorded_progress: 20, issues: [] };
  const { rerender } = render(<PhotoInsightPanel insight={base} />);
  expect(screen.queryByText("Setujui")).toBeNull();
  expect(screen.queryByText("Tolak")).toBeNull();
  const pending = { id: "ac1", status: "pending", progress: 80, recorded_at_proposal: 20 };
  rerender(<PhotoInsightPanel insight={{ ...base, action_id: "ac1", action: pending }} />);
  expect(screen.getByText("Setujui")).toBeInTheDocument();
  expect(screen.getByText("Tolak")).toBeInTheDocument();
  expect(screen.getByText("Progres: 20% -> 80%")).toBeInTheDocument();  // angka aksi, bukan rentang insight ini
  rerender(<PhotoInsightPanel insight={{ ...base, action_id: "ac1", action: { ...pending, status: "executed" } }} />);
  expect(screen.queryByText("Setujui")).toBeNull();
});

test("AiCopilotPage membuka percakapan dari ?c=", async () => {
  aiApi.getStatus.mockResolvedValue({});
  aiApi.listConversations.mockResolvedValue([]);
  aiApi.getConversation.mockResolvedValue({ id: "c42" });
  render(<MemoryRouter initialEntries={["/ai?c=c42"]}><AiCopilotPage /></MemoryRouter>);
  await waitFor(() => expect(aiApi.getConversation).toHaveBeenCalledWith("c42"));
  await waitFor(() => expect(screen.getByTestId("chat")).toHaveTextContent("c42"));
});

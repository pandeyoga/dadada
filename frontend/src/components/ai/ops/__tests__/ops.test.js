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
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: { name: "A" }, can: () => false }) }));
jest.mock("@/components/ai/AiChat", () => (p) => <div data-testid="chat">{p.conversationId}</div>);
jest.mock("@/components/ai/AiSidebar", () => () => <div />);
jest.mock("@/components/ai/AiArtifactPanel", () => () => <div />);
jest.mock("sonner", () => ({ toast: { error: jest.fn() } }));

const alert = { id: "a1", item_name: "Pondasi", rule: "over_rab", severity: "tinggi", numbers: { rab: 100, realisasi: 120, pct: 120 }, explanation: "x", suggestion: "y", status: "open" };

test("BudgetAlertsPanel memanggil ack sekali meski diklik dua kali", async () => {
  ops.listBudgetAlerts.mockResolvedValue([alert]);
  let resolve; ops.ackBudgetAlert.mockImplementation(() => new Promise((r) => { resolve = r; }));
  render(<BudgetAlertsPanel projectId="p1" />);
  const btn = await screen.findByText("Tandai ditangani");
  fireEvent.click(btn); fireEvent.click(btn);
  expect(ops.ackBudgetAlert).toHaveBeenCalledTimes(1);
  resolve({});
});

test("KprPrecheckResult selalu menampilkan label tetap dan daftar kurang", () => {
  render(<KprPrecheckResult result={{ status: "kurang", missing: ["NPWP", "Slip gaji"], documents: [] }} />);
  expect(screen.getByText("Pemeriksaan awal, bukan keputusan bank")).toBeInTheDocument();
  expect(screen.getByTestId("kpr-missing")).toHaveTextContent("NPWP");
  expect(screen.getByTestId("kpr-missing")).toHaveTextContent("Slip gaji");
});

test("PhotoInsightPanel menampilkan Setujui/Tolak hanya bila action_id", () => {
  const base = { stage_seen: "Dinding", progress_range: [45, 55], recorded_progress: 20, issues: [] };
  const { rerender } = render(<PhotoInsightPanel insight={base} />);
  expect(screen.queryByText("Setujui")).toBeNull();
  expect(screen.queryByText("Tolak")).toBeNull();
  rerender(<PhotoInsightPanel insight={{ ...base, action_id: "ac1" }} />);
  expect(screen.getByText("Setujui")).toBeInTheDocument();
  expect(screen.getByText("Tolak")).toBeInTheDocument();
});

test("AiCopilotPage membuka percakapan dari ?c=", async () => {
  aiApi.getStatus.mockResolvedValue({});
  aiApi.listConversations.mockResolvedValue([]);
  aiApi.getConversation.mockResolvedValue({ id: "c42" });
  render(<MemoryRouter initialEntries={["/ai?c=c42"]}><AiCopilotPage /></MemoryRouter>);
  await waitFor(() => expect(aiApi.getConversation).toHaveBeenCalledWith("c42"));
  await waitFor(() => expect(screen.getByTestId("chat")).toHaveTextContent("c42"));
});

import React from "react";
import { render, screen, fireEvent, waitFor, act } from "@testing-library/react";
import PortalLoginCodeButton from "../PortalLoginCodeButton";
import api from "@/services/apiClient";

let mockCan = () => true;
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ can: (...a) => mockCan(...a) }) }));
jest.mock("@/services/apiClient", () => ({ __esModule: true, default: { post: jest.fn() } }));
jest.mock("sonner", () => ({ toast: { error: jest.fn(), success: jest.fn() } }));

// Nilai uji dibangkitkan, bukan literal.
const CODE = String(Math.floor(10000000 + Math.random() * 89999999));

beforeEach(() => {
  mockCan = () => true;
  api.post.mockReset();
});

test("tersembunyi bila tidak punya izin portal_access:create", () => {
  mockCan = () => false;
  render(<PortalLoginCodeButton customerId="c1" />);
  expect(screen.queryByTestId("customer-portal-code-button")).toBeNull();
});

test("klik dua kali cepat memanggil API sekali; kode tampil lalu hilang saat dialog ditutup", async () => {
  let resolve;
  api.post.mockReturnValue(new Promise((r) => { resolve = r; }));
  render(<PortalLoginCodeButton customerId="c1" />);
  const btn = screen.getByTestId("customer-portal-code-button");
  fireEvent.click(btn);
  fireEvent.click(btn);
  expect(api.post).toHaveBeenCalledTimes(1);
  expect(api.post).toHaveBeenCalledWith("/customers/c1/portal-login-code");
  await act(async () => {
    resolve({ data: { data: { code: CODE, expires_at: "x", ttl_minutes: 10, login_with: "+628111" } } });
  });
  expect((await screen.findByTestId("customer-portal-code-value")).textContent).toBe(CODE);
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  await waitFor(() => expect(screen.queryByTestId("customer-portal-code-value")).toBeNull());
  expect(screen.queryByText(CODE)).toBeNull();
});

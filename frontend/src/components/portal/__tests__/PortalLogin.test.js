import React from "react";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import PortalLogin from "../PortalLogin";
import portalApi from "@/services/portalClient";

jest.mock("@/services/portalClient", () => ({ __esModule: true, default: { post: jest.fn() } }));
jest.mock("@/context/PortalAuthContext", () => ({
  usePortalAuth: () => ({ login: jest.fn(), endReason: null }),
  PORTAL_END_MESSAGE: {},
}));
jest.mock("sonner", () => ({ toast: { error: jest.fn(), success: jest.fn() } }));

test("tautan kode staf membuka input kode tanpa meminta OTP, dan kirim 8 digit tanpa spasi", async () => {
  portalApi.post.mockResolvedValue({ data: { token: "t", profile: {} } });
  render(<MemoryRouter><PortalLogin /></MemoryRouter>);
  fireEvent.change(screen.getByTestId("portal-identifier-input"), { target: { value: "ani@contoh.co.id" } });
  fireEvent.click(screen.getByTestId("portal-staff-code-link"));
  expect(portalApi.post).not.toHaveBeenCalled();
  const input = screen.getByTestId("portal-otp-input");
  fireEvent.change(input, { target: { value: "1234 5678" } });
  fireEvent.click(screen.getByTestId("portal-verify-otp-button"));
  await waitFor(() => expect(portalApi.post).toHaveBeenCalledWith(
    "/portal/auth/verify-otp", { identifier: "ani@contoh.co.id", code: "12345678" }));
});

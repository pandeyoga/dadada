import "@testing-library/jest-dom";
import React from "react";
import { render, screen, fireEvent } from "@testing-library/react";
import WaContactsTable from "../WaContactsTable";

jest.mock("@/services/apiClient", () => ({ __esModule: true, default: { post: jest.fn() } }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
// DataTable punya ujinya sendiri; di sini hanya isi selnya yang diperiksa.
jest.mock("@/components/patterns/DataTable", () => ({
  __esModule: true,
  default: ({ columns, rows, bulkActions }) => (
    <div>
      {rows.map((r) => columns.map((c) => <div key={r.id + c.key}>{c.render ? c.render(r) : r[c.key]}</div>))}
      {bulkActions.map((a) => <button key={a.key} type="button" onClick={() => a.onRun(rows, () => {})}>{a.label}</button>)}
    </div>
  ),
}));

const contact = (over) => ({ id: "k1", name: "Kontak Uji", phone: "+628120000001", source: "import", status: "captured",
  lead_id: null, lead_gone: false, ...over });
const show = (row, props) => render(<WaContactsTable rows={[row]} total={1} filters={{ status: "", q: "", dup: "" }}
  onFilters={() => {}} onRefresh={() => {}} canCreate onOpenLead={() => {}} {...props} />);

test("kontak yang lead-nya sudah dihapus bisa dijadikan lead lagi", () => {
  const onCapture = jest.fn();
  const row = contact({ lead_gone: true });
  show(row, { onCapture });
  expect(screen.getByText("Lead dihapus")).toBeInTheDocument();
  expect(screen.queryByTitle("Buka profil lead")).toBeNull();
  expect(screen.queryByTitle("Lewati")).toBeNull();
  fireEvent.click(screen.getByTitle("Jadikan lead"));
  fireEvent.click(screen.getByText("Jadikan lead (terpilih)…"));
  expect(onCapture.mock.calls).toEqual([[[row]], [[row]]]);
});

test("kontak yang lead-nya masih ada tidak punya tombol jadikan lead", () => {
  const onCapture = jest.fn();
  show(contact({ lead_id: "l1" }), { onCapture });
  expect(screen.getByText("Jadi lead")).toBeInTheDocument();
  expect(screen.getByTitle("Buka profil lead")).toBeInTheDocument();
  expect(screen.queryByTitle("Jadikan lead")).toBeNull();
  fireEvent.click(screen.getByText("Jadikan lead (terpilih)…"));
  expect(onCapture).not.toHaveBeenCalled();
});

test("kontak yang menunggu tetap bisa dijadikan lead atau dilewati", () => {
  show(contact({ status: "new" }), { onCapture: jest.fn() });
  expect(screen.getByTitle("Jadikan lead")).toBeInTheDocument();
  expect(screen.getByTitle("Lewati")).toBeInTheDocument();
});

test("tanpa izin membuat lead, tombolnya tidak tampil", () => {
  show(contact({ lead_gone: true }), { onCapture: jest.fn(), canCreate: false });
  expect(screen.queryByTitle("Jadikan lead")).toBeNull();
});

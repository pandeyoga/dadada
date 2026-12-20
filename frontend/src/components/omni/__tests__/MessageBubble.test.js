import "@testing-library/jest-dom";
import React from "react";
import { render, screen } from "@testing-library/react";
import MessageBubble from "../MessageBubble";

const msg = (media) => ({ direction: "in", body: "", created_at: "2026-12-20T03:00:00Z", media });

test("audio dengan transkrip menampilkan label dan teks", () => {
  render(<MessageBubble m={msg({ type: "audio", url: "/x.ogg", transcript: "kapan serah terima" })} />);
  const t = screen.getByTestId("msg-transcript");
  expect(t).toHaveTextContent("Transkrip otomatis · bisa keliru");
  expect(t).toHaveTextContent("“kapan serah terima”");
});

test("audio tanpa transkrip tidak menampilkan blok transkrip", () => {
  render(<MessageBubble m={msg({ type: "audio", url: "/x.ogg" })} />);
  expect(screen.queryByTestId("msg-transcript")).toBeNull();
});

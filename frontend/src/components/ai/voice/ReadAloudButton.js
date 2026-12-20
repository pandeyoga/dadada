import React, { useEffect, useRef, useState } from "react";
import { Volume2, Square } from "lucide-react";
import { pickIndonesianVoice, speak, stripMarkdown } from "./speech";

const hasSynth = () => typeof window !== "undefined" && !!window.speechSynthesis
  && typeof window.SpeechSynthesisUtterance === "function";

export default function ReadAloudButton({ text }) {
  const [voice, setVoice] = useState(() => (hasSynth() ? pickIndonesianVoice(window.speechSynthesis.getVoices()) : null));
  const [speaking, setSpeaking] = useState(false);
  const stopRef = useRef(null);
  const token = useRef(0);
  const selfStart = useRef(false);

  useEffect(() => {
    if (!hasSynth()) return undefined;
    const synth = window.speechSynthesis;
    const refresh = () => setVoice(pickIndonesianVoice(synth.getVoices()));
    synth.addEventListener?.("voiceschanged", refresh);
    refresh();
    return () => synth.removeEventListener?.("voiceschanged", refresh);
  }, []);

  useEffect(() => {
    const onOther = () => {
      if (selfStart.current) return;
      token.current += 1; stopRef.current = null; setSpeaking(false);
    };
    window.addEventListener("estora-tts-start", onOther);
    return () => {
      window.removeEventListener("estora-tts-start", onOther);
      if (stopRef.current) { stopRef.current(); stopRef.current = null; }
    };
  }, []);

  const clean = stripMarkdown(text);
  if (!hasSynth() || !voice || !clean) return null;

  const toggle = () => {
    if (speaking) {
      token.current += 1;
      stopRef.current?.(); stopRef.current = null; setSpeaking(false);
      return;
    }
    const mine = ++token.current;
    selfStart.current = true;
    try {
      stopRef.current = speak(clean, voice, () => {
        if (token.current === mine) { stopRef.current = null; setSpeaking(false); }
      });
    } finally { selfStart.current = false; }
    setSpeaking(true);
  };

  return (
    <button type="button" onClick={toggle} aria-pressed={speaking}
      className="inline-flex min-h-[32px] items-center gap-1.5 rounded-[10px] border border-[#DDE7E3] bg-white px-2.5 text-[13px] text-[#2B4744] hover:bg-[#EEF3F1]">
      {speaking ? <Square className="h-3.5 w-3.5" aria-hidden="true" /> : <Volume2 className="h-4 w-4" aria-hidden="true" />}
      {speaking ? "Berhenti" : "Bacakan"}
    </button>
  );
}

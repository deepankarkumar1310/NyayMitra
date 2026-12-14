import { useEffect, useRef, useState } from "react";
import { HELPLINES } from "./i18n.js";

const synth = typeof window !== "undefined" ? window.speechSynthesis : undefined;

function useVoices() {
  const [voices, setVoices] = useState(() => synth?.getVoices() || []);
  useEffect(() => {
    if (!synth) return undefined;
    const update = () => setVoices(synth.getVoices());
    synth.addEventListener?.("voiceschanged", update);
    return () => synth.removeEventListener?.("voiceschanged", update);
  }, []);
  return voices;
}

function pickVoice(voices, locale) {
  const lang = locale.slice(0, 2).toLowerCase();
  const norm = (v) => v.lang.replace("_", "-").toLowerCase();
  return (
    voices.find((v) => norm(v) === locale.toLowerCase()) ||
    voices.find((v) => norm(v).startsWith(lang)) ||
    null
  );
}

/** Text that is read aloud / shared: summary, then the numbered steps. */
function answerLines(answer, t) {
  const lines = [answer.summary];
  if (answer.not_found) lines.push(t.notFound);
  lines.push(t.steps);
  answer.steps.forEach((s, i) => lines.push(`${i + 1}. ${s}`));
  if (answer.document_findings?.length) {
    lines.push(t.findings);
    answer.document_findings.forEach((f) => lines.push(f));
  }
  return lines.filter(Boolean);
}

/** 🔊 Reads the answer aloud with the phone's own text-to-speech (free, offline-capable). */
export function ReadAloud({ answer, t }) {
  const voices = useVoices();
  const [speaking, setSpeaking] = useState(false);
  const token = useRef(0);

  // Stop when the answer or language changes, or the card goes away.
  useEffect(() => {
    token.current += 1;
    synth?.cancel();
    setSpeaking(false);
    return () => synth?.cancel();
  }, [answer, t.locale]);

  if (!synth) return null;
  const voice = pickVoice(voices, t.locale);
  const noVoice = voices.length > 0 && !voice;

  function start() {
    synth.cancel();
    const run = ++token.current;
    const lines = answerLines(answer, t);
    // One utterance per line: Chrome cuts off long utterances after ~15 s.
    lines.forEach((line, i) => {
      const u = new SpeechSynthesisUtterance(line);
      u.lang = t.locale;
      if (voice) u.voice = voice;
      u.rate = 0.95;
      if (i === lines.length - 1) u.onend = () => run === token.current && setSpeaking(false);
      u.onerror = () => run === token.current && setSpeaking(false);
      synth.speak(u);
    });
    setSpeaking(true);
  }

  function stop() {
    token.current += 1;
    synth.cancel();
    setSpeaking(false);
  }

  return (
    <>
      <button type="button" className={`tool ${speaking ? "on" : ""}`} onClick={speaking ? stop : start}>
        {speaking ? `⏹ ${t.stopListen}` : `🔊 ${t.listen}`}
      </button>
      {noVoice && <span className="muted small">{t.noVoice}</span>}
    </>
  );
}

/** Opens WhatsApp with the answer, official links and helplines, ready to forward. */
export function ShareWhatsApp({ answer, t }) {
  function share() {
    const parts = [`*⚖️ ${t.shareIntro}*`, "", `*${t.summary}:* ${answer.summary}`];
    if (answer.not_found) parts.push(t.notFound);
    parts.push("", `*${t.steps}:*`, ...answer.steps.map((s, i) => `${i + 1}. ${s}`));
    if (answer.sources?.length) {
      parts.push("", `*${t.sources}:*`, ...answer.sources.map((s) => `${s.name}: ${s.url}`));
    }
    parts.push(
      "",
      `*${t.helplines}:*`,
      ...HELPLINES.slice(0, 4).map((h) => `📞 ${t.hl[h.key]}: ${h.number}`),
      "",
      `NyayMitra: ${window.location.origin}`
    );
    const url = `https://wa.me/?text=${encodeURIComponent(parts.join("\n"))}`;
    window.open(url, "_blank", "noopener");
  }

  return (
    <button type="button" className="tool whatsapp" onClick={share}>
      <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
        <path
          fill="currentColor"
          d="M12 2a10 10 0 0 0-8.6 15.1L2 22l5-1.3A10 10 0 1 0 12 2Zm0 18.2a8.2 8.2 0 0 1-4.2-1.1l-.3-.2-3 .8.8-2.9-.2-.3A8.2 8.2 0 1 1 12 20.2Zm4.5-6.1c-.2-.1-1.5-.7-1.7-.8s-.4-.1-.6.1-.7.8-.8 1-.3.2-.5.1a6.7 6.7 0 0 1-3.3-2.9c-.3-.4.3-.4.7-1.3a.5.5 0 0 0 0-.4l-.8-1.8c-.2-.5-.4-.4-.6-.4h-.5a1 1 0 0 0-.7.3 3 3 0 0 0-.9 2.2 5.2 5.2 0 0 0 1.1 2.7 11.8 11.8 0 0 0 4.5 4c1.7.7 2.3.8 3.2.6a2.6 2.6 0 0 0 1.7-1.2 2.1 2.1 0 0 0 .2-1.2c-.1-.1-.3-.2-.5-.3Z"
        />
      </svg>
      {t.share}
    </button>
  );
}

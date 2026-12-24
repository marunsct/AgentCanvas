/** Voice on the share link's chat page (COMP-12), when the builder switched it on: the browser's own speech
 * recognition turns what a visitor says into the message box's text, and its speech synthesis reads answers aloud.
 * Nothing new is sent to AgentCanvas: the page sends text as before. Browsers differ: Chrome, Edge and Safari
 * recognise speech (and may send the recording to their maker's service to do it), Firefox does not; every current
 * browser reads aloud, on the device. Where a browser cannot, the buttons are simply not shown. */
import { useCallback, useEffect, useRef, useState } from "react";

/** The part of the Web Speech API's SpeechRecognition this page uses (not in TypeScript's DOM types). */
export interface Recognition {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  maxAlternatives: number;
  onresult: ((e: { resultIndex: number; results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}
type RecognitionCtor = new () => Recognition;

export function recognitionCtor(w: Window = window): RecognitionCtor | null {
  const any = w as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor };
  return any.SpeechRecognition ?? any.webkitSpeechRecognition ?? null;
}

export function canReadAloud(w: Window = window): boolean {
  return "speechSynthesis" in w && typeof (w as unknown as { SpeechSynthesisUtterance?: unknown }).SpeechSynthesisUtterance === "function";
}

/** What the visitor's browser says when listening fails, in plain words. */
export function listenError(code: string): string {
  if (code === "not-allowed" || code === "service-not-allowed") return "The microphone is not allowed. Allow it in your browser's site settings to speak.";
  if (code === "no-speech") return "Nothing was heard. Try again, a little closer to the microphone.";
  if (code === "audio-capture") return "No microphone was found.";
  if (code === "network") return "Your browser's speech service could not be reached.";
  return "Speaking did not work in this browser. Type your message instead.";
}

/** Text a person would want read: Markdown marks and links' addresses left out. */
export function speakable(text: string): string {
  return text
    .replace(/```[\s\S]*?```/g, " (code) ")
    .replace(/!\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/[*_`#>|~]+/g, " ")
    .replace(/https?:\/\/\S+/g, "a link")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 4000);
}

/** Listening: `start` asks the browser to listen (it asks the visitor for the microphone the first time); what is
 * heard so far goes to `onText`, and the whole of it once they stop. */
export function useListening(onText: (text: string, final: boolean) => void, lang: string) {
  const Ctor = recognitionCtor();
  const [listening, setListening] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const rec = useRef<Recognition | null>(null);
  const said = useRef(onText);
  said.current = onText;

  const stop = useCallback(() => { rec.current?.stop(); }, []);
  const start = useCallback(() => {
    if (!Ctor || rec.current) return;
    const r = new Ctor();
    r.lang = lang;
    r.interimResults = true;
    r.continuous = false;
    r.maxAlternatives = 1;
    let text = "";
    r.onresult = (e) => {
      let interim = "";
      let finished = "";
      for (let i = 0; i < e.results.length; i++) {
        const result = e.results[i];
        if (result.isFinal) finished += result[0].transcript;
        else interim += result[0].transcript;
      }
      text = (finished + interim).trim();
      said.current(text, false);
    };
    r.onerror = (e) => { if (e.error !== "aborted") setError(listenError(e.error)); };
    r.onend = () => {
      rec.current = null;
      setListening(false);
      if (text) said.current(text, true);
    };
    setError(null);
    rec.current = r;
    try {
      r.start();
      setListening(true);
    } catch {
      rec.current = null;
      setError(listenError("start"));
    }
  }, [Ctor, lang]);

  useEffect(() => () => { rec.current?.abort(); }, []); // leaving the page stops the microphone
  return { supported: Boolean(Ctor), listening, error, start, stop };
}

/** Reading answers aloud, while the visitor has it on (kept for the page's lifetime only). */
export function useReadAloud(lang: string) {
  const supported = canReadAloud();
  const [on, setOn] = useState(false);
  const cancel = useCallback(() => { if (supported) window.speechSynthesis.cancel(); }, [supported]);
  const read = useCallback((text: string) => {
    if (!supported || !on) return;
    const words = speakable(text);
    if (!words) return;
    window.speechSynthesis.cancel(); // the newest answer, not a queue of old ones
    const u = new SpeechSynthesisUtterance(words);
    u.lang = lang;
    window.speechSynthesis.speak(u);
  }, [supported, on, lang]);
  const toggle = useCallback(() => { setOn((v) => { if (v && supported) window.speechSynthesis.cancel(); return !v; }); }, [supported]);
  useEffect(() => cancel, [cancel]);
  return { supported, on, toggle, read, cancel };
}

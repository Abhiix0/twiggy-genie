"use client";

import { useEffect, useRef, useState } from "react";

type RecognitionResult = { isFinal: boolean; 0: { transcript: string } };
type Recognition = {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((event: { results: ArrayLike<RecognitionResult> }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
};
type SpeechWindow = Window & {
  SpeechRecognition?: new () => Recognition;
  webkitSpeechRecognition?: new () => Recognition;
};

const recognitionErrors: Record<string, string> = {
  "not-allowed": "Microphone permission was denied. You can still type.",
  "service-not-allowed": "This browser did not allow speech recognition. You can still type.",
  "audio-capture": "No microphone was available. Check your device or type your request.",
  "no-speech": "No speech was detected. Try again or type your request.",
  network: "Speech recognition lost its connection. Try again or type your request.",
  aborted: "Listening stopped. You can still type.",
  "language-not-supported": "The selected recognition language is unavailable in this browser.",
};

function abortRecognition(recorder: Recognition | null) {
  try { recorder?.abort(); }
  catch { /* The browser already closed this recognition session. */ }
}

export function spokenText(text: string) {
  const reply = text.trim();
  const safe = [
    "Here is the current cart.", "Yeh aapka cart hai.", "Your cart is empty.",
    "These dishes match your filters. Check the listed allergens and ETA.",
    "Yeh dishes aapke filters mein fit hoti hain. Listed allergens aur delivery ETA dekhiye.",
    "Should I exclude peanuts, tree nuts, or both?", "Peanuts, tree nuts ya dono exclude karun?",
    "I added the selected recommendation to your cart.", "Yeh dish aapke cart mein add kar di.",
    "I updated the quantity. Review the cart total and delivery estimate.",
    "Quantity update ho gayi. Cart total aur delivery ETA dekhiye.",
    "Review this exact quote. Say yes or approve it to place the order.",
    "Is quote ko check karein. Order place karne ke liye approve karein.",
    "For a spoken request, use the visible approval button to place the order.",
    "Is voice request ke liye, order place karne se pehle visible approval button use karein.",
  ];
  const amount = /^Your default food budget is ₹[\d,]+\.\d{2} per order\.$/;
  const lifecycle = /^(?:The current order status is |Your simulated order was placed\. Current status is |Aapke order ka status )(PLACED|ACCEPTED|PREPARING|OUT_FOR_DELIVERY|DELIVERED|CANCELLED)(?: hai)?\.$/;
  if (!reply) return "";
  if (!safe.includes(reply) && !amount.test(reply) && !lifecycle.test(reply)) {
    return "Your reply is ready. Read the conversation for details.";
  }
  return reply.replace(/_/g, " ").replace(/₹([\d,]+)(?:\.(\d{1,2}))?/g, (_, rupees: string, decimals?: string) => {
      const paise = Number((decimals ?? "").padEnd(2, "0"));
      return `${rupees.replaceAll(",", "")} rupees${paise ? ` and ${paise} paise` : ""}`;
    });
}

export function useGenieSpeech(accept: (text: string) => void) {
  const [language, setLanguage] = useState<"en-IN" | "hi-IN">("en-IN");
  const [activity, setActivity] = useState<"idle" | "listening" | "finishing">("idle");
  const [interim, setInterim] = useState("");
  const [message, setMessage] = useState("");
  const [enabled, setEnabled] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const mic = useRef<Recognition | null>(null);
  const utterance = useRef<SpeechSynthesisUtterance | null>(null);

  useEffect(() => () => {
    const recorder = mic.current;
    mic.current = null;
    abortRecognition(recorder);
    if (utterance.current) {
      utterance.current = null;
      window.speechSynthesis.cancel();
    }
  }, []);

  function stopSpeaking() {
    if (utterance.current) {
      utterance.current = null;
      window.speechSynthesis.cancel();
    }
    setSpeaking(false);
  }

  function cancelListening() {
    const recorder = mic.current;
    mic.current = null;
    abortRecognition(recorder);
    setActivity("idle");
    setInterim("");
    setMessage("");
  }

  function listen() {
    if (mic.current) return;
    const browser = window as SpeechWindow;
    const Recognition = browser.SpeechRecognition ?? browser.webkitSpeechRecognition;
    if (!Recognition) {
      setMessage("Microphone transcription is unavailable in this browser. You can still type.");
      return;
    }
    stopSpeaking();
    let final = "";
    try {
      const recorder = new Recognition();
      mic.current = recorder;
      recorder.lang = language;
      recorder.continuous = false;
      recorder.interimResults = true;
      recorder.onresult = (event) => {
        if (mic.current !== recorder) return;
        const results = Array.from(event.results);
        final = results.filter((part) => part.isFinal).map((part) => part[0].transcript.trim()).join(" ");
        setInterim(results.map((part) => part[0].transcript.trim()).join(" ").slice(0, 2000));
      };
      recorder.onerror = (event) => {
        if (mic.current !== recorder) return;
        cancelListening();
        setMessage(recognitionErrors[event.error] ?? "Listening interrupted. Try again or type your request.");
      };
      recorder.onend = () => {
        if (mic.current !== recorder) return;
        mic.current = null;
        setActivity("idle");
        setInterim("");
        if (final) {
          accept(final.slice(0, 2000));
          setMessage("Review the transcript, then send when you’re ready.");
        } else {
          setMessage(recognitionErrors["no-speech"]);
        }
      };
      setMessage("");
      setActivity("listening");
      recorder.start();
    } catch {
      cancelListening();
      setMessage("Listening could not start. You can still type.");
    }
  }

  function finishListening() {
    if (!mic.current) return;
    setActivity("finishing");
    try { mic.current.stop(); }
    catch { cancelListening(); }
  }

  function speak(text: string, source?: string) {
    if (mic.current || !window.speechSynthesis || !window.SpeechSynthesisUtterance) return;
    const content = spokenText(text);
    if (!content) return;
    stopSpeaking();
    const player = new SpeechSynthesisUtterance(content);
    player.lang = /\b(aap|mujhe|chahiye|dikhao|karun|nahi|khana)\b|[\u0900-\u097f]/i.test(text + " " + (source ?? ""))
      ? "hi-IN" : "en-IN";
    const voices = window.speechSynthesis.getVoices().filter((voice) => voice.localService);
    const voice = voices.find((item) => item.lang === player.lang) ??
      voices.find((item) => item.lang.startsWith(player.lang.slice(0, 2)));
    if (voice) player.voice = voice;
    const ended = () => {
      if (utterance.current !== player) return;
      utterance.current = null;
      setSpeaking(false);
    };
    player.onend = ended;
    player.onerror = ended;
    utterance.current = player;
    setSpeaking(true);
    window.speechSynthesis.speak(player);
  }

  function togglePlayback() {
    if (!window.speechSynthesis || !window.SpeechSynthesisUtterance) {
      setMessage("Spoken replies are unavailable in this browser.");
      return;
    }
    if (enabled) stopSpeaking();
    setEnabled(!enabled);
  }

  return { language, setLanguage, activity, interim, message, enabled, speaking,
    listen, finishListening, cancelListening, speak, stopSpeaking, togglePlayback };
}

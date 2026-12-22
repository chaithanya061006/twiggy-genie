/**
 * Browser Web Speech API helpers (zero paid APIs, zero server audio uploads).
 * Note: SpeechRecognition in Chrome/Edge may route audio through the browser provider's
 * speech recognition service. We never record, store, or transmit raw audio ourselves.
 */

export const VOICE_LANGUAGES = [
  { code: 'en-IN', label: 'English (IN)', shortLabel: 'EN' },
  { code: 'hi-IN', label: 'हिन्दी / Hinglish (IN)', shortLabel: 'HI' },
];

export function getSpeechRecognitionConstructor() {
  if (typeof window === 'undefined') return null;
  return window.SpeechRecognition || window.webkitSpeechRecognition || null;
}

export function isSpeechRecognitionSupported() {
  return Boolean(getSpeechRecognitionConstructor());
}

export function isSpeechSynthesisSupported() {
  return typeof window !== 'undefined' && 'speechSynthesis' in window && typeof window.SpeechSynthesisUtterance !== 'undefined';
}

/**
 * Strip markdown, raw JSON blocks, URLs, tool traces, and technical symbols so TTS reads
 * natural conversational prose aloud.
 */
export function stripForSpeech(rawText) {
  if (!rawText) return '';
  let text = String(rawText);

  // Remove fenced code blocks (often JSON or tool payloads)
  text = text.replace(/```[\s\S]*?```/g, ' ');
  // Remove inline JSON objects/arrays that look like structured payloads
  text = text.replace(/\{[^{}]{12,}\}/g, ' ');
  // Remove URLs
  text = text.replace(/https?:\/\/\S+/gi, ' ');
  // Replace markdown links [label](url) with just label
  text = text.replace(/\[([^\]]+)\]\([^)]+\)/g, '$1');
  // Remove inline code backticks while preserving readable text (skip bare UUIDs)
  text = text.replace(/`([^`]+)`/g, (_match, inner) => {
    if (/^[0-9a-f-]{24,}$/i.test(inner.trim())) return '';
    return inner;
  });
  // Strip bare UUIDs and confirmation hashes
  text = text.replace(/\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b/gi, '');
  // Replace ₹ with spoken rupees
  text = text.replace(/₹\s*(\d[\d,]*)/g, '$1 rupees');
  // Remove markdown headings, emphasis, blockquotes, bullets, pipe chars
  text = text
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/\*{1,3}([^*]+)\*{1,3}/g, '$1')
    .replace(/_{1,2}([^_]+)_{1,2}/g, '$1')
    .replace(/^\s*[-*•>]\s+/gm, '')
    .replace(/[|`~#*_]+/g, ' ');
  // Collapse whitespace
  text = text.replace(/\s+/g, ' ').trim();
  return text;
}

/**
 * Select the best available voice for the requested language (`en-IN` or `hi-IN`).
 * Falls back gracefully to English/Hindi/default voice if exact locale is missing.
 */
export function pickPreferredVoice(voices, preferredLang = 'en-IN') {
  if (!Array.isArray(voices) || voices.length === 0) return null;
  const target = (preferredLang || 'en-IN').toLowerCase();
  const baseLang = target.split('-')[0];

  const exact = voices.find((v) => v.lang?.toLowerCase() === target);
  if (exact) return exact;

  // Prefer Indian regional voice for English/Hindi
  const indiaMatch = voices.find(
    (v) => v.lang?.toLowerCase().startsWith(baseLang) && v.lang?.toLowerCase().includes('in')
  );
  if (indiaMatch) return indiaMatch;

  const sameBase = voices.find((v) => v.lang?.toLowerCase().startsWith(baseLang));
  if (sameBase) return sameBase;

  if (baseLang !== 'en') {
    const enIn = voices.find((v) => v.lang?.toLowerCase() === 'en-in');
    if (enIn) return enIn;
    const enAny = voices.find((v) => v.lang?.toLowerCase().startsWith('en'));
    if (enAny) return enAny;
  }

  return voices.find((v) => v.default) || voices[0];
}

/**
 * Detect whether text contains Devanagari characters to automatically choose a Hindi voice.
 */
export function detectSpeechLang(text, fallbackLang = 'en-IN') {
  if (/[\u0900-\u097F]/.test(String(text || ''))) {
    return 'hi-IN';
  }
  return fallbackLang || 'en-IN';
}

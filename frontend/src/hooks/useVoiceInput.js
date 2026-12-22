import { useCallback, useEffect, useRef, useState } from 'react';
import { getSpeechRecognitionConstructor } from '../utils/speech';

/**
 * Hook wrapping browser Web Speech API (SpeechRecognition / webkitSpeechRecognition).
 * - Requests mic permission ONLY when user invokes startListening().
 * - Never records, saves, or uploads raw audio.
 * - Never auto-submits or confirms orders; only populates editable transcript text.
 */
export function useVoiceInput({ defaultLang = 'en-IN', onTranscript } = {}) {
  const [supported] = useState(() => Boolean(getSpeechRecognitionConstructor()));
  const [lang, setLang] = useState(defaultLang);
  const [status, setStatus] = useState('idle'); // 'idle' | 'listening' | 'processing' | 'error'
  const [interimTranscript, setInterimTranscript] = useState('');
  const [error, setError] = useState('');

  const recognitionRef = useRef(null);
  const cancelledRef = useRef(false);
  const finalBufferRef = useRef('');
  const onTranscriptRef = useRef(onTranscript);

  useEffect(() => {
    onTranscriptRef.current = onTranscript;
  }, [onTranscript]);

  const cleanup = useCallback(() => {
    const rec = recognitionRef.current;
    if (rec) {
      rec.onstart = null;
      rec.onresult = null;
      rec.onerror = null;
      rec.onend = null;
      recognitionRef.current = null;
    }
  }, []);

  useEffect(() => {
    return () => {
      cancelledRef.current = true;
      try {
        recognitionRef.current?.abort();
      } catch {
        // ignore abort errors during unmount
      }
      cleanup();
    };
  }, [cleanup]);

  const startListening = useCallback(() => {
    const SpeechRecognitionCtor = getSpeechRecognitionConstructor();
    if (!SpeechRecognitionCtor) {
      setStatus('error');
      setError('Voice input is not supported in this browser. Try Chrome or Edge, or type below.');
      return;
    }

    if (recognitionRef.current) {
      try {
        recognitionRef.current.abort();
      } catch {
        // ignore
      }
      cleanup();
    }

    cancelledRef.current = false;
    finalBufferRef.current = '';
    setInterimTranscript('');
    setError('');
    setStatus('listening');

    const recognition = new SpeechRecognitionCtor();
    recognition.lang = lang;
    recognition.continuous = false;
    recognition.interimResults = true;
    recognition.maxAlternatives = 1;

    recognition.onstart = () => {
      setStatus('listening');
    };

    recognition.onresult = (event) => {
      if (cancelledRef.current) return;
      let interim = '';
      let finalChunk = '';

      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const result = event.results[i];
        const phrase = result[0]?.transcript || '';
        if (result.isFinal) {
          finalChunk += phrase;
        } else {
          interim += phrase;
        }
      }

      if (finalChunk) {
        finalBufferRef.current = `${finalBufferRef.current} ${finalChunk}`.trim();
        onTranscriptRef.current?.(finalChunk.trim(), { isFinal: true, fullText: finalBufferRef.current });
      }
      setInterimTranscript(interim.trim());
    };

    recognition.onerror = (event) => {
      if (cancelledRef.current) return;
      const code = event?.error || 'unknown';
      if (code === 'not-allowed' || code === 'service-not-allowed') {
        setError('Microphone permission was denied. Please allow access or type your message.');
      } else if (code === 'no-speech') {
        setError('No speech detected. Please try again.');
      } else if (code === 'audio-capture') {
        setError('No microphone found on this device.');
      } else if (code === 'network') {
        setError('Browser speech service could not be reached. Please type instead.');
      } else if (code === 'aborted') {
        setStatus('idle');
        return;
      } else {
        setError(`Voice recognition error (${code}). You can type your message instead.`);
      }
      setStatus('error');
    };

    recognition.onend = () => {
      cleanup();
      setInterimTranscript('');
      if (cancelledRef.current) {
        setStatus('idle');
        return;
      }
      setStatus((prev) => (prev === 'error' ? 'error' : 'idle'));
    };

    recognitionRef.current = recognition;
    try {
      recognition.start();
    } catch {
      cleanup();
      setStatus('error');
      setError('Could not start voice recognition. Please try again.');
    }
  }, [lang, cleanup]);

  const stopListening = useCallback(() => {
    if (!recognitionRef.current) {
      setStatus('idle');
      return;
    }
    setStatus('processing');
    try {
      recognitionRef.current.stop();
    } catch {
      cleanup();
      setStatus('idle');
    }
  }, [cleanup]);

  const cancelListening = useCallback(() => {
    cancelledRef.current = true;
    finalBufferRef.current = '';
    setInterimTranscript('');
    setError('');
    if (recognitionRef.current) {
      try {
        recognitionRef.current.abort();
      } catch {
        // ignore
      }
      cleanup();
    }
    setStatus('idle');
  }, [cleanup]);

  return {
    supported,
    lang,
    setLang,
    status,
    isListening: status === 'listening',
    isProcessing: status === 'processing',
    interimTranscript,
    error,
    clearError: () => setError(''),
    startListening,
    stopListening,
    cancelListening,
  };
}

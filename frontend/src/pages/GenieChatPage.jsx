import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  Sparkles,
  Send,
  Plus,
  Trash2,
  MessageSquare,
  ChevronDown,
  ChevronRight,
  CheckCircle2,
  AlertCircle,
  ShieldAlert,
  Clock3,
  Menu,
  X,
  Radio,
  Mic,
  MicOff,
  Square,
  Volume2,
  VolumeX,
  Pause,
  Play,
  Users,
  Sparkles as RecSparkles,
} from 'lucide-react';
import { apiRequest } from '../api/client';
import { streamSseRequest } from '../api/sse';
import { useAuth } from '../context/AuthContext';
import { useCart } from '../context/CartContext';
import { useToast } from '../context/ToastContext';
import { useVoiceInput } from '../hooks/useVoiceInput';
import {
  VOICE_LANGUAGES,
  detectSpeechLang,
  isSpeechSynthesisSupported,
  pickPreferredVoice,
  stripForSpeech,
} from '../utils/speech';
import { SUGGESTED_PROMPTS, formatINR, getOrderStatusBadgeClass } from '../utils/constants';
import { ErrorAlert } from '../components/ErrorAlert';
import { DishImage } from '../components/DishImage';
import { RecommendationsSection } from '../components/RecommendationsSection';

function renderSafeInline(text) {
  if (!text) return null;
  const parts = String(text).split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return (
        <strong key={idx} className="font-bold text-stone-900">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return (
        <code
          key={idx}
          className="rounded bg-stone-100 px-1.5 py-0.5 font-mono text-[12px] text-orange-800"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return part;
  });
}

function ToolTraceList({ trace }) {
  const [open, setOpen] = useState(true);
  if (!trace || trace.length === 0) return null;

  return (
    <div className="mb-2 rounded-xl border border-stone-200 bg-stone-50/80 text-xs">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between px-3 py-2 font-semibold text-stone-700"
      >
        <span className="inline-flex items-center gap-1.5">
          {open ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
          Activity ({trace.length} {trace.length === 1 ? 'step' : 'steps'})
        </span>
      </button>
      {open && (
        <ul className="space-y-1.5 border-t border-stone-200/80 px-3 py-2">
          {trace.map((step, idx) => (
            <li key={`${step.tool_name}-${idx}`} className="flex items-start gap-2 text-stone-600">
              {step.status === 'ok' ? (
                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
              ) : step.status === 'awaiting_consent' ? (
                <Clock3 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
              ) : step.status === 'blocked' ? (
                <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-700" />
              ) : (
                <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-600" />
              )}
              <div className="min-w-0 flex-1">
                <span className="font-semibold text-stone-800">{step.label || step.tool_name}</span>
                {step.summary && <span className="ml-1.5 text-stone-500">— {step.summary}</span>}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function GenieChatPage() {
  const { token, logout, profile } = useAuth();
  const { setCart, refreshCart } = useCart();
  const toast = useToast();
  const [searchParams, setSearchParams] = useSearchParams();

  const [conversations, setConversations] = useState([]);
  const [activeConvId, setActiveConvId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [pendingConsent, setPendingConsent] = useState(null);
  const [preferences, setPreferences] = useState({});
  const [input, setInput] = useState('');
  const [streaming, setStreaming] = useState(false);
  const [liveOrder, setLiveOrder] = useState(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [error, setError] = useState('');
  const [showRecs, setShowRecs] = useState(false);

  // Voice output (TTS) — auto-read is strictly OFF by default
  const [ttsSupported] = useState(() => isSpeechSynthesisSupported());
  const [autoRead, setAutoRead] = useState(false);
  const [speakingMsgId, setSpeakingMsgId] = useState(null);
  const [speechPaused, setSpeechPaused] = useState(false);

  const voice = useVoiceInput({
    defaultLang: 'en-IN',
    onTranscript: (chunk) => {
      // Populate editable input box only — NEVER auto-send or auto-confirm orders
      setInput((prev) => (prev.trim() ? `${prev.trim()} ${chunk}` : chunk));
    },
  });

  const stopSpeech = useCallback(() => {
    if (!ttsSupported) return;
    try {
      window.speechSynthesis.cancel();
    } catch {
      // ignore
    }
    setSpeakingMsgId(null);
    setSpeechPaused(false);
  }, [ttsSupported]);

  const speakMessage = useCallback(
    (msgId, rawContent) => {
      if (!ttsSupported) {
        toast.info('Speech output is not supported in this browser.');
        return;
      }
      if (speakingMsgId === msgId) {
        stopSpeech();
        return;
      }
      stopSpeech();
      const cleaned = stripForSpeech(rawContent);
      if (!cleaned) return;
      const targetLang = detectSpeechLang(cleaned, voice.lang);
      const utterance = new window.SpeechSynthesisUtterance(cleaned);
      utterance.lang = targetLang;
      const voices = window.speechSynthesis.getVoices?.() || [];
      const chosen = pickPreferredVoice(voices, targetLang);
      if (chosen) utterance.voice = chosen;
      utterance.onend = () => {
        setSpeakingMsgId(null);
        setSpeechPaused(false);
      };
      utterance.onerror = () => {
        setSpeakingMsgId(null);
        setSpeechPaused(false);
      };
      setSpeakingMsgId(msgId);
      setSpeechPaused(false);
      window.speechSynthesis.speak(utterance);
    },
    [ttsSupported, speakingMsgId, stopSpeech, toast, voice.lang]
  );

  const togglePauseSpeech = useCallback(() => {
    if (!ttsSupported || !speakingMsgId) return;
    try {
      if (speechPaused) {
        window.speechSynthesis.resume();
        setSpeechPaused(false);
      } else {
        window.speechSynthesis.pause();
        setSpeechPaused(true);
      }
    } catch {
      stopSpeech();
    }
  }, [ttsSupported, speakingMsgId, speechPaused, stopSpeech]);

  const streamAbortRef = useRef(null);
  const orderStreamAbortRef = useRef(null);
  const lastOrderStatusRef = useRef({});
  const reconnectTimerRef = useRef(null);
  const endRef = useRef(null);

  // Prefill prompt from homepage without auto-sending
  useEffect(() => {
    const prefill = searchParams.get('prompt');
    if (prefill) {
      setInput(prefill);
      setSearchParams({}, { replace: true });
    }
  }, [searchParams, setSearchParams]);

  const loadConversations = useCallback(async () => {
    try {
      const list = await apiRequest('/agent/conversations', { token });
      setConversations(Array.isArray(list) ? list : []);
    } catch {
      // non-fatal on first load
    }
  }, [token]);

  useEffect(() => {
    loadConversations();
  }, [loadConversations]);

  useEffect(() => {
    if (messages.length > 0) {
      endRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [messages, streaming]);

  useEffect(() => {
    return () => {
      streamAbortRef.current?.abort();
      orderStreamAbortRef.current?.abort();
      if (reconnectTimerRef.current) {
        window.clearTimeout(reconnectTimerRef.current);
      }
      if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
        try {
          window.speechSynthesis.cancel();
        } catch {
          // ignore
        }
      }
    };
  }, []);

  const subscribeToOrderStatus = useCallback(
    (orderId, attempt = 0) => {
      if (!orderId) return;
      orderStreamAbortRef.current?.abort();
      if (reconnectTimerRef.current) {
        window.clearTimeout(reconnectTimerRef.current);
        reconnectTimerRef.current = null;
      }
      const controller = new AbortController();
      orderStreamAbortRef.current = controller;
      const terminalStates = new Set(['DELIVERED', 'CANCELLED']);
      let reachedTerminal = false;

      const handleOrderUpdate = (orderObj) => {
        const oid = orderObj.id || orderObj.order_id;
        const nextStatus = orderObj.status;
        if (!oid || !nextStatus) return;

        setLiveOrder((prev) =>
          prev && prev.id === oid ? { ...prev, ...orderObj, status: nextStatus } : orderObj
        );
        // Sync inline order cards directly inside chat feed (zero refresh, zero Gemini calls)
        setMessages((prev) => {
          const updatedCards = prev.map((m) =>
            m.cards?.order?.id === oid
              ? { ...m, cards: { ...m.cards, order: { ...m.cards.order, ...orderObj, status: nextStatus } } }
              : m
          );
          const prevKnown = lastOrderStatusRef.current[oid];
          lastOrderStatusRef.current[oid] = nextStatus;
          if (prevKnown && prevKnown !== nextStatus) {
            const labels = {
              ACCEPTED: 'Restaurant accepted your order!',
              PREPARING: 'Your food is now being prepared.',
              OUT_FOR_DELIVERY: 'Your order is out for delivery!',
              DELIVERED: 'Order delivered — enjoy your meal!',
              CANCELLED: 'Your order was cancelled.',
            };
            return [
              ...updatedCards,
              {
                id: `live-${oid}-${nextStatus}-${Date.now()}`,
                role: 'assistant',
                isLiveUpdate: true,
                content: `Live order update (${nextStatus}): ${labels[nextStatus] || `Status changed to ${nextStatus}.`}`,
                tool_trace: [],
                cards: { order: { ...orderObj, id: oid, status: nextStatus } },
              },
            ];
          }
          return updatedCards;
        });

        if (terminalStates.has(nextStatus)) {
          reachedTerminal = true;
        }
      };

      streamSseRequest(
        `/orders/${encodeURIComponent(orderId)}/stream?poll_interval_seconds=2&max_duration_seconds=300`,
        {
          method: 'GET',
          token,
          signal: controller.signal,
          onUnauthorized: (msg) => logout(msg),
          onEvent: (eventName, payload) => {
            if (eventName === 'order_status' && payload?.id) {
              handleOrderUpdate(payload);
            } else if (eventName === 'stream_end' && terminalStates.has(payload?.status)) {
              reachedTerminal = true;
            }
          },
        }
      )
        .then(() => {
          if (!reachedTerminal && !controller.signal.aborted && attempt < 5) {
            const delayMs = Math.min(15000, 1500 * 2 ** attempt);
            reconnectTimerRef.current = window.setTimeout(() => {
              subscribeToOrderStatus(orderId, attempt + 1);
            }, delayMs);
          }
        })
        .catch(() => {
          if (!reachedTerminal && !controller.signal.aborted && attempt < 5) {
            const delayMs = Math.min(15000, 1500 * 2 ** attempt);
            reconnectTimerRef.current = window.setTimeout(() => {
              subscribeToOrderStatus(orderId, attempt + 1);
            }, delayMs);
          }
        });
    },
    [token, logout]
  );

  const openConversation = async (convId) => {
    setError('');
    setSidebarOpen(false);
    try {
      const detail = await apiRequest(`/agent/conversations/${convId}`, { token });
      setActiveConvId(detail.id);
      setMessages(
        (detail.messages || []).map((m) => ({
          id: m.id,
          role: m.role,
          content: m.content,
          tool_trace: m.tool_trace || [],
          cards: m.cards || {},
        }))
      );
      setPendingConsent(detail.pending_confirmation || null);
      setPreferences(detail.preferences || {});
      if (detail.preferences?.last_order_id) {
        subscribeToOrderStatus(detail.preferences.last_order_id);
      }
    } catch (err) {
      setError(err.message);
    }
  };

  const startNewConversation = () => {
    streamAbortRef.current?.abort();
    setActiveConvId(null);
    setMessages([]);
    setPendingConsent(null);
    setPreferences({});
    setLiveOrder(null);
    setError('');
    setSidebarOpen(false);
  };

  const deleteConversation = async (convId, e) => {
    e.stopPropagation();
    try {
      await apiRequest(`/agent/conversations/${convId}`, { method: 'DELETE', token });
      if (activeConvId === convId) startNewConversation();
      await loadConversations();
      toast.info('Conversation deleted');
    } catch (err) {
      toast.error(err.message);
    }
  };

  const sendMessage = async (textOverride = null) => {
    const text = (textOverride ?? input).trim();
    if (!text || streaming) return;

    setInput('');
    setError('');
    const userMsgId = `u-${Date.now()}`;
    const assistantMsgId = `a-${Date.now()}`;

    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: 'user', content: text, tool_trace: [], cards: {} },
      { id: assistantMsgId, role: 'assistant', content: '', tool_trace: [], cards: {}, isStreaming: true },
    ]);
    setStreaming(true);

    const controller = new AbortController();
    streamAbortRef.current = controller;

    const patchAssistant = (updater) => {
      setMessages((prev) =>
        prev.map((m) => (m.id === assistantMsgId ? updater(m) : m))
      );
    };

    try {
      await streamSseRequest('/agent/chat/stream', {
        method: 'POST',
        token,
        signal: controller.signal,
        body: {
          message: text,
          conversation_id: activeConvId,
        },
        onUnauthorized: (msg) => logout(msg),
        onEvent: (eventName, payload) => {
          if (eventName === 'tool_call') {
            patchAssistant((m) => ({
              ...m,
              tool_trace: [
                ...m.tool_trace,
                {
                  tool_name: payload.tool_name,
                  label: payload.label || payload.tool_name,
                  status: 'ok',
                  summary: 'Running…',
                },
              ],
            }));
          } else if (eventName === 'text_delta') {
            patchAssistant((m) => ({
              ...m,
              content: (m.content || '') + (payload.delta || ''),
            }));
          } else if (eventName === 'cart_updated' && payload.cart) {
            setCart(payload.cart);
          } else if (eventName === 'confirmation_required' && payload.pending) {
            setPendingConsent(payload.pending);
          } else if (eventName === 'order_placed' && payload.order) {
            setLiveOrder(payload.order);
            refreshCart();
            if (payload.order.id) subscribeToOrderStatus(payload.order.id);
          } else if (eventName === 'order_status' && payload.order_id && payload.status) {
            setLiveOrder((prev) =>
              prev && prev.id === payload.order_id ? { ...prev, status: payload.status } : prev
            );
          } else if (eventName === 'error') {
            setError(payload.message || 'Genie encountered an error.');
          } else if (eventName === 'message_end' && payload.conversation_id) {
            setActiveConvId(payload.conversation_id);
            setPendingConsent(payload.pending_confirmation || null);
            patchAssistant((m) => ({
              ...m,
              content: payload.reply ?? m.content,
              tool_trace: payload.tool_trace || m.tool_trace,
              cards: payload.cards || m.cards,
              isStreaming: false,
            }));
            if (payload.cards?.order?.id) {
              setLiveOrder(payload.cards.order);
              subscribeToOrderStatus(payload.cards.order.id);
            }
            if (autoRead && payload.reply) {
              speakMessage(assistantMsgId, payload.reply);
            }
          }
        },
      });
      await loadConversations();
    } catch (err) {
      if (err?.name !== 'AbortError') {
        setError(err.message);
        patchAssistant((m) => ({
          ...m,
          content: m.content || err.message,
          isStreaming: false,
        }));
      }
    } finally {
      setStreaming(false);
      patchAssistant((m) => ({ ...m, isStreaming: false }));
    }
  };

  const handleConsentAction = (choiceText) => {
    if (streaming) return;
    sendMessage(choiceText);
  };

  const sidebarContent = (
    <div className="flex h-full flex-col bg-white">
      <div className="flex items-center justify-between border-b border-stone-200 px-4 py-3.5">
        <span className="inline-flex items-center gap-1.5 text-sm font-bold text-stone-900">
          <Sparkles className="h-4 w-4 text-orange-600" />
          Conversations
        </span>
        <button
          type="button"
          onClick={startNewConversation}
          className="inline-flex items-center gap-1 rounded-lg bg-orange-600 px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-orange-700"
        >
          <Plus className="h-3.5 w-3.5" />
          New
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-2">
        {conversations.length === 0 ? (
          <p className="px-3 py-6 text-center text-xs text-stone-400">
            No conversations yet. Start chatting!
          </p>
        ) : (
          <ul className="space-y-1">
            {conversations.map((conv) => (
              <li key={conv.id}>
                <button
                  type="button"
                  onClick={() => openConversation(conv.id)}
                  className={`group flex w-full items-center justify-between gap-2 rounded-xl px-3 py-2.5 text-left text-xs transition ${
                    activeConvId === conv.id
                      ? 'bg-orange-50 font-semibold text-orange-800'
                      : 'text-stone-700 hover:bg-stone-100'
                  }`}
                >
                  <span className="flex min-w-0 items-center gap-2">
                    <MessageSquare className="h-3.5 w-3.5 shrink-0 text-stone-400" />
                    <span className="truncate">{conv.title}</span>
                  </span>
                  <span
                    role="button"
                    tabIndex={0}
                    aria-label="Delete conversation"
                    onClick={(e) => deleteConversation(conv.id, e)}
                    onKeyDown={(e) => e.key === 'Enter' && deleteConversation(conv.id, e)}
                    className="rounded p-1 text-stone-400 opacity-0 transition group-hover:opacity-100 hover:bg-rose-50 hover:text-rose-600"
                  >
                    <Trash2 className="h-3 w-3" />
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {/* Persistent conversational memory badge */}
      <div className="border-t border-stone-200 bg-stone-50 p-3 text-[11px] text-stone-600">
        <p className="font-semibold text-stone-800">Active Profile Guardrails</p>
        <p className="mt-0.5">
          {profile?.city} · {profile?.diet}
          {profile?.allergens?.length > 0 ? ` · no ${profile.allergens.join(', ')}` : ''}
          {profile?.default_budget_inr ? ` · ₹${profile.default_budget_inr} cap` : ''}
        </p>
        {preferences?.selected_restaurant_id && (
          <p className="mt-1 text-orange-700">
            Context: {preferences.selected_restaurant_name || preferences.selected_restaurant_id}
          </p>
        )}
      </div>
    </div>
  );

  return (
    <div className="flex h-[calc(100dvh-4rem)] min-h-0 overflow-hidden bg-stone-50">
      {/* Desktop sidebar */}
      <aside className="hidden w-72 shrink-0 border-r border-stone-200 md:block">
        {sidebarContent}
      </aside>

      {/* Mobile sidebar drawer */}
      {sidebarOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div className="fixed inset-0 bg-stone-900/40" onClick={() => setSidebarOpen(false)} />
          <aside className="relative z-10 h-full w-72 max-w-[85vw] shadow-xl">
            <button
              type="button"
              onClick={() => setSidebarOpen(false)}
              aria-label="Close sidebar"
              className="absolute top-3 right-3 z-20 rounded-lg p-1 text-stone-500"
            >
              <X className="h-4 w-4" />
            </button>
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Main chat pane */}
      <section className="flex min-w-0 flex-1 flex-col">
        {/* Chat top bar */}
        <div className="flex items-center justify-between border-b border-stone-200 bg-white px-4 py-3">
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              aria-label="Open conversations"
              className="rounded-lg border border-stone-200 p-1.5 text-stone-700 md:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-xl bg-gradient-to-br from-orange-500 to-orange-600 text-white">
              <Sparkles className="h-4 w-4" />
            </span>
            <div>
              <h1 className="text-sm font-bold text-stone-900">Twiggy Genie Assistant</h1>
              <p className="text-[11px] text-stone-500">
                English, Hindi &amp; Hinglish · Voice &amp; MCP · Explicit multi-turn consent
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setShowRecs((v) => !v)}
              className={`inline-flex items-center gap-1 rounded-full border px-2 py-1 text-[11px] font-semibold transition sm:px-2.5 ${
                showRecs
                  ? 'border-orange-300 bg-orange-50 text-orange-700'
                  : 'border-stone-200 bg-white text-stone-600 hover:bg-stone-50'
              }`}
            >
              <RecSparkles className="h-3 w-3" />
              <span className="hidden sm:inline">Picks</span>
            </button>
            <Link
              to="/groups"
              aria-label="Group Order"
              className="inline-flex items-center gap-1 rounded-full border border-stone-200 bg-white px-2 py-1 text-[11px] font-semibold text-stone-700 hover:border-orange-300 hover:text-orange-700 sm:px-2.5"
            >
              <Users className="h-3 w-3" />
              <span className="hidden sm:inline">Group</span>
            </Link>
            {ttsSupported && (
              <label className="hidden items-center gap-1 rounded-full border border-stone-200 bg-stone-50 px-2.5 py-1 text-[11px] font-medium text-stone-600 sm:inline-flex">
                <input
                  type="checkbox"
                  checked={autoRead}
                  onChange={(e) => {
                    setAutoRead(e.target.checked);
                    if (!e.target.checked) stopSpeech();
                  }}
                />
                Auto-read
              </label>
            )}
            {liveOrder && (
              <Link
                to={`/orders/${liveOrder.id}/track`}
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[11px] font-bold ${getOrderStatusBadgeClass(
                  liveOrder.status
                )}`}
              >
                <Radio className="h-3 w-3 animate-pulse" />
                {liveOrder.status}
              </Link>
            )}
          </div>
        </div>

        {/* Message feed */}
        <div className="min-h-0 flex-1 overflow-y-auto px-3 py-4 sm:px-6 sm:py-5">
          <div className="mx-auto max-w-3xl space-y-4">
            <ErrorAlert message={error} />

            {showRecs && (
              <RecommendationsSection
                compact
                onAskGenie={(promptText) => {
                  setInput(promptText);
                  setShowRecs(false);
                }}
              />
            )}

            {messages.length === 0 ? (
              <div className="pt-4 pb-6 text-center sm:py-8">
                <span className="mx-auto inline-flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-orange-500 to-amber-500 text-white shadow-lg shadow-orange-500/25 sm:h-14 sm:w-14">
                  <Sparkles className="h-6 w-6 sm:h-7 sm:w-7" />
                </span>
                <h2 className="mt-4 text-2xl font-extrabold text-stone-900">
                  What are you craving today?
                </h2>
                <p className="mt-1 text-sm text-stone-500">
                  Click a suggestion to place it in the box — nothing is sent automatically.
                </p>
                <div className="mt-6 grid gap-2 text-left sm:grid-cols-2">
                  {SUGGESTED_PROMPTS.map((prompt) => (
                    <button
                      key={prompt}
                      type="button"
                      onClick={() => setInput(prompt)}
                      className="rounded-xl border border-stone-200 bg-white px-3.5 py-2.5 text-xs font-medium text-stone-700 shadow-xs transition hover:border-orange-300 hover:bg-orange-50 hover:text-orange-800"
                    >
                      {prompt}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((msg) => (
                <div
                  key={msg.id}
                  className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}
                >
                  <div
                    className={`max-w-[90%] sm:max-w-[82%] ${
                      msg.role === 'user'
                        ? 'rounded-2xl rounded-br-sm bg-orange-600 px-4 py-2.5 text-sm text-white shadow-xs'
                        : 'w-full'
                    }`}
                  >
                    {msg.role === 'assistant' && <ToolTraceList trace={msg.tool_trace} />}

                    {msg.role === 'assistant' ? (
                      <div className="rounded-2xl rounded-bl-sm border border-stone-200 bg-white px-4 py-3 text-sm leading-relaxed whitespace-pre-wrap text-stone-800 shadow-xs">
                        {msg.content ? renderSafeInline(msg.content) : msg.isStreaming ? 'Thinking…' : ''}
                        {msg.isStreaming && (
                          <span className="ml-1 inline-block h-3.5 w-1.5 animate-pulse bg-orange-500 align-middle" />
                        )}
                        {!msg.isStreaming && msg.content && ttsSupported && (
                          <div className="mt-2 flex items-center gap-1.5 border-t border-stone-100 pt-2">
                            <button
                              type="button"
                              onClick={() => speakMessage(msg.id, msg.content)}
                              aria-label={speakingMsgId === msg.id ? 'Stop reading' : 'Read aloud'}
                              className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] font-semibold text-stone-500 transition hover:bg-orange-50 hover:text-orange-700"
                            >
                              {speakingMsgId === msg.id ? (
                                <>
                                  <VolumeX className="h-3.5 w-3.5" />
                                  Stop
                                </>
                              ) : (
                                <>
                                  <Volume2 className="h-3.5 w-3.5" />
                                  Listen
                                </>
                              )}
                            </button>
                            {speakingMsgId === msg.id && (
                              <button
                                type="button"
                                onClick={togglePauseSpeech}
                                aria-label={speechPaused ? 'Resume speech' : 'Pause speech'}
                                className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] font-semibold text-stone-600 hover:bg-stone-100"
                              >
                                {speechPaused ? (
                                  <>
                                    <Play className="h-3.5 w-3.5" />
                                    Resume
                                  </>
                                ) : (
                                  <>
                                    <Pause className="h-3.5 w-3.5" />
                                    Pause
                                  </>
                                )}
                              </button>
                            )}
                          </div>
                        )}
                      </div>
                    ) : (
                      msg.content
                    )}

                    {/* Inline Restaurant Cards */}
                    {msg.cards?.restaurants?.length > 0 && (
                      <div className="mt-2.5 grid gap-2 sm:grid-cols-2">
                        {msg.cards.restaurants.slice(0, 4).map((r) => (
                          <Link
                            key={r.restaurant_id || r.id}
                            to={`/restaurants/${r.restaurant_id || r.id}`}
                            className="rounded-xl border border-stone-200 bg-white p-3 text-xs shadow-xs transition hover:border-orange-300"
                          >
                            <div className="flex justify-between font-bold text-stone-900">
                              <span className="truncate">{r.name}</span>
                              <span className="text-orange-600">{r.rating} ★</span>
                            </div>
                            <p className="mt-0.5 text-stone-500">
                              {r.cuisine} · {r.city}
                              {r.estimated_eta_minutes != null
                                ? ` · ~${r.estimated_eta_minutes}m`
                                : ''}
                            </p>
                          </Link>
                        ))}
                      </div>
                    )}

                    {/* Inline Dish Cards */}
                    {msg.cards?.dishes?.length > 0 && (
                      <div className="mt-2.5 grid gap-2 sm:grid-cols-2">
                        {msg.cards.dishes.slice(0, 4).map((d) => (
                          <div
                            key={d.dish_id || d.id}
                            className="flex items-center gap-2.5 rounded-xl border border-stone-200 bg-white p-2.5 text-xs shadow-xs"
                          >
                            <DishImage
                              name={d.name}
                              vegType={d.veg_type}
                              jainFriendly={Boolean(d.jain_friendly)}
                              className="h-12 w-12 shrink-0"
                              roundedClass="rounded-lg"
                            />
                            <div className="min-w-0 flex-1">
                              <div className="flex justify-between gap-2 font-bold text-stone-900">
                                <span className="truncate">{d.name}</span>
                                <span>{formatINR(d.price_inr ?? d.price)}</span>
                              </div>
                              <p className="mt-0.5 text-stone-500">
                                <span className="font-mono">{d.dish_id || d.id}</span> · Spice{' '}
                                {d.spice_level}/5{d.jain_friendly ? ' · Jain' : ''}
                              </p>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}

                    {/* Inline Order Card */}
                    {msg.cards?.order?.id && (
                      <div className="mt-2.5 flex items-center justify-between rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs">
                        <div>
                          <p className="font-bold text-emerald-900">
                            Order {msg.cards.order.status} · {formatINR(msg.cards.order.total_inr)}
                          </p>
                          <p className="font-mono text-[10px] text-emerald-700">
                            {msg.cards.order.id}
                          </p>
                        </div>
                        <Link
                          to={`/orders/${msg.cards.order.id}/track`}
                          className="rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white hover:bg-emerald-700"
                        >
                          Track Live
                        </Link>
                      </div>
                    )}
                  </div>
                </div>
              ))
            )}

            {/* Explicit Pending Human Confirmation Card */}
            {pendingConsent && (
              <div className="rounded-2xl border-2 border-amber-300 bg-amber-50 p-4 shadow-sm">
                <p className="text-xs font-bold tracking-wide text-amber-900 uppercase">
                  {pendingConsent.stage === 'AWAITING_HIGH_VALUE_APPROVAL'
                    ? 'Step 2 of 2: High-Value Approval (> ₹2,000)'
                    : pendingConsent.action_type === 'cart_replace_confirm'
                      ? 'Confirm Cart Replacement'
                      : pendingConsent.action_type === 'cancel_order_confirm'
                        ? 'Confirm Order Cancellation'
                        : 'Confirm Your Order'}
                </p>
                <p className="mt-1 text-sm text-amber-950">{pendingConsent.prompt_to_user}</p>
                <div className="mt-3 flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={streaming}
                    onClick={() =>
                      handleConsentAction(
                        pendingConsent.stage === 'AWAITING_HIGH_VALUE_APPROVAL'
                          ? 'approve'
                          : pendingConsent.action_type === 'cart_replace_confirm'
                            ? 'yes, replace the cart'
                            : pendingConsent.action_type === 'cancel_order_confirm'
                              ? 'yes, cancel my order'
                              : 'yes, confirm order'
                      )
                    }
                    className="rounded-xl bg-orange-600 px-4 py-2 text-xs font-bold text-white hover:bg-orange-700 disabled:opacity-50"
                  >
                    {pendingConsent.stage === 'AWAITING_HIGH_VALUE_APPROVAL'
                      ? `Approve (${formatINR(pendingConsent.quoted_total_inr)})`
                      : pendingConsent.action_type === 'cart_replace_confirm'
                        ? 'Yes, replace cart'
                        : pendingConsent.action_type === 'cancel_order_confirm'
                          ? 'Yes, cancel order'
                          : 'Yes, confirm'}
                  </button>
                  <button
                    type="button"
                    disabled={streaming}
                    onClick={() => handleConsentAction('no')}
                    className="rounded-xl border border-stone-300 bg-white px-4 py-2 text-xs font-semibold text-stone-700 hover:bg-stone-50 disabled:opacity-50"
                  >
                    Cancel
                  </button>
                </div>
              </div>
            )}

            <div ref={endRef} />
          </div>
        </div>

        {/* Input bar with browser Web Speech API voice input */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            sendMessage();
          }}
          className="border-t border-stone-200 bg-white px-4 py-3 sm:px-6"
        >
          {(voice.isListening || voice.isProcessing || voice.error) && (
            <div className="mx-auto mb-2 flex max-w-3xl flex-wrap items-center justify-between gap-2 rounded-xl border border-stone-200 bg-stone-50 px-3 py-1.5 text-xs">
              {voice.isListening ? (
                <span className="inline-flex items-center gap-2 font-semibold text-orange-700">
                  <span className="h-2 w-2 animate-ping rounded-full bg-orange-600" />
                  Listening ({voice.lang})…{' '}
                  {voice.interimTranscript && (
                    <em className="font-normal text-stone-600">{voice.interimTranscript}</em>
                  )}
                </span>
              ) : voice.isProcessing ? (
                <span className="font-semibold text-stone-700">Processing speech…</span>
              ) : (
                <span className="text-rose-700">{voice.error}</span>
              )}
              <div className="flex items-center gap-2">
                {(voice.isListening || voice.isProcessing) && (
                  <>
                    <button
                      type="button"
                      onClick={voice.stopListening}
                      className="rounded-lg bg-orange-600 px-2 py-0.5 font-semibold text-white"
                    >
                      Done
                    </button>
                    <button
                      type="button"
                      onClick={voice.cancelListening}
                      className="rounded-lg border border-stone-300 bg-white px-2 py-0.5 font-semibold text-stone-700"
                    >
                      Cancel
                    </button>
                  </>
                )}
                {voice.error && (
                  <button
                    type="button"
                    onClick={voice.clearError}
                    className="text-stone-500 hover:text-stone-800"
                  >
                    Dismiss
                  </button>
                )}
              </div>
            </div>
          )}

          <div className="mx-auto flex max-w-3xl items-center gap-1.5 sm:gap-2">
            {voice.supported && (
              <select
                value={voice.lang}
                onChange={(e) => voice.setLang(e.target.value)}
                disabled={voice.isListening || streaming}
                aria-label="Voice language"
                className="h-10 shrink-0 rounded-xl border border-stone-300 bg-stone-50 px-1.5 text-xs font-semibold text-stone-700 sm:px-2"
              >
                {VOICE_LANGUAGES.map((l) => (
                  <option key={l.code} value={l.code}>
                    {l.shortLabel}
                  </option>
                ))}
              </select>
            )}
            <button
              type="button"
              disabled={streaming}
              onClick={voice.isListening ? voice.stopListening : voice.startListening}
              aria-label={voice.isListening ? 'Stop voice input' : 'Start voice input'}
              title={
                voice.supported
                  ? 'Speak your request (editable before sending)'
                  : 'Voice input unavailable in this browser'
              }
              className={`inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border transition ${
                voice.isListening
                  ? 'border-rose-300 bg-rose-600 text-white'
                  : voice.supported
                    ? 'border-stone-300 bg-stone-50 text-stone-700 hover:border-orange-300 hover:bg-orange-50 hover:text-orange-700'
                    : 'border-stone-200 bg-stone-100 text-stone-400'
              }`}
            >
              {voice.isListening ? (
                <Square className="h-4 w-4" />
              ) : voice.supported ? (
                <Mic className="h-4 w-4" />
              ) : (
                <MicOff className="h-4 w-4" />
              )}
            </button>

            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              disabled={streaming}
              placeholder="Ask in English, Hindi or Hinglish (e.g., 300 ke andar veg food batao)…"
              aria-label="Message Twiggy Genie"
              className="min-w-0 flex-1 rounded-xl border border-stone-300 bg-stone-50 px-3 py-2.5 text-sm focus:border-orange-500 focus:bg-white focus:ring-2 focus:ring-orange-500/20 focus:outline-none sm:px-4"
            />
            {streaming ? (
              <button
                type="button"
                onClick={() => {
                  streamAbortRef.current?.abort();
                  setStreaming(false);
                }}
                aria-label="Stop generating"
                className="inline-flex h-10 shrink-0 items-center justify-center rounded-xl border border-stone-300 bg-white px-3 text-xs font-semibold text-stone-700 shadow-sm transition hover:bg-stone-50"
              >
                Stop
              </button>
            ) : (
              <button
                type="submit"
                disabled={!input.trim()}
                aria-label="Send message"
                className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-orange-600 text-white shadow-sm transition hover:bg-orange-700 disabled:cursor-not-allowed disabled:bg-stone-200 disabled:text-stone-400"
              >
                <Send className="h-4 w-4" />
              </button>
            )}
          </div>
          <p className="mx-auto mt-1.5 max-w-3xl text-[10px] text-stone-400">
            Voice uses your browser&apos;s built-in speech service (no raw audio is stored by Twiggy
            Genie). Recognized text stays editable and never places an order without confirmation.
          </p>
        </form>
      </section>
    </div>
  );
}

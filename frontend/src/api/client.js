import { API_BASE_URL } from '../utils/constants';

export class ApiError extends Error {
  constructor(message, { status = 0, code = null, details = null } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

let unauthorizedHandler = null;

export function setUnauthorizedHandler(fn) {
  unauthorizedHandler = fn;
}

// --- Cold-start wake-up tracker (no artificial keep-alive traffic!) ---
const WAKEUP_DELAY_MS = 5000;
let activeInflight = 0;
let wakeupTimer = null;
let isWakingUp = false;
const wakeupListeners = new Set();

function notifyWakeup() {
  for (const listener of wakeupListeners) {
    listener(isWakingUp);
  }
}

export function subscribeWakeup(listener) {
  wakeupListeners.add(listener);
  listener(isWakingUp);
  return () => {
    wakeupListeners.delete(listener);
  };
}

export function beginSlowRequestTracker() {
  activeInflight += 1;
  if (!isWakingUp && !wakeupTimer) {
    wakeupTimer = window.setTimeout(() => {
      wakeupTimer = null;
      if (activeInflight > 0) {
        isWakingUp = true;
        notifyWakeup();
      }
    }, WAKEUP_DELAY_MS);
  }
  let done = false;
  return () => {
    if (done) return;
    done = true;
    activeInflight = Math.max(0, activeInflight - 1);
    if (activeInflight === 0) {
      if (wakeupTimer) {
        window.clearTimeout(wakeupTimer);
        wakeupTimer = null;
      }
      if (isWakingUp) {
        isWakingUp = false;
        notifyWakeup();
      }
    }
  };
}

export function extractErrorMessage(payload, fallback = 'Something went wrong. Please try again.') {
  if (!payload) return { message: fallback, code: null, details: null };
  if (typeof payload === 'string') return { message: payload, code: null, details: null };
  const detail = payload.detail;
  if (typeof detail === 'string') return { message: detail, code: null, details: null };
  if (detail && typeof detail === 'object') {
    if (Array.isArray(detail)) {
      const msg = detail
        .map((e) => (e?.msg ? `${e.loc?.slice(-1)[0] || 'field'}: ${e.msg}` : JSON.stringify(e)))
        .join('; ');
      return { message: msg || fallback, code: 'VALIDATION_ERROR', details: detail };
    }
    return {
      message: detail.message || fallback,
      code: detail.code || null,
      details: detail.details || null,
    };
  }
  return { message: payload.message || fallback, code: payload.code || null, details: null };
}

export async function apiRequest(
  path,
  { method = 'GET', body, token = null, signal, suppressAuthRedirect = false } = {}
) {
  const headers = {};
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  const endTracker = beginSlowRequestTracker();
  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal,
    });
  } catch (err) {
    endTracker();
    if (err?.name === 'AbortError') throw err;
    throw new ApiError(
      'Unable to reach the Twiggy Genie server. Please try again in a moment.',
      { status: 0, code: 'NETWORK_ERROR' }
    );
  } finally {
    endTracker();
  }

  if (response.status === 204) {
    return null;
  }

  let data = null;
  const contentType = response.headers.get('content-type') || '';
  if (contentType.includes('application/json')) {
    try {
      data = await response.json();
    } catch {
      data = null;
    }
  } else {
    const text = await response.text().catch(() => '');
    data = text ? { detail: text } : null;
  }

  if (!response.ok) {
    const parsed = extractErrorMessage(data, `Request failed (${response.status}).`);
    if (response.status === 401 && token && !suppressAuthRedirect && unauthorizedHandler) {
      unauthorizedHandler(parsed.message);
    }
    throw new ApiError(parsed.message, {
      status: response.status,
      code: parsed.code,
      details: parsed.details,
    });
  }

  return data;
}

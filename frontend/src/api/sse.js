import { API_BASE_URL } from '../utils/constants';
import { ApiError, beginSlowRequestTracker, extractErrorMessage } from './client';

/**
 * Parse a Server-Sent Events buffer safely handling partial network chunks,
 * CRLF/LF line endings, multi-line `data:` fields, comments, and malformed JSON.
 */
export function parseSseBuffer(buffer) {
  const normalized = buffer.replace(/\r\n/g, '\n');
  const blocks = normalized.split('\n\n');
  const remainder = blocks.pop() ?? '';
  const events = [];

  for (const block of blocks) {
    if (!block.trim()) continue;
    let eventName = 'message';
    const dataLines = [];

    for (const line of block.split('\n')) {
      if (!line || line.startsWith(':')) continue;
      const colonIdx = line.indexOf(':');
      const field = colonIdx === -1 ? line : line.slice(0, colonIdx);
      const rawValue = colonIdx === -1 ? '' : line.slice(colonIdx + 1);
      const value = rawValue.startsWith(' ') ? rawValue.slice(1) : rawValue;

      if (field === 'event') {
        eventName = value.trim() || 'message';
      } else if (field === 'data') {
        dataLines.push(value);
      }
    }

    if (dataLines.length === 0) continue;
    const rawData = dataLines.join('\n');
    try {
      events.push({ event: eventName, data: JSON.parse(rawData) });
    } catch {
      events.push({ event: 'malformed', data: { raw: rawData, originalEvent: eventName } });
    }
  }

  return { events, remainder };
}

/**
 * Authenticated Fetch-based SSE consumer supporting both POST (Genie chat stream)
 * and GET (live order tracking stream).
 */
export async function streamSseRequest(
  path,
  {
    method = 'POST',
    body,
    token,
    signal,
    onEvent,
    onUnauthorized,
  } = {}
) {
  const headers = {
    Accept: 'text/event-stream',
  };
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  // Track wake-up delay for interactive POST chat streams (not long-lived GET order SSE)
  const endTracker = method === 'POST' ? beginSlowRequestTracker() : () => {};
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
    if (err?.name === 'AbortError') return;
    throw new ApiError('Stream connection failed. Please check your connection.', {
      status: 0,
      code: 'STREAM_NETWORK_ERROR',
    });
  } finally {
    endTracker();
  }

  if (!response.ok) {
    let payload = null;
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
    const parsed = extractErrorMessage(payload, `Stream error (${response.status}).`);
    if (response.status === 401 && onUnauthorized) {
      onUnauthorized(parsed.message);
    }
    throw new ApiError(parsed.message, {
      status: response.status,
      code: parsed.code,
      details: parsed.details,
    });
  }

  if (!response.body) {
    throw new ApiError('Streaming is not supported by this browser response.', {
      code: 'NO_STREAM_BODY',
    });
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const { events, remainder } = parseSseBuffer(buffer);
      buffer = remainder;
      for (const evt of events) {
        if (evt.event !== 'malformed' && onEvent) {
          onEvent(evt.event, evt.data);
        }
      }
    }
    // Flush any trailing complete event without trailing double newline
    if (buffer.trim()) {
      const { events } = parseSseBuffer(buffer + '\n\n');
      for (const evt of events) {
        if (evt.event !== 'malformed' && onEvent) {
          onEvent(evt.event, evt.data);
        }
      }
    }
  } finally {
    try {
      reader.releaseLock();
    } catch {
      // ignore release errors on aborted streams
    }
  }
}

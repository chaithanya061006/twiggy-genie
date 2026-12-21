import { describe, expect, it } from 'vitest';
import { parseSseBuffer } from '../api/sse';

describe('parseSseBuffer', () => {
  it('handles partial chunks and CRLF line endings', () => {
    const chunk1 = 'event: tool_call\r\ndata: {"tool_name":"search_';
    const first = parseSseBuffer(chunk1);
    expect(first.events).toHaveLength(0);
    expect(first.remainder).toContain('tool_call');

    const chunk2 = first.remainder + 'restaurants"}\r\n\r\nevent: text_delta\r\ndata: {"delta":"Hi"}\r\n\r\n';
    const second = parseSseBuffer(chunk2);
    expect(second.events).toHaveLength(2);
    expect(second.events[0]).toEqual({
      event: 'tool_call',
      data: { tool_name: 'search_restaurants' },
    });
    expect(second.events[1]).toEqual({
      event: 'text_delta',
      data: { delta: 'Hi' },
    });
  });

  it('handles multi-line data fields and skips comments', () => {
    const raw =
      ': keep-alive\n\n' +
      'event: message_end\n' +
      'data: {"reply":\n' +
      'data: "ok"}\n\n';
    const res = parseSseBuffer(raw);
    expect(res.events).toHaveLength(1);
    expect(res.events[0]).toEqual({
      event: 'message_end',
      data: { reply: 'ok' },
    });
  });

  it('flags malformed JSON payloads safely without throwing', () => {
    const res = parseSseBuffer('event: text_delta\ndata: {broken\n\n');
    expect(res.events).toHaveLength(1);
    expect(res.events[0].event).toBe('malformed');
  });
});

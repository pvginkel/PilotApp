/**
 * The helpers the Chat tab's tests share.
 */

export const ZONE = 'Europe/Amsterdam';

export const clock = (at: string) => new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: ZONE }).format(new Date(at));

// Invented lines in `claude`'s shapes (backend/tests/fixtures/raw/), each naming its conversation.
const CONVERSATION = '9b2e4c71-3a5d-4f8e-b6c0-2d7a1e5f9c38';
export const line = (value: object) => JSON.stringify({ ...value, session_id: CONVERSATION });
export const text = (id: string, words: string) =>
  line({ type: 'assistant', message: { id: `msg_${id}`, content: [{ type: 'text', text: words }] }, parent_tool_use_id: null });

/** A block of the reply that begins to come, and its next words. */
export const blockStart = (type: 'text' | 'thinking' = 'text') =>
  line({ type: 'stream_event', event: { type: 'content_block_start', index: 0, content_block: { type, [type]: '' } }, parent_tool_use_id: null });
export const delta = (words: string) =>
  line({ type: 'stream_event', event: { type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: words } }, parent_tool_use_id: null });

// A reply long enough to fill the tab's view.
export const LONG = ['The route, stage by stage:', '', ...Array.from({ length: 30 }, (_, index) => `${index + 1}. Stage ${index + 1}, by the lake.`)].join('\n');

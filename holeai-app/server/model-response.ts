import type {Engagement, ModelResponseDiagnostics} from '../shared/types.ts';

export const MAX_COMPLETION_TOKENS = 512;
/** The most chat bubbles one reply may have (the writer schema in server/brain.ts uses the same limit). */
export const MAX_BUBBLES = 5;
export const REPLY_FORMAT = {
  type: 'json_schema',
  json_schema: {
    name: 'creator_reply',
    strict: true,
    schema: {
      type: 'object',
      properties: {
        reply: {type: 'string', description: 'The complete concise conversational reply. Prices and actions stay in application metadata.'},
        engagement: {type: 'string', enum: ['warm', 'neutral', 'cold'], description: 'Interest expressed in the latest fan message; neutral if uncertain.'},
        memorySuggestions: {
          type: 'array', description: 'At most five explicit fan-stated facts, or an empty array.',
          items: {
            type: 'object',
            properties: {key: {type: 'string'}, value: {type: 'string'}, sourceMessageIds: {type: 'array', items: {type: 'string'}}},
            required: ['key', 'value', 'sourceMessageIds'], additionalProperties: false
          }
        }
      },
      required: ['reply', 'engagement', 'memorySuggestions'], additionalProperties: false
    }
  }
} as const;

export class ModelReplyError extends Error {
  constructor(message: string, public diagnostics: ModelResponseDiagnostics) {
    super(message);
    this.name = 'ModelReplyError';
  }
}

const RECOGNIZED_FIELDS = ['bubbles', 'afterthought', 'reply', 'engagement', 'memorySuggestions', 'message', 'messages', 'response', 'text', 'content', 'refusal', 'error'];
const FINISH_REASONS = ['stop', 'length', 'content_filter', 'error', 'tool_calls'];
const record = (value: unknown): value is Record<string, unknown> => !!value && typeof value === 'object' && !Array.isArray(value);
const refusal = (value: unknown) => value === true || (typeof value === 'string' && !!value.trim()) || record(value);

/** Decode transport shape without recording reply text, arbitrary JSON keys or refusal bodies. */
export function readModelReply(result: unknown) {
  const root = record(result) ? result : {};
  const choice = Array.isArray(root.choices) && record(root.choices[0]) ? root.choices[0] : {};
  const message = record(choice.message) ? choice.message : {};
  const reason = choice.finish_reason;
  const diagnostics: ModelResponseDiagnostics = {
    finishReason: typeof reason === 'string' && FINISH_REASONS.includes(reason) ? reason : 'unknown',
    contentType: typeof message.content === 'string' ? 'text' : Array.isArray(message.content) ? 'text_parts' : 'missing',
    format: 'unread', recognizedFields: []
  };
  const fail = (problem: ModelResponseDiagnostics['problem'], explanation: string): never => {
    diagnostics.problem = problem;
    throw new ModelReplyError(explanation, diagnostics);
  };
  if (refusal(message.refusal) || reason === 'content_filter') {
    fail('refusal', 'Provider reported a refusal or content restriction; no reply was queued');
  }
  if (reason === 'length' || choice.native_finish_reason === 'MAX_TOKENS') {
    fail('truncated', 'Model output reached its token limit; incomplete output was not queued');
  }
  const content = typeof message.content === 'string' ? message.content : Array.isArray(message.content)
    ? message.content.filter(part => record(part) && ['text', 'output_text'].includes(String(part.type)) && typeof part.text === 'string').map(part => part.text).join('')
    : '';
  if (!content.trim()) fail('empty', 'Provider returned no text; no reply was queued');
  const text = content.trim().replace(/^```(?:json)?\s*([\s\S]*?)\s*```$/i, '$1');
  let parsed: unknown;
  try { parsed = JSON.parse(text); }
  catch { fail('invalid_json', 'Model returned invalid JSON; no reply was queued'); }
  if (!record(parsed)) fail('invalid_shape', 'Model returned JSON without a reply object; no reply was queued');
  const obj = parsed as Record<string, unknown>;
  diagnostics.recognizedFields = RECOGNIZED_FIELDS.filter(field => Object.hasOwn(obj, field));
  if (refusal(obj.refusal)) fail('refusal', 'Model reported a refusal; no reply was queued');
  // Compatibility for well-formed older shapes. Never turn plain text or a refusal into a reply.
  let reply = obj.reply;
  // The writer returns 1–5 chat bubbles; they are stored joined by blank lines and split again at delivery. A blank bubble is
  // skipped, not a failed reply.
  const bubbles = Array.isArray(obj.bubbles) && obj.bubbles.every(item => typeof item === 'string')
    ? (obj.bubbles as string[]).map(item => item.trim()).filter(Boolean) : [];
  if (reply === undefined && bubbles.length >= 1 && bubbles.length <= MAX_BUBBLES) reply = bubbles.join('\n\n');
  if (reply === undefined) {
    reply = [obj.message, obj.response, obj.text, obj.content].find(value => typeof value === 'string');
    if (reply === undefined && record(obj.message)) reply = obj.message.content;
    if (reply === undefined && Array.isArray(obj.messages) && obj.messages.length > 0 && obj.messages.length <= MAX_BUBBLES
      && obj.messages.every(item => record(item) && ['ai', 'assistant'].includes(String(item.role)) && typeof item.content === 'string' && item.content.trim())) {
      reply = obj.messages.map(item => (item as Record<string, unknown>).content).join('\n\n');
    }
    if (typeof reply === 'string') diagnostics.format = 'normalized_json';
  }
  if (typeof reply !== 'string') fail('missing_reply', 'Model returned JSON without reply text; this is a response-format error');
  const replyText = reply as string;
  if (!replyText.trim()) fail('empty', 'Model returned an empty reply; no reply was queued');
  if (diagnostics.format === 'unread') diagnostics.format = 'reply_json';
  const engagement: Engagement = ['warm', 'neutral', 'cold'].includes(String(obj.engagement)) ? obj.engagement as Engagement : 'neutral';
  const memorySuggestions = Array.isArray(obj.memorySuggestions) ? obj.memorySuggestions.filter(item => record(item) && typeof item.key === 'string' && typeof item.value === 'string' && Array.isArray(item.sourceMessageIds) && item.sourceMessageIds.every(id => typeof id === 'string')).slice(0, 5) as {key:string;value:string;sourceMessageIds:string[]}[] : [];
  // Her second thought, decided while writing (owner 2026-10-13: "the bot is supposed to know when"): empty almost always.
  const afterthought = typeof obj.afterthought === 'string' ? obj.afterthought.trim().slice(0, 300) : '';
  return {reply: replyText.trim(), engagement, memorySuggestions, diagnostics, afterthought};
}

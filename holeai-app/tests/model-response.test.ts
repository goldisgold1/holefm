import test from 'node:test';
import assert from 'node:assert/strict';
import {MAX_BUBBLES, ModelReplyError, readModelReply, REPLY_FORMAT} from '../server/model-response.ts';
import {WRITER_FORMAT} from '../server/brain.ts';

const response = (content: unknown, extra: Record<string, unknown> = {}) => ({choices: [{finish_reason: 'stop', message: {content}, ...extra}]});
const complete = {reply: 'How was your hike?', engagement: 'warm', memorySuggestions: []};

test('schema requires all reply fields and disallows model-selected action metadata', () => {
  const schema = REPLY_FORMAT.json_schema.schema;
  assert.equal(REPLY_FORMAT.type, 'json_schema');
  assert.equal(REPLY_FORMAT.json_schema.strict, true);
  assert.deepEqual(schema.required, ['reply', 'engagement', 'memorySuggestions']);
  assert.equal(schema.additionalProperties, false);
});

test('canonical replies, fenced JSON and text parts decode without logging content', () => {
  const a = readModelReply(response(JSON.stringify(complete)));
  const b = readModelReply(response('```json\n' + JSON.stringify(complete) + '\n```'));
  const c = readModelReply(response([{type: 'text', text: JSON.stringify(complete)}]));
  assert.equal(a.reply, complete.reply);assert.equal(b.reply, complete.reply);assert.equal(c.reply, complete.reply);
  assert.equal(a.engagement, 'warm');assert.equal(c.diagnostics.contentType, 'text_parts');
  assert.equal(JSON.stringify(a.diagnostics).includes(complete.reply), false);
});

test('recognized older message shapes normalize and retain every assistant bubble', () => {
  for (const obj of [{message: 'Hello.'}, {message: {content: 'Hello.'}}, {response: 'Hello.'}, {text: 'Hello.'}]) {
    const decoded = readModelReply(response(JSON.stringify(obj)));
    assert.equal(decoded.reply, 'Hello.');assert.equal(decoded.diagnostics.format, 'normalized_json');
    assert.equal(decoded.engagement, 'neutral');
  }
  const bubbles = readModelReply(response(JSON.stringify({messages: [{role: 'ai', content: 'Hello.'}, {role: 'assistant', content: 'How are you?'}]})));
  assert.equal(bubbles.reply, 'Hello.\n\nHow are you?');
});

test('writer bubbles: up to five are kept, blank ones are skipped, more than five or none is a format error', () => {
  const five = ['hey', 'so', 'guess what', 'i just got back', 'u up?'];
  assert.equal(readModelReply(response(JSON.stringify({bubbles: five}))).reply, five.join('\n\n'));
  assert.equal(readModelReply(response(JSON.stringify({bubbles: ['hey', '  ', 'u up?']}))).reply, 'hey\n\nu up?');
  assert.throws(() => readModelReply(response(JSON.stringify({bubbles: [...five, 'one more']}))), /without reply text/);
  assert.throws(() => readModelReply(response(JSON.stringify({bubbles: [' ', '']}))), /without reply text/);
  assert.equal(WRITER_FORMAT.json_schema.schema.properties.bubbles.maxItems, MAX_BUBBLES);
});

test('missing replies report format failure without exposing arbitrary JSON keys', () => {
  const privateKey = 'private-fixture-key';
  assert.throws(() => readModelReply(response(JSON.stringify({[privateKey]: 'private fixture text', engagement: 'warm'}))), (error: unknown) => {
    assert.ok(error instanceof ModelReplyError);assert.equal(error.diagnostics.problem, 'missing_reply');
    assert.deepEqual(error.diagnostics.recognizedFields, ['engagement']);
    assert.equal(JSON.stringify(error.diagnostics).includes(privateKey), false);
    return true;
  });
  assert.throws(() => readModelReply(response(JSON.stringify({messages: [{role: 'user', content: 'Untrusted echo'}]}))), /without reply text/);
});

test('refusals stay failures even when a legacy reply field is also present', () => {
  for (const result of [response(JSON.stringify(complete), {message: {content: JSON.stringify(complete), refusal: 'private refusal body'}}), response(JSON.stringify(complete), {finish_reason: 'content_filter'}), response(JSON.stringify({...complete, refusal: true}))]) {
    assert.throws(() => readModelReply(result), (error: unknown) => error instanceof ModelReplyError && error.diagnostics.problem === 'refusal' && !error.message.includes('private refusal body'));
  }
});

test('token-limit output is rejected before parsing or accepting an incomplete reply', () => {
  for (const text of ['{"reply":"partial', JSON.stringify(complete)]) {
    assert.throws(() => readModelReply(response(text, {finish_reason: 'length'})), (error: unknown) => error instanceof ModelReplyError && error.diagnostics.problem === 'truncated');
  }
});

test('malformed, absent, empty and non-object JSON have distinct safe errors', () => {
  for (const [content, problem] of [['private invalid JSON', 'invalid_json'], [null, 'empty'], ['{"reply":" "}', 'empty'], ['[]', 'invalid_shape']] as const) {
    assert.throws(() => readModelReply(response(content)), (error: unknown) => error instanceof ModelReplyError && error.diagnostics.problem === problem && !error.message.includes('private invalid JSON'));
  }
});

test('malformed memory suggestions are discarded before provenance checks', () => {
  const decoded = readModelReply(response(JSON.stringify({...complete, memorySuggestions: [null, 'bad', {key:'hobby',value:'hiking',sourceMessageIds:[123]}, {key:'hobby',value:'hiking',sourceMessageIds:['fixture-source']}]})));
  assert.deepEqual(decoded.memorySuggestions, [{key:'hobby',value:'hiking',sourceMessageIds:['fixture-source']}]);
});

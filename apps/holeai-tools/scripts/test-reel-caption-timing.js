'use strict';

const assert = require('assert');
const timing = require('../lib/reel-caption-timing');

const normalized = timing.normalizeWhisperTiming([
  { word: 'hello', start: 0.2, end: 0.48 },
  { word: 'world', start: 0.45, end: 0.74 },
  { word: 'again', start: 1.24, end: 1.51 }
], [
  { id: 0, text: 'hello world', start: 0.18, end: 0.78 },
  { id: 1, text: 'again', start: 1.2, end: 1.58 }
], 3, { responseDuration: 1.58, timelineOffsetSeconds: 0.12 });

assert.strictEqual(normalized.words.length, 3, 'keeps all valid words');
assert.strictEqual(normalized.diagnostics.audioTimelineOffsetMs, 120, 'applies the audio/video stream offset');
assert(normalized.words[0].start >= 0.3 && normalized.words[0].start <= 0.33, 'moves word timing onto the video timeline');
assert(normalized.words[0].end <= normalized.words[1].start, 'repairs overlapping word boundaries');
assert.strictEqual(normalized.diagnostics.segmentCount, 2, 'keeps Whisper segment timing diagnostics');

const chunks = timing.buildCaptionChunks(normalized.words, 3);
assert.strictEqual(chunks.length, 2, 'splits phrases at a real speech pause');
assert(chunks[0].start <= normalized.words[0].start, 'adds a small speech lead-in');
assert(chunks[0].end > normalized.words[1].end, 'adds a small readable tail');
assert(chunks[0].end <= chunks[1].start, 'never creates overlapping caption blocks');
assert(chunks.every(chunk => Number((chunk.start * 100).toFixed(6)) % 1 === 0 && Number((chunk.end * 100).toFixed(6)) % 1 === 0), 'review times match ASS centisecond precision');

const timingWords = [
  ['we', 0.4, 0.58],
  ['need', 0.61, 0.82],
  ['better', 0.86, 1.1],
  ['caption', 1.14, 1.43],
  ['timing', 1.47, 1.72],
  ['now', 1.76, 1.95]
].map(([word, start, end]) => ({ word, start, end }));
const aligned = timing.alignCaptionTextToTimingWords('we really need better captions timing now', timingWords, 2.2);
assert.strictEqual(aligned.words.length, 7, 'keeps every OCR caption word');
assert(aligned.diagnostics.matchedWords >= 5, 'anchors OCR text to matching spoken words instead of proportional indexes');
assert(aligned.words.every((word, index, words) => index === 0 || word.start >= words[index - 1].start), 'keeps aligned OCR timing monotonic');
assert(aligned.words[5].start >= 1.4 && aligned.words[5].start <= 1.55, 'places a matched late word on its real spoken timestamp');

assert.strictEqual(timing.assTime(1.009, 'start'), '0:00:01.00', 'caption starts round down');
assert.strictEqual(timing.assTime(1.001, 'end'), '0:00:01.01', 'caption ends round up instead of disappearing early');
assert.strictEqual(timing.parseFrameRate('30000/1001').toFixed(3), '29.970', 'parses fractional reel frame rates');

console.log(JSON.stringify({
  ok: true,
  normalizedWords: normalized.words,
  chunks,
  alignment: aligned.diagnostics,
  assRange: [timing.assTime(chunks[0].start, 'start'), timing.assTime(chunks[0].end, 'end')]
}, null, 2));

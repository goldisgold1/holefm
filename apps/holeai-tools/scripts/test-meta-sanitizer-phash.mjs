import assert from 'node:assert/strict';
import { computeMetaSanitizerPHash, metaSanitizerPHashDistance, summarizeMetaSanitizerPHash } from '../src/metaSanitizerPhash.mjs';

const SIZE = 32;
const gradient = Uint8Array.from({ length: SIZE * SIZE }, (_unused, index) => {
  const x = index % SIZE;
  const y = Math.floor(index / SIZE);
  return 40 + ((x * 3 + y * 2) % 128);
});
const brighter = Uint8Array.from(gradient, value => Math.min(255, value + 12));
const shifted = Uint8Array.from({ length: SIZE * SIZE }, (_unused, index) => {
  const x = index % SIZE;
  const y = Math.floor(index / SIZE);
  return gradient[y * SIZE + ((x + 5) % SIZE)];
});

const baseHash = computeMetaSanitizerPHash(gradient);
const repeatHash = computeMetaSanitizerPHash(gradient);
const brightHash = computeMetaSanitizerPHash(brighter);
const shiftedHash = computeMetaSanitizerPHash(shifted);

assert.match(baseHash, /^[0-9a-f]{16}$/);
assert.equal(baseHash, repeatHash);
assert.equal(metaSanitizerPHashDistance(baseHash, repeatHash), 0);
assert.equal(metaSanitizerPHashDistance('0000000000000000', '0000000000000001'), 1);
assert.equal(metaSanitizerPHashDistance('0000000000000000', 'ffffffffffffffff'), 64);
assert.equal(metaSanitizerPHashDistance(baseHash, brightHash), metaSanitizerPHashDistance(brightHash, baseHash));
assert.ok(metaSanitizerPHashDistance(baseHash, brightHash) <= 8, 'pHash should be resilient to a modest uniform brightness shift.');
assert.ok(metaSanitizerPHashDistance(baseHash, shiftedHash) > 0, 'pHash should react to a geometric shift.');

const strictReview = summarizeMetaSanitizerPHash({
  beforeSamples: [{ fraction: null, hash: baseHash }],
  afterSamples: [{ fraction: null, hash: shiftedHash }],
  strength: 'aggressive',
  mediaType: 'image'
});
assert.equal(strictReview.policy.minimumDistance, 23);
assert.equal(strictReview.targetMet, strictReview.samples[0].distance >= 23);

console.log('Metadata sanitizer pHash tests passed.');

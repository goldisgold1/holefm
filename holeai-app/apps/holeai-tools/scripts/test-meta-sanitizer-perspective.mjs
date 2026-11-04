import assert from 'node:assert/strict';
import {
  applyMetaSanitizerAffineTransform,
  computeMetaSanitizerAffineTransform,
  getMetaSanitizerMaximumSourceQuad,
  interpolateMetaSanitizerQuad
} from '../src/metaSanitizerPerspective.mjs';

const almostEqual = (left, right, epsilon = 1e-8) => Math.abs(left - right) <= epsilon;
const assertPoint = (actual, expected) => {
  assert.ok(almostEqual(actual.x, expected.x), `Expected x=${expected.x}, received ${actual.x}`);
  assert.ok(almostEqual(actual.y, expected.y), `Expected y=${expected.y}, received ${actual.y}`);
};

const identitySource = [{ x: 0, y: 0 }, { x: 100, y: 0 }, { x: 0, y: 100 }];
const identity = computeMetaSanitizerAffineTransform(identitySource, identitySource);
assertPoint(applyMetaSanitizerAffineTransform(identity, { x: 37, y: 61 }), { x: 37, y: 61 });

const source = [{ x: 8, y: 4 }, { x: 94, y: 1 }, { x: 2, y: 98 }];
const destination = [{ x: 0, y: 0 }, { x: 1920, y: 0 }, { x: 0, y: 1080 }];
const transform = computeMetaSanitizerAffineTransform(source, destination);
source.forEach((point, index) => assertPoint(applyMetaSanitizerAffineTransform(transform, point), destination[index]));

const quad = getMetaSanitizerMaximumSourceQuad(4000, 3000);
assertPoint(interpolateMetaSanitizerQuad(quad, 0, 0), quad.topLeft);
assertPoint(interpolateMetaSanitizerQuad(quad, 1, 0), quad.topRight);
assertPoint(interpolateMetaSanitizerQuad(quad, 0, 1), quad.bottomLeft);
assertPoint(interpolateMetaSanitizerQuad(quad, 1, 1), quad.bottomRight);
for (const point of Object.values(quad)) {
  assert.ok(point.x >= 0 && point.x <= 4000);
  assert.ok(point.y >= 0 && point.y <= 3000);
}
assert.notEqual(quad.topLeft.y, quad.topRight.y, 'Maximum quad must include a real keystone tilt.');
assert.notEqual(quad.bottomLeft.y, quad.bottomRight.y, 'Maximum quad must include an asymmetric bottom edge.');

console.log('Metadata sanitizer perspective tests passed.');

import assert from 'node:assert/strict';
import { classifyMetaSanitizerMarkers } from '../src/metaSanitizerMarkers.mjs';

const xmp = { id: 'xmp', label: 'XMP packet' };
const aiSource = { id: 'ai-source', label: 'AI source label' };
const c2pa = { id: 'c2pa', label: 'C2PA / Content Credentials' };
const captureContext = {
  requestedInjection: true,
  injectionApplied: true,
  injectionFields: ['XMP-tiff:Make', 'XMP-exif:GPSLatitude'],
  afterTags: { 'XMP-tiff:Make': 'Apple' },
};

let result = classifyMetaSanitizerMarkers({ markers: [xmp], ...captureContext });
assert.equal(result.expectedCaptureXmp, true);
assert.deepEqual(result.allowedMarkers, [xmp]);
assert.deepEqual(result.blockingMarkers, []);

result = classifyMetaSanitizerMarkers({
  markers: [xmp],
  requestedInjection: false,
  injectionApplied: false,
  injectionFields: [],
  afterTags: { 'XMP-tiff:Make': 'Apple' },
});
assert.deepEqual(result.blockingMarkers, [xmp], 'Unrequested XMP must remain blocking.');

result = classifyMetaSanitizerMarkers({ markers: [xmp, aiSource, c2pa], ...captureContext });
assert.deepEqual(result.allowedMarkers, [xmp]);
assert.deepEqual(result.blockingMarkers, [aiSource, c2pa], 'AI-source and C2PA markers must remain blocking.');

result = classifyMetaSanitizerMarkers({
  markers: [xmp],
  ...captureContext,
  injectionApplied: false,
});
assert.deepEqual(result.blockingMarkers, [xmp], 'Requested but unapplied capture metadata must not whitelist XMP.');

console.log('Metadata sanitizer marker-classification tests passed.');

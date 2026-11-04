import assert from 'node:assert/strict';
import {
  META_SANITIZER_ENCODER_IDENTIFIER_IDS,
  inspectMetaSanitizerEncoderBmff,
  normalizeMetaSanitizerEncoderBmff,
  scanMetaSanitizerEncoderIdentifiers,
} from '../src/metaSanitizerEncoder.mjs';

const uint32 = (value) => {
  const bytes = Buffer.alloc(4);
  bytes.writeUInt32BE(value >>> 0, 0);
  return bytes;
};

const box = (type, payload = Buffer.alloc(0)) => Buffer.concat([
  uint32(8 + payload.length),
  Buffer.from(type, 'latin1'),
  payload,
]);

const writePascalCompressorName = (entry, value) => {
  const text = Buffer.from(value, 'latin1').subarray(0, 31);
  entry.fill(0, 50, 82);
  entry[50] = text.length;
  text.copy(entry, 51);
};

const visualSampleEntry = (type, compressorName, vendorId = '') => {
  const entry = Buffer.alloc(86);
  entry.writeUInt32BE(entry.length, 0);
  entry.write(type, 4, 4, 'latin1');
  entry.writeUInt16BE(1, 14);
  if (vendorId) entry.write(String(vendorId).slice(0, 4).padEnd(4, ' '), 20, 4, 'latin1');
  entry.writeUInt16BE(320, 32);
  entry.writeUInt16BE(240, 34);
  entry.writeUInt32BE(0x00480000, 36);
  entry.writeUInt32BE(0x00480000, 40);
  entry.writeUInt16BE(1, 48);
  writePascalCompressorName(entry, compressorName);
  entry.writeUInt16BE(24, 82);
  entry.writeInt16BE(-1, 84);
  return entry;
};

const handlerBox = (handlerType = 'vide', vendorId = '') => {
  const vendor = Buffer.alloc(4);
  if (vendorId) vendor.write(String(vendorId).slice(0, 4).padEnd(4, ' '), 0, 4, 'latin1');
  return box('hdlr', Buffer.concat([
    Buffer.alloc(4),
    Buffer.alloc(4),
    Buffer.from(String(handlerType).slice(0, 4).padEnd(4, ' '), 'latin1'),
    vendor,
    Buffer.alloc(8),
    Buffer.from('VideoHandler\0', 'latin1'),
  ]));
};

const stsd = (...entries) => box('stsd', Buffer.concat([
  Buffer.alloc(4),
  uint32(entries.length),
  ...entries,
]));

const bmff = ({
  sampleEntries = [visualSampleEntry('avc1', 'Lavc60.31.102 libx264')],
  mdatPayload = Buffer.from('ordinary payload', 'latin1'),
  majorBrand = 'isom',
  minorVersion = 512,
  compatibleBrands = ['isom', 'iso2', 'avc1', 'mp41'],
  handlerType = 'vide',
  handlerVendorId = '',
} = {}) => {
  const ftypPayload = Buffer.concat([
    Buffer.from(majorBrand, 'latin1'),
    uint32(minorVersion),
    ...compatibleBrands.map(brand => Buffer.from(brand, 'latin1')),
  ]);
  const sampleTable = box('stbl', stsd(...sampleEntries));
  const movie = box('moov', box('trak', box('mdia', Buffer.concat([
    handlerBox(handlerType, handlerVendorId),
    box('minf', sampleTable),
  ]))));
  return Buffer.concat([box('ftyp', ftypPayload), movie, box('mdat', mdatPayload)]);
};

const runScannerTests = () => {
  assert.deepEqual(META_SANITIZER_ENCODER_IDENTIFIER_IDS, [
    'x264-core',
    'libx264',
    'versioned-lavc',
    'versioned-lavf',
    'ffmpeg-tool-name',
    'ffmpeg-vendor-fourcc',
    'ffmpeg-version',
  ]);

  const source = Buffer.from([
    'x264 - core 164 r3172',
    'libx264',
    'Lavc60.31.102',
    'Lavf60.16.100',
    'FFmpeg',
    'FFMP',
    'ffmpeg version 6.1.1-essentials_build',
  ].join('|'), 'latin1');
  const whole = scanMetaSanitizerEncoderIdentifiers(source);
  assert.deepEqual(new Set(whole.map(finding => finding.id)), new Set(META_SANITIZER_ENCODER_IDENTIFIER_IDS));

  const splitPoints = [3, 11, 24, 33, 47, 66, source.length - 2];
  let cursor = 0;
  const chunks = [];
  for (const splitPoint of splitPoints) {
    chunks.push(source.subarray(cursor, splitPoint));
    cursor = splitPoint;
  }
  chunks.push(source.subarray(cursor));
  assert.deepEqual(scanMetaSanitizerEncoderIdentifiers(chunks), whole, 'chunked scanning must bridge identifiers split across chunks');

  assert.deepEqual(
    scanMetaSanitizerEncoderIdentifiers(Buffer.from('LAVC Lavf VideoHandler H.264', 'latin1')),
    [],
    'short generic strings must not be treated as strong tooling identifiers',
  );
};

const runStructuralNormalizationTests = () => {
  const payloadSentinel = Buffer.from('payload avc1 Lavc60.31.102 libx264 must remain byte-for-byte', 'latin1');
  const source = bmff({
    sampleEntries: [visualSampleEntry('avc1', 'Lavc60.31.102 libx264', 'FFMP')],
    mdatPayload: payloadSentinel,
    majorBrand: 'mp42',
    minorVersion: 0,
    compatibleBrands: ['isom', 'mp42', 'iso2', 'avc1'],
    handlerVendorId: 'FFMP',
  });
  const originalLength = source.length;
  const payloadOffset = source.indexOf(payloadSentinel);
  assert.ok(payloadOffset > 0);

  const result = normalizeMetaSanitizerEncoderBmff(source, {
    capturePlatform: 'neutral',
    containerProfile: 'neutral',
    compressorNameMode: 'h264',
  });
  assert.ok(Buffer.isBuffer(result.buffer), 'a Buffer input should produce a Buffer output');
  assert.equal(result.buffer.length, originalLength, 'normalization must preserve exact file length');
  assert.notStrictEqual(result.buffer, source, 'normalization must clone instead of mutating the caller buffer');
  assert.deepEqual(result.buffer.subarray(payloadOffset, payloadOffset + payloadSentinel.length), payloadSentinel, 'mdat payload must never be rewritten by string search');
  assert.deepEqual(source.subarray(payloadOffset, payloadOffset + payloadSentinel.length), payloadSentinel, 'source buffer must remain unchanged');

  assert.deepEqual(result.buffer.subarray(0, 32), Buffer.concat([
    uint32(32),
    Buffer.from('ftypisom', 'latin1'),
    uint32(512),
    Buffer.from('isomiso2avc1mp41', 'latin1'),
  ]));
  assert.deepEqual(result.inspection.fileType, {
    offset: 0,
    size: 32,
    majorBrand: 'isom',
    minorVersion: 512,
    compatibleBrands: ['isom', 'iso2', 'avc1', 'mp41'],
  });
  assert.equal(result.inspection.compressorNames.length, 1);
  assert.equal(result.inspection.compressorNames[0].value, 'H.264');
  assert.equal(result.inspection.compressorNames[0].vendorId, '');
  assert.deepEqual(result.inspection.handlerVendorIds.map(entry => entry.vendorId), ['']);
  assert.ok(result.changes.some(change => change.type === 'neutral-ftyp'));
  assert.ok(result.changes.some(change => change.type === 'compressor-name'));
  assert.ok(result.changes.some(change => change.type === 'sample-vendor-id'));
  assert.ok(result.changes.some(change => change.type === 'handler-vendor-id'));

  const idempotentResult = normalizeMetaSanitizerEncoderBmff(result.buffer, {
    capturePlatform: 'neutral',
    containerProfile: 'neutral',
    compressorNameMode: 'h264',
  });
  assert.equal(idempotentResult.changed, false, 'running the neutral normalizer twice must be idempotent');
  assert.deepEqual(idempotentResult.buffer, result.buffer);
  assert.deepEqual(idempotentResult.warnings, []);

  const remainingPayloadFindings = scanMetaSanitizerEncoderIdentifiers(result.buffer);
  assert.ok(remainingPayloadFindings.some(finding => finding.id === 'libx264'), 'scanner must still report a deliberate payload sentinel even though the structural normalizer leaves it untouched');

  const h264Result = normalizeMetaSanitizerEncoderBmff(
    bmff({ mdatPayload: Buffer.from('clean payload', 'latin1') }),
    { compressorNameMode: 'h264' },
  );
  assert.equal(h264Result.inspection.compressorNames[0].value, 'H.264');

  const hevcResult = normalizeMetaSanitizerEncoderBmff(
    bmff({ sampleEntries: [visualSampleEntry('hvc1', 'Lavc60.31.102 libx264')] }),
    { compressorNameMode: 'h264' },
  );
  assert.equal(hevcResult.inspection.compressorNames[0].value, '', 'H.264 must never be stamped into an HEVC sample entry');

  const cleanSource = bmff({ sampleEntries: [
    visualSampleEntry('avc3', 'H.264'),
    visualSampleEntry('hev1', 'HEVC'),
  ] });
  const cleanResult = normalizeMetaSanitizerEncoderBmff(cleanSource);
  assert.deepEqual(cleanResult.buffer, cleanSource, 'clean compressor names should be preserved');
  assert.equal(cleanResult.changed, false);
  assert.deepEqual(cleanResult.inspection.compressorNames.map(entry => entry.value), ['H.264', 'HEVC']);

  const appleSource = bmff();
  const appleFtyp = Buffer.from(appleSource.subarray(0, 32));
  const appleResult = normalizeMetaSanitizerEncoderBmff(appleSource, { capturePlatform: 'apple' });
  assert.deepEqual(appleResult.buffer.subarray(0, 32), appleFtyp, 'Apple capture must not receive Android ftyp normalization');
  assert.ok(appleResult.changes.every(change => change.type !== 'android-ftyp'));

  const payloadOnly = box('mdat', Buffer.from('fake stsd avc1 Lavc60.31.102 libx264', 'latin1'));
  const payloadOnlyResult = normalizeMetaSanitizerEncoderBmff(payloadOnly);
  assert.deepEqual(payloadOnlyResult.buffer, payloadOnly, 'an avc1-looking payload outside the structural stsd path must not be mutated');

  const inspection = inspectMetaSanitizerEncoderBmff(result.buffer);
  assert.equal(inspection.fileType.majorBrand, 'isom');
  assert.equal(inspection.fileType.minorVersion, 512);
  assert.deepEqual(inspection.fileType.compatibleBrands, ['isom', 'iso2', 'avc1', 'mp41']);
  assert.equal(inspection.compressorNames[0].value, 'H.264');
  assert.equal(inspection.compressorNames[0].vendorId, '');
  assert.deepEqual(inspection.handlerVendorIds.map(entry => entry.vendorId), ['']);
};

runScannerTests();
runStructuralNormalizationTests();
console.log('meta sanitizer encoder tests passed');

const ASCII_DECODER = new TextDecoder('latin1');

const TOOLING_IDENTIFIER_DEFINITIONS = Object.freeze([
  {
    id: 'x264-core',
    label: 'x264 core build string',
    source: String.raw`\bx264\s*-\s*core(?:\s+\d+)?\b`,
  },
  {
    id: 'libx264',
    label: 'libx264 encoder name',
    source: String.raw`\blibx264\b`,
  },
  {
    id: 'versioned-lavc',
    label: 'versioned Lavc encoder name',
    source: String.raw`\bLavc(?:\s+version\s+)?\d+(?:\.\d+){1,3}\b`,
  },
  {
    id: 'versioned-lavf',
    label: 'versioned Lavf muxer name',
    source: String.raw`\bLavf(?:\s+version\s+)?\d+(?:\.\d+){1,3}\b`,
  },
  {
    id: 'ffmpeg-tool-name',
    label: 'FFmpeg tool name',
    source: String.raw`\bFFmpeg\b`,
  },
  {
    id: 'ffmpeg-vendor-fourcc',
    label: 'FFmpeg vendor fourcc',
    source: String.raw`\bFFMP\b`,
  },
  {
    id: 'ffmpeg-version',
    label: 'FFmpeg version string',
    source: String.raw`\bffmpeg\s+version\s+(?:n?\d+(?:\.\d+){0,3}(?:-[0-9A-Za-z._-]+)?|git-[0-9A-Za-z._-]+|N-\d+(?:-g[0-9A-Fa-f]+)?)\b`,
  },
]);

const SCAN_OVERLAP_BYTES = 256;
const VISUAL_SAMPLE_ENTRY_TYPES = new Set(['avc1', 'avc3', 'hvc1', 'hev1']);
const VISUAL_SAMPLE_ENTRY_MIN_SIZE = 86;
const VISUAL_SAMPLE_ENTRY_VENDOR_OFFSET = 20;
const VISUAL_SAMPLE_ENTRY_VENDOR_SIZE = 4;
const VISUAL_SAMPLE_ENTRY_COMPRESSOR_OFFSET = 50;
const VISUAL_SAMPLE_ENTRY_COMPRESSOR_SIZE = 32;
const HANDLER_BOX_MIN_SIZE = 24;
const HANDLER_TYPE_OFFSET = 16;
const HANDLER_VENDOR_OFFSET = 20;

const isByteView = (value) => (
  value instanceof Uint8Array
  || (typeof ArrayBuffer !== 'undefined' && ArrayBuffer.isView(value))
);

const toUint8Array = (value) => {
  if (value instanceof Uint8Array) return value;
  if (value instanceof ArrayBuffer) return new Uint8Array(value);
  if (typeof SharedArrayBuffer !== 'undefined' && value instanceof SharedArrayBuffer) return new Uint8Array(value);
  if (isByteView(value)) return new Uint8Array(value.buffer, value.byteOffset, value.byteLength);
  throw new TypeError('Expected a Buffer, Uint8Array, ArrayBuffer, or iterable of byte chunks.');
};

const cloneBytesPreservingBuffer = (value) => {
  const source = toUint8Array(value);
  const copy = new Uint8Array(source.byteLength);
  copy.set(source);
  if (typeof Buffer !== 'undefined' && typeof Buffer.isBuffer === 'function' && Buffer.isBuffer(value)) {
    return Buffer.from(copy);
  }
  return copy;
};

const normalizeChunks = (input) => {
  if (input instanceof ArrayBuffer || (typeof SharedArrayBuffer !== 'undefined' && input instanceof SharedArrayBuffer) || isByteView(input)) {
    return [toUint8Array(input)];
  }
  if (!input || typeof input[Symbol.iterator] !== 'function') {
    throw new TypeError('Expected a Buffer, Uint8Array, ArrayBuffer, or iterable of byte chunks.');
  }
  return input;
};

const concatBytes = (left, right) => {
  if (left.byteLength === 0) return right;
  if (right.byteLength === 0) return left;
  const combined = new Uint8Array(left.byteLength + right.byteLength);
  combined.set(left, 0);
  combined.set(right, left.byteLength);
  return combined;
};

/**
 * Scan a whole byte buffer or an iterable of byte chunks for strong, explicit
 * FFmpeg/x264 tooling identifiers. Chunk boundaries are bridged with a small
 * overlap so callers can scan streams without concatenating an entire video.
 */
export const scanMetaSanitizerEncoderIdentifiers = (input) => {
  const chunks = normalizeChunks(input);
  const findingsByKey = new Map();
  let carry = new Uint8Array(0);
  let processedBytes = 0;

  for (const rawChunk of chunks) {
    const chunk = toUint8Array(rawChunk);
    const combined = concatBytes(carry, chunk);
    const combinedStart = processedBytes - carry.byteLength;
    const text = ASCII_DECODER.decode(combined);

    for (const definition of TOOLING_IDENTIFIER_DEFINITIONS) {
      const regex = new RegExp(definition.source, 'gi');
      for (let match = regex.exec(text); match; match = regex.exec(text)) {
        const offset = combinedStart + match.index;
        if (offset < 0) continue;
        const key = `${definition.id}:${offset}`;
        const finding = {
          id: definition.id,
          label: definition.label,
          offset,
          length: match[0].length,
          match: match[0],
        };
        const previous = findingsByKey.get(key);
        if (!previous || finding.length > previous.length) findingsByKey.set(key, finding);
      }
    }

    processedBytes += chunk.byteLength;
    const carryStart = Math.max(0, combined.byteLength - SCAN_OVERLAP_BYTES);
    carry = combined.slice(carryStart);
  }

  const findings = Array.from(findingsByKey.values());
  findings.sort((left, right) => left.offset - right.offset || left.id.localeCompare(right.id));
  return findings;
};

export const META_SANITIZER_ENCODER_IDENTIFIER_IDS = Object.freeze(
  TOOLING_IDENTIFIER_DEFINITIONS.map(({ id }) => id),
);

const readUint32 = (bytes, offset) => (
  ((bytes[offset] * 0x1000000)
    + (bytes[offset + 1] << 16)
    + (bytes[offset + 2] << 8)
    + bytes[offset + 3]) >>> 0
);

const writeUint32 = (bytes, offset, value) => {
  const normalized = Number(value) >>> 0;
  bytes[offset] = (normalized >>> 24) & 0xff;
  bytes[offset + 1] = (normalized >>> 16) & 0xff;
  bytes[offset + 2] = (normalized >>> 8) & 0xff;
  bytes[offset + 3] = normalized & 0xff;
};

const readUint64Safe = (bytes, offset) => {
  let value = 0n;
  for (let index = 0; index < 8; index += 1) value = (value << 8n) | BigInt(bytes[offset + index]);
  return value <= BigInt(Number.MAX_SAFE_INTEGER) ? Number(value) : null;
};

const writeAscii = (bytes, offset, value) => {
  for (let index = 0; index < value.length; index += 1) bytes[offset + index] = value.charCodeAt(index) & 0xff;
};

const readAscii = (bytes, offset, length) => {
  let value = '';
  for (let index = 0; index < length; index += 1) value += String.fromCharCode(bytes[offset + index]);
  return value;
};

const parseBoxes = (bytes, start, end, warnings, path) => {
  const boxes = [];
  let cursor = start;
  while (cursor + 8 <= end) {
    const size32 = readUint32(bytes, cursor);
    const type = readAscii(bytes, cursor + 4, 4);
    let headerSize = 8;
    let size = size32;

    if (size32 === 1) {
      if (cursor + 16 > end) {
        warnings.push(`${path}: truncated extended-size ${type || 'box'} at ${cursor}`);
        break;
      }
      headerSize = 16;
      size = readUint64Safe(bytes, cursor + 8);
      if (size == null) {
        warnings.push(`${path}: unsupported box size above Number.MAX_SAFE_INTEGER at ${cursor}`);
        break;
      }
    } else if (size32 === 0) {
      size = end - cursor;
    }

    if (!Number.isSafeInteger(size) || size < headerSize || cursor + size > end) {
      warnings.push(`${path}: invalid ${type || 'box'} size ${String(size)} at ${cursor}`);
      break;
    }

    boxes.push({
      type,
      start: cursor,
      end: cursor + size,
      size,
      headerSize,
      payloadStart: cursor + headerSize,
    });
    cursor += size;
    if (size32 === 0) break;
  }

  if (cursor < end && end - cursor >= 8) warnings.push(`${path}: stopped before ${end - cursor} trailing bytes`);
  return boxes;
};

const findChildBoxes = (bytes, parent, type, warnings, path) => (
  parseBoxes(bytes, parent.payloadStart, parent.end, warnings, path).filter(box => box.type === type)
);

const findVisualSampleEntries = (bytes, warnings) => {
  const entries = [];
  const topLevel = parseBoxes(bytes, 0, bytes.byteLength, warnings, 'root');
  const moovBoxes = topLevel.filter(box => box.type === 'moov');

  for (const moov of moovBoxes) {
    for (const trak of findChildBoxes(bytes, moov, 'trak', warnings, 'moov')) {
      for (const mdia of findChildBoxes(bytes, trak, 'mdia', warnings, 'moov/trak')) {
        for (const minf of findChildBoxes(bytes, mdia, 'minf', warnings, 'moov/trak/mdia')) {
          for (const stbl of findChildBoxes(bytes, minf, 'stbl', warnings, 'moov/trak/mdia/minf')) {
            for (const stsd of findChildBoxes(bytes, stbl, 'stsd', warnings, 'moov/trak/mdia/minf/stbl')) {
              if (stsd.payloadStart + 8 > stsd.end) {
                warnings.push(`stsd: truncated full-box header at ${stsd.start}`);
                continue;
              }
              const entryCount = readUint32(bytes, stsd.payloadStart + 4);
              const parsedEntries = parseBoxes(
                bytes,
                stsd.payloadStart + 8,
                stsd.end,
                warnings,
                'moov/trak/mdia/minf/stbl/stsd',
              );
              const boundedCount = Math.min(entryCount, parsedEntries.length);
              for (let index = 0; index < boundedCount; index += 1) {
                const entry = parsedEntries[index];
                if (VISUAL_SAMPLE_ENTRY_TYPES.has(entry.type)) entries.push(entry);
              }
              if (entryCount > parsedEntries.length) {
                warnings.push(`stsd: declared ${entryCount} entries but parsed ${parsedEntries.length}`);
              }
            }
          }
        }
      }
    }
  }
  return entries;
};

const findHandlerBoxes = (bytes, warnings) => {
  const handlers = [];
  const topLevel = parseBoxes(bytes, 0, bytes.byteLength, warnings, 'root');
  const parseMetadataHandlers = (meta, path) => {
    if (meta.payloadStart + 4 > meta.end) {
      warnings.push(`${path}: truncated meta full-box header at ${meta.start}`);
      return;
    }
    parseBoxes(bytes, meta.payloadStart + 4, meta.end, warnings, path)
      .filter(box => box.type === 'hdlr')
      .forEach(handler => handlers.push(handler));
  };

  for (const moov of topLevel.filter(box => box.type === 'moov')) {
    const moovChildren = parseBoxes(bytes, moov.payloadStart, moov.end, warnings, 'moov');
    for (const trak of moovChildren.filter(box => box.type === 'trak')) {
      for (const mdia of findChildBoxes(bytes, trak, 'mdia', warnings, 'moov/trak')) {
        findChildBoxes(bytes, mdia, 'hdlr', warnings, 'moov/trak/mdia').forEach(handler => handlers.push(handler));
      }
    }
    moovChildren.filter(box => box.type === 'meta').forEach(meta => parseMetadataHandlers(meta, 'moov/meta'));
    for (const udta of moovChildren.filter(box => box.type === 'udta')) {
      parseBoxes(bytes, udta.payloadStart, udta.end, warnings, 'moov/udta')
        .filter(box => box.type === 'meta')
        .forEach(meta => parseMetadataHandlers(meta, 'moov/udta/meta'));
    }
  }
  return handlers;
};

const decodeVendorId = (bytes, offset) => {
  const value = readAscii(bytes, offset, 4);
  return /^\0{4}$/.test(value) ? '' : value;
};

const writeVendorId = (bytes, offset, value = '') => {
  bytes.fill(0, offset, offset + 4);
  if (value) writeAscii(bytes, offset, String(value).slice(0, 4).padEnd(4, ' '));
};

const decodeCompressorName = (bytes, fieldOffset) => {
  const declaredLength = Math.min(bytes[fieldOffset], VISUAL_SAMPLE_ENTRY_COMPRESSOR_SIZE - 1);
  const text = readAscii(bytes, fieldOffset + 1, declaredLength);
  return text.replace(/\0+$/g, '').trim();
};

const writeCompressorName = (bytes, fieldOffset, value) => {
  bytes.fill(0, fieldOffset, fieldOffset + VISUAL_SAMPLE_ENTRY_COMPRESSOR_SIZE);
  if (!value) return;
  const asciiValue = String(value).replace(/[^\x20-\x7e]/g, '').slice(0, VISUAL_SAMPLE_ENTRY_COMPRESSOR_SIZE - 1);
  bytes[fieldOffset] = asciiValue.length;
  writeAscii(bytes, fieldOffset + 1, asciiValue);
};

const compressorContainsFfmpegIdentity = (value) => /(?:Lavc|libx264)/i.test(value);

const normalizeVendorIdsInPlace = (bytes, capturePlatform, warnings, changes) => {
  for (const entry of findVisualSampleEntries(bytes, warnings)) {
    if (entry.size < VISUAL_SAMPLE_ENTRY_MIN_SIZE) continue;
    const offset = entry.start + VISUAL_SAMPLE_ENTRY_VENDOR_OFFSET;
    const before = decodeVendorId(bytes, offset);
    if (!before) continue;
    writeVendorId(bytes, offset, '');
    changes.push({ type: 'sample-vendor-id', sampleEntryType: entry.type, offset, before, after: '' });
  }

  for (const handler of findHandlerBoxes(bytes, warnings)) {
    if (handler.size < HANDLER_BOX_MIN_SIZE) {
      warnings.push(`hdlr: handler box is too short at ${handler.start}`);
      continue;
    }
    const handlerType = readAscii(bytes, handler.start + HANDLER_TYPE_OFFSET, 4);
    const offset = handler.start + HANDLER_VENDOR_OFFSET;
    const before = decodeVendorId(bytes, offset);
    let after = before;
    if (capturePlatform === 'android' || capturePlatform === 'neutral') after = '';
    else if (capturePlatform === 'apple') after = handlerType === 'mdta' ? '' : 'appl';
    else if (/^(?:FFMP|FFmpeg)$/i.test(before)) after = '';
    if (after === before) continue;
    writeVendorId(bytes, offset, after);
    changes.push({ type: 'handler-vendor-id', handlerType, offset, before, after });
  }
};

const normalizeCompressorNamesInPlace = (bytes, mode, warnings, changes) => {
  const entries = findVisualSampleEntries(bytes, warnings);
  for (const entry of entries) {
    if (entry.size < VISUAL_SAMPLE_ENTRY_MIN_SIZE) {
      warnings.push(`${entry.type}: visual sample entry is too short at ${entry.start}`);
      continue;
    }
    const compressorOffset = entry.start + VISUAL_SAMPLE_ENTRY_COMPRESSOR_OFFSET;
    const before = decodeCompressorName(bytes, compressorOffset);
    const isAvc = entry.type === 'avc1' || entry.type === 'avc3';
    const canonicalAvcName = mode === 'h264' && isAvc;
    if (!canonicalAvcName && !compressorContainsFfmpegIdentity(before)) continue;

    const replacement = canonicalAvcName ? 'H.264' : '';
    if (before === replacement) continue;
    writeCompressorName(bytes, compressorOffset, replacement);
    changes.push({
      type: 'compressor-name',
      sampleEntryType: entry.type,
      offset: compressorOffset,
      before,
      after: replacement,
    });
  }
};

const normalizeAndroidFtypInPlace = (bytes, warnings, changes) => {
  const topLevel = parseBoxes(bytes, 0, bytes.byteLength, warnings, 'root');
  const ftyp = topLevel.find(box => box.type === 'ftyp');
  if (!ftyp) {
    warnings.push('ftyp: no top-level ftyp box was found');
    return;
  }
  if (
    ftyp.size === 24
    && ftyp.headerSize === 8
    && readAscii(bytes, ftyp.start + 8, 4) === 'mp42'
    && readUint32(bytes, ftyp.start + 12) === 0
    && readAscii(bytes, ftyp.start + 16, 4) === 'isom'
    && readAscii(bytes, ftyp.start + 20, 4) === 'mp42'
  ) {
    return;
  }
  if (ftyp.size !== 32 || ftyp.headerSize !== 8) {
    warnings.push(`ftyp: Android normalization requires an exact 32-byte box; found ${ftyp.size}`);
    return;
  }

  const before = {
    majorBrand: readAscii(bytes, ftyp.start + 8, 4),
    minorVersion: readUint32(bytes, ftyp.start + 12),
    compatibleBrands: [
      readAscii(bytes, ftyp.start + 16, 4),
      readAscii(bytes, ftyp.start + 20, 4),
      readAscii(bytes, ftyp.start + 24, 4),
      readAscii(bytes, ftyp.start + 28, 4),
    ],
  };

  writeUint32(bytes, ftyp.start, 24);
  writeAscii(bytes, ftyp.start + 4, 'ftyp');
  writeAscii(bytes, ftyp.start + 8, 'mp42');
  writeUint32(bytes, ftyp.start + 12, 0);
  writeAscii(bytes, ftyp.start + 16, 'isom');
  writeAscii(bytes, ftyp.start + 20, 'mp42');
  writeUint32(bytes, ftyp.start + 24, 8);
  writeAscii(bytes, ftyp.start + 28, 'free');

  changes.push({
    type: 'android-ftyp',
    offset: ftyp.start,
    before,
    after: { majorBrand: 'mp42', minorVersion: 0, compatibleBrands: ['isom', 'mp42'] },
  });
};

const normalizeNeutralFtypInPlace = (bytes, warnings, changes) => {
  const topLevel = parseBoxes(bytes, 0, bytes.byteLength, warnings, 'root');
  const ftyp = topLevel.find(box => box.type === 'ftyp');
  if (!ftyp) {
    warnings.push('ftyp: no top-level ftyp box was found');
    return;
  }
  const desiredBrands = ['isom', 'iso2', 'avc1', 'mp41'];
  const existingBrands = [];
  for (let offset = ftyp.start + 16; offset + 4 <= ftyp.end; offset += 4) existingBrands.push(readAscii(bytes, offset, 4));
  if (
    ftyp.size === 32
    && ftyp.headerSize === 8
    && readAscii(bytes, ftyp.start + 8, 4) === 'isom'
    && readUint32(bytes, ftyp.start + 12) === 512
    && existingBrands.join('|') === desiredBrands.join('|')
  ) return;
  if (ftyp.size !== 32 || ftyp.headerSize !== 8) {
    warnings.push(`ftyp: neutral normalization requires an exact 32-byte box; found ${ftyp.size}`);
    return;
  }
  const before = {
    majorBrand: readAscii(bytes, ftyp.start + 8, 4),
    minorVersion: readUint32(bytes, ftyp.start + 12),
    compatibleBrands: existingBrands,
  };
  writeUint32(bytes, ftyp.start, 32);
  writeAscii(bytes, ftyp.start + 4, 'ftyp');
  writeAscii(bytes, ftyp.start + 8, 'isom');
  writeUint32(bytes, ftyp.start + 12, 512);
  desiredBrands.forEach((brand, index) => writeAscii(bytes, ftyp.start + 16 + index * 4, brand));
  changes.push({
    type: 'neutral-ftyp',
    offset: ftyp.start,
    before,
    after: { majorBrand: 'isom', minorVersion: 512, compatibleBrands: desiredBrands },
  });
};

/**
 * Inspect only the structurally-addressed BMFF fields used by the sanitizer.
 */
export const inspectMetaSanitizerEncoderBmff = (input) => {
  const bytes = toUint8Array(input);
  const warnings = [];
  const topLevel = parseBoxes(bytes, 0, bytes.byteLength, warnings, 'root');
  const ftyp = topLevel.find(box => box.type === 'ftyp');
  const compressorNames = findVisualSampleEntries(bytes, warnings)
    .filter(entry => entry.size >= VISUAL_SAMPLE_ENTRY_MIN_SIZE)
    .map(entry => ({
      sampleEntryType: entry.type,
      offset: entry.start + VISUAL_SAMPLE_ENTRY_COMPRESSOR_OFFSET,
      vendorId: decodeVendorId(bytes, entry.start + VISUAL_SAMPLE_ENTRY_VENDOR_OFFSET),
      value: decodeCompressorName(bytes, entry.start + VISUAL_SAMPLE_ENTRY_COMPRESSOR_OFFSET),
    }));
  const handlerVendorIds = findHandlerBoxes(bytes, warnings)
    .filter(handler => handler.size >= HANDLER_BOX_MIN_SIZE)
    .map(handler => ({
      handlerType: readAscii(bytes, handler.start + HANDLER_TYPE_OFFSET, 4),
      offset: handler.start + HANDLER_VENDOR_OFFSET,
      vendorId: decodeVendorId(bytes, handler.start + HANDLER_VENDOR_OFFSET),
    }));

  let fileType = null;
  if (ftyp && ftyp.size >= 16) {
    const compatibleBrands = [];
    for (let offset = ftyp.start + 16; offset + 4 <= ftyp.end; offset += 4) {
      compatibleBrands.push(readAscii(bytes, offset, 4));
    }
    fileType = {
      offset: ftyp.start,
      size: ftyp.size,
      majorBrand: readAscii(bytes, ftyp.start + 8, 4),
      minorVersion: readUint32(bytes, ftyp.start + 12),
      compatibleBrands,
    };
  }

  return { fileType, compressorNames, handlerVendorIds, warnings };
};

/**
 * Clone and normalize structurally-known encoder fields. This never searches
 * for and rewrites arbitrary byte strings in mdat or other media payloads.
 */
export const normalizeMetaSanitizerEncoderBmff = (input, options = {}) => {
  const buffer = cloneBytesPreservingBuffer(input);
  const bytes = toUint8Array(buffer);
  const warnings = [];
  const changes = [];
  const capturePlatform = String(options.capturePlatform || '').trim().toLowerCase();
  const androidCapture = options.androidCapture === true || capturePlatform === 'android';
  const containerProfile = String(options.containerProfile || '').trim().toLowerCase();
  const neutralProfile = capturePlatform === 'neutral' || containerProfile === 'neutral';
  const compressorNameMode = neutralProfile || options.compressorNameMode === 'h264' ? 'h264' : 'zero';
  const vendorProfile = neutralProfile ? 'neutral' : capturePlatform;

  normalizeVendorIdsInPlace(bytes, vendorProfile, warnings, changes);
  normalizeCompressorNamesInPlace(bytes, compressorNameMode, warnings, changes);
  if (neutralProfile) normalizeNeutralFtypInPlace(bytes, warnings, changes);
  else if (androidCapture) normalizeAndroidFtypInPlace(bytes, warnings, changes);

  return {
    buffer,
    changed: changes.length > 0,
    changes,
    warnings,
    inspection: inspectMetaSanitizerEncoderBmff(buffer),
  };
};

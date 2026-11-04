// v188: CLI around HoleA.I's own src/metaSanitizerEncoder.mjs (copied unchanged as holeai_meta_encoder.mjs).
//   node holeai_meta_encoder_cli.mjs normalize FILE  -> rewrites FILE in place exactly like the app's
//        normalizeMetaSanitizerVideoEncoderFingerprint (capturePlatform/containerProfile 'neutral', compressorNameMode 'h264')
//   node holeai_meta_encoder_cli.mjs scan FILE       -> FFmpeg/x264 tooling strings still in the file
//   node holeai_meta_encoder_cli.mjs seed TEXT       -> metaSanitizerStableSeed(TEXT) (parity check for repurpose.py)
import fs from 'node:fs';
import { normalizeMetaSanitizerEncoderBmff, scanMetaSanitizerEncoderIdentifiers } from './holeai_meta_encoder.mjs';

const [cmd, arg] = process.argv.slice(2);
if (cmd === 'normalize') {
  const result = normalizeMetaSanitizerEncoderBmff(fs.readFileSync(arg), {
    capturePlatform: 'neutral', containerProfile: 'neutral', compressorNameMode: 'h264'
  });
  if (result.changed) fs.writeFileSync(arg, result.buffer);
  console.log(JSON.stringify({
    changed: result.changed, changes: result.changes, warnings: result.warnings,
    fileType: result.inspection?.fileType || null, compressorNames: result.inspection?.compressorNames || [],
    handlerVendorIds: result.inspection?.handlerVendorIds || []
  }));
} else if (cmd === 'scan') {
  // scan every top-level box except mdat (compressed media bytes match short patterns like "fFmp" by chance;
  // the app's normaliser never touches mdat either)
  const buf = fs.readFileSync(arg);
  const parts = [];
  for (let off = 0; off + 8 <= buf.length;) {
    let size = buf.readUInt32BE(off);
    const type = buf.toString('latin1', off + 4, off + 8);
    if (size === 1 && off + 16 <= buf.length) size = Number(buf.readBigUInt64BE(off + 8));
    else if (size === 0) size = buf.length - off;
    if (size < 8) { parts.push(buf.subarray(off)); break; }
    if (type !== 'mdat') parts.push(buf.subarray(off, Math.min(buf.length, off + size)));
    off += size;
  }
  const found = scanMetaSanitizerEncoderIdentifiers(parts);
  console.log(JSON.stringify({ identifiers: found.map(f => ({ id: f.id, match: f.match, offset: f.offset })) }));
} else if (cmd === 'seed') {
  const text = String(arg || 'hole-ai-metadata-sanitizer');
  let seed = 2166136261;
  for (let i = 0; i < text.length; i++) seed = Math.imul(seed ^ text.charCodeAt(i), 16777619) >>> 0;
  console.log((seed & 0x7fffffff) || 1);
} else {
  console.error('usage: normalize FILE | scan FILE | seed TEXT');
  process.exit(2);
}

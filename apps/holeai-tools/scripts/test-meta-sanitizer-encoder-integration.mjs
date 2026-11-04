import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import ffmpegPath from 'ffmpeg-static';
import {
  normalizeMetaSanitizerEncoderBmff,
  scanMetaSanitizerEncoderIdentifiers
} from '../src/metaSanitizerEncoder.mjs';

const projectRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const exiftoolPath = join(projectRoot, 'tools', process.platform === 'win32' ? 'exiftool.exe' : 'exiftool');
assert.ok(existsSync(exiftoolPath), 'The official ExifTool runtime must be bundled in tools.');

const run = (command, args, options = {}) => execFileSync(command, args, {
  encoding: options.encoding ?? null,
  maxBuffer: 32 * 1024 * 1024,
  windowsHide: true,
  stdio: options.encoding ? ['ignore', 'pipe', 'pipe'] : ['ignore', 'ignore', 'pipe']
});

const workDir = mkdtempSync(join(tmpdir(), 'holeai-encoder-integration-'));
const sourcePath = join(workDir, 'source.mp4');
const encodedPath = join(workDir, 'encoded.mp4');
const cleanedPath = join(workDir, 'cleaned.mp4');
const seiPath = join(workDir, 'sei.h264');

try {
  run(ffmpegPath, [
    '-hide_banner', '-loglevel', 'error', '-y',
    '-f', 'lavfi', '-i', 'testsrc2=size=320x240:rate=24',
    '-f', 'lavfi', '-i', 'sine=frequency=880:sample_rate=44100',
    '-t', '2', '-shortest',
    '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
    '-c:a', 'aac', sourcePath
  ]);

  run(ffmpegPath, [
    '-hide_banner', '-loglevel', 'error', '-y', '-i', sourcePath,
    '-map', '0:V:0', '-map', '0:a:0?',
    '-vf', 'eq=brightness=-0.006:contrast=1.002:saturation=1.005,noise=alls=18:allf=t+u:all_seed=12345,scale=ceil(iw/0.98/2)*2:ceil(ih/0.98/2)*2:flags=lanczos,crop=trunc(iw*0.98/2)*2:trunc(ih*0.98/2)*2,pad=ceil(iw/2)*2:ceil(ih/2)*2:0:0:color=black,setsar=0,format=yuv420p',
    '-af', 'aresample=44100,asetrate=43747.200,aresample=44100,atempo=1.01108871',
    '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '22', '-profile:v', 'high', '-level:v', '4.0', '-pix_fmt', 'yuv420p',
    '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', '-color_range', 'tv',
    '-c:a', 'aac', '-b:a', '192k', '-ar', '44100', '-ac', '2',
    '-bsf:v', 'filter_units=remove_types=6',
    '-fflags', '+bitexact', '-flags:v', '+bitexact', '-flags:a', '+bitexact',
    '-map_metadata', '-1', '-map_chapters', '-1', '-metadata', 'encoder=',
    '-brand', 'isom', '-movie_timescale', '1000',
    '-metadata:s:v:0', 'handler_name=VideoHandler',
    '-metadata:s:a:0', 'handler_name=SoundHandler',
    '-movflags', '+faststart', '-shortest', encodedPath
  ]);

  run(exiftoolPath, ['-all=', '-jumbf:all=', '-overwrite_original', encodedPath]);
  const normalized = normalizeMetaSanitizerEncoderBmff(readFileSync(encodedPath), {
    capturePlatform: 'neutral',
    containerProfile: 'neutral',
    compressorNameMode: 'h264'
  });
  writeFileSync(cleanedPath, normalized.buffer);

  assert.ok(normalized.changes.some(change => change.type === 'compressor-name'), 'The structural compressor field should be normalized.');
  assert.equal(normalized.inspection.fileType?.majorBrand, 'isom');
  assert.equal(normalized.inspection.fileType?.minorVersion, 512);
  assert.deepEqual(normalized.inspection.fileType?.compatibleBrands, ['isom', 'iso2', 'avc1', 'mp41']);
  assert.ok(normalized.inspection.compressorNames.length > 0, 'The normalized file must contain a visual sample entry.');
  assert.ok(normalized.inspection.compressorNames.every(entry => entry.value === 'H.264'), 'Every AVC sample entry must report CompressorName H.264.');
  assert.ok(normalized.inspection.compressorNames.every(entry => entry.vendorId === ''), 'Every visual sample vendor ID must be blank/zero.');
  assert.ok(normalized.inspection.handlerVendorIds.length >= 2, 'The normalized file must expose video and audio handler boxes.');
  assert.ok(normalized.inspection.handlerVendorIds.every(entry => entry.vendorId === ''), 'Every handler vendor ID must be blank/zero.');
  assert.deepEqual(scanMetaSanitizerEncoderIdentifiers(readFileSync(cleanedPath)), [], 'No strong FFmpeg/x264 tooling identifier may remain.');

  const captureTimestampLocal = '2025:04:10 09:15:30';
  const captureTimestampIso = '2025-04-10T09:15:30+02:00';
  const captureLatitude = 35.123456;
  const captureLongitude = -120.654321;
  const captureAltitude = 42;
  run(exiftoolPath, [
    '-UserData:Make=Apple',
    '-UserData:Model=iPhone 15',
    '-XMP-tiff:Make=Apple',
    '-XMP-tiff:Model=iPhone 15',
    '-Keys:Software=17.6.1',
    '-XMP-tiff:Software=17.6.1',
    `-Keys:CreationDate=${captureTimestampIso}`,
    `-QuickTime:CreateDate=${captureTimestampLocal}`,
    `-QuickTime:ModifyDate=${captureTimestampLocal}`,
    `-XMP-xmp:CreateDate=${captureTimestampLocal}`,
    `-XMP-xmp:ModifyDate=${captureTimestampLocal}`,
    `-ItemList:GPSCoordinates=+${captureLatitude.toFixed(6)}${captureLongitude.toFixed(6)}+${captureAltitude.toFixed(1)}/`,
    `-XMP-exif:GPSLatitude=${captureLatitude.toFixed(8)} N`,
    `-XMP-exif:GPSLongitude=${Math.abs(captureLongitude).toFixed(8)} W`,
    `-XMP-exif:GPSAltitude=${captureAltitude.toFixed(2)}`,
    '-XMP-x:XMPToolkit=',
    '-overwrite_original', cleanedPath,
  ]);

  const captureNormalized = normalizeMetaSanitizerEncoderBmff(readFileSync(cleanedPath), {
    capturePlatform: 'neutral',
    containerProfile: 'neutral',
    compressorNameMode: 'h264'
  });
  writeFileSync(cleanedPath, captureNormalized.buffer);
  assert.equal(captureNormalized.inspection.fileType?.majorBrand, 'isom');
  assert.equal(captureNormalized.inspection.fileType?.minorVersion, 512);
  assert.deepEqual(captureNormalized.inspection.fileType?.compatibleBrands, ['isom', 'iso2', 'avc1', 'mp41']);
  assert.ok(captureNormalized.inspection.compressorNames.every(entry => entry.value === 'H.264'));
  assert.ok(captureNormalized.inspection.compressorNames.every(entry => entry.vendorId === ''));
  assert.ok(captureNormalized.inspection.handlerVendorIds.every(entry => entry.vendorId === ''));
  assert.deepEqual(
    scanMetaSanitizerEncoderIdentifiers(readFileSync(cleanedPath)),
    [],
    'Capture metadata injection followed by neutral normalization must not reintroduce FFmpeg/x264 tooling identifiers.',
  );

  run(ffmpegPath, [
    '-hide_banner', '-loglevel', 'error', '-y', '-i', cleanedPath,
    '-map', '0:v:0', '-c:v', 'copy',
    '-bsf:v', 'filter_units=pass_types=6', '-an', '-f', 'h264', seiPath
  ]);
  assert.equal(statSync(seiPath).size, 0, 'The sanitized H.264 stream must contain no SEI NAL units.');

  const exifJson = JSON.parse(run(exiftoolPath, ['-j', '-G1', '-s', '-a', '-n', cleanedPath], { encoding: 'utf8' }));
  const metadata = exifJson[0] || {};
  assert.equal(metadata['QuickTime:MajorBrand'], 'isom');
  assert.equal(metadata['QuickTime:MinorVersion'], '0.2.0');
  assert.deepEqual(metadata['QuickTime:CompatibleBrands'], ['isom', 'iso2', 'avc1', 'mp41']);
  assert.equal(metadata['QuickTime:TimeScale'], 1000);
  assert.equal(metadata['Track1:HandlerDescription'], 'VideoHandler');
  assert.equal(metadata['Track1:CompressorID'], 'avc1');
  assert.equal(metadata['Track1:CompressorName'], 'H.264');
  assert.equal(metadata['Track1:ColorProfiles'], 'nclx');
  assert.equal(metadata['Track1:ColorPrimaries'], 1, 'Color primaries 1 is BT.709.');
  assert.equal(metadata['Track1:TransferCharacteristics'], 1, 'Transfer characteristics 1 is BT.709.');
  assert.equal(metadata['Track1:MatrixCoefficients'], 1, 'Matrix coefficients 1 is BT.709.');
  assert.equal(metadata['Track1:VideoFullRangeFlag'], 0, 'Video full range flag 0 is limited range.');
  assert.equal(metadata['Track1:VideoFrameRate'], 24, 'Source-FPS mode must preserve the 24 FPS input cadence.');
  assert.equal(metadata['Track2:HandlerDescription'], 'SoundHandler');
  assert.equal(metadata['Track2:AudioFormat'], 'mp4a');
  assert.equal(metadata['Track2:AudioChannels'], 2);
  assert.equal(metadata['Track2:AudioBitsPerSample'], 16);
  assert.equal(metadata['Track2:AudioSampleRate'], 44100);
  assert.equal(metadata['UserData:Make'], 'Apple');
  assert.equal(metadata['UserData:Model'], 'iPhone 15');
  assert.equal(metadata['XMP-tiff:Make'], 'Apple');
  assert.equal(metadata['XMP-tiff:Model'], 'iPhone 15', 'XMP-tiff:Model is displayed by ExifTool as Camera Model Name.');
  assert.equal(metadata['Keys:Software'], '17.6.1');
  assert.equal(metadata['XMP-tiff:Software'], '17.6.1');
  assert.equal(metadata['Keys:CreationDate'], '2025:04:10 09:15:30+02:00');
  assert.equal(metadata['QuickTime:CreateDate'], captureTimestampLocal);
  assert.equal(metadata['QuickTime:ModifyDate'], captureTimestampLocal);
  assert.equal(metadata['XMP-xmp:CreateDate'], captureTimestampLocal);
  assert.equal(metadata['XMP-xmp:ModifyDate'], captureTimestampLocal);
  assert.equal(metadata['ItemList:GPSCoordinates'], `${captureLatitude} ${captureLongitude} ${captureAltitude}`);
  assert.equal(Number(metadata['XMP-exif:GPSLatitude']), captureLatitude);
  assert.equal(Number(metadata['XMP-exif:GPSLongitude']), captureLongitude);
  assert.equal(Number(metadata['XMP-exif:GPSAltitude']), captureAltitude);
  assert.deepEqual(
    Object.keys(metadata).filter(key => /xmptoolkit/i.test(key)),
    [],
    'ExifTool injection must not leave an XMP Toolkit signature.',
  );
  assert.deepEqual(
    Object.keys(metadata).filter(key => /pixelaspectratio/i.test(key)),
    [],
    'The neutral MP4 target must not include a redundant pasp/Pixel Aspect Ratio row.',
  );
  for (const dateKey of [
    'Track1:TrackCreateDate', 'Track1:TrackModifyDate', 'Track1:MediaCreateDate', 'Track1:MediaModifyDate',
    'Track2:TrackCreateDate', 'Track2:TrackModifyDate', 'Track2:MediaCreateDate', 'Track2:MediaModifyDate',
  ]) assert.equal(metadata[dateKey], '0000:00:00 00:00:00', `${dateKey} must remain zero.`);
  assert.deepEqual(
    Object.keys(metadata).filter(key => /vendorid/i.test(key)),
    [],
    'ExifTool must not expose a Vendor ID row for the neutral target.',
  );

  const tagText = Object.entries(metadata)
    .filter(([key]) => /encoder|compressorname|vendorid|encodedby|writingapplication|muxingapplication|muxingapp/i.test(key))
    .map(([, value]) => String(value))
    .join('\n');
  assert.deepEqual(scanMetaSanitizerEncoderIdentifiers(Buffer.from(tagText, 'latin1')), [], 'ExifTool tag readback must not expose a strong FFmpeg/x264 identifier.');

  const jumbfJson = JSON.parse(run(exiftoolPath, ['-jumbf:all', '-G3', '-j', '-u', '-struct', cleanedPath], { encoding: 'utf8' }));
  assert.deepEqual(Object.keys(jumbfJson[0] || {}).filter(key => key !== 'SourceFile'), [], 'Structured ExifTool readback must find no JUMBF tags.');

  console.log('Metadata sanitizer Maximum integration passed: neutral MP4 topology, BT.709 limited video, 44.1 kHz stereo AAC, vendor IDs 0, strong IDs 0, H.264 SEI bytes 0, JUMBF tags 0.');
} finally {
  rmSync(workDir, { recursive: true, force: true });
}

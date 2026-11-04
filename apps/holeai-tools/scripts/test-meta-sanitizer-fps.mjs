import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import ffmpegPath from 'ffmpeg-static';
import {
  META_SANITIZER_FRAME_RATE_MODES,
  buildMetaSanitizerFrameRateFilter,
  composeMetaSanitizerInterpolatedFilterChain,
  getMetaSanitizerH264Level,
  normalizeMetaSanitizerFrameRateMode,
} from '../src/metaSanitizerFps.mjs';
import { compactNativeProcessFailure } from '../src/nativeProcessError.mjs';

const projectRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const exiftoolPath = join(projectRoot, 'tools', process.platform === 'win32' ? 'exiftool.exe' : 'exiftool');
assert.ok(existsSync(exiftoolPath), 'The bundled ExifTool runtime is required.');

assert.equal(normalizeMetaSanitizerFrameRateMode('bogus'), 'source');
assert.equal(normalizeMetaSanitizerFrameRateMode('60'), '60-smooth');
assert.equal(buildMetaSanitizerFrameRateFilter('source'), '');
assert.equal(buildMetaSanitizerFrameRateFilter('30'), 'fps=fps=30:round=near');
assert.equal(buildMetaSanitizerFrameRateFilter('60-smooth'), 'framerate=fps=60');
assert.match(buildMetaSanitizerFrameRateFilter('60-optical'), /^minterpolate=fps=60:/);
assert.doesNotMatch(buildMetaSanitizerFrameRateFilter('60-smooth'), /^fps=/, '60 FPS Smooth must interpolate frames, not duplicate them.');
assert.deepEqual(composeMetaSanitizerInterpolatedFilterChain({
  geometryFilters: ['crop', 'hflip'],
  frameRateFilter: 'framerate=fps=60',
  resizeFilters: ['scale=1080:1920', 'pad=1080:1920'],
  postInterpolationFilters: ['noise'],
}), ['crop', 'hflip', 'framerate=fps=60', 'scale=1080:1920', 'pad=1080:1920', 'noise'], 'Production FPS chains must interpolate before preset upscaling and add grain afterwards.');
assert.equal(getMetaSanitizerH264Level('source', 'original'), '', 'Source cadence must let x264 select a level that fits the input.');
assert.equal(getMetaSanitizerH264Level('30', 'original'), '', 'Original-size 30 FPS outputs must let x264 choose a level valid for 1440p/4K inputs.');
assert.equal(getMetaSanitizerH264Level('30', 'instagram'), '4.0');
assert.equal(getMetaSanitizerH264Level('60-smooth', 'instagram'), '4.2');
assert.equal(getMetaSanitizerH264Level('60-optical', 'instagram'), '4.2');
assert.equal(getMetaSanitizerH264Level('60-smooth', 'original'), '', 'Unknown original dimensions require automatic level selection.');

const compactProgressFailure = compactNativeProcessFailure({
  stderr: 'Metadata:\rhandler_name : SoundHandler\rframe=  532 fps=2.7 q=30.0 size=5632KiB time=00:00:09.47 bitrate=4872.0kbits/s speed=0.048x',
  toolLabel: 'ffmpeg metadata sanitizer',
  code: 3221225477,
});
assert.match(compactProgressFailure, /stopped before completion/);
assert.match(compactProgressFailure, /exit code 3221225477/);
assert.doesNotMatch(compactProgressFailure, /frame=|handler_name|bitrate=/, 'FFmpeg progress must not be rendered as an error message.');

const run = (command, args, options = {}) => execFileSync(command, args, {
  encoding: options.encoding ?? null,
  maxBuffer: 32 * 1024 * 1024,
  timeout: options.timeout ?? 120000,
  windowsHide: true,
  stdio: options.encoding ? ['ignore', 'pipe', 'pipe'] : ['ignore', 'ignore', 'pipe'],
});

const readMetadata = (filePath) => {
  const parsed = JSON.parse(run(exiftoolPath, ['-j', '-G1', '-s', '-a', '-n', filePath], { encoding: 'utf8' }));
  return parsed[0] || {};
};

const readAvcConfig = (filePath) => {
  const buffer = readFileSync(filePath);
  const markerOffset = buffer.indexOf(Buffer.from('avcC'));
  assert.ok(markerOffset >= 4, 'MP4 output must contain an avcC configuration box.');
  assert.equal(buffer[markerOffset + 4], 1, 'avcC configurationVersion must be 1.');
  return {
    profile: buffer[markerOffset + 5],
    level: buffer[markerOffset + 7],
  };
};

const workDir = mkdtempSync(join(tmpdir(), 'holeai-fps-integration-'));
const sourcePath = join(workDir, 'source-24fps.mp4');

try {
  run(ffmpegPath, [
    '-hide_banner', '-loglevel', 'error', '-y',
    '-f', 'lavfi', '-i', 'testsrc2=size=180x320:rate=24',
    '-f', 'lavfi', '-i', 'sine=frequency=660:sample_rate=44100',
    '-t', '1.25', '-shortest',
    '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
    '-c:a', 'aac', '-ar', '44100', '-ac', '2', sourcePath,
  ]);

  const sourceMetadata = readMetadata(sourcePath);
  assert.equal(sourceMetadata['Track1:VideoFrameRate'], 24);
  const sourceDuration = Number(sourceMetadata['QuickTime:Duration']);

  for (const mode of ['30', '60-smooth', '60-optical']) {
    const profile = META_SANITIZER_FRAME_RATE_MODES[mode];
    const outputPath = join(workDir, `output-${profile.targetFps}fps.mp4`);
    const rateFilter = buildMetaSanitizerFrameRateFilter(mode);
    const vf = [
      rateFilter,
      'scale=1080:1920:force_original_aspect_ratio=decrease:flags=lanczos',
      'pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=black',
      'noise=alls=0.75:allf=t+u:all_seed=12345',
      'pad=ceil(iw/2)*2:ceil(ih/2)*2:0:0:color=black',
      'setsar=0',
      'format=yuv420p',
    ].filter(Boolean).join(',');
    const level = getMetaSanitizerH264Level(mode, 'instagram');

    run(ffmpegPath, [
      '-hide_banner', '-loglevel', 'error', '-y', '-i', sourcePath,
      '-map', '0:v:0', '-map', '0:a:0', '-vf', vf,
      '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '22', '-profile:v', 'high', '-level:v', level,
      '-pix_fmt', 'yuv420p', '-fps_mode', 'cfr',
      '-c:a', 'aac', '-b:a', '192k', '-ar', '44100', '-ac', '2',
      '-movflags', '+faststart', '-shortest', outputPath,
    ]);

    const metadata = readMetadata(outputPath);
    assert.equal(metadata['Track1:VideoFrameRate'], profile.targetFps, `${mode} must read back at the requested frame rate.`);
    assert.equal(metadata['Track1:ImageWidth'], 1080);
    assert.equal(metadata['Track1:ImageHeight'], 1920);
    assert.equal(metadata['Track2:AudioSampleRate'], 44100);
    assert.equal(metadata['Track2:AudioChannels'], 2);
    assert.ok(Math.abs(Number(metadata['QuickTime:Duration']) - sourceDuration) <= 0.15, `${mode} must preserve duration within 150 ms.`);
    assert.ok(Math.abs(Number(metadata['Track2:MediaDuration']) - Number(metadata['Track1:MediaDuration'])) <= 0.10, `${mode} audio/video duration drift is too large.`);
    const avc = readAvcConfig(outputPath);
    assert.equal(avc.profile, 100, `${mode} must use H.264 High profile.`);
    assert.equal(avc.level, mode === '30' ? 40 : 42, `${mode} must signal the correct H.264 level.`);
  }

  const realisticSourcePath = join(workDir, 'source-1080x1920-30fps.mp4');
  const realisticOutputPath = join(workDir, 'output-1080x1920-60fps-compatible.mp4');
  run(ffmpegPath, [
    '-hide_banner', '-loglevel', 'error', '-y',
    '-f', 'lavfi', '-i', 'testsrc2=size=1080x1920:rate=30',
    '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000',
    '-t', '0.75', '-shortest',
    '-c:v', 'libx264', '-preset', 'veryfast', '-pix_fmt', 'yuv420p',
    '-c:a', 'aac', '-ar', '48000', '-ac', '2', realisticSourcePath,
  ]);
  const realisticSourceMetadata = readMetadata(realisticSourcePath);
  const realisticFilter = [
    buildMetaSanitizerFrameRateFilter('60-smooth'),
    'noise=alls=0.75:allf=t+u:all_seed=67890',
    'pad=ceil(iw/2)*2:ceil(ih/2)*2:0:0:color=black',
    'setsar=0',
    'format=yuv420p',
  ].join(',');
  run(ffmpegPath, [
    '-hide_banner', '-loglevel', 'error', '-y', '-i', realisticSourcePath,
    '-map', '0:v:0', '-map', '0:a:0', '-vf', realisticFilter,
    '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-profile:v', 'high',
    '-pix_fmt', 'yuv420p', '-fps_mode', 'cfr',
    '-c:a', 'aac', '-b:a', '192k', '-ar', '44100', '-ac', '2',
    '-movflags', '+faststart', '-shortest', realisticOutputPath,
  ], { timeout: 90000 });
  const realisticMetadata = readMetadata(realisticOutputPath);
  assert.equal(realisticMetadata['Track1:VideoFrameRate'], 60);
  assert.equal(realisticMetadata['Track1:ImageWidth'], 1080);
  assert.equal(realisticMetadata['Track1:ImageHeight'], 1920);
  assert.equal(realisticMetadata['Track2:AudioSampleRate'], 44100);
  assert.equal(realisticMetadata['Track2:AudioChannels'], 2);
  assert.ok(Math.abs(Number(realisticMetadata['QuickTime:Duration']) - Number(realisticSourceMetadata['QuickTime:Duration'])) <= 0.15, 'Realistic 60 FPS render must retain source duration.');
  assert.ok(readAvcConfig(realisticOutputPath).level >= 42, '1080x1920 at 60 FPS must signal H.264 Level 4.2 or higher.');

  console.log('Metadata sanitizer FPS tests passed: 30 FPS, compatible and motion-compensated 60 FPS, realistic 1080x1920 smoke, concise errors, audio/duration retained, H.264 levels valid.');
} finally {
  rmSync(workDir, { recursive: true, force: true });
}

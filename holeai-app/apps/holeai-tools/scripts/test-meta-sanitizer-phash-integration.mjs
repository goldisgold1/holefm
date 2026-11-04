import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import ffmpegPath from 'ffmpeg-static';
import {
  META_SANITIZER_PHASH_ALGORITHM,
  computeMetaSanitizerPHash,
  metaSanitizerPHashDistance,
  summarizeMetaSanitizerPHash
} from '../src/metaSanitizerPhash.mjs';

const HASH_WIDTH = 32;
const HASH_BYTE_COUNT = HASH_WIDTH * HASH_WIDTH;
const VIDEO_DURATION_SECONDS = 2;
const SAMPLE_FRACTIONS = [0.1, 0.3, 0.5, 0.7, 0.9];

assert.equal(typeof ffmpegPath, 'string', 'ffmpeg-static must resolve an executable path.');

const runFfmpeg = (args) => execFileSync(ffmpegPath, [
  '-hide_banner',
  '-loglevel', 'error',
  ...args
], {
  encoding: null,
  maxBuffer: 16 * 1024 * 1024,
  windowsHide: true
});

const extractGrayFrame = (filePath, timeSeconds = null) => {
  const seekArgs = Number.isFinite(timeSeconds) ? ['-ss', Number(timeSeconds).toFixed(6)] : [];
  const output = runFfmpeg([
    '-i', filePath,
    ...seekArgs,
    '-map', '0:v:0',
    '-frames:v', '1',
    '-vf', `scale=${HASH_WIDTH}:${HASH_WIDTH}:flags=lanczos,format=gray`,
    '-an',
    '-sn',
    '-dn',
    '-f', 'rawvideo',
    '-pix_fmt', 'gray',
    'pipe:1'
  ]);
  assert.equal(output.length, HASH_BYTE_COUNT, `Expected one ${HASH_WIDTH}x${HASH_WIDTH} grayscale frame.`);
  return output;
};

const sampleVideo = (filePath) => SAMPLE_FRACTIONS.map(fraction => {
  const timeSeconds = Number((VIDEO_DURATION_SECONDS * fraction).toFixed(6));
  return {
    fraction,
    timeSeconds,
    hash: computeMetaSanitizerPHash(extractGrayFrame(filePath, timeSeconds))
  };
});

const workDir = mkdtempSync(join(tmpdir(), 'holeai-phash-integration-'));
const imagePath = join(workDir, 'synthetic-testsrc2.png');
const sourceVideoPath = join(workDir, 'synthetic-testsrc2.mp4');
const remuxedVideoPath = join(workDir, 'synthetic-testsrc2-remuxed.mp4');

try {
  runFfmpeg([
    '-y',
    '-f', 'lavfi',
    '-i', 'testsrc2=size=160x96:rate=1',
    '-frames:v', '1',
    imagePath
  ]);

  runFfmpeg([
    '-y',
    '-f', 'lavfi',
    '-i', 'testsrc2=size=160x96:rate=10',
    '-t', String(VIDEO_DURATION_SECONDS),
    '-an',
    '-c:v', 'libx264',
    '-preset', 'ultrafast',
    '-crf', '18',
    '-pix_fmt', 'yuv420p',
    '-threads', '1',
    '-map_metadata', '-1',
    sourceVideoPath
  ]);

  runFfmpeg([
    '-y',
    '-i', sourceVideoPath,
    '-map', '0:v:0',
    '-c:v', 'copy',
    '-map_metadata', '-1',
    '-movflags', '+faststart',
    remuxedVideoPath
  ]);

  const imageGray = extractGrayFrame(imagePath);
  const imageHash = computeMetaSanitizerPHash(imageGray);
  const repeatedImageHash = computeMetaSanitizerPHash(extractGrayFrame(imagePath));
  assert.match(imageHash, /^[0-9a-f]{16}$/, 'Synthetic image must produce a 64-bit hexadecimal pHash.');
  assert.equal(imageHash, repeatedImageHash, 'Repeated extraction of the same image must be deterministic.');
  assert.equal(metaSanitizerPHashDistance(imageHash, repeatedImageHash), 0, 'Identical image samples must have distance zero.');

  const beforeSamples = sampleVideo(sourceVideoPath);
  const afterSamples = sampleVideo(remuxedVideoPath);
  const report = summarizeMetaSanitizerPHash({
    beforeSamples,
    afterSamples,
    strength: 'aggressive',
    mediaType: 'video'
  });

  assert.equal(report.algorithm, META_SANITIZER_PHASH_ALGORITHM);
  assert.equal(report.status, 'ok');
  assert.equal(report.validPairs, SAMPLE_FRACTIONS.length);
  assert.equal(report.samples.length, SAMPLE_FRACTIONS.length);
  assert.ok(report.samples.every(sample => Number.isInteger(sample.distance)), 'Every paired sample must have a measured Hamming distance.');
  assert.ok(report.samples.every(sample => sample.distance === 0), 'A container-only remux must preserve every sampled perceptual hash.');
  assert.equal(report.summary.median, 0);
  assert.equal(report.summary.distinctPairRatio, 0);
  assert.equal(report.policy.required, true);
  assert.equal(report.policy.minimumDistance, 23);
  assert.equal(report.targetMet, false, 'Strict pHash policy must not falsely pass perceptually unchanged media.');

  console.log(`Metadata sanitizer pHash integration passed: ${report.validPairs} video pairs measured, median distance ${report.summary.median}, strict target ${report.targetMet ? 'PASS' : 'REVIEW'}.`);
} finally {
  rmSync(workDir, { recursive: true, force: true });
}

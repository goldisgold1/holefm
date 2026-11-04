import assert from 'node:assert/strict';
import { calculateCaptionTimelineEdit, calculateCaptionTimelineTimeFromClientX, checkpointCaptionTimelineHistory, duplicateCaptionTimelineBlock, findCaptionTimelineInsertion, getCaptionTimelineTextAtTime, mergeCaptionTimelineBlocks, redoCaptionTimelineHistory, snapCaptionTimelineDelta, splitCaptionTimelineBlock, stepCaptionTimelineFrame, undoCaptionTimelineHistory } from '../src/reelCaptionTimeline.mjs';

const base = { start: 1, end: 2, previousEnd: 0.5, nextStart: 3, duration: 4 };

assert.deepEqual(
  calculateCaptionTimelineEdit({ ...base, mode: 'move', deltaSeconds: 10 }),
  { start: 2, end: 3 },
  'moving right stops exactly at the next caption'
);
assert.deepEqual(
  calculateCaptionTimelineEdit({ ...base, mode: 'move', deltaSeconds: -10 }),
  { start: 0.5, end: 1.5 },
  'moving left stops exactly at the previous caption'
);
assert.deepEqual(
  calculateCaptionTimelineEdit({ ...base, mode: 'resize-start', deltaSeconds: 5 }),
  { start: 1.95, end: 2 },
  'the left handle preserves the minimum visible duration'
);
assert.deepEqual(
  calculateCaptionTimelineEdit({ ...base, mode: 'resize-end', deltaSeconds: 5 }),
  { start: 1, end: 3 },
  'the right handle cannot overlap the next caption'
);
assert.deepEqual(
  calculateCaptionTimelineEdit({ ...base, mode: 'move', deltaSeconds: 0.126 }),
  { start: 1.13, end: 2.13 },
  'timeline edits snap to the same 10 ms precision used for ASS burn-in'
);

for (const mode of ['move', 'resize-start', 'resize-end']) {
  const edited = calculateCaptionTimelineEdit({ ...base, mode, deltaSeconds: 0.777 });
  assert(edited.start >= base.previousEnd, `${mode} never crosses the previous caption`);
  assert(edited.end <= base.nextStart, `${mode} never crosses the next caption`);
  assert(edited.end - edited.start >= 0.05 - Number.EPSILON, `${mode} keeps at least 50 ms of caption time`);
  assert.equal(Math.round(edited.start * 100), edited.start * 100, `${mode} start is an exact centisecond`);
  assert.equal(Math.round(edited.end * 100), edited.end * 100, `${mode} end is an exact centisecond`);
}

assert.equal(
  snapCaptionTimelineDelta({ ...base, mode: 'resize-end', deltaSeconds: 0.94, playhead: 2.95, toleranceSeconds: 0.08 }),
  0.9500000000000002,
  'magnetic snapping lands a dragged edge on the playhead'
);

const originalDraft = [{ id: 'a', text: 'first', start: 0, end: 1 }];
const checkpoint = checkpointCaptionTimelineHistory({ draft: originalDraft, undo: [] });
const editedDraft = [{ id: 'a', text: 'edited', start: 0.2, end: 1 }];
const undone = undoCaptionTimelineHistory({ draft: editedDraft, undo: checkpoint.undo, redo: checkpoint.redo });
assert.deepEqual(undone.draft, originalDraft, 'undo restores the exact pre-cut caption draft');
const redone = redoCaptionTimelineHistory({ draft: undone.draft, undo: undone.undo, redo: undone.redo });
assert.deepEqual(redone.draft, editedDraft, 'redo restores the exact cut caption draft');
redone.draft[0].text = 'mutated proof';
assert.equal(editedDraft[0].text, 'edited', 'history snapshots are isolated from later mutations');
assert.deepEqual(
  splitCaptionTimelineBlock({ text: 'make every caption easy to edit', start: 1, end: 3, playhead: 2 }),
  [
    { text: 'make every caption', start: 1, end: 2 },
    { text: 'easy to edit', start: 2, end: 3 }
  ],
  'split divides both the timing and words at the playhead ratio'
);
assert.equal(
  splitCaptionTimelineBlock({ text: 'tiny', start: 1, end: 1.2, playhead: 1.02 }),
  null,
  'split rejects cuts that would create an unusably short caption'
);
assert.deepEqual(
  duplicateCaptionTimelineBlock({ chunk: { id: 'a', text: 'copy me', start: 1, end: 1.6 }, nextStart: 2.5, duration: 4 }),
  { id: 'a', text: 'copy me', start: 1.6, end: 2.2 },
  'duplicate places a same-length caption in the next free timeline space'
);
assert.equal(
  duplicateCaptionTimelineBlock({ chunk: { text: 'blocked', start: 1, end: 1.6 }, nextStart: 1.62, duration: 4 }),
  null,
  'duplicate refuses to overlap the next caption'
);
assert.equal(stepCaptionTimelineFrame({ time: 1, direction: 1, frameRate: 30, duration: 4 }), 1.033, 'frame stepping advances exactly one video frame');
assert.equal(stepCaptionTimelineFrame({ time: 0, direction: -1, frameRate: 30, duration: 4 }), 0, 'frame stepping cannot leave the reel');
assert.deepEqual(
  mergeCaptionTimelineBlocks(
    { id: 'a', text: 'merge this', start: 1, end: 1.5 },
    { id: 'b', text: 'with next', start: 1.6, end: 2.2 }
  ),
  { id: 'a', text: 'merge this with next', start: 1, end: 2.2 },
  'merge combines adjacent caption text and preserves the full time range'
);
assert.deepEqual(
  findCaptionTimelineInsertion({
    draft: [{ start: 0, end: 1 }, { start: 2, end: 3 }],
    playhead: 1.25,
    duration: 4,
    defaultDuration: 0.5
  }),
  { index: 1, start: 1.25, end: 1.75 },
  'add-caption finds free space at the playhead without overlapping neighboring blocks'
);

const visibilityDraft = [
  { text: 'first visible caption', start: 0.2, end: 1 },
  { text: '   ', start: 1.5, end: 2 },
  { text: 'last visible caption', start: 2.25, end: 3 }
];
assert.equal(getCaptionTimelineTextAtTime({ draft: visibilityDraft, time: 0.5 }), 'first visible caption', 'an active caption appears in the live video preview');
assert.equal(getCaptionTimelineTextAtTime({ draft: visibilityDraft, time: 1.2 }), '', 'a timeline gap makes the live caption disappear');
assert.equal(getCaptionTimelineTextAtTime({ draft: visibilityDraft, time: 1.7 }), '', 'an intentionally blank caption block stays invisible');
assert.equal(getCaptionTimelineTextAtTime({ draft: visibilityDraft, time: 3.2 }), '', 'the preview does not fall back to an old caption after the last block');
assert.equal(calculateCaptionTimelineTimeFromClientX({ clientX: 450, left: 50, width: 800, duration: 10 }), 5, 'clicking the center of a timeline seeks to its midpoint');
assert.equal(calculateCaptionTimelineTimeFromClientX({ clientX: -100, left: 50, width: 800, duration: 10 }), 0, 'timeline seeking clamps before the reel start');
assert.equal(calculateCaptionTimelineTimeFromClientX({ clientX: 1200, left: 50, width: 800, duration: 10 }), 10, 'timeline seeking clamps after the reel end');

console.log(JSON.stringify({ ok: true, testedModes: ['move', 'resize-start', 'resize-end', 'split', 'merge', 'duplicate', 'add', 'snap', 'frame-step', 'undo', 'redo', 'blank-gap-preview', 'click-seek'], precisionMs: 10 }, null, 2));

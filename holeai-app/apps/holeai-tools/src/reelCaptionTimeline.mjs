const clamp = (value, minimum, maximum) => Math.max(minimum, Math.min(maximum, value));
const centisecond = value => Number((Math.round(Number(value) * 100) / 100).toFixed(2));
const cloneDraft = draft => (Array.isArray(draft) ? draft : []).map(chunk => ({ ...chunk }));

export function getCaptionTimelineTextAtTime({ draft = [], time = 0 } = {}) {
  const playhead = Number(time);
  if (!Number.isFinite(playhead)) return '';
  const active = (Array.isArray(draft) ? draft : []).find(chunk => {
    const start = Number(chunk?.start);
    const end = Number(chunk?.end);
    return Number.isFinite(start) && Number.isFinite(end) && playhead >= start && playhead < end;
  });
  return active ? String(active.text ?? '').trim() : '';
}

export function calculateCaptionTimelineTimeFromClientX({ clientX = 0, left = 0, width = 1, duration = 0 } = {}) {
  const safeDuration = Math.max(0, Number(duration) || 0);
  const safeWidth = Number(width);
  if (!Number.isFinite(safeWidth) || safeWidth <= 0) return 0;
  const ratio = clamp((Number(clientX) - Number(left || 0)) / safeWidth, 0, 1);
  return Number((ratio * safeDuration).toFixed(3));
}

export function checkpointCaptionTimelineHistory({ draft = [], undo = [], limit = 60 } = {}) {
  return {
    undo: [...undo, cloneDraft(draft)].slice(-Math.max(1, Number(limit) || 60)),
    redo: []
  };
}

export function undoCaptionTimelineHistory({ draft = [], undo = [], redo = [], limit = 60 } = {}) {
  if (!undo.length) return null;
  return {
    draft: cloneDraft(undo[undo.length - 1]),
    undo: undo.slice(0, -1).map(cloneDraft),
    redo: [...redo, cloneDraft(draft)].slice(-Math.max(1, Number(limit) || 60)).map(cloneDraft)
  };
}

export function redoCaptionTimelineHistory({ draft = [], undo = [], redo = [], limit = 60 } = {}) {
  if (!redo.length) return null;
  return {
    draft: cloneDraft(redo[redo.length - 1]),
    undo: [...undo, cloneDraft(draft)].slice(-Math.max(1, Number(limit) || 60)).map(cloneDraft),
    redo: redo.slice(0, -1).map(cloneDraft)
  };
}

export function calculateCaptionTimelineEdit({
  mode = 'move',
  deltaSeconds = 0,
  start = 0,
  end = 0.8,
  previousEnd = 0,
  nextStart,
  duration = 60
} = {}) {
  const safeDuration = Math.max(0.05, Number(duration) || 0.05);
  const safePreviousEnd = clamp(Number(previousEnd) || 0, 0, safeDuration);
  const safeNextStart = clamp(Number.isFinite(Number(nextStart)) ? Number(nextStart) : safeDuration, safePreviousEnd, safeDuration);
  const originalStart = clamp(Number(start) || 0, safePreviousEnd, safeNextStart);
  const originalEnd = clamp(Math.max(originalStart + 0.05, Number(end) || originalStart + 0.05), originalStart + 0.05, safeNextStart);
  const requestedDelta = Number(deltaSeconds) || 0;
  let editedStart = originalStart;
  let editedEnd = originalEnd;

  if (mode === 'move') {
    const length = originalEnd - originalStart;
    const maximumStart = Math.max(safePreviousEnd, Math.min(safeDuration - length, safeNextStart - length));
    editedStart = clamp(centisecond(originalStart + requestedDelta), safePreviousEnd, maximumStart);
    editedEnd = editedStart + length;
  } else if (mode === 'resize-start') {
    editedStart = clamp(centisecond(originalStart + requestedDelta), safePreviousEnd, originalEnd - 0.05);
  } else if (mode === 'resize-end') {
    editedEnd = clamp(centisecond(originalEnd + requestedDelta), originalStart + 0.05, Math.min(safeDuration, safeNextStart));
  }

  editedStart = centisecond(editedStart);
  editedEnd = centisecond(editedEnd);
  if (editedStart < safePreviousEnd) editedStart = centisecond(safePreviousEnd);
  if (editedEnd > safeNextStart) editedEnd = centisecond(safeNextStart);
  if (editedEnd < editedStart + 0.05) {
    if (mode === 'resize-start') editedStart = centisecond(Math.max(safePreviousEnd, editedEnd - 0.05));
    else editedEnd = centisecond(Math.min(safeNextStart, editedStart + 0.05));
  }
  return { start: editedStart, end: editedEnd };
}

export function snapCaptionTimelineDelta({
  mode = 'move',
  deltaSeconds = 0,
  start = 0,
  end = 0.8,
  previousEnd = 0,
  nextStart,
  playhead,
  toleranceSeconds = 0.08
} = {}) {
  const delta = Number(deltaSeconds) || 0;
  const originalStart = Number(start) || 0;
  const originalEnd = Math.max(originalStart + 0.05, Number(end) || originalStart + 0.05);
  const anchors = [Number(previousEnd), Number(nextStart), Number(playhead)].filter(Number.isFinite);
  const movingEdges = mode === 'resize-start'
    ? [originalStart + delta]
    : mode === 'resize-end'
      ? [originalEnd + delta]
      : [originalStart + delta, originalEnd + delta];
  let bestAdjustment = 0;
  let bestDistance = Math.max(0, Number(toleranceSeconds) || 0);
  for (const edge of movingEdges) {
    for (const anchor of anchors) {
      const adjustment = anchor - edge;
      const distance = Math.abs(adjustment);
      if (distance <= bestDistance) {
        bestDistance = distance;
        bestAdjustment = adjustment;
      }
    }
  }
  return delta + bestAdjustment;
}

export function splitCaptionTimelineBlock({ text = '', start = 0, end = 0.8, playhead = 0.4 } = {}) {
  const safeStart = centisecond(Math.max(0, Number(start) || 0));
  const safeEnd = centisecond(Math.max(safeStart + 0.1, Number(end) || safeStart + 0.1));
  const splitTime = centisecond(Number(playhead));
  if (!Number.isFinite(splitTime) || splitTime < safeStart + 0.05 || splitTime > safeEnd - 0.05) return null;
  const cleanText = String(text || '').replace(/\s+/g, ' ').trim();
  const words = cleanText.split(' ').filter(Boolean);
  let leftText = cleanText;
  let rightText = cleanText;
  if (words.length > 1) {
    const ratio = (splitTime - safeStart) / Math.max(0.1, safeEnd - safeStart);
    const wordIndex = Math.max(1, Math.min(words.length - 1, Math.round(words.length * ratio)));
    leftText = words.slice(0, wordIndex).join(' ');
    rightText = words.slice(wordIndex).join(' ');
  }
  return [
    { text: leftText, start: safeStart, end: splitTime },
    { text: rightText, start: splitTime, end: safeEnd }
  ];
}

export function duplicateCaptionTimelineBlock({ chunk, nextStart, duration = 60 } = {}) {
  if (!chunk) return null;
  const safeDuration = Math.max(0.05, Number(duration) || 0.05);
  const sourceStart = Math.max(0, Number(chunk.start) || 0);
  const sourceEnd = Math.max(sourceStart + 0.05, Number(chunk.end) || sourceStart + 0.05);
  const duplicateStart = centisecond(sourceEnd);
  const limit = clamp(Number.isFinite(Number(nextStart)) ? Number(nextStart) : safeDuration, duplicateStart, safeDuration);
  if (limit - duplicateStart < 0.05) return null;
  return {
    ...chunk,
    start: duplicateStart,
    end: centisecond(Math.min(limit, duplicateStart + (sourceEnd - sourceStart)))
  };
}

export function mergeCaptionTimelineBlocks(left, right) {
  if (!left || !right) return null;
  const start = centisecond(Math.max(0, Number(left.start) || 0));
  const end = centisecond(Math.max(start + 0.05, Number(right.end) || Number(left.end) || start + 0.05));
  return {
    ...left,
    text: `${String(left.text || '').trim()} ${String(right.text || '').trim()}`.replace(/\s+/g, ' ').trim(),
    start,
    end
  };
}

export function findCaptionTimelineInsertion({ draft = [], playhead = 0, duration = 60, defaultDuration = 0.8 } = {}) {
  const safeDuration = Math.max(0.05, Number(duration) || 0.05);
  const captions = cloneDraft(draft).sort((left, right) => Number(left.start) - Number(right.start));
  const gaps = [];
  let cursor = 0;
  for (let index = 0; index <= captions.length; index += 1) {
    const nextStart = index < captions.length ? clamp(Number(captions[index].start) || 0, 0, safeDuration) : safeDuration;
    if (nextStart - cursor >= 0.05) gaps.push({ index, start: cursor, end: nextStart });
    if (index < captions.length) cursor = Math.max(cursor, clamp(Number(captions[index].end) || nextStart, nextStart, safeDuration));
  }
  if (!gaps.length) return null;
  const requested = clamp(Number(playhead) || 0, 0, safeDuration);
  const gap = gaps.find(item => requested >= item.start && requested <= item.end - 0.05)
    || gaps.find(item => item.start >= requested)
    || gaps.sort((left, right) => (right.end - right.start) - (left.end - left.start))[0];
  const start = centisecond(clamp(requested, gap.start, gap.end - 0.05));
  return {
    index: gap.index,
    start,
    end: centisecond(Math.min(gap.end, start + Math.max(0.05, Number(defaultDuration) || 0.8)))
  };
}

export function stepCaptionTimelineFrame({ time = 0, direction = 1, frameRate = 30, duration = 60 } = {}) {
  const safeDuration = Math.max(0, Number(duration) || 0);
  const safeFrameRate = clamp(Number(frameRate) || 30, 1, 240);
  return Number(clamp((Number(time) || 0) + (Number(direction) || 0) / safeFrameRate, 0, safeDuration).toFixed(3));
}

export default calculateCaptionTimelineEdit;

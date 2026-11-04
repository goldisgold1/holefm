'use strict';

const clamp = (value, minimum, maximum) => Math.max(minimum, Math.min(maximum, value));

function parseFrameRate(value, fallback = 30) {
  const raw = String(value || '').trim();
  if (!raw) return fallback;
  const [numerator, denominator] = raw.split('/').map(Number);
  const parsed = denominator ? numerator / denominator : Number(raw);
  return Number.isFinite(parsed) && parsed >= 1 && parsed <= 240 ? parsed : fallback;
}

function median(values = [], fallback = 0.28) {
  const sorted = values.filter(Number.isFinite).sort((left, right) => left - right);
  if (!sorted.length) return fallback;
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
}

function cleanCaptionWord(word) {
  return String(word || '').replace(/\s+/g, ' ').trim();
}

function normalizeToken(value) {
  return cleanCaptionWord(value)
    .toLocaleLowerCase()
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^\p{L}\p{N}']/gu, '');
}

function levenshteinDistance(leftValue, rightValue) {
  const left = String(leftValue || '');
  const right = String(rightValue || '');
  if (!left.length) return right.length;
  if (!right.length) return left.length;
  let previous = new Uint16Array(right.length + 1);
  let current = new Uint16Array(right.length + 1);
  for (let index = 0; index <= right.length; index += 1) previous[index] = index;
  for (let leftIndex = 1; leftIndex <= left.length; leftIndex += 1) {
    current[0] = leftIndex;
    for (let rightIndex = 1; rightIndex <= right.length; rightIndex += 1) {
      const substitution = previous[rightIndex - 1] + (left[leftIndex - 1] === right[rightIndex - 1] ? 0 : 1);
      current[rightIndex] = Math.min(previous[rightIndex] + 1, current[rightIndex - 1] + 1, substitution);
    }
    [previous, current] = [current, previous];
  }
  return previous[right.length];
}

function tokenSimilarity(left, right) {
  const a = normalizeToken(left);
  const b = normalizeToken(right);
  if (!a || !b) return 0;
  if (a === b) return 1;
  return 1 - levenshteinDistance(a, b) / Math.max(a.length, b.length);
}

function normalizeWhisperTiming(rawWords = [], rawSegments = [], durationSeconds = 0, options = {}) {
  const mediaDuration = Math.max(0, Number(durationSeconds) || 0);
  const responseDuration = Math.max(0, Number(options.responseDuration) || 0);
  const timelineOffsetSeconds = clamp(Number(options.timelineOffsetSeconds) || 0, -10, 10);
  const timelineLimit = Math.max(0.1, mediaDuration || responseDuration + Math.max(0, timelineOffsetSeconds) || 86400);
  const segments = (Array.isArray(rawSegments) ? rawSegments : [])
    .map((segment, index) => {
      const start = Number(segment?.start) + timelineOffsetSeconds;
      const end = Number(segment?.end) + timelineOffsetSeconds;
      return {
        id: Number.isFinite(Number(segment?.id)) ? Number(segment.id) : index,
        text: cleanCaptionWord(segment?.text),
        start: clamp(start, 0, timelineLimit),
        end: clamp(end, 0, timelineLimit)
      };
    })
    .filter(segment => Number.isFinite(segment.start) && Number.isFinite(segment.end) && segment.end > segment.start)
    .sort((left, right) => left.start - right.start || left.end - right.end);

  const words = (Array.isArray(rawWords) ? rawWords : [])
    .map((item, index) => ({
      index,
      word: cleanCaptionWord(item?.word),
      start: Number(item?.start) + timelineOffsetSeconds,
      end: Number(item?.end) + timelineOffsetSeconds
    }))
    .filter(item => item.word && Number.isFinite(item.start) && Number.isFinite(item.end))
    .sort((left, right) => left.start - right.start || left.end - right.end || left.index - right.index);

  const typicalWordDuration = clamp(median(words.map(item => item.end - item.start).filter(value => value >= 0.04 && value <= 1.2), 0.28), 0.08, 0.65);
  let repairedWordCount = 0;
  let segmentClampedWordCount = 0;

  for (let index = 0; index < words.length; index += 1) {
    const word = words[index];
    const originalStart = word.start;
    const originalEnd = word.end;
    word.start = clamp(word.start, 0, timelineLimit);
    word.end = clamp(word.end, 0, timelineLimit);
    if (word.start > timelineLimit - 0.035) word.start = Math.max(0, timelineLimit - 0.035);

    if (segments.length) {
      const center = (word.start + word.end) / 2;
      const segment = segments.find(item => center >= item.start - 0.12 && center <= item.end + 0.12)
        || segments.reduce((best, item) => {
          const distance = Math.min(Math.abs(center - item.start), Math.abs(center - item.end));
          return !best || distance < best.distance ? { item, distance } : best;
        }, null)?.item;
      if (segment) {
        const clampedStart = clamp(word.start, Math.max(0, segment.start - 0.08), Math.min(timelineLimit, segment.end));
        const clampedEnd = clamp(word.end, Math.max(0, segment.start), Math.min(timelineLimit, segment.end + 0.1));
        if (Math.abs(clampedStart - word.start) > 0.001 || Math.abs(clampedEnd - word.end) > 0.001) segmentClampedWordCount += 1;
        word.start = clampedStart;
        word.end = clampedEnd;
      }
    }

    if (word.end - word.start < 0.035) {
      const nextStart = Number(words[index + 1]?.start);
      const repairedEnd = Number.isFinite(nextStart) && nextStart > word.start + 0.035
        ? Math.min(nextStart, word.start + typicalWordDuration)
        : word.start + typicalWordDuration;
      word.end = clamp(repairedEnd, word.start + 0.035, timelineLimit);
    }
    if (Math.abs(originalStart - word.start) > 0.001 || Math.abs(originalEnd - word.end) > 0.001) repairedWordCount += 1;
  }

  for (let index = 1; index < words.length; index += 1) {
    const previous = words[index - 1];
    const current = words[index];
    if (current.start < previous.end) {
      const lower = previous.start + 0.03;
      const upper = current.end - 0.03;
      const boundary = clamp((previous.end + current.start) / 2, Math.min(lower, upper), Math.max(lower, upper));
      previous.end = clamp(boundary, previous.start + 0.03, timelineLimit);
      current.start = clamp(boundary, 0, Math.max(0, current.end - 0.03));
      repairedWordCount += 1;
    }
  }

  const normalizedWords = words
    .filter(item => item.end > item.start && item.start < timelineLimit)
    .map(item => ({
      word: item.word,
      start: Number(item.start.toFixed(3)),
      end: Number(item.end.toFixed(3))
    }));

  return {
    words: normalizedWords,
    segments: segments.map(segment => ({ ...segment, start: Number(segment.start.toFixed(3)), end: Number(segment.end.toFixed(3)) })),
    diagnostics: {
      source: segments.length ? 'Whisper word + segment timestamps' : 'Whisper word timestamps',
      wordCount: normalizedWords.length,
      segmentCount: segments.length,
      repairedWordCount,
      segmentClampedWordCount,
      audioTimelineOffsetMs: Math.round(timelineOffsetSeconds * 1000),
      responseDuration: Number(responseDuration.toFixed(3)),
      mediaDuration: Number(mediaDuration.toFixed(3)),
      typicalWordDurationMs: Math.round(typicalWordDuration * 1000)
    }
  };
}

function alignCaptionTextToTimingWords(text, timingWords = [], durationSeconds = 0) {
  const targetWords = String(text || '').split(/\s+/).map(cleanCaptionWord).filter(Boolean);
  const sourceWords = (Array.isArray(timingWords) ? timingWords : [])
    .map(item => ({ word: cleanCaptionWord(item?.word), start: Number(item?.start), end: Number(item?.end) }))
    .filter(item => item.word && Number.isFinite(item.start) && Number.isFinite(item.end) && item.end > item.start);
  if (!targetWords.length) return { words: [], diagnostics: { method: 'empty', matchedWords: 0, targetWords: 0, timingWords: sourceWords.length } };
  if (!sourceWords.length) {
    const duration = Math.max(1, Number(durationSeconds) || targetWords.length * 0.35);
    return {
      words: targetWords.map((word, index) => ({ word, start: duration * index / targetWords.length, end: duration * (index + 1) / targetWords.length })),
      diagnostics: { method: 'duration_fallback', matchedWords: 0, targetWords: targetWords.length, timingWords: 0 }
    };
  }

  const rows = targetWords.length + 1;
  const columns = sourceWords.length + 1;
  const cellCount = rows * columns;
  const costs = new Float32Array(cellCount);
  const directions = new Uint8Array(cellCount); // 1 diagonal, 2 target-only, 3 timing-only
  for (let row = 1; row < rows; row += 1) {
    costs[row * columns] = row * 0.9;
    directions[row * columns] = 2;
  }
  for (let column = 1; column < columns; column += 1) {
    costs[column] = column * 0.9;
    directions[column] = 3;
  }
  for (let row = 1; row < rows; row += 1) {
    for (let column = 1; column < columns; column += 1) {
      const similarity = tokenSimilarity(targetWords[row - 1], sourceWords[column - 1].word);
      const diagonal = costs[(row - 1) * columns + column - 1] + (1 - similarity) * 1.15;
      const targetOnly = costs[(row - 1) * columns + column] + 0.9;
      const timingOnly = costs[row * columns + column - 1] + 0.9;
      const cell = row * columns + column;
      if (diagonal <= targetOnly && diagonal <= timingOnly) {
        costs[cell] = diagonal;
        directions[cell] = 1;
      } else if (targetOnly <= timingOnly) {
        costs[cell] = targetOnly;
        directions[cell] = 2;
      } else {
        costs[cell] = timingOnly;
        directions[cell] = 3;
      }
    }
  }

  const anchors = [];
  let row = targetWords.length;
  let column = sourceWords.length;
  while (row > 0 || column > 0) {
    const direction = directions[row * columns + column];
    if (row > 0 && column > 0 && direction === 1) {
      const similarity = tokenSimilarity(targetWords[row - 1], sourceWords[column - 1].word);
      if (similarity >= 0.55) anchors.push({ targetIndex: row - 1, timingIndex: column - 1, similarity });
      row -= 1;
      column -= 1;
    } else if (row > 0 && (direction === 2 || column === 0)) {
      row -= 1;
    } else if (column > 0) {
      column -= 1;
    } else {
      break;
    }
  }
  anchors.reverse();

  const mappedIndexes = targetWords.map((_word, targetIndex) => {
    if (!anchors.length) return targetWords.length === 1 ? 0 : Math.round(targetIndex * (sourceWords.length - 1) / Math.max(1, targetWords.length - 1));
    const exact = anchors.find(anchor => anchor.targetIndex === targetIndex);
    if (exact) return exact.timingIndex;
    const before = [...anchors].reverse().find(anchor => anchor.targetIndex < targetIndex);
    const after = anchors.find(anchor => anchor.targetIndex > targetIndex);
    if (before && after) {
      const ratio = (targetIndex - before.targetIndex) / Math.max(1, after.targetIndex - before.targetIndex);
      return Math.round(before.timingIndex + ratio * (after.timingIndex - before.timingIndex));
    }
    if (before) return Math.min(sourceWords.length - 1, before.timingIndex + (targetIndex - before.targetIndex));
    return Math.max(0, after.timingIndex - (after.targetIndex - targetIndex));
  });
  for (let index = 1; index < mappedIndexes.length; index += 1) mappedIndexes[index] = Math.max(mappedIndexes[index - 1], mappedIndexes[index]);

  const mappedWords = [];
  let targetIndex = 0;
  while (targetIndex < targetWords.length) {
    const timingIndex = clamp(mappedIndexes[targetIndex], 0, sourceWords.length - 1);
    let groupEnd = targetIndex + 1;
    while (groupEnd < targetWords.length && mappedIndexes[groupEnd] === mappedIndexes[targetIndex]) groupEnd += 1;
    const timing = sourceWords[timingIndex];
    const groupSize = groupEnd - targetIndex;
    const span = Math.max(0.06 * groupSize, timing.end - timing.start);
    for (let offset = 0; offset < groupSize; offset += 1) {
      mappedWords.push({
        word: targetWords[targetIndex + offset],
        start: timing.start + span * offset / groupSize,
        end: timing.start + span * (offset + 1) / groupSize
      });
    }
    targetIndex = groupEnd;
  }

  const averageSimilarity = anchors.length ? anchors.reduce((sum, anchor) => sum + anchor.similarity, 0) / anchors.length : 0;
  return {
    words: mappedWords,
    diagnostics: {
      method: anchors.length ? 'token_sequence_alignment' : 'proportional_fallback',
      matchedWords: anchors.length,
      targetWords: targetWords.length,
      timingWords: sourceWords.length,
      averageMatchPercent: Math.round(averageSimilarity * 100)
    }
  };
}

function quantizeCaptionChunks(chunks = [], durationSeconds = 0) {
  const duration = Math.max(0.05, Number(durationSeconds) || 86400);
  const quantized = chunks.map(chunk => ({
    ...chunk,
    start: clamp(Math.floor((Number(chunk.start) + 1e-7) * 100) / 100, 0, duration),
    end: clamp(Math.ceil((Number(chunk.end) - 1e-7) * 100) / 100, 0, duration)
  }));
  for (let index = 0; index < quantized.length; index += 1) {
    const chunk = quantized[index];
    const next = quantized[index + 1];
    if (next && chunk.end > next.start) {
      const boundary = clamp(Math.round(((chunk.end + next.start) / 2) * 100) / 100, chunk.start + 0.05, next.end - 0.05);
      chunk.end = boundary;
      next.start = boundary;
    }
    if (chunk.end < chunk.start + 0.05) chunk.end = Math.min(duration, Number((chunk.start + 0.05).toFixed(2)));
    chunk.start = Number(chunk.start.toFixed(2));
    chunk.end = Number(chunk.end.toFixed(2));
  }
  return quantized.filter(chunk => chunk.end > chunk.start);
}

function buildCaptionChunks(rawWords = [], durationSeconds = 0, options = {}) {
  const duration = Math.max(0, Number(durationSeconds) || 0);
  const words = (Array.isArray(rawWords) ? rawWords : [])
    .map(item => ({ word: cleanCaptionWord(item?.word), start: Math.max(0, Number(item?.start) || 0), end: Math.max(0, Number(item?.end) || 0) }))
    .filter(item => item.word && item.end > item.start)
    .sort((left, right) => left.start - right.start || left.end - right.end);
  if (!words.length) return [];
  const maxWords = clamp(Math.round(Number(options.maxWords) || 5), 2, 8);
  const maxDuration = clamp(Number(options.maxDuration) || 1.55, 0.7, 3);
  const maxCharacters = clamp(Math.round(Number(options.maxCharacters) || 34), 12, 60);
  const pauseThreshold = clamp(Number(options.pauseThreshold) || 0.32, 0.12, 1.2);
  const leadSeconds = clamp(Number(options.leadSeconds) || 0.04, 0, 0.25);
  const tailSeconds = clamp(Number(options.tailSeconds) || 0.1, 0, 0.4);
  const groups = [];
  let current = [];
  const flush = () => {
    if (!current.length) return;
    groups.push(current);
    current = [];
  };
  for (const word of words) {
    const previous = current[current.length - 1];
    const pause = previous ? word.start - previous.end : 0;
    const nextCharacterCount = current.reduce((sum, item) => sum + item.word.length, 0) + word.word.length + current.length;
    const shouldSplit = current.length > 0 && (
      current.length >= maxWords
      || word.end - current[0].start > maxDuration
      || nextCharacterCount > maxCharacters
      || pause > pauseThreshold
      || /[.!?]$/.test(previous.word)
    );
    if (shouldSplit) flush();
    current.push(word);
  }
  flush();

  const chunks = groups.map(group => {
    const rawStart = group[0].start;
    const rawEnd = group[group.length - 1].end;
    return {
      text: group.map(item => item.word).join(' ').replace(/\s+([,.;:!?])/g, '$1').trim(),
      rawStart,
      rawEnd,
      start: Math.max(0, rawStart - leadSeconds),
      end: duration ? Math.min(duration, rawEnd + tailSeconds) : rawEnd + tailSeconds
    };
  });
  for (let index = 1; index < chunks.length; index += 1) {
    const previous = chunks[index - 1];
    const currentChunk = chunks[index];
    if (previous.end > currentChunk.start) {
      const boundary = clamp((previous.rawEnd + currentChunk.rawStart) / 2, previous.rawStart + 0.05, currentChunk.rawEnd - 0.05);
      previous.end = Math.min(previous.end, boundary);
      currentChunk.start = Math.max(currentChunk.start, boundary);
    }
  }
  return quantizeCaptionChunks(chunks.map(({ rawStart, rawEnd, ...chunk }) => chunk), duration);
}

function buildCaptionChunksFromText(text, durationSeconds = 0, timingWords = [], options = {}) {
  const aligned = alignCaptionTextToTimingWords(text, timingWords, durationSeconds);
  return buildCaptionChunks(aligned.words, durationSeconds, options);
}

function assTime(seconds, edge = 'start') {
  const safe = Math.max(0, Number(seconds) || 0);
  const totalCentiseconds = edge === 'end'
    ? Math.ceil((safe - 1e-7) * 100)
    : Math.floor((safe + 1e-7) * 100);
  const hours = Math.floor(totalCentiseconds / 360000);
  const minutes = Math.floor((totalCentiseconds % 360000) / 6000);
  const secs = Math.floor((totalCentiseconds % 6000) / 100);
  const centis = totalCentiseconds % 100;
  return `${hours}:${String(minutes).padStart(2, '0')}:${String(secs).padStart(2, '0')}.${String(centis).padStart(2, '0')}`;
}

module.exports = {
  alignCaptionTextToTimingWords,
  assTime,
  buildCaptionChunks,
  buildCaptionChunksFromText,
  normalizeWhisperTiming,
  parseFrameRate,
  quantizeCaptionChunks,
  tokenSimilarity
};

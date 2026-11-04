const clampInteger = (value, min, max, fallback) => {
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) return fallback;
  return Math.max(min, Math.min(max, Math.round(parsed)));
};

export const normalizeAdaptiveFaceSwapSettings = (settings = {}) => ({
  faceSwapsPerAttempt: clampInteger(settings.faceSwapsPerAttempt, 1, 3, 1),
  maxQualityAttempts: clampInteger(settings.maxQualityAttempts, 1, 3, 3),
  technicalRetries: clampInteger(settings.technicalRetries, 0, 5, 2),
  autoApproveScore: clampInteger(settings.autoApproveScore, 1, 100, 85),
  judgeEnabled: settings.judgeEnabled !== false
});

export const runAdaptiveFaceSwap = async ({
  settings,
  generateAttempt,
  judgeCandidates,
  onUpdate = () => {}
}) => {
  const normalized = normalizeAdaptiveFaceSwapSettings(settings);
  const attempts = [];
  const candidates = [];
  const judgeResults = [];

  for (let attemptIndex = 0; attemptIndex < normalized.maxQualityAttempts; attemptIndex += 1) {
    onUpdate({ state: 'generating_faceswap', attemptIndex, attempts, candidates, judgeResults });
    const generated = await generateAttempt({
      attemptIndex,
      count: normalized.faceSwapsPerAttempt,
      technicalRetries: normalized.technicalRetries
    });
    const attemptCandidates = (generated || []).filter(Boolean);
    candidates.push(...attemptCandidates);
    attempts.push({
      attemptIndex,
      state: attemptCandidates.some(candidate => candidate.url) ? 'generated' : 'failed',
      candidateIds: attemptCandidates.map(candidate => candidate.id)
    });

    const successfulCandidates = candidates.filter(candidate => candidate.url);
    if (successfulCandidates.length === 0) continue;

    if (!normalized.judgeEnabled) {
      const winner = successfulCandidates[0];
      return { state: 'selected', winner, candidates, attempts, judgeResults };
    }

    onUpdate({ state: 'judging', attemptIndex, attempts, candidates, judgeResults });
    const judgeResult = await judgeCandidates({
      attemptIndex,
      candidates: successfulCandidates,
      autoApproveScore: normalized.autoApproveScore
    });
    judgeResults.push(judgeResult);
    const winner = successfulCandidates.find(candidate => candidate.id === judgeResult?.winnerCandidateId) || null;
    if (winner && judgeResult?.approved && Number(judgeResult?.winnerScore || 0) >= normalized.autoApproveScore) {
      return { state: 'selected', winner, candidates, attempts, judgeResults };
    }
  }

  return { state: 'skipped', winner: null, candidates, attempts, judgeResults };
};

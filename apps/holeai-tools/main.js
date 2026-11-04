const { app, BrowserWindow, session, ipcMain, dialog, safeStorage, protocol, net, Tray, Menu, Notification, nativeImage, screen, shell } = require('electron');
const path = require('path');
const fs = require('fs');
const crypto = require('crypto');
const os = require('os');
const childProcess = require('child_process');
const { pathToFileURL } = require('url');
const reelCaptionTiming = require('./lib/reel-caption-timing');
const isKlingWorkerStressTest = process.argv.includes('--kling-worker-stress-test');
const isReelFinisherSmokeTest = process.argv.includes('--reel-finisher-smoke-test');
const isSocialScraperSmokeTest = process.argv.includes('--social-scraper-smoke-test');
const isScrapeOne = process.argv.includes('--scrape-one');
const isAutomationKpiStressTest = process.argv.includes('--automation-kpi-stress-test');
const isAioStudioPickerStressTest = process.argv.includes('--aio-studio-picker-stress-test');
const isKlingUploadDiagnostic = process.env.HOLEAI_KLING_INSPECT_UPLOAD === '1';
const hasSingleInstanceLock = isKlingWorkerStressTest || isReelFinisherSmokeTest || isSocialScraperSmokeTest || isScrapeOne || isAutomationKpiStressTest || isAioStudioPickerStressTest || isKlingUploadDiagnostic || app.requestSingleInstanceLock();
if (!hasSingleInstanceLock) app.quit();
if (process.env.HOLEAI_STRESS_USER_DATA) {
  app.setPath('userData', path.resolve(process.env.HOLEAI_STRESS_USER_DATA));
}

const DEFAULT_KLING_MULTISHOT_JUDGE_PROMPT = 'These screenshots show the same Kling AI Multi-Shot dialog containing exactly {{availableRowCount}} candidate rows. The first image is the verified top viewport. {{scrollContext}} Compare every complete candidate row across the supplied screenshots. Select the best row for identity consistency, facial fidelity, useful front/side angles, and artifact-free quality. Count rows from 1 through {{availableRowCount}} from top to bottom across the dialog, not separately per screenshot. Return JSON only with rowNumber and summary.';
const fillPromptTemplate = (template, values = {}) => Object.entries(values).reduce(
  (text, [key, value]) => text.replaceAll(`{{${key}}}`, String(value ?? '')),
  String(template || '')
);
const openAiRequestsInFlight = new Map();
const openAiResponseCache = new Map();
let openAiActiveRequestCount = 0;
const openAiRequestWaiters = [];
const OPENAI_MAX_CONCURRENT_REQUESTS = 4;
const OPENAI_SUCCESS_CACHE_MS = 30 * 60 * 1000;
const OPENAI_FAILURE_CACHE_MS = 45 * 1000;
const WAVESPEED_API_BASE = 'https://api.wavespeed.ai/api/v3';
const WAVESPEED_RESULT_URL_BASE = 'https://api.wavespeed.ai/api/v3/predictions';
const AIO_FM_API_BASE = 'https://aio.fm/studio/api/v1';
const AIO_FM_MOTION_CONTROL_MODEL = 'aio-mc-3-0';
const AIO_FM_STUDIO_CREATE_URL = `https://aio.fm/studio/create/playground?model=${AIO_FM_MOTION_CONTROL_MODEL}`;
const ELEVENLABS_API_BASE = String(
  isReelFinisherSmokeTest && process.env.HOLEAI_ELEVENLABS_API_BASE
    ? process.env.HOLEAI_ELEVENLABS_API_BASE
    : 'https://api.elevenlabs.io/v1'
).replace(/\/+$/, '');
const REEL_FINISHER_DEFAULT_VOICE_MODEL = 'eleven_multilingual_sts_v2';
const REEL_FINISHER_DEFAULT_VOICE_OUTPUT_FORMAT = 'mp3_44100_128';
const REEL_FINISHER_VOICE_OUTPUT_FORMATS = new Set(['mp3_44100_128', 'mp3_44100_192']);
const REEL_FINISHER_DEFAULT_VOICE_ID = 'a3AkyqGG4v8Pg7SWQ0Y3';
const REEL_FINISHER_VIDEO_EXTENSIONS = new Set(['.mp4', '.mov', '.m4v', '.webm', '.mkv']);

async function acquireOpenAiRequestSlot() {
  if (openAiActiveRequestCount < OPENAI_MAX_CONCURRENT_REQUESTS) {
    openAiActiveRequestCount += 1;
    return;
  }
  await new Promise(resolve => openAiRequestWaiters.push(resolve));
}

function releaseOpenAiRequestSlot() {
  const next = openAiRequestWaiters.shift();
  if (next) {
    next();
    return;
  }
  openAiActiveRequestCount = Math.max(0, openAiActiveRequestCount - 1);
}

function pruneOpenAiResponseCache() {
  const now = Date.now();
  for (const [key, entry] of openAiResponseCache) {
    if (entry.expiresAt <= now) openAiResponseCache.delete(key);
  }
  while (openAiResponseCache.size > 300) openAiResponseCache.delete(openAiResponseCache.keys().next().value);
}

function appendOpenAiAudit(entry) {
  try {
    const root = path.join(app.getPath('userData'), 'automation', 'logs');
    fs.mkdirSync(root, { recursive: true });
    fs.appendFileSync(path.join(root, 'openai-requests.jsonl'), `${JSON.stringify({ at: new Date().toISOString(), ...entry })}\n`, 'utf8');
  } catch (_error) {}
}

async function runDeduplicatedOpenAiResponse(payload, { purpose = '', dedupeKey = '' } = {}) {
  const apiKey = readOpenAiKey();
  if (!apiKey) throw new Error('Add your OpenAI API key in Settings first.');
  const payloadJson = JSON.stringify(payload || {});
  const key = dedupeKey || crypto.createHash('sha256').update(payloadJson).digest('hex');
  pruneOpenAiResponseCache();
  const cached = openAiResponseCache.get(key);
  if (cached && cached.expiresAt > Date.now()) {
    appendOpenAiAudit({ purpose, key: key.slice(0, 16), source: cached.error ? 'failure_cache' : 'success_cache' });
    if (cached.error) throw new Error(cached.error);
    return cached.value;
  }
  if (openAiRequestsInFlight.has(key)) {
    appendOpenAiAudit({ purpose, key: key.slice(0, 16), source: 'in_flight_deduplicated' });
    return openAiRequestsInFlight.get(key);
  }
  const request = (async () => {
    await acquireOpenAiRequestSlot();
    appendOpenAiAudit({ purpose, key: key.slice(0, 16), source: 'network_start', activeRequests: openAiActiveRequestCount });
    try {
      const response = await fetch('https://api.openai.com/v1/responses', {
        method: 'POST',
        headers: { Authorization: `Bearer ${apiKey}`, 'Content-Type': 'application/json' },
        body: payloadJson
      });
      const rawText = await response.text();
      let result = null;
      try {
        result = rawText ? JSON.parse(rawText) : null;
      } catch (_error) {
        result = rawText;
      }
      if (!response.ok) throw new Error(result?.error?.message || rawText || `OpenAI Responses API failed with HTTP ${response.status}`);
      openAiResponseCache.set(key, { value: result, expiresAt: Date.now() + OPENAI_SUCCESS_CACHE_MS });
      appendOpenAiAudit({ purpose, key: key.slice(0, 16), source: 'network_success' });
      return result;
    } catch (error) {
      const message = error?.message || String(error);
      openAiResponseCache.set(key, { error: message, expiresAt: Date.now() + OPENAI_FAILURE_CACHE_MS });
      appendOpenAiAudit({ purpose, key: key.slice(0, 16), source: 'network_failure', error: message });
      throw error;
    } finally {
      releaseOpenAiRequestSlot();
      openAiRequestsInFlight.delete(key);
    }
  })();
  openAiRequestsInFlight.set(key, request);
  return request;
}

protocol.registerSchemesAsPrivileged([{
  scheme: 'holeai-media',
  privileges: {
    standard: true,
    secure: true,
    supportFetchAPI: true,
    stream: true,
    corsEnabled: true
  }
}]);

function openAiKeyPath() {
  return path.join(app.getPath('userData'), 'secrets', 'openai-api-key.bin');
}

function geminiKeyPath() {
  return path.join(app.getPath('userData'), 'secrets', 'gemini-api-key.bin');
}

function elevenLabsKeyPath() {
  return path.join(app.getPath('userData'), 'secrets', 'elevenlabs-api-key.bin');
}

function aioFmApiKeyPath() {
  return path.join(app.getPath('userData'), 'secrets', 'aio-fm-api-key.bin');
}

function readOpenAiKey() {
  const keyPath = openAiKeyPath();
  if (!fs.existsSync(keyPath)) return '';
  if (!safeStorage.isEncryptionAvailable()) {
    throw new Error('Secure credential storage is unavailable on this computer.');
  }
  return safeStorage.decryptString(fs.readFileSync(keyPath));
}

function saveOpenAiKey(apiKey) {
  if (!safeStorage.isEncryptionAvailable()) {
    throw new Error('Secure credential storage is unavailable on this computer.');
  }
  const keyPath = openAiKeyPath();
  fs.mkdirSync(path.dirname(keyPath), { recursive: true });
  fs.writeFileSync(keyPath, safeStorage.encryptString(String(apiKey || '').trim()));
}

function readElevenLabsKey() {
  const envKey = String(process.env.HOLEAI_ELEVENLABS_API_KEY || '').trim();
  if (envKey) return envKey;
  const keyPath = elevenLabsKeyPath();
  if (!fs.existsSync(keyPath)) return '';
  if (!safeStorage.isEncryptionAvailable()) {
    throw new Error('Secure credential storage is unavailable on this computer.');
  }
  return safeStorage.decryptString(fs.readFileSync(keyPath));
}

function saveElevenLabsKey(apiKey) {
  if (!safeStorage.isEncryptionAvailable()) {
    throw new Error('Secure credential storage is unavailable on this computer.');
  }
  const keyPath = elevenLabsKeyPath();
  fs.mkdirSync(path.dirname(keyPath), { recursive: true });
  fs.writeFileSync(keyPath, safeStorage.encryptString(String(apiKey || '').trim()));
}

function readGeminiKey() {
  const keyPath = geminiKeyPath();
  if (!fs.existsSync(keyPath)) return '';
  if (!safeStorage.isEncryptionAvailable()) {
    throw new Error('Secure credential storage is unavailable on this computer.');
  }
  return safeStorage.decryptString(fs.readFileSync(keyPath));
}

function saveGeminiKey(apiKey) {
  if (!safeStorage.isEncryptionAvailable()) {
    throw new Error('Secure credential storage is unavailable on this computer.');
  }
  const keyPath = geminiKeyPath();
  fs.mkdirSync(path.dirname(keyPath), { recursive: true });
  fs.writeFileSync(keyPath, safeStorage.encryptString(String(apiKey || '').trim()));
}

function readAioFmApiKey() {
  const envKey = String(process.env.HOLEAI_AIO_FM_API_KEY || process.env.AIO_FM_API_KEY || '').trim();
  if (envKey) return envKey;
  const keyPath = aioFmApiKeyPath();
  if (!fs.existsSync(keyPath)) return '';
  if (!safeStorage.isEncryptionAvailable()) {
    throw new Error('Secure credential storage is unavailable on this computer.');
  }
  return safeStorage.decryptString(fs.readFileSync(keyPath));
}

function saveAioFmApiKey(apiKey) {
  if (!safeStorage.isEncryptionAvailable()) {
    throw new Error('Secure credential storage is unavailable on this computer.');
  }
  const keyPath = aioFmApiKeyPath();
  fs.mkdirSync(path.dirname(keyPath), { recursive: true });
  fs.writeFileSync(keyPath, safeStorage.encryptString(String(apiKey || '').trim()));
}

function automationRoot() {
  return path.join(app.getPath('userData'), 'automation');
}

function ensureAutomationFolders() {
  const root = automationRoot();
  ['sessions', 'jobs', 'reports', 'workspace', 'outfit-references', 'avatar-references', 'kling-element-references'].forEach(name => fs.mkdirSync(path.join(root, name), { recursive: true }));
  return root;
}

function readJsonFile(filePath, fallback) {
  try {
    return JSON.parse(fs.readFileSync(filePath, 'utf8'));
  } catch (_error) {
    return fallback;
  }
}

function writeJsonFile(filePath, value) {
  fs.mkdirSync(path.dirname(filePath), { recursive: true });
  fs.writeFileSync(filePath, JSON.stringify(value, null, 2), 'utf8');
}

function automationSettingsPath() {
  return path.join(ensureAutomationFolders(), 'settings.json');
}

function supervisorStatePath() {
  return path.join(ensureAutomationFolders(), 'supervisor-state.json');
}

function telegramSecretPath() {
  return path.join(app.getPath('userData'), 'secrets', 'telegram-bot-token.bin');
}

function automationJobPath(jobId) {
  return path.join(ensureAutomationFolders(), 'jobs', `${safeFileName(jobId)}.json`);
}

function automationSessionPath(sessionId) {
  return path.join(ensureAutomationFolders(), 'sessions', `${safeFileName(sessionId)}.json`);
}

function automationReelFinisherInboxPath() {
  const root = path.join(ensureAutomationFolders(), 'reel-finisher-inbox');
  fs.mkdirSync(root, { recursive: true });
  return root;
}

function automationReelFinisherReviewPath() {
  const root = path.join(automationReelFinisherInboxPath(), 'human-review');
  fs.mkdirSync(root, { recursive: true });
  return root;
}

function stageAutomationReelFinisherBundle(job = {}, finalVideoPath = '') {
  const toEditSource = String(finalVideoPath || '').trim();
  const originalCandidate = String(job.originalSourcePath || '').trim();
  const workspaceCandidate = String(job.sourcePath || '').trim();
  const captionSource = originalCandidate && fs.existsSync(originalCandidate) ? originalCandidate : workspaceCandidate;
  if (!toEditSource || !fs.existsSync(toEditSource)) throw new Error('Kling output video is unavailable for Reel Finisher staging.');
  if (!captionSource || !fs.existsSync(captionSource)) throw new Error('Original source reel is unavailable for Reel Finisher caption OCR staging.');
  const sourceBase = safeFileName(path.basename(String(job.sourceName || captionSource), path.extname(String(job.sourceName || captionSource)))) || 'reel';
  const bundleId = `${sourceBase}_${String(job.id || Date.now()).slice(-18).replace(/[^a-z0-9-]+/gi, '')}`;
  const settings = supervisorDefaults(readJsonFile(automationSettingsPath(), {}));
  const reviewPath = String(settings.reviewFolder || '').trim() || automationReelFinisherReviewPath();
  const approvedInboxPath = String(settings.reelFinisherInboxFolder || '').trim() || automationReelFinisherInboxPath();
  fs.mkdirSync(reviewPath, { recursive: true });
  fs.mkdirSync(approvedInboxPath, { recursive: true });
  const bundleDir = uniqueSavePath(reviewPath, bundleId);
  fs.mkdirSync(bundleDir, { recursive: true });
  const toEditName = `${sourceBase}_toedit.mp4`;
  const captionSourceName = `${sourceBase}_original${path.extname(captionSource) || '.mp4'}`;
  const toEditPath = path.join(bundleDir, toEditName);
  const captionSourcePath = path.join(bundleDir, captionSourceName);
  fs.copyFileSync(toEditSource, toEditPath);
  fs.copyFileSync(captionSource, captionSourcePath);
  const manifest = {
    schema: 'holeai.reelFinisher.bundle.v1',
    id: path.basename(bundleDir),
    createdAt: new Date().toISOString(),
    createdBy: 'ai_automation',
    reviewState: 'pending_human_review',
    reviewInstruction: `Move this whole folder into ${approvedInboxPath} after the final reel and original caption source pass review.`,
    automationJobId: job.id || '',
    sourceName: job.sourceName || path.basename(captionSource),
    originalSourcePath: captionSource,
    generatedVideoPath: toEditSource,
    toEdit: toEditName,
    captionSource: captionSourceName,
    toEditPath,
    captionSourcePath
  };
  writeJsonFile(path.join(bundleDir, 'manifest.json'), manifest);
  return { ...manifest, bundleDir, manifestPath: path.join(bundleDir, 'manifest.json'), reviewPath, approvedInboxPath };
}

const klingStagehandByProfile = { login: null, worker: null };
const klingStagehandInitPromiseByProfile = { login: null, worker: null };
const aioStudioStagehandByProfile = { login: null, worker: null };
const aioStudioStagehandInitPromiseByProfile = { login: null, worker: null };
let aioStudioBridgeChain = Promise.resolve();
const klingSubmissionLocks = new Set();
const aioFmSubmissionLocks = new Set();
const klingStressActiveWorkers = new Set();
let klingBackendWorkerActiveCount = 0;
const klingBackendWorkerActiveSlots = new Set();
const klingBackendWorkerWaiters = [];
const klingReusableWorkers = new Map();
let klingDownloaderPageRecord = null;
let klingDownloaderCheckChain = Promise.resolve();
const KLING_AUTH_MARKER = '.holeai-kling-authenticated';
const AIO_STUDIO_AUTH_MARKER = '.holeai-aio-studio-authenticated';
const KLING_SUBMISSION_STALE_MS = 20 * 60 * 1000;
const KLING_MAX_WORKER_LANES = 3;
const SUPERVISOR_TICK_MS = 5000;
const SUPERVISOR_RETRY_DELAYS_MS = [15000, 60 * 1000, 3 * 60 * 1000, 8 * 60 * 1000, 20 * 60 * 1000];
const SUPERVISOR_RECOVERY_WINDOW_MS = 24 * 60 * 60 * 1000;
const SUPERVISOR_COMMAND_DEDUPE_MS = 20 * 1000;
const SUPERVISOR_UNKNOWN_FAILURE_BACKOFF_MS = 10 * 60 * 1000;
const SUPERVISOR_TRANSIENT_FAILURE_LOOKBACK_MS = 10 * 60 * 1000;
const SUPERVISOR_TRANSIENT_PAUSE_THRESHOLD = 4;
let mainWindowRef = null;
let supervisorTimer = null;
let supervisorBusy = false;
let supervisorLastCommandAt = 0;
let supervisorTray = null;
let supervisorTrayBaseIcon = null;
let backgroundHudWindow = null;
let appIsQuitting = false;
let telegramPollingTimer = null;
let telegramUpdateOffset = 0;

function readEncryptedSecret(filePath) {
  if (!fs.existsSync(filePath)) return '';
  if (!safeStorage.isEncryptionAvailable()) throw new Error('Secure credential storage is unavailable on this computer.');
  return safeStorage.decryptString(fs.readFileSync(filePath));
}

function writeEncryptedSecret(filePath, value) {
  if (!safeStorage.isEncryptionAvailable()) throw new Error('Secure credential storage is unavailable on this computer.');
  fs.mkdirSync(path.dirname(filePath), { recursive: true });
  fs.writeFileSync(filePath, safeStorage.encryptString(String(value || '').trim()));
}

async function acquireKlingBackendWorkerSlot(limit = 2) {
  const safeLimit = Math.max(1, Math.min(KLING_MAX_WORKER_LANES, Number(limit) || 2));
  const takeSlot = () => {
    for (let slotId = 1; slotId <= safeLimit; slotId += 1) {
      if (!klingBackendWorkerActiveSlots.has(slotId)) {
        klingBackendWorkerActiveSlots.add(slotId);
        klingBackendWorkerActiveCount = klingBackendWorkerActiveSlots.size;
        return slotId;
      }
    }
    return null;
  };
  const slotId = takeSlot();
  if (slotId) {
    return { active: klingBackendWorkerActiveCount, limit: safeLimit, waited: false, slotId };
  }
  return new Promise(resolve => {
    klingBackendWorkerWaiters.push({
      limit: safeLimit,
      resolve: () => {
        const nextSlotId = takeSlot() || 1;
        resolve({ active: klingBackendWorkerActiveCount, limit: safeLimit, waited: true, slotId: nextSlotId });
      }
    });
  });
}

function releaseKlingBackendWorkerSlot(slotId = null) {
  if (slotId) klingBackendWorkerActiveSlots.delete(slotId);
  else {
    const firstSlot = Array.from(klingBackendWorkerActiveSlots).sort((a, b) => a - b)[0];
    if (firstSlot) klingBackendWorkerActiveSlots.delete(firstSlot);
  }
  klingBackendWorkerActiveCount = klingBackendWorkerActiveSlots.size;
  const nextIndex = klingBackendWorkerWaiters.findIndex(waiter => klingBackendWorkerActiveSlots.size < waiter.limit);
  if (nextIndex >= 0) {
    const [next] = klingBackendWorkerWaiters.splice(nextIndex, 1);
    queueMicrotask(next.resolve);
    return { active: klingBackendWorkerActiveCount, handedOff: true };
  }
  return { active: klingBackendWorkerActiveCount, handedOff: false };
}

function appendSupervisorAudit(entry) {
  const root = path.join(ensureAutomationFolders(), 'logs');
  fs.mkdirSync(root, { recursive: true });
  fs.appendFileSync(path.join(root, 'supervisor.jsonl'), `${JSON.stringify({ at: new Date().toISOString(), ...entry })}\n`, 'utf8');
}

function supervisorDefaults(settings = {}) {
  return {
    supervisorEnabled: false,
    backgroundOpsEnabled: false,
    backgroundHudEnabled: true,
    backgroundAskBeforeRun: true,
    backgroundScheduleTime: '08:00',
    launchAtLogin: false,
    minimizeToTray: true,
    archiveInboxFiles: true,
    outfitOnlyFolder: '',
    straightKlingFolder: '',
    reviewFolder: '',
    reelFinisherInboxFolder: '',
    automationAvatarReferences: [],
    premadeAvatarMode: 'saved',
    premadeAvatarAssignment: 'balanced_random',
    kpiFaceSwapCount: 0,
    kpiOutfitOnlyCount: 0,
    kpiStraightKlingCount: 0,
    klingConcurrency: 2,
    klingRamSaver: true,
    imageConcurrency: 0,
    providerCooldownMinutes: 5,
    outfitOnlyBreastEnhancement: false,
    recoveryWindowHours: 24,
    faceSwapFallbackModels: ['wavespeed-gpt-image-2-edit', 'vertex-nano-banana-pro'],
    workWindows: [{ start: '08:00', end: '12:00' }, { start: '18:00', end: '22:00' }],
    telegramEnabled: false,
    telegramChatId: '',
    automationVideoProvider: 'aio',
    aioFmModel: AIO_FM_MOTION_CONTROL_MODEL,
    aioFmWorkflow: 'wan-animate-uni3c',
    aioFmProvider: 'aio',
    aioFmProjectId: '',
    aioFmPrompt: '',
    aioFmNegativePrompt: '',
    aioFmPollIntervalMs: 10000,
    aioFmPollMaxMinutes: 90,
    aioFmMaxDataUrlMb: 200,
    aioFmKeepOriginalSound: true,
    aioFmResolution: '1080p',
    aioFmAspectRatio: '9:16',
    ...settings,
    automationVideoProvider: 'aio',
    klingStagehandEnabled: false,
    premadeAvatarAssignment: settings.premadeAvatarAssignment || 'balanced_random'
  };
}

function getSupervisorStatus() {
  const settings = supervisorDefaults(readJsonFile(automationSettingsPath(), {}));
  const state = readJsonFile(supervisorStatePath(), {});
  const jobs = listJsonFiles(path.join(ensureAutomationFolders(), 'jobs'));
  const spending = jobs.reduce((totals, job) => {
    const candidates = [...(job.candidates || []), ...(job.outfitCandidates || []), ...(job.enhancementCandidates || [])];
    totals.acceptedImageTasks += candidates.filter(candidate => candidate.taskId || candidate.url).length;
    totals.klingSubmissions += job.klingSubmissionKey ? 1 : 0;
    return totals;
  }, { acceptedImageTasks: 0, klingSubmissions: 0 });
  return {
    enabled: !!settings.supervisorEnabled,
    backgroundOpsEnabled: !!settings.backgroundOpsEnabled,
    backgroundHudEnabled: settings.backgroundHudEnabled !== false,
    backgroundAskBeforeRun: settings.backgroundAskBeforeRun !== false,
    backgroundIntakePrompt: state.backgroundIntakePrompt || null,
    launchAtLogin: !!settings.launchAtLogin,
    minimizeToTray: settings.minimizeToTray !== false,
    withinWorkWindow: isWithinSupervisorWorkWindow(settings),
    nextWorkWindow: getNextSupervisorWorkWindow(settings),
    lastTickAt: state.lastTickAt || null,
    lastCommand: state.lastCommand || '',
    lastError: state.lastError || '',
    providerPausedUntil: Number(state.providerPausedUntil || 0),
    providerPauseReason: state.providerPauseReason || '',
    queued: jobs.filter(job => ['queued', 'retry_scheduled', 'ready_for_kling'].includes(job.state)).length,
    active: jobs.filter(job => ['extracting_frame', 'generating_faceswap', 'judging', 'changing_outfit', 'enhancing_breast', 'submitting_kling', 'kling_processing'].includes(job.state)).length,
    quarantined: jobs.filter(job => job.state === 'quarantined').length,
    awaitingDecision: jobs.filter(job => job.state === 'awaiting_kling_decision').length,
    spending,
    telegramConfigured: (() => { try { return Boolean(readEncryptedSecret(telegramSecretPath())); } catch (_error) { return false; } })(),
    telegramChatId: settings.telegramChatId || ''
  };
}

function minutesNow(date = new Date()) {
  return date.getHours() * 60 + date.getMinutes();
}

function parseClock(value) {
  const [hours, minutes] = String(value || '00:00').split(':').map(Number);
  return Math.max(0, Math.min(1439, (Number(hours) || 0) * 60 + (Number(minutes) || 0)));
}

function isWithinSupervisorWorkWindow(settings, date = new Date()) {
  const current = minutesNow(date);
  return (settings.workWindows || []).some(window => {
    const start = parseClock(window.start);
    const end = parseClock(window.end);
    return start <= end ? current >= start && current < end : current >= start || current < end;
  });
}

function getNextSupervisorWorkWindow(settings, date = new Date()) {
  const windows = settings.workWindows || [];
  if (!windows.length) return '';
  const current = minutesNow(date);
  const starts = windows.map(window => parseClock(window.start)).sort((a, b) => a - b);
  const next = starts.find(start => start > current) ?? starts[0];
  const day = next <= current ? 'tomorrow ' : '';
  return `${day}${String(Math.floor(next / 60)).padStart(2, '0')}:${String(next % 60).padStart(2, '0')}`;
}

function classifySupervisorFailure(message) {
  const text = String(message || '').toLowerCase();
  if (/final_submit|already clicked|confirmation pending|no new generation card appeared|submission key/.test(text)) return 'ambiguous_kling_submission';
  if (/sign in|login|authenticated|credential|api key|service account|permission/.test(text)) return 'configuration_blocker';
  if (/safety|content polic|flagged|violat/.test(text)) return 'safety_rejection';
  if (/internal error|try again later|timeout|timed out|did not finish processing|did not load|frozen|network|socket|connection|no output|no image|overloaded|http 50[0234]|bad gateway|service unavailable/.test(text)) return 'transient_provider_failure';
  return 'unknown_failure';
}

function hashSupervisorPayload(action, payload = {}) {
  return crypto.createHash('sha1').update(JSON.stringify({ action, payload })).digest('hex');
}

function supervisorCommandIdentity(action, payload = {}) {
  const jobId = String(payload.jobId || '').trim();
  if (jobId) return `${action}:${jobId}`;
  return `${action}:${hashSupervisorPayload(action, payload)}`;
}

function shouldDispatchSupervisorCommand(action, payload = {}, dedupeMs = SUPERVISOR_COMMAND_DEDUPE_MS) {
  const state = readJsonFile(supervisorStatePath(), {});
  const pending = state.pendingSupervisorCommand || null;
  const hash = hashSupervisorPayload(action, payload);
  const identity = supervisorCommandIdentity(action, payload);
  if (pending && (pending.hash === hash || pending.identity === identity) && Date.now() - Number(pending.sentAt || 0) < dedupeMs) return false;
  writeJsonFile(supervisorStatePath(), {
    ...state,
    pendingSupervisorCommand: {
      action,
      identity,
      hash,
      payload,
      sentAt: Date.now()
    }
  });
  return true;
}

function extractOpenAiOutputText(result) {
  if (result?.output_text) return String(result.output_text);
  return (result?.output || []).flatMap(item => item?.content || []).map(item => item?.text || item?.output_text || '').filter(Boolean).join('\n');
}

async function classifyUnknownSupervisorFailure(job, settings) {
  const payload = {
    model: settings.openAiTextModel || 'gpt-5.4-mini',
    reasoning: { effort: 'low' },
    input: [{
      role: 'user',
      content: [{
        type: 'input_text',
        text: `Classify this HoleA.I automation failure for safe recovery. Never recommend spending past configured limits or resubmitting an ambiguous Kling generation.
Job state: ${job.state}
Current stage: ${job.currentStage || job.klingStep || 'unknown'}
Error: ${job.error || job.klingLastError || 'unknown'}
Recent attempts: ${JSON.stringify((job.attempts || []).slice(-5))}
Return the safest category and action.`
      }]
    }],
    text: {
      format: {
        type: 'json_schema',
        name: 'supervisor_failure_decision',
        strict: true,
        schema: {
          type: 'object',
          additionalProperties: false,
          required: ['category', 'action', 'confidence', 'reason'],
          properties: {
            category: { type: 'string', enum: ['transient_provider_failure', 'configuration_blocker', 'safety_rejection', 'quality_failure', 'ambiguous_kling_submission', 'unknown_failure'] },
            action: { type: 'string', enum: ['retry_later', 'quarantine', 'await_human', 'preserve_last_winner'] },
            confidence: { type: 'number' },
            reason: { type: 'string' }
          }
        }
      }
    }
  };
  const result = await runDeduplicatedOpenAiResponse(payload, { purpose: 'va_supervisor_failure_classifier', dedupeKey: `supervisor:${job.id}:${crypto.createHash('sha1').update(String(job.error || '')).digest('hex')}` });
  return JSON.parse(extractOpenAiOutputText(result));
}

function sendSupervisorCommand(action, payload = {}) {
  if (!mainWindowRef || mainWindowRef.isDestroyed()) return false;
  if (!shouldDispatchSupervisorCommand(action, payload)) return false;
  const pending = readJsonFile(supervisorStatePath(), {}).pendingSupervisorCommand || null;
  mainWindowRef.webContents.send('hole-ai-supervisor-command', {
    action,
    ...payload,
    __supervisorCommandIdentity: pending?.identity || supervisorCommandIdentity(action, payload),
    __supervisorCommandHash: pending?.hash || hashSupervisorPayload(action, payload),
    __supervisorCommandSentAt: pending?.sentAt || Date.now()
  });
  supervisorLastCommandAt = Date.now();
  writeJsonFile(supervisorStatePath(), { ...readJsonFile(supervisorStatePath(), {}), lastCommand: action, lastCommandAt: supervisorLastCommandAt, lastTickAt: Date.now() });
  appendSupervisorAudit({ event: 'command', action, payload });
  return true;
}

function acknowledgeSupervisorCommand(payload = {}) {
  const state = readJsonFile(supervisorStatePath(), {});
  const pending = state.pendingSupervisorCommand || null;
  if (!pending) return false;
  const identity = String(payload.identity || payload.__supervisorCommandIdentity || '').trim();
  const hash = String(payload.hash || payload.__supervisorCommandHash || '').trim();
  const action = String(payload.action || '').trim();
  const matches = (identity && pending.identity === identity)
    || (hash && pending.hash === hash)
    || (action && pending.action === action);
  if (!matches) return false;
  const next = { ...state, pendingSupervisorCommand: null, lastCommandAckAt: Date.now(), lastCommandAckIdentity: pending.identity || '' };
  writeJsonFile(supervisorStatePath(), next);
  appendSupervisorAudit({ event: 'command_ack', action: pending.action, identity: pending.identity });
  return true;
}

function summarizeInboxEntries(entries = []) {
  return entries.reduce((summary, entry) => {
    if (entry.mode === 'face_swap') summary.faceSwap += 1;
    else if (entry.mode === 'outfit_only') summary.outfitOnly += 1;
    else if (entry.mode === 'straight_kling') summary.straightKling += 1;
    summary.total += 1;
    return summary;
  }, { total: 0, faceSwap: 0, outfitOnly: 0, straightKling: 0 });
}

function filterInboxEntriesForActiveKpis(settings = {}, entries = []) {
  const faceSwapKpi = Math.max(0, Number(settings.kpiFaceSwapCount) || 0);
  const outfitOnlyKpi = Math.max(0, Number(settings.kpiOutfitOnlyCount) || 0);
  const straightKlingKpi = Math.max(0, Number(settings.kpiStraightKlingCount) || 0);
  const hasKpiPlan = faceSwapKpi > 0 || outfitOnlyKpi > 0 || straightKlingKpi > 0;
  if (!hasKpiPlan) return entries;
  return entries.filter(entry =>
    (entry.mode === 'face_swap' && faceSwapKpi > 0)
    || (entry.mode === 'outfit_only' && outfitOnlyKpi > 0)
    || (entry.mode === 'straight_kling' && straightKlingKpi > 0)
  );
}

function createBackgroundPromptFromEntries(settings, entries = [], status = 'waiting', patch = {}) {
  const schedulableEntries = filterInboxEntriesForActiveKpis(settings, entries);
  if (!schedulableEntries.length) return null;
  const counts = summarizeInboxEntries(schedulableEntries);
  const signature = backgroundIntakeSignature(schedulableEntries);
  return {
    signature,
    status,
    detectedAt: Date.now(),
    updatedAt: Date.now(),
    counts,
    files: schedulableEntries.map(entry => ({ mode: entry.mode, filePath: entry.filePath, name: path.basename(entry.filePath) })).slice(0, 60),
    ...patch
  };
}

function scheduleBackgroundReels(status = 'scheduled', patch = {}) {
  const settings = supervisorDefaults(readJsonFile(automationSettingsPath(), {}));
  const entries = filterInboxEntriesForActiveKpis(settings, collectAutomationInboxFiles(settings));
  const nextPrompt = createBackgroundPromptFromEntries(settings, entries, status, patch);
  if (!nextPrompt) {
    showNativeSupervisorNotification('HoleA.I schedule skipped', 'No reels were found in the active KPI inbox folder(s).');
    showBackgroundHud({
      title: 'No reels to schedule',
      detail: 'Put reels into an active KPI folder first, then schedule again.',
      counts: { total: 0, faceSwap: 0, outfitOnly: 0, straightKling: 0 }
    });
    return null;
  }
  const state = readJsonFile(supervisorStatePath(), {});
  writeJsonFile(supervisorStatePath(), { ...state, backgroundIntakePrompt: nextPrompt });
  appendSupervisorAudit({ event: 'background_reels_scheduled', status, counts: nextPrompt.counts, runAt: nextPrompt.runAt || null });
  showBackgroundHud();
  updateSupervisorTrayStatus();
  return nextPrompt;
}

function backgroundIntakeSignature(entries = []) {
  const payload = entries.map(entry => {
    let stat = null;
    try { stat = fs.statSync(entry.filePath); } catch (_error) {}
    return {
      mode: entry.mode,
      filePath: entry.filePath,
      size: stat?.size || 0,
      mtimeMs: Math.round(stat?.mtimeMs || 0)
    };
  }).sort((a, b) => `${a.mode}:${a.filePath}`.localeCompare(`${b.mode}:${b.filePath}`));
  return crypto.createHash('sha1').update(JSON.stringify(payload)).digest('hex');
}

function showNativeSupervisorNotification(title, body) {
  try {
    if (!Notification.isSupported()) return;
    const notification = new Notification({
      title: title || 'HoleA.I Supervisor',
      body: String(body || '').slice(0, 240),
      silent: false
    });
    notification.on('click', () => {
      showBackgroundHud();
      if (backgroundHudWindow && !backgroundHudWindow.isDestroyed()) backgroundHudWindow.focus();
    });
    notification.show();
  } catch (error) {
    appendSupervisorAudit({ event: 'notification_error', error: error?.message || String(error) });
  }
}

function renderBackgroundHudHtml(status = {}) {
  const settings = supervisorDefaults(readJsonFile(automationSettingsPath(), {}));
  const counts = status.counts || {};
  const esc = value => String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));
  const title = status.title || 'HoleA.I Background Ops';
  const detail = status.detail || 'Supervisor is watching your folders.';
  const pending = status.pending || null;
  const active = Number(status.active || 0);
  const queued = Number(status.queued || 0);
  const total = Number(counts.total || 0);
  const scheduleTime = sanitizeClockTime(pending?.scheduleTime || settings.backgroundScheduleTime || settings.dailyTime || '08:00');
  return `<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <style>
    * { box-sizing: border-box; letter-spacing: 0; }
    body { margin: 0; overflow: hidden; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; color: #f7f2e8; background: transparent; }
    .hud { width: 360px; min-height: 188px; border: 1px solid rgba(216,196,148,.24); border-radius: 18px; background: linear-gradient(145deg, rgba(9,9,11,.96), rgba(18,18,16,.96)); box-shadow: 0 24px 80px rgba(0,0,0,.52); padding: 14px; }
    .top { display: flex; align-items: start; justify-content: space-between; gap: 10px; }
    .eyebrow { color: #d8c494; font-size: 10px; font-weight: 900; text-transform: uppercase; }
    h1 { margin: 3px 0 0; font-size: 15px; line-height: 1.2; }
    p { margin: 7px 0 0; color: #a7a094; font-size: 11px; line-height: 1.45; }
    .close { width: 28px; height: 28px; border: 1px solid rgba(255,255,255,.1); border-radius: 10px; background: rgba(255,255,255,.04); color: #d8c494; cursor: pointer; }
    .grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 7px; margin-top: 12px; }
    .tile { border: 1px solid rgba(255,255,255,.08); border-radius: 12px; background: rgba(0,0,0,.26); padding: 8px 7px; }
    .num { font-size: 17px; font-weight: 950; color: #f7f2e8; }
    .label { margin-top: 1px; color: #766f66; font-size: 8px; font-weight: 900; text-transform: uppercase; }
    .actions { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 7px; margin-top: 12px; }
    button.action { border: 1px solid rgba(216,196,148,.22); border-radius: 12px; background: rgba(255,250,232,.06); color: #f7f2e8; padding: 9px 6px; font-size: 10px; font-weight: 950; cursor: pointer; }
    button.action.primary { background: linear-gradient(180deg, #6d4aff, #4c1d95); border-color: rgba(196,181,253,.6); color: white; }
    button.action:hover, .close:hover { filter: brightness(1.15); }
    .schedule { display: grid; grid-template-columns: 98px 1fr; gap: 7px; margin-top: 8px; }
    input[type="time"] { width: 100%; border: 1px solid rgba(216,196,148,.2); border-radius: 12px; background: rgba(0,0,0,.42); color: #f7f2e8; padding: 8px 7px; font-size: 11px; font-weight: 900; color-scheme: dark; }
    .foot { margin-top: 10px; color: #766f66; font-size: 9px; line-height: 1.35; }
  </style>
</head>
<body>
  <div class="hud">
    <div class="top">
      <div>
        <div class="eyebrow">${pending ? 'New reels detected' : 'Background mode'}</div>
        <h1>${esc(title)}</h1>
        <p>${esc(detail)}</p>
      </div>
      <button class="close" onclick="window.holeHud('hide')">x</button>
    </div>
    <div class="grid">
      <div class="tile"><div class="num">${total}</div><div class="label">new</div></div>
      <div class="tile"><div class="num">${active}</div><div class="label">active</div></div>
      <div class="tile"><div class="num">${queued}</div><div class="label">queued</div></div>
      <div class="tile"><div class="num">${Number(counts.straightKling || 0)}</div><div class="label">kling</div></div>
    </div>
    <div class="actions">
      <button class="action primary" onclick="window.holeHud('run-now')">Run now</button>
      <button class="action" onclick="window.holeHud('wait-work')">Work time</button>
      <button class="action" onclick="window.holeHud('hide')">Hide</button>
    </div>
    <div class="schedule">
      <input id="scheduleTime" type="time" value="${esc(scheduleTime)}" aria-label="Schedule time" />
      <button class="action" onclick="window.scheduleHoleReels()">Schedule at clock time</button>
    </div>
    <div class="foot">${esc(status.footer || 'Double-click tray icon to reopen HoleA.I. Watchers and Supervisor stay alive while hidden.')}</div>
  </div>
  <script>
    const { ipcRenderer } = require('electron');
    window.holeHud = (action, payload = {}) => ipcRenderer.send('hole-ai-background-hud-action', action, payload);
    window.scheduleHoleReels = () => {
      const time = document.getElementById('scheduleTime')?.value || '08:00';
      window.holeHud('schedule', { time });
    };
  </script>
</body>
</html>`;
}

function getBackgroundHudStatus(extra = {}) {
  const settings = supervisorDefaults(readJsonFile(automationSettingsPath(), {}));
  const state = readJsonFile(supervisorStatePath(), {});
  const jobs = listJsonFiles(path.join(ensureAutomationFolders(), 'jobs'));
  const pending = state.backgroundIntakePrompt || null;
  const counts = pending?.counts || countAutomationPipeline(settings).source;
  return {
    title: pending ? `${counts.total || 0} reel(s) waiting` : 'Supervisor is running',
    detail: pending
      ? `${counts.faceSwap || 0} FaceSwap, ${counts.outfitOnly || 0} Outfit Only, ${counts.straightKling || 0} Straight to AIO.`
      : `Next work window: ${getNextSupervisorWorkWindow(settings) || 'not set'}`,
    counts,
    pending,
    queued: jobs.filter(job => ['queued', 'retry_scheduled', 'ready_for_kling'].includes(job.state)).length,
    active: jobs.filter(job => ['extracting_frame', 'generating_faceswap', 'judging', 'changing_outfit', 'enhancing_breast', 'submitting_kling', 'kling_processing'].includes(job.state)).length,
    footer: pending?.status === 'scheduled'
      ? `Scheduled for ${new Date(Number(pending.runAt || 0)).toLocaleTimeString()}.`
      : pending?.status === 'wait_work_window'
        ? `Waiting for work window ${getNextSupervisorWorkWindow(settings) || ''}.`
        : '',
    ...extra
  };
}

function getSupervisorProgressSummary() {
  const settings = supervisorDefaults(readJsonFile(automationSettingsPath(), {}));
  const state = readJsonFile(supervisorStatePath(), {});
  const jobs = listJsonFiles(path.join(ensureAutomationFolders(), 'jobs'));
  const activeStates = new Set(['extracting_frame', 'generating_faceswap', 'judging', 'changing_outfit', 'enhancing_breast', 'submitting_kling', 'kling_processing']);
  const doneStates = new Set(['selected', 'skipped', 'failed', 'quarantined', 'cancelled', 'kling_completed', 'kling_test_ready']);
  const active = jobs.filter(job => activeStates.has(job.state)).length;
  const total = jobs.filter(job => job.sessionId || job.automationMode || job.state).length;
  const done = jobs.filter(job => doneStates.has(job.state)).length;
  const percent = total > 0 ? Math.max(0, Math.min(100, Math.round((done / total) * 100))) : 0;
  const pending = state.backgroundIntakePrompt || null;
  return {
    settings,
    pending,
    total,
    done,
    active,
    percent,
    queued: jobs.filter(job => ['queued', 'retry_scheduled', 'ready_for_kling'].includes(job.state)).length,
    awaitingDecision: jobs.filter(job => job.state === 'awaiting_kling_decision').length
  };
}

function createTrayBadgeImage(label, accent = '#d8c494') {
  const safeLabel = String(label || '').slice(0, 3);
  const fontSize = safeLabel.length >= 3 ? 9 : 11;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 32 32">
    <defs>
      <linearGradient id="g" x1="0" x2="1" y1="0" y2="1">
        <stop offset="0" stop-color="#171713"/>
        <stop offset="1" stop-color="#050505"/>
      </linearGradient>
    </defs>
    <circle cx="16" cy="16" r="15" fill="url(#g)" stroke="${accent}" stroke-width="2"/>
    <circle cx="16" cy="16" r="9" fill="#050505" stroke="rgba(255,255,255,.14)" stroke-width="1"/>
    <text x="16" y="20" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="${fontSize}" font-weight="900" fill="#f7f2e8">${safeLabel}</text>
  </svg>`;
  return nativeImage.createFromDataURL(`data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`);
}

function updateSupervisorTrayStatus(extra = {}) {
  if (!supervisorTray || supervisorTray.isDestroyed?.()) return;
  const summary = { ...getSupervisorProgressSummary(), ...extra };
  const pendingCount = Number(summary.pending?.counts?.total || 0);
  const statusLine = pendingCount > 0
    ? `${pendingCount} new reel(s) waiting for a decision`
    : summary.active > 0
      ? `${summary.percent}% complete (${summary.done}/${summary.total})`
      : summary.queued > 0
        ? `${summary.queued} job(s) queued`
        : 'Idle';
  supervisorTray.setToolTip([
    'HoleA.I Background Ops',
    statusLine,
    summary.settings.backgroundOpsEnabled ? 'Watchers: on' : 'Watchers: normal',
    summary.settings.supervisorEnabled ? 'Supervisor: on' : 'Supervisor: off'
  ].join('\n'));
  try {
    if (pendingCount > 0) {
      supervisorTray.setImage(createTrayBadgeImage('NEW', '#f59e0b'));
    } else if (summary.active > 0 || summary.queued > 0) {
      supervisorTray.setImage(createTrayBadgeImage(`${summary.percent}`, summary.percent >= 100 ? '#10b981' : '#8b5cf6'));
    } else if (supervisorTrayBaseIcon) {
      supervisorTray.setImage(supervisorTrayBaseIcon);
    }
  } catch (error) {
    appendSupervisorAudit({ event: 'tray_badge_error', error: error?.message || String(error) });
  }
}

function showBackgroundHud(extra = {}) {
  const settings = supervisorDefaults(readJsonFile(automationSettingsPath(), {}));
  if (settings.backgroundHudEnabled === false) return null;
  if (!backgroundHudWindow || backgroundHudWindow.isDestroyed()) {
    backgroundHudWindow = new BrowserWindow({
      width: 380,
      height: 246,
      resizable: false,
      frame: false,
      transparent: true,
      alwaysOnTop: true,
      skipTaskbar: true,
      show: false,
      backgroundColor: '#00000000',
      webPreferences: {
        nodeIntegration: true,
        contextIsolation: false
      }
    });
    backgroundHudWindow.on('closed', () => { backgroundHudWindow = null; });
  }
  const { workArea } = screen.getPrimaryDisplay();
  backgroundHudWindow.setBounds({
    x: Math.max(workArea.x, workArea.x + workArea.width - 396),
    y: Math.max(workArea.y, workArea.y + workArea.height - 268),
    width: 380,
    height: 246
  });
  backgroundHudWindow.loadURL(`data:text/html;charset=utf-8,${encodeURIComponent(renderBackgroundHudHtml(getBackgroundHudStatus(extra)))}`).catch(() => {});
  backgroundHudWindow.showInactive();
  updateSupervisorTrayStatus();
  return backgroundHudWindow;
}

function hideBackgroundHud() {
  if (backgroundHudWindow && !backgroundHudWindow.isDestroyed()) backgroundHudWindow.hide();
  updateSupervisorTrayStatus();
}

function sanitizeClockTime(value, fallback = '08:00') {
  const match = String(value || '').match(/^([01]?\d|2[0-3]):([0-5]\d)$/);
  if (!match) return fallback;
  return `${String(Number(match[1])).padStart(2, '0')}:${match[2]}`;
}

function nextScheduledRunAt(settings, timeOverride = '') {
  const clockTime = sanitizeClockTime(timeOverride || settings.backgroundScheduleTime || settings.dailyTime || '08:00');
  const [hours, minutes] = clockTime.split(':').map(Number);
  const runAt = new Date();
  runAt.setHours(Number(hours) || 8, Number(minutes) || 0, 0, 0);
  if (runAt.getTime() <= Date.now()) runAt.setDate(runAt.getDate() + 1);
  return runAt.getTime();
}

function setBackgroundPromptStatus(status, patch = {}) {
  const state = readJsonFile(supervisorStatePath(), {});
  if (!state.backgroundIntakePrompt) return scheduleBackgroundReels(status, patch);
  const nextPrompt = { ...state.backgroundIntakePrompt, ...patch, status, updatedAt: Date.now() };
  writeJsonFile(supervisorStatePath(), { ...state, backgroundIntakePrompt: nextPrompt });
  showBackgroundHud();
  updateSupervisorTrayStatus();
  return nextPrompt;
}

function runBackgroundPendingNow(source = 'background_hud') {
  const state = readJsonFile(supervisorStatePath(), {});
  const prompt = state.backgroundIntakePrompt || null;
  writeJsonFile(supervisorStatePath(), {
    ...state,
    backgroundIntakePrompt: null,
    lastBackgroundRunAt: Date.now(),
    lastBackgroundRunSource: source
  });
  const sent = sendSupervisorCommand('run_session', { scheduled: source !== 'background_hud', source });
  showBackgroundHud({
    title: sent ? 'Content Flow started' : 'Run request queued',
    detail: prompt ? `${prompt.counts?.total || 0} reel(s) handed to Supervisor.` : 'Supervisor will pick up the folder shortly.'
  });
  return sent;
}

function handleBackgroundHudAction(action, payload = {}) {
  const settings = supervisorDefaults(readJsonFile(automationSettingsPath(), {}));
  if (action === 'hide') {
    hideBackgroundHud();
    return;
  }
  if (action === 'run-now') {
    runBackgroundPendingNow('background_hud');
    return;
  }
  if (action === 'schedule') {
    const scheduleTime = sanitizeClockTime(payload.time || settings.backgroundScheduleTime || settings.dailyTime || '08:00');
    writeJsonFile(automationSettingsPath(), { ...settings, backgroundScheduleTime: scheduleTime });
    const runAt = nextScheduledRunAt(settings, scheduleTime);
    const prompt = setBackgroundPromptStatus('scheduled', { runAt, scheduleTime });
    if (prompt) showNativeSupervisorNotification('HoleA.I scheduled', `${prompt.counts?.total || 0} reel(s) will run at ${new Date(runAt).toLocaleTimeString()}.`);
    return;
  }
  if (action === 'wait-work') {
    const prompt = setBackgroundPromptStatus('wait_work_window');
    if (prompt) showNativeSupervisorNotification('Hole.AI waiting for work time', `${prompt.counts?.total || 0} reel(s) will run at the next work window: ${getNextSupervisorWorkWindow(settings) || 'not set'}.`);
  }
}

function maybePromptBackgroundIntake(settings, stableInboxFiles = []) {
  if (!stableInboxFiles.length || !settings.backgroundOpsEnabled || settings.backgroundAskBeforeRun === false) return false;
  const schedulableFiles = filterInboxEntriesForActiveKpis(settings, stableInboxFiles);
  if (!schedulableFiles.length) return false;
  const counts = summarizeInboxEntries(schedulableFiles);
  const signature = backgroundIntakeSignature(schedulableFiles);
  const state = readJsonFile(supervisorStatePath(), {});
  const current = state.backgroundIntakePrompt || null;
  if (current?.signature === signature && ['waiting', 'scheduled', 'wait_work_window'].includes(current.status)) return true;
  const prompt = createBackgroundPromptFromEntries(settings, schedulableFiles, 'waiting');
  writeJsonFile(supervisorStatePath(), { ...state, backgroundIntakePrompt: prompt });
  appendSupervisorAudit({ event: 'background_intake_detected', counts, signature });
  showNativeSupervisorNotification('HoleA.I found new reels', `${counts.total} new reel(s): ${counts.faceSwap} FaceSwap, ${counts.outfitOnly} Outfit, ${counts.straightKling} AIO. Choose Run now, Schedule, or Work time.`);
  sendTelegramSupervisorMessage(
    `HoleA.I found ${counts.total} new reel(s).\nFaceSwap: ${counts.faceSwap}\nOutfit Only: ${counts.outfitOnly}\nStraight to AIO: ${counts.straightKling}\n\nOpen the HUD/tray to run now, schedule, or wait for work time.`
  ).catch(() => {});
  showBackgroundHud();
  return true;
}

function processBackgroundPrompt(settings) {
  const state = readJsonFile(supervisorStatePath(), {});
  const prompt = state.backgroundIntakePrompt || null;
  if (!prompt) return false;
  if (prompt.status === 'scheduled' && Date.now() >= Number(prompt.runAt || 0)) {
    runBackgroundPendingNow('background_scheduled');
    return true;
  }
  if (prompt.status === 'wait_work_window' && isWithinSupervisorWorkWindow(settings)) {
    runBackgroundPendingNow('background_work_window');
    return true;
  }
  return ['waiting', 'scheduled', 'wait_work_window'].includes(prompt.status);
}

function supportedInboxReels(incomingFolder) {
  if (!incomingFolder || !fs.existsSync(incomingFolder)) return [];
  const supported = new Set(['.mp4', '.mov', '.m4v', '.webm']);
  return fs.readdirSync(incomingFolder, { withFileTypes: true })
    .filter(entry => entry.isFile() && supported.has(path.extname(entry.name).toLowerCase()))
    .map(entry => path.join(incomingFolder, entry.name))
    .sort((a, b) => path.basename(a).localeCompare(path.basename(b), undefined, { numeric: true, sensitivity: 'base' }));
}

function countPipelineBundles(folder) {
  if (!folder || !fs.existsSync(folder)) return 0;
  const supported = new Set(['.mp4', '.mov', '.m4v', '.webm']);
  let count = 0;
  for (const entry of fs.readdirSync(folder, { withFileTypes: true })) {
    const fullPath = path.join(folder, entry.name);
    if (entry.isDirectory()) {
      const hasManifest = fs.existsSync(path.join(fullPath, 'manifest.json'));
      const hasToEdit = fs.readdirSync(fullPath, { withFileTypes: true }).some(child => child.isFile() && /_toedit\.(mp4|mov|m4v|webm)$/i.test(child.name));
      if (hasManifest || hasToEdit) count += 1;
    } else if (entry.isFile() && supported.has(path.extname(entry.name).toLowerCase())) {
      count += 1;
    }
  }
  return count;
}

function countAutomationPipeline(settings = {}) {
  const faceSwap = supportedInboxReels(String(settings.incomingFolder || '').trim()).length;
  const outfitOnly = supportedInboxReels(String(settings.outfitOnlyFolder || '').trim()).length;
  const straightKling = supportedInboxReels(String(settings.straightKlingFolder || '').trim()).length;
  const reviewFolder = String(settings.reviewFolder || '').trim() || automationReelFinisherReviewPath();
  const approvedFolder = String(settings.reelFinisherInboxFolder || settings.reelFinisherWatchFolder || '').trim() || automationReelFinisherInboxPath();
  return {
    source: { faceSwap, outfitOnly, straightKling, total: faceSwap + outfitOnly + straightKling },
    review: { folder: reviewFolder, total: countPipelineBundles(reviewFolder) },
    approved: { folder: approvedFolder, total: countPipelineBundles(approvedFolder) }
  };
}

function collectAutomationInboxFiles(settings = {}) {
  const lanes = [
    { mode: 'face_swap', folder: settings.incomingFolder },
    { mode: 'outfit_only', folder: settings.outfitOnlyFolder },
    { mode: 'straight_kling', folder: settings.straightKlingFolder }
  ];
  return lanes.flatMap(lane => supportedInboxReels(lane.folder).map(filePath => ({ ...lane, filePath })));
}

function ensureInboxArchiveFolders(incomingFolder) {
  const root = path.join(incomingFolder, '_HoleAI');
  const folders = {};
  for (const name of ['Processing', 'Completed', 'Quarantined', 'Cancelled']) {
    folders[name.toLowerCase()] = path.join(root, name);
    fs.mkdirSync(folders[name.toLowerCase()], { recursive: true });
  }
  return folders;
}

function moveFileUnique(sourcePath, targetFolder) {
  fs.mkdirSync(targetFolder, { recursive: true });
  const parsed = path.parse(sourcePath);
  let target = path.join(targetFolder, parsed.base);
  let index = 1;
  while (fs.existsSync(target)) target = path.join(targetFolder, `${parsed.name}-${index++}${parsed.ext}`);
  try {
    fs.renameSync(sourcePath, target);
  } catch (_error) {
    fs.copyFileSync(sourcePath, target);
    fs.unlinkSync(sourcePath);
  }
  return target;
}

function restoreProcessingFileToIntake(job, reason = 'job_failed_before_submit') {
  const currentPath = String(job.originalSourcePath || '');
  const intakePath = String(job.intakeSourcePath || '');
  if (!currentPath || !intakePath || currentPath === intakePath) return job;
  if (!/[\\/]_HoleAI[\\/]Processing[\\/]/i.test(currentPath)) return job;
  if (!fs.existsSync(currentPath)) return job;
  const intakeFolder = path.dirname(intakePath);
  let restoredPath = intakePath;
  fs.mkdirSync(intakeFolder, { recursive: true });
  if (fs.existsSync(restoredPath)) restoredPath = uniqueSavePath(intakeFolder, path.basename(intakePath));
  try {
    fs.renameSync(currentPath, restoredPath);
  } catch (_error) {
    fs.copyFileSync(currentPath, restoredPath);
    fs.unlinkSync(currentPath);
  }
  appendSupervisorAudit({
    event: 'automation_processing_restored',
    jobId: job.id || '',
    reason,
    from: currentPath,
    to: restoredPath
  });
  return {
    ...job,
    originalSourcePath: restoredPath,
    restoredInboxPath: restoredPath,
    restoredInboxAt: Date.now(),
    restoreReason: reason
  };
}

async function telegramApi(method, body = {}) {
  const token = readEncryptedSecret(telegramSecretPath());
  if (!token) throw new Error('Telegram bot token is not configured.');
  const response = await fetch(`https://api.telegram.org/bot${token}/${method}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  });
  const result = await response.json();
  if (!response.ok || !result.ok) throw new Error(result.description || `Telegram ${method} failed.`);
  return result.result;
}

async function sendTelegramSupervisorMessage(text, replyMarkup = null) {
  const settings = supervisorDefaults(readJsonFile(automationSettingsPath(), {}));
  if (!settings.telegramEnabled || !settings.telegramChatId) return false;
  await telegramApi('sendMessage', {
    chat_id: settings.telegramChatId,
    text: String(text || '').slice(0, 3900),
    ...(replyMarkup ? { reply_markup: replyMarkup } : {})
  });
  return true;
}

async function notifyAmbiguousKlingJob(job) {
  if (job.telegramDecisionNotifiedAt) return;
  const settings = supervisorDefaults(readJsonFile(automationSettingsPath(), {}));
  if (/^https?:\/\//i.test(String(job.winner?.url || '')) && settings.telegramEnabled && settings.telegramChatId) {
    await telegramApi('sendPhoto', {
      chat_id: settings.telegramChatId,
      photo: job.winner.url,
      caption: `Approved image for ${job.sourceName}`
    }).catch(() => {});
  }
  const sent = await sendTelegramSupervisorMessage(
    `HoleA.I needs a decision.\n\nReel: ${job.sourceName}\nKling may have accepted Generate, but submission could not be confirmed.\n\n${job.error || job.klingLastError || ''}`,
    { inline_keyboard: [[
      { text: 'Already submitted', callback_data: `ks:${job.id.slice(-24)}` },
      { text: 'Retry submission', callback_data: `kr:${job.id.slice(-24)}` },
      { text: 'Cancel reel', callback_data: `kc:${job.id.slice(-24)}` }
    ]] }
  );
  if (sent) updateKlingJobWorker(job.id, { telegramDecisionNotifiedAt: Date.now() });
}

async function pollTelegramDecisions() {
  const settings = supervisorDefaults(readJsonFile(automationSettingsPath(), {}));
  if (!settings.telegramEnabled || !readEncryptedSecret(telegramSecretPath())) return;
  const updates = await telegramApi('getUpdates', { offset: telegramUpdateOffset, timeout: 0, allowed_updates: ['message', 'callback_query'] });
  for (const update of updates) {
    telegramUpdateOffset = Math.max(telegramUpdateOffset, Number(update.update_id || 0) + 1);
    if (update.message?.chat?.id && !settings.telegramChatId) {
      settings.telegramChatId = String(update.message.chat.id);
      writeJsonFile(automationSettingsPath(), settings);
      await telegramApi('sendMessage', { chat_id: settings.telegramChatId, text: 'HoleA.I VA Supervisor connected.' });
    }
    const callback = update.callback_query;
    if (!callback?.data) continue;
    const [action, jobSuffix] = String(callback.data).split(':');
    const job = listJsonFiles(path.join(ensureAutomationFolders(), 'jobs')).find(candidate => String(candidate.id).endsWith(jobSuffix));
    if (!job) continue;
    if (action === 'ks') {
      writeJsonFile(automationJobPath(job.id), { ...job, state: 'kling_processing', error: null, telegramDecision: action, updatedAt: Date.now() });
      sendSupervisorCommand('check_kling_job', { jobId: job.id });
    } else if (action === 'kr') {
      writeJsonFile(automationJobPath(job.id), { ...job, state: 'ready_for_kling', error: null, klingSubmissionKey: null, telegramDecision: action, updatedAt: Date.now() });
      sendSupervisorCommand('run_kling_job', { jobId: job.id });
    } else if (action === 'kc') {
      const next = { ...job, state: 'cancelled', error: 'Cancelled through Telegram.', telegramDecision: action, updatedAt: Date.now() };
      writeJsonFile(automationJobPath(job.id), next);
      archiveJobOriginal(next, 'cancelled');
    }
    await telegramApi('answerCallbackQuery', { callback_query_id: callback.id, text: 'HoleA.I updated the job.' }).catch(() => {});
  }
}

function archiveJobOriginal(job, category) {
  const settings = supervisorDefaults(readJsonFile(automationSettingsPath(), {}));
  const inboxFolder = String(job.inboxFolder || settings.incomingFolder || '');
  if (!settings.archiveInboxFiles || !inboxFolder) return job;
  const sourcePath = String(job.originalSourcePath || '');
  if (!sourcePath || !fs.existsSync(sourcePath)) return job;
  const folders = ensureInboxArchiveFolders(inboxFolder);
  const targetFolder = folders[category];
  if (!targetFolder) return job;
  const moved = moveFileUnique(sourcePath, targetFolder);
  const next = { ...job, originalSourcePath: moved, archiveCategory: category, archivedAt: Date.now(), updatedAt: Date.now() };
  writeJsonFile(automationJobPath(job.id), next);
  return next;
}

async function runSupervisorTick() {
  if (supervisorBusy) return;
  supervisorBusy = true;
  try {
    const settings = supervisorDefaults(readJsonFile(automationSettingsPath(), {}));
    const state = readJsonFile(supervisorStatePath(), {});
    const inboxSizes = { ...(state.inboxSizes || {}) };
    const inboxEntries = collectAutomationInboxFiles(settings);
    const inboxKeys = inboxEntries.map(entry => `${entry.mode}:${entry.filePath}`);
    const stableInboxFiles = inboxEntries.filter(entry => {
      const size = fs.statSync(entry.filePath).size;
      const key = `${entry.mode}:${entry.filePath}`;
      const stable = inboxSizes[key] === size;
      inboxSizes[key] = size;
      return stable;
    });
    for (const recordedPath of Object.keys(inboxSizes)) if (!inboxKeys.includes(recordedPath)) delete inboxSizes[recordedPath];
    writeJsonFile(supervisorStatePath(), { ...state, inboxSizes, lastTickAt: Date.now(), lastError: '' });
    if (!settings.supervisorEnabled) return;
    const jobs = recoverStaleKlingSubmissionJobs();
    const rendererWorkerAlive = !!state.rendererAutomationRunning && Date.now() - Number(state.rendererAutomationHeartbeatAt || 0) < 15000;
    for (const job of jobs) {
      if (!rendererWorkerAlive && ['extracting_frame', 'generating_faceswap', 'judging', 'changing_outfit', 'enhancing_breast'].includes(job.state)) {
        writeJsonFile(automationJobPath(job.id), {
          ...job,
          state: 'retry_scheduled',
          failureCategory: 'interrupted_worker',
          nextRetryAt: Date.now(),
          error: 'Recovered an interrupted background worker.',
          updatedAt: Date.now()
        });
        continue;
      }
      if (['selected', 'kling_completed'].includes(job.state)) archiveJobOriginal(job, 'completed');
      if (job.state === 'skipped') {
        const quarantined = { ...job, state: 'quarantined', failureCategory: 'face_swap_quality_failure', updatedAt: Date.now() };
        writeJsonFile(automationJobPath(job.id), quarantined);
        archiveJobOriginal(quarantined, 'quarantined');
      }
      if (job.state === 'quarantined') archiveJobOriginal(job, 'quarantined');
      if (job.state === 'cancelled') archiveJobOriginal(job, 'cancelled');
      if (job.state === 'awaiting_kling_decision') await notifyAmbiguousKlingJob(job).catch(error => appendSupervisorAudit({ event: 'telegram_error', error: error.message }));
      if (job.state !== 'failed') continue;
      let category = classifySupervisorFailure(job.error || job.klingLastError);
      let agentDecision = job.agentDecision || null;
      if (category === 'unknown_failure' && !agentDecision) {
        if (Date.now() - Number(job.agentDecisionFailedAt || 0) < SUPERVISOR_UNKNOWN_FAILURE_BACKOFF_MS) continue;
        try {
          agentDecision = await classifyUnknownSupervisorFailure(job, settings);
          category = agentDecision.category;
          writeJsonFile(automationJobPath(job.id), { ...job, failureCategory: category, agentDecision: { ...agentDecision, decidedAt: Date.now() }, updatedAt: Date.now() });
          appendSupervisorAudit({ event: 'agent_decision', jobId: job.id, decision: agentDecision });
        } catch (error) {
          const message = error?.message || String(error);
          const fallbackCategory = classifySupervisorFailure(message);
          writeJsonFile(automationJobPath(job.id), {
            ...job,
            failureCategory: fallbackCategory === 'unknown_failure' ? category : fallbackCategory,
            agentDecisionFailedAt: Date.now(),
            agentDecisionFailure: message,
            updatedAt: Date.now()
          });
          appendSupervisorAudit({ event: 'agent_decision_failed', jobId: job.id, error: message });
          if (fallbackCategory === 'configuration_blocker') category = fallbackCategory;
        }
      }
      if (category === 'ambiguous_kling_submission') {
        writeJsonFile(automationJobPath(job.id), { ...job, state: 'awaiting_kling_decision', failureCategory: category, agentDecision, updatedAt: Date.now() });
        continue;
      }
      if (category === 'configuration_blocker') {
        if (!job.telegramBlockerNotifiedAt) {
          await sendTelegramSupervisorMessage(`HoleA.I is blocked by configuration.\n\nReel: ${job.sourceName}\n${job.error || job.klingLastError || ''}`).catch(() => {});
          writeJsonFile(automationJobPath(job.id), { ...job, failureCategory: category, telegramBlockerNotifiedAt: Date.now(), updatedAt: Date.now() });
        }
        continue;
      }
      if (['quality_failure', 'safety_rejection', 'unknown_failure'].includes(category) && Number(job.supervisorRetryCount || 0) >= 2) {
        const quarantined = { ...job, state: 'quarantined', failureCategory: category, agentDecision, updatedAt: Date.now() };
        writeJsonFile(automationJobPath(job.id), quarantined);
        archiveJobOriginal(quarantined, 'quarantined');
        continue;
      }
      if (category !== 'transient_provider_failure') continue;
      const recoveryStartedAt = Number(job.recoveryStartedAt || Date.now());
      const retryCount = Number(job.supervisorRetryCount || 0);
      if (Date.now() - recoveryStartedAt > (Number(settings.recoveryWindowHours || 24) * 60 * 60 * 1000)) {
        const quarantined = { ...job, state: 'quarantined', failureCategory: category, error: `Recovery window expired. ${job.error || ''}`, updatedAt: Date.now() };
        writeJsonFile(automationJobPath(job.id), quarantined);
        archiveJobOriginal(quarantined, 'quarantined');
        continue;
      }
      const delay = SUPERVISOR_RETRY_DELAYS_MS[Math.min(retryCount, SUPERVISOR_RETRY_DELAYS_MS.length - 1)];
      writeJsonFile(automationJobPath(job.id), {
        ...job,
        state: 'retry_scheduled',
        failureCategory: category,
        recoveryStartedAt,
        supervisorRetryCount: retryCount,
        nextRetryAt: Date.now() + delay,
        updatedAt: Date.now()
      });
    }
    const transientFailures = jobs.filter(job => classifySupervisorFailure(job.error || job.klingLastError) === 'transient_provider_failure' && Date.now() - Number(job.updatedAt || 0) < SUPERVISOR_TRANSIENT_FAILURE_LOOKBACK_MS);
    const cooldownMs = Math.max(1, Math.min(180, Number(settings.providerCooldownMinutes) || 5)) * 60000;
    const existingPauseUntil = Number(state.providerPausedUntil || 0);
    const providerPausedUntil = transientFailures.length >= SUPERVISOR_TRANSIENT_PAUSE_THRESHOLD
      ? (existingPauseUntil > Date.now() ? Math.min(existingPauseUntil, Date.now() + cooldownMs) : Date.now() + cooldownMs)
      : 0;
    if (providerPausedUntil !== Number(state.providerPausedUntil || 0)) {
      writeJsonFile(supervisorStatePath(), { ...readJsonFile(supervisorStatePath(), {}), providerPausedUntil, providerPauseReason: `${transientFailures.length} recent transient provider failures` });
      if (!state.providerPauseNotifiedAt || Date.now() - Number(state.providerPauseNotifiedAt) > 60 * 60000) {
        await sendTelegramSupervisorMessage(`HoleA.I paused new provider work for ${Math.round(cooldownMs / 60000)} minutes after ${transientFailures.length} recent transient failures.`).catch(() => {});
        writeJsonFile(supervisorStatePath(), { ...readJsonFile(supervisorStatePath(), {}), providerPauseNotifiedAt: Date.now() });
      }
    }
    const backgroundPromptActive = processBackgroundPrompt(settings);
    const backgroundPromptCreated = maybePromptBackgroundIntake(settings, stableInboxFiles);
    if (Date.now() - supervisorLastCommandAt < 10000) return;
    const refreshedJobs = listJsonFiles(path.join(ensureAutomationFolders(), 'jobs'));
    const active = refreshedJobs.some(job => ['extracting_frame', 'generating_faceswap', 'judging', 'changing_outfit', 'enhancing_breast', 'submitting_kling'].includes(job.state));
    if (!active && isWithinSupervisorWorkWindow(settings) && Date.now() >= providerPausedUntil) {
      const retry = refreshedJobs.find(job => job.state === 'retry_scheduled' && Number(job.nextRetryAt || 0) <= Date.now());
      if (retry) {
        const retryCount = Number(retry.supervisorRetryCount || 0);
        const route = [settings.faceSwapModel, ...(settings.faceSwapFallbackModels || [])].filter(Boolean);
        const faceSwapModelOverride = route[Math.min(retryCount, route.length - 1)] || settings.faceSwapModel;
        if (sendSupervisorCommand('retry_job', { jobId: retry.id, faceSwapModelOverride })) {
          writeJsonFile(automationJobPath(retry.id), { ...retry, supervisorRetryCount: retryCount + 1, supervisorRouteModel: faceSwapModelOverride, updatedAt: Date.now() });
        }
      } else if (Date.now() >= providerPausedUntil && stableInboxFiles.length && !backgroundPromptActive && !backgroundPromptCreated) {
        sendSupervisorCommand('run_session', { scheduled: true, source: 'supervisor' });
      }
    }
    const klingProcessing = refreshedJobs.find(job => ['kling_submitted', 'kling_processing'].includes(job.state) && Date.now() - Number(job.checkedAt || job.klingSubmittedAt || 0) >= 5 * 60000);
    if (klingProcessing) sendSupervisorCommand('check_kling_job', { jobId: klingProcessing.id });
    const today = new Date().toISOString().slice(0, 10);
    const currentMinutes = minutesNow();
    const lastWindowEnd = Math.max(...(settings.workWindows || []).map(window => parseClock(window.end)), 0);
    const currentState = readJsonFile(supervisorStatePath(), {});
    if (settings.telegramEnabled && currentMinutes >= lastWindowEnd && currentState.lastDailyReportDate !== today) {
      const allJobs = listJsonFiles(path.join(ensureAutomationFolders(), 'jobs'));
      await sendTelegramSupervisorMessage(
        `HoleA.I daily report\n\nCompleted: ${allJobs.filter(job => job.state === 'kling_completed').length}\nProcessing: ${allJobs.filter(job => ['kling_submitted', 'kling_processing'].includes(job.state)).length}\nRetry scheduled: ${allJobs.filter(job => job.state === 'retry_scheduled').length}\nQuarantined: ${allJobs.filter(job => job.state === 'quarantined').length}\nNeeds decision: ${allJobs.filter(job => job.state === 'awaiting_kling_decision').length}`
      ).then(() => writeJsonFile(supervisorStatePath(), { ...readJsonFile(supervisorStatePath(), {}), lastDailyReportDate: today })).catch(() => {});
    }
    await pollTelegramDecisions().catch(error => appendSupervisorAudit({ event: 'telegram_poll_error', error: error.message }));
  } catch (error) {
    const state = readJsonFile(supervisorStatePath(), {});
    writeJsonFile(supervisorStatePath(), { ...state, lastTickAt: Date.now(), lastError: error?.message || String(error) });
    appendSupervisorAudit({ event: 'tick_error', error: error?.message || String(error) });
  } finally {
    updateSupervisorTrayStatus();
    supervisorBusy = false;
  }
}

function startSupervisor() {
  if (supervisorTimer) clearInterval(supervisorTimer);
  supervisorTimer = setInterval(() => void runSupervisorTick(), SUPERVISOR_TICK_MS);
  setTimeout(() => void runSupervisorTick(), 3000);
}

function updateKlingJobWorker(jobId, patch = {}) {
  const current = readJsonFile(automationJobPath(jobId), null);
  if (!current) return null;
  const next = {
    ...current,
    ...patch,
    klingWorkerHeartbeatAt: Date.now(),
    updatedAt: Date.now()
  };
  writeJsonFile(automationJobPath(jobId), next);
  return next;
}

function recoverStaleKlingSubmissionJobs() {
  const jobsDir = path.join(ensureAutomationFolders(), 'jobs');
  const now = Date.now();
  return listJsonFiles(jobsDir).map(job => {
    if (job.state !== 'submitting_kling') return job;
    const heartbeatAt = Number(job.klingWorkerHeartbeatAt || job.klingWorkerStartedAt || job.updatedAt || 0);
    const activeInThisProcess = klingSubmissionLocks.has(String(job.id)) || aioFmSubmissionLocks.has(String(job.id));
    const stale = !activeInThisProcess;
    if (!stale) return job;
    const next = {
      ...job,
      state: job.winner?.url ? 'ready_for_kling' : 'failed',
      klingWorkerActive: false,
      klingStep: 'recovered_stale_submission',
      error: 'Recovered a stale Kling submission worker. The approved image was preserved and the job is ready to retry.',
      klingLastError: 'Stale Kling submission worker recovered.',
      updatedAt: now
    };
    writeJsonFile(automationJobPath(job.id), next);
    return next;
  });
}

function markKlingProfileAuthenticated(profileDir) {
  if (!profileDir) return;
  fs.mkdirSync(profileDir, { recursive: true });
  fs.writeFileSync(path.join(profileDir, KLING_AUTH_MARKER), String(Date.now()), 'utf8');
}

function newestVerifiedKlingProfile() {
  const automationRoot = path.join(app.getPath('userData'), 'automation');
  const candidates = [
    path.join(automationRoot, 'kling-stagehand-edge-profile'),
    path.join(automationRoot, 'kling-stagehand-profile')
  ];
  // Isolated job profiles may still be open and contain locked Cookies/History
  // databases. They are execution sandboxes, never authentication templates.
  return candidates
    .filter(profileDir => fs.existsSync(path.join(profileDir, KLING_AUTH_MARKER)) && fs.existsSync(path.join(profileDir, 'Local State')))
    .map(profileDir => ({ profileDir, mtimeMs: fs.statSync(path.join(profileDir, KLING_AUTH_MARKER)).mtimeMs }))
    .sort((left, right) => right.mtimeMs - left.mtimeMs)[0]?.profileDir || '';
}

function aioStudioProfileDir() {
  return path.join(app.getPath('userData'), 'automation', 'aio-studio-stagehand-profile');
}

function markAioStudioProfileAuthenticated(profileDir = aioStudioProfileDir()) {
  if (!profileDir) return;
  fs.mkdirSync(profileDir, { recursive: true });
  fs.writeFileSync(path.join(profileDir, AIO_STUDIO_AUTH_MARKER), String(Date.now()), 'utf8');
}

function aioStudioProfileIsMarked(profileDir = aioStudioProfileDir()) {
  return Boolean(profileDir && fs.existsSync(path.join(profileDir, AIO_STUDIO_AUTH_MARKER)));
}

function copyKlingProfileTemplate(sourceDir, targetDir) {
  const skippedNames = new Set([
    'SingletonCookie',
    'SingletonLock',
    'SingletonSocket',
    'chrome.pid',
    'chrome-out.log',
    'chrome-err.log',
    'LOCK',
    'LOCKFILE'
  ]);
  const copyEntry = (source, target) => {
    const name = path.basename(source);
    if (skippedNames.has(name) || /(?:^|[-_.])(journal|shm|wal)$/i.test(name)) return;
    const stats = fs.statSync(source);
    if (stats.isDirectory()) {
      fs.mkdirSync(target, { recursive: true });
      for (const entry of fs.readdirSync(source)) copyEntry(path.join(source, entry), path.join(target, entry));
      return;
    }
    for (let attempt = 1; attempt <= 4; attempt += 1) {
      try {
        fs.copyFileSync(source, target);
        return;
      } catch (error) {
        const locked = ['EBUSY', 'EPERM', 'EACCES'].includes(error?.code);
        if (!locked) throw error;
        if (attempt === 4) {
          appendSupervisorAudit({
            event: 'kling_profile_copy_skipped_locked_file',
            source,
            target,
            code: error?.code || '',
            error: error?.message || String(error)
          });
          return;
        }
        const waitUntil = Date.now() + 150 * attempt;
        while (Date.now() < waitUntil) {}
      }
    }
  };
  fs.mkdirSync(targetDir, { recursive: true });
  copyEntry(sourceDir, targetDir);
}

function cleanupKlingBrowserProfileLocks(profileDir) {
  if (!profileDir || !fs.existsSync(profileDir)) return;
  const lockNames = new Set([
    'SingletonCookie',
    'SingletonLock',
    'SingletonSocket',
    'chrome.pid',
    'chrome-out.log',
    'chrome-err.log',
    'DevToolsActivePort',
    'LOCK',
    'LOCKFILE'
  ]);
  for (const name of lockNames) {
    try { fs.rmSync(path.join(profileDir, name), { force: true }); } catch (_error) {}
  }
}

function pruneOldKlingRuntimeProfiles(runtimeRoot) {
  try {
    if (!runtimeRoot || !fs.existsSync(runtimeRoot)) return;
    const cutoff = Date.now() - 3 * 24 * 60 * 60 * 1000;
    for (const entry of fs.readdirSync(runtimeRoot, { withFileTypes: true })) {
      if (!entry.isDirectory()) continue;
      const dir = path.join(runtimeRoot, entry.name);
      let mtimeMs = 0;
      try { mtimeMs = fs.statSync(dir).mtimeMs; } catch (_error) {}
      if (mtimeMs && mtimeMs < cutoff) fs.rmSync(dir, { recursive: true, force: true });
    }
  } catch (_error) {}
}

function prepareKlingWorkerRuntimeProfile() {
  const automationRoot = path.join(app.getPath('userData'), 'automation');
  const runtimeRoot = path.join(automationRoot, 'kling-stagehand-runtime-profiles');
  pruneOldKlingRuntimeProfiles(runtimeRoot);
  fs.mkdirSync(runtimeRoot, { recursive: true });
  const profileDir = path.join(runtimeRoot, `worker-${Date.now()}-${crypto.randomBytes(3).toString('hex')}`);
  const loginProfileDir = newestVerifiedKlingProfile() || path.join(automationRoot, 'kling-stagehand-edge-profile');
  if (fs.existsSync(path.join(loginProfileDir, 'Local State'))) {
    copyKlingProfileTemplate(loginProfileDir, profileDir);
    if (fs.existsSync(path.join(loginProfileDir, KLING_AUTH_MARKER))) markKlingProfileAuthenticated(profileDir);
  }
  fs.mkdirSync(profileDir, { recursive: true });
  cleanupKlingBrowserProfileLocks(profileDir);
  return profileDir;
}

function prepareAioStudioRuntimeProfile() {
  const automationRoot = path.join(app.getPath('userData'), 'automation');
  const runtimeRoot = path.join(automationRoot, 'aio-studio-runtime-profiles');
  pruneOldKlingRuntimeProfiles(runtimeRoot);
  fs.mkdirSync(runtimeRoot, { recursive: true });
  const profileDir = path.join(runtimeRoot, `worker-${Date.now()}-${crypto.randomBytes(3).toString('hex')}`);
  const loginProfileDir = aioStudioProfileDir();
  if (fs.existsSync(path.join(loginProfileDir, 'Local State'))) {
    copyKlingProfileTemplate(loginProfileDir, profileDir);
    if (aioStudioProfileIsMarked(loginProfileDir)) markAioStudioProfileAuthenticated(profileDir);
  }
  fs.mkdirSync(profileDir, { recursive: true });
  cleanupKlingBrowserProfileLocks(profileDir);
  return profileDir;
}

async function getStagehandPageUrl(page) {
  try {
    if (!page || page.isClosed?.()) return '';
    return String(page.url?.() || '').trim();
  } catch (_error) {
    return '';
  }
}

async function cleanupKlingBlankTabs(stagehand, { keepPage = null, reason = 'kling_cleanup', allowClosingLast = false } = {}) {
  const context = stagehand?.context;
  if (!context?.pages) return { closed: 0, skipped: 0 };
  const pages = context.pages().filter(page => !page.isClosed?.());
  if (pages.length <= 1) return { closed: 0, skipped: pages.length };
  let closed = 0;
  let skipped = 0;
  for (const page of pages) {
    if (keepPage && page === keepPage) {
      skipped += 1;
      continue;
    }
    const url = (await getStagehandPageUrl(page)).toLowerCase();
    const isBlank = !url || url === 'about:blank' || url === 'edge://newtab/' || url === 'edge://newtab' || url === 'chrome://newtab/' || url === 'chrome://newtab';
    if (!isBlank) {
      skipped += 1;
      continue;
    }
    const stillOpen = context.pages().filter(candidate => !candidate.isClosed?.()).length;
    if (stillOpen <= 1 && !allowClosingLast) {
      skipped += 1;
      continue;
    }
    await page.close().then(() => { closed += 1; }).catch(() => { skipped += 1; });
  }
  if (closed > 0) appendSupervisorAudit({ event: 'kling_blank_tabs_cleaned', closed, skipped, reason });
  return { closed, skipped };
}

async function getKlingStagehand({ klingUrl = 'https://kling.ai/app/', visible = true, workerProfile = false } = {}) {
  const profileKey = workerProfile ? 'worker' : 'login';
  const getUsablePage = async stagehand => {
    const context = stagehand?.context;
    if (!context) throw new Error('Stagehand initialized without a browser context.');
    const pages = context.pages();
    const page = pages.find(candidate => String(candidate.url?.() || '').startsWith('http')) || pages[0] || await context.newPage(klingUrl);
    await cleanupKlingBlankTabs(stagehand, { keepPage: page, reason: 'get_usable_kling_page' }).catch(() => {});
    return page;
  };
  if (klingStagehandByProfile[profileKey]) {
    try {
      await getUsablePage(klingStagehandByProfile[profileKey]);
      return klingStagehandByProfile[profileKey];
    } catch (_error) {
      await klingStagehandByProfile[profileKey].close({ force: true }).catch(() => {});
      klingStagehandByProfile[profileKey] = null;
    }
  }
  if (klingStagehandInitPromiseByProfile[profileKey]) return klingStagehandInitPromiseByProfile[profileKey];
  const apiKey = readOpenAiKey();
  if (!apiKey) throw new Error('Add your OpenAI API key before starting Kling Stagehand.');
  klingStagehandInitPromiseByProfile[profileKey] = (async () => {
    const { Stagehand } = await import('@browserbasehq/stagehand');
    const profileDir = workerProfile
      ? prepareKlingWorkerRuntimeProfile()
      : path.join(app.getPath('userData'), 'automation', 'kling-stagehand-edge-profile');
    const downloadsPath = path.join(app.getPath('userData'), 'automation', 'kling-downloads');
    const edgePath = 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';
    fs.mkdirSync(profileDir, { recursive: true });
    fs.mkdirSync(downloadsPath, { recursive: true });
    cleanupKlingBrowserProfileLocks(profileDir);
    let lastError = null;
    for (let attempt = 1; attempt <= 3; attempt += 1) {
      let candidate = null;
      try {
        candidate = new Stagehand({
          env: 'LOCAL',
          keepAlive: true,
          model: { modelName: 'openai/gpt-5.4-mini', apiKey },
          selfHeal: true,
          cacheDir: path.join(app.getPath('userData'), 'automation', 'stagehand-cache'),
          localBrowserLaunchOptions: {
            headless: !visible,
            executablePath: fs.existsSync(edgePath) ? edgePath : undefined,
            userDataDir: profileDir,
            preserveUserDataDir: true,
            downloadsPath,
            viewport: { width: 1440, height: 1000 }
          }
        });
        await candidate.init();
        const page = await getUsablePage(candidate);
        if (!String(page.url() || '').startsWith('http')) {
          await page.goto(klingUrl, { waitUntil: 'domcontentloaded', timeoutMs: 60000 });
        }
        await cleanupKlingBlankTabs(candidate, { keepPage: page, reason: 'stagehand_init' }).catch(() => {});
        klingStagehandByProfile[profileKey] = candidate;
        return candidate;
      } catch (error) {
        lastError = error;
        await candidate?.close({ force: true }).catch(() => {});
        klingStagehandByProfile[profileKey] = null;
        if (attempt < 3) await wait(1500 * attempt);
      }
    }
    throw new Error(`Could not start the visible Stagehand browser after 3 attempts: ${lastError?.message || lastError}`);
  })();
  try {
    return await klingStagehandInitPromiseByProfile[profileKey];
  } finally {
    klingStagehandInitPromiseByProfile[profileKey] = null;
  }
}

async function getKlingStagehandPage(options = {}) {
  const stagehand = await getKlingStagehand(options);
  const context = stagehand?.context;
  if (!context) {
    await stagehand?.close({ force: true }).catch(() => {});
    klingStagehandByProfile[options.workerProfile ? 'worker' : 'login'] = null;
    throw new Error('Stagehand browser context is unavailable. Click Open Kling Login again.');
  }
  const page = context.activePage() || context.pages().find(candidate => String(candidate.url?.() || '').startsWith('http')) || context.pages()[0] || await context.newPage(options.klingUrl || 'https://kling.ai/app/video-motion-control/new');
  await cleanupKlingBlankTabs(stagehand, { keepPage: page, reason: 'get_stagehand_page' }).catch(() => {});
  return { stagehand, page };
}

async function cleanupAioStudioBlankTabs(stagehand, { keepPage = null, reason = 'aio_studio_cleanup', allowClosingLast = false } = {}) {
  const context = stagehand?.context;
  if (!context?.pages) return { closed: 0, skipped: 0 };
  const pages = context.pages().filter(page => !page.isClosed?.());
  if (pages.length <= 1) return { closed: 0, skipped: pages.length };
  let closed = 0;
  let skipped = 0;
  for (const page of pages) {
    if (keepPage && page === keepPage) {
      skipped += 1;
      continue;
    }
    const url = (await getStagehandPageUrl(page)).toLowerCase();
    const blankish = !url || url === 'about:blank' || url.startsWith('chrome://newtab') || url.startsWith('edge://newtab');
    if (!blankish && !allowClosingLast) {
      skipped += 1;
      continue;
    }
    await page.close().then(() => { closed += 1; }).catch(() => { skipped += 1; });
  }
  if (closed > 0) appendSupervisorAudit({ event: 'aio_studio_blank_tabs_cleaned', closed, skipped, reason });
  return { closed, skipped };
}

async function readAioStudioPageState(page) {
  return page.evaluate(() => {
    const text = String(document.body?.innerText || '');
    const lower = text.toLowerCase();
    const fileInputs = Array.from(document.querySelectorAll('input[type="file"]')).map((input, index) => ({
      index,
      name: input.getAttribute('name') || '',
      accept: input.getAttribute('accept') || '',
      id: input.getAttribute('id') || '',
      aria: input.getAttribute('aria-label') || ''
    }));
    const buttons = Array.from(document.querySelectorAll('button, [role="button"]')).map(button => {
      const rect = button.getBoundingClientRect();
      const style = getComputedStyle(button);
      const label = String(button.innerText || button.textContent || button.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim();
      return {
        label,
        disabled: Boolean(button.disabled || button.getAttribute('aria-disabled') === 'true'),
        visible: rect.width > 2 && rect.height > 2 && style.display !== 'none' && style.visibility !== 'hidden'
      };
    });
    const generateButton = buttons.find(button => button.visible && /^(generate|run|create)$/i.test(button.label))
      || buttons.find(button => button.visible && /generate/i.test(button.label));
    const visibleMedia = Array.from(document.querySelectorAll('img, video')).filter(element => {
      const rect = element.getBoundingClientRect();
      const style = getComputedStyle(element);
      return rect.width > 20 && rect.height > 20 && style.display !== 'none' && style.visibility !== 'hidden';
    }).map(element => {
      const rect = element.getBoundingClientRect();
      return {
        tag: element.tagName,
        x: Math.round(rect.x),
        y: Math.round(rect.y),
        width: Math.round(rect.width),
        height: Math.round(rect.height)
      };
    });
    const hasSelectedFirstFrame = !/add first frame/i.test(text) && visibleMedia.some(media => media.tag === 'IMG' && media.x < 220 && media.y < 420 && media.width >= 60 && media.height >= 60);
    const hasSelectedVideo = !/select video/i.test(text)
      && !/select a source video to see cost/i.test(text)
      && (/estimated cost/i.test(text) || visibleMedia.some(media => media.x < 220 && media.y >= 340 && media.y < 760 && media.width >= 60 && media.height >= 80));
    const missingRequiredMedia = !hasSelectedFirstFrame || !hasSelectedVideo || /requires at least one source image|requires.*source video|select a source video to see cost/i.test(text);
    return {
      url: location.href,
      title: document.title || '',
      textSample: text.slice(0, 1200),
      needsLogin: /\/sign-in\b/i.test(location.pathname) || (/sign in|log in|continue with google|enter your email|magic link/i.test(text) && !/generate/i.test(text)),
      hasPlayground: /aio motion control|first frame|driving video|source video|generate/i.test(text) || fileInputs.length > 0,
      fileInputs,
      selectedMedia: { firstFrame: hasSelectedFirstFrame, video: hasSelectedVideo },
      missingRequiredMedia,
      generateReady: Boolean(generateButton && !generateButton.disabled && !missingRequiredMedia),
      generateLabel: generateButton?.label || '',
      loading: /uploading|processing|loading|analyzing/i.test(lower)
    };
  }).catch(error => ({
    url: '',
    title: '',
    textSample: '',
    needsLogin: true,
    hasPlayground: false,
    fileInputs: [],
    selectedMedia: { firstFrame: false, video: false },
    missingRequiredMedia: true,
    generateReady: false,
    generateLabel: '',
    loading: false,
    error: error?.message || String(error)
  }));
}

async function verifyAioStudioAuthenticated(page) {
  const state = await readAioStudioPageState(page);
  if (state.hasPlayground && !state.needsLogin) return state;
  throw new Error('AIO Studio browser is not logged in. Click Open AIO Studio Login, sign into aio.fm once, then run the automation again.');
}

async function getAioStudioStagehand({ studioUrl = AIO_FM_STUDIO_CREATE_URL, visible = true, workerProfile = false } = {}) {
  const profileKey = workerProfile ? 'worker' : 'login';
  const getUsablePage = async stagehand => {
    const context = stagehand?.context;
    if (!context) throw new Error('AIO Studio browser context is unavailable.');
    const page = context.activePage?.() || context.pages().find(candidate => String(candidate.url?.() || '').startsWith('http')) || context.pages()[0] || await context.newPage(studioUrl);
    await cleanupAioStudioBlankTabs(stagehand, { keepPage: page, reason: 'get_usable_aio_studio_page' }).catch(() => {});
    return page;
  };
  if (aioStudioStagehandByProfile[profileKey]) {
    try {
      await getUsablePage(aioStudioStagehandByProfile[profileKey]);
      return aioStudioStagehandByProfile[profileKey];
    } catch (_error) {
      await aioStudioStagehandByProfile[profileKey].close({ force: true }).catch(() => {});
      aioStudioStagehandByProfile[profileKey] = null;
    }
  }
  if (aioStudioStagehandInitPromiseByProfile[profileKey]) return aioStudioStagehandInitPromiseByProfile[profileKey];
  const apiKey = readOpenAiKey();
  if (!apiKey) throw new Error('Add your OpenAI API key before starting the AIO Studio browser bridge.');
  aioStudioStagehandInitPromiseByProfile[profileKey] = (async () => {
    const { Stagehand } = await import('@browserbasehq/stagehand');
    const profileDir = workerProfile ? prepareAioStudioRuntimeProfile() : aioStudioProfileDir();
    const downloadsPath = path.join(app.getPath('userData'), 'automation', 'aio-studio-downloads');
    const edgePath = 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';
    fs.mkdirSync(profileDir, { recursive: true });
    fs.mkdirSync(downloadsPath, { recursive: true });
    cleanupKlingBrowserProfileLocks(profileDir);
    let lastError = null;
    for (let attempt = 1; attempt <= 3; attempt += 1) {
      let candidate = null;
      try {
        candidate = new Stagehand({
          env: 'LOCAL',
          keepAlive: true,
          model: { modelName: 'openai/gpt-5.4-mini', apiKey },
          selfHeal: true,
          cacheDir: path.join(app.getPath('userData'), 'automation', 'aio-studio-stagehand-cache'),
          localBrowserLaunchOptions: {
            headless: !visible,
            executablePath: fs.existsSync(edgePath) ? edgePath : undefined,
            userDataDir: profileDir,
            preserveUserDataDir: true,
            downloadsPath,
            viewport: { width: 1440, height: 1000 }
          }
        });
        await candidate.init();
        aioStudioStagehandByProfile[profileKey] = candidate;
        const page = await getUsablePage(candidate);
        if (!String(page.url() || '').startsWith('http')) {
          await page.goto(studioUrl, { waitUntil: 'domcontentloaded', timeoutMs: 60000 });
        }
        return candidate;
      } catch (error) {
        lastError = error;
        await candidate?.close({ force: true }).catch(() => {});
        aioStudioStagehandByProfile[profileKey] = null;
        if (attempt < 3) await wait(1500 * attempt);
      }
    }
    throw new Error(`Could not start the AIO Studio browser bridge after 3 attempts: ${lastError?.message || lastError}`);
  })();
  try {
    return await aioStudioStagehandInitPromiseByProfile[profileKey];
  } finally {
    aioStudioStagehandInitPromiseByProfile[profileKey] = null;
  }
}

async function getAioStudioStagehandPage({ studioUrl = AIO_FM_STUDIO_CREATE_URL, visible = true, freshPage = false, workerProfile = false } = {}) {
  const stagehand = await getAioStudioStagehand({ studioUrl, visible, workerProfile });
  const context = stagehand?.context;
  if (!context) throw new Error('AIO Studio browser context is unavailable. Click Open AIO Studio Login again.');
  const page = freshPage
    ? await context.newPage(studioUrl)
    : (context.activePage?.() || context.pages().find(candidate => String(candidate.url?.() || '').startsWith('http')) || context.pages()[0] || await context.newPage(studioUrl));
  await cleanupAioStudioBlankTabs(stagehand, { keepPage: page, reason: 'get_aio_studio_page' }).catch(() => {});
  return { stagehand, page, profileDir: workerProfile ? '' : aioStudioProfileDir() };
}

async function openAioStudioLoginBrowser(payload = {}) {
  const studioUrl = payload.studioUrl || AIO_FM_STUDIO_CREATE_URL;
  const { page, profileDir } = await getAioStudioStagehandPage({ studioUrl, visible: true });
  await page.goto(studioUrl, { waitUntil: 'domcontentloaded', timeoutMs: 60000 });
  const authenticated = await verifyAioStudioAuthenticated(page).then(() => true).catch(() => false);
  if (authenticated) markAioStudioProfileAuthenticated(profileDir);
  return { opened: true, authenticated, url: page.url(), profileMarked: aioStudioProfileIsMarked(profileDir) };
}

async function createSharedKlingStagehandPage({ klingUrl, jobId } = {}) {
  const stagehand = await getKlingStagehand({ klingUrl, visible: true, workerProfile: true });
  const context = stagehand?.context;
  if (!context) throw new Error('Shared Kling Stagehand browser context is unavailable.');
  const page = await context.newPage(klingUrl || 'https://kling.ai/app/video-motion-control/new');
  await cleanupKlingBlankTabs(stagehand, { keepPage: page, reason: 'create_shared_kling_page' }).catch(() => {});
  const safeJobId = safeFileName(jobId || `job-${Date.now()}`);
  const downloadsPath = path.join(app.getPath('userData'), 'automation', 'kling-downloads');
  fs.mkdirSync(downloadsPath, { recursive: true });
  return {
    stagehand,
    page,
    downloadsPath,
    profileDir: path.join(app.getPath('userData'), 'automation', 'kling-stagehand-edge-profile'),
    shared: true
  };
}

function runSerializedKlingDownloaderCheck(task) {
  const run = klingDownloaderCheckChain.catch(() => {}).then(task);
  klingDownloaderCheckChain = run.catch(() => {});
  return run;
}

async function discardKlingDownloaderTab(reason = 'discard_downloader_tab') {
  const record = klingDownloaderPageRecord;
  klingDownloaderPageRecord = null;
  if (!record?.page) return false;
  await record.page.close?.().catch(() => {});
  appendSupervisorAudit({ event: 'kling_downloader_tab_discarded', reason });
  return true;
}

async function createKlingDownloaderStagehandPage({ klingUrl, jobId } = {}) {
  const stagehand = await getKlingStagehand({ klingUrl, visible: true, workerProfile: true });
  const context = stagehand?.context;
  if (!context) throw new Error('Kling downloader browser context is unavailable.');
  let record = klingDownloaderPageRecord;
  let page = record?.page;
  if (!page || page.isClosed?.()) {
    page = await context.newPage(klingUrl || 'https://kling.ai/app/video-motion-control/new');
    record = { page, createdAt: Date.now(), useCount: 0 };
    klingDownloaderPageRecord = record;
  }
  record.useCount = Number(record.useCount || 0) + 1;
  record.lastJobId = jobId || '';
  record.lastUsedAt = Date.now();
  await cleanupKlingBlankTabs(stagehand, { keepPage: page, reason: 'create_kling_downloader_page' }).catch(() => {});
  const downloadsPath = path.join(app.getPath('userData'), 'automation', 'kling-downloads', 'single-downloader');
  fs.mkdirSync(downloadsPath, { recursive: true });
  return {
    stagehand,
    page,
    downloadsPath,
    profileDir: path.join(app.getPath('userData'), 'automation', 'kling-stagehand-edge-profile'),
    shared: true,
    downloader: true
  };
}

function getReusableKlingTabKey({ savedAvatar = null, jobId = '', slotId = 1 } = {}) {
  const saved = normalizeSavedKlingAvatar(savedAvatar || {});
  const raw = saved.elementId || saved.elementName || saved.id || jobId || `slot-${slotId}`;
  const base = safeFileName(String(raw || 'avatar').toLowerCase()).slice(0, 72) || 'avatar';
  return `${base}-slot-${Math.max(1, Number(slotId) || 1)}`.slice(0, 90);
}

async function discardReusableKlingTab(key, reason = 'discard_reusable_tab') {
  const record = klingReusableWorkers.get(key);
  if (!record) return false;
  await record.page?.close?.().catch(() => {});
  klingReusableWorkers.delete(key);
  appendSupervisorAudit({ event: 'kling_reusable_tab_discarded', key, reason });
  return true;
}

async function createReusableKlingStagehandPage({ klingUrl, jobId, slotId = 1, savedAvatar = null } = {}) {
  const stagehand = await getKlingStagehand({ klingUrl, visible: true, workerProfile: true });
  const context = stagehand?.context;
  if (!context) throw new Error('Reusable Kling Stagehand browser context is unavailable.');
  const key = getReusableKlingTabKey({ savedAvatar, jobId, slotId });
  let record = klingReusableWorkers.get(key);
  let page = record?.page;
  if (!page || page.isClosed?.()) {
    page = await context.newPage(klingUrl || 'https://kling.ai/app/video-motion-control/new');
    record = { key, page, createdAt: Date.now(), useCount: 0, savedAvatar: normalizeSavedKlingAvatar(savedAvatar || {}) };
    klingReusableWorkers.set(key, record);
  }
  record.useCount = Number(record.useCount || 0) + 1;
  record.lastJobId = jobId || '';
  record.lastUsedAt = Date.now();
  await cleanupKlingBlankTabs(stagehand, { keepPage: page, reason: 'create_reusable_kling_page' }).catch(() => {});
  const downloadsPath = path.join(app.getPath('userData'), 'automation', 'kling-downloads');
  fs.mkdirSync(downloadsPath, { recursive: true });
  return {
    stagehand,
    page,
    downloadsPath,
    profileDir: path.join(app.getPath('userData'), 'automation', 'kling-stagehand-edge-profile'),
    shared: true,
    reusable: true,
    workerSlotId: slotId,
    reusableKey: key,
    reusableRecord: record
  };
}

async function createIsolatedKlingStagehandPage({ klingUrl, jobId, visible = true } = {}) {
  const apiKey = readOpenAiKey();
  if (!apiKey) throw new Error('Add your OpenAI API key before starting Kling Stagehand.');
  const { Stagehand } = await import('@browserbasehq/stagehand');
  const safeJobId = safeFileName(jobId || `job-${Date.now()}`);
  const profileDir = path.join(app.getPath('userData'), 'automation', 'kling-stagehand-jobs', safeJobId);
  const defaultLoginProfileDir = path.join(app.getPath('userData'), 'automation', 'kling-stagehand-edge-profile');
  const loginProfileDir = newestVerifiedKlingProfile() || defaultLoginProfileDir;
  const downloadsPath = path.join(app.getPath('userData'), 'automation', 'kling-downloads', safeJobId);
  const edgePath = 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';
  if (!fs.existsSync(path.join(profileDir, KLING_AUTH_MARKER)) && fs.existsSync(path.join(loginProfileDir, 'Local State'))) {
    if (fs.existsSync(profileDir)) fs.rmSync(profileDir, { recursive: true, force: true });
    fs.mkdirSync(path.dirname(profileDir), { recursive: true });
    copyKlingProfileTemplate(loginProfileDir, profileDir);
  }
  fs.mkdirSync(profileDir, { recursive: true });
  fs.mkdirSync(downloadsPath, { recursive: true });
  cleanupKlingBrowserProfileLocks(profileDir);
  const stagehand = new Stagehand({
    env: 'LOCAL',
    keepAlive: true,
    model: { modelName: 'openai/gpt-5.4-mini', apiKey },
    selfHeal: true,
    cacheDir: path.join(app.getPath('userData'), 'automation', 'stagehand-cache', safeJobId),
    localBrowserLaunchOptions: {
      headless: !visible,
      executablePath: fs.existsSync(edgePath) ? edgePath : undefined,
      userDataDir: profileDir,
      preserveUserDataDir: true,
      downloadsPath,
      viewport: { width: 1440, height: 1000 }
    }
  });
  await stagehand.init();
  const context = stagehand.context;
  if (!context) throw new Error('Isolated Stagehand browser context is unavailable.');
  const page = context.activePage() || context.pages()[0] || await context.newPage(klingUrl);
  await cleanupKlingBlankTabs(stagehand, { keepPage: page, reason: 'create_isolated_kling_page' }).catch(() => {});
  return { stagehand, page, downloadsPath, profileDir };
}

async function downloadRemoteFile(url, targetPath) {
  const cleanUrl = String(url || '').trim();
  if (cleanUrl.startsWith('data:')) {
    const match = cleanUrl.match(/^data:([^;,]+)?(;base64)?,(.*)$/s);
    if (!match) throw new Error('Data URL media is malformed.');
    const body = decodeURIComponent(match[3] || '');
    const buffer = match[2] ? Buffer.from(match[3] || '', 'base64') : Buffer.from(body, 'utf8');
    fs.mkdirSync(path.dirname(targetPath), { recursive: true });
    fs.writeFileSync(targetPath, buffer);
    return targetPath;
  }
  if (cleanUrl.startsWith('holeai-media:')) {
    const sourcePath = new URL(cleanUrl).searchParams.get('path') || '';
    if (!sourcePath || !fs.existsSync(sourcePath)) throw new Error(`Local HoleA.I media is unavailable: ${sourcePath || cleanUrl}`);
    fs.mkdirSync(path.dirname(targetPath), { recursive: true });
    fs.copyFileSync(sourcePath, targetPath);
    return targetPath;
  }
  if (cleanUrl.startsWith('file://')) {
    const { fileURLToPath } = require('url');
    fs.mkdirSync(path.dirname(targetPath), { recursive: true });
    fs.copyFileSync(fileURLToPath(cleanUrl), targetPath);
    return targetPath;
  }
  const response = await fetch(url);
  if (!response.ok) throw new Error(`Kling download failed with HTTP ${response.status}.`);
  fs.mkdirSync(path.dirname(targetPath), { recursive: true });
  fs.writeFileSync(targetPath, Buffer.from(await response.arrayBuffer()));
  return targetPath;
}

const wait = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));

function createUniqueKlingElementName(prefix = 'holeai') {
  const cleanPrefix = String(prefix || 'holeai')
    .replace(/[^a-z0-9]+/gi, '')
    .slice(0, 6) || 'holeai';
  const timePart = Date.now().toString(36).slice(-7);
  const randomPart = crypto.randomBytes(4).toString('hex').slice(0, 6);
  return `${cleanPrefix}-${timePart}-${randomPart}`.slice(0, 20);
}

function listDownloadedFiles(dir) {
  if (!dir || !fs.existsSync(dir)) return [];
  return fs.readdirSync(dir, { withFileTypes: true })
    .filter(entry => entry.isFile() && !/\.(crdownload|tmp|part)$/i.test(entry.name))
    .map(entry => {
      const filePath = path.join(dir, entry.name);
      const stat = fs.statSync(filePath);
      return { filePath, size: stat.size, mtimeMs: stat.mtimeMs };
    })
    .sort((left, right) => right.mtimeMs - left.mtimeMs);
}

async function waitForKlingDownload(downloadsPath, existingPaths, timeoutMs = 60000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const completed = listDownloadedFiles(downloadsPath)
      .find(file => !existingPaths.has(file.filePath) && file.size > 0);
    if (completed) return completed.filePath;
    await wait(500);
  }
  throw new Error('Kling download did not complete within 60 seconds.');
}

async function pageContains(page, pattern) {
  const text = await page.evaluate(() => String(document.body?.innerText || ''));
  return pattern.test(text);
}

async function waitForPageText(page, pattern, timeoutMs = 10000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (await pageContains(page, pattern)) return true;
    await wait(350);
  }
  return false;
}

async function clickVisibleText(page, text, exact = false) {
  return page.evaluate(({ targetText, exactMatch }) => {
    const normalize = value => String(value || '').replace(/\s+/g, ' ').trim().toLowerCase();
    const target = normalize(targetText);
    const elements = Array.from(document.querySelectorAll('button, [role="button"], a, div, span'));
    const matches = elements.filter(element => {
      const rect = element.getBoundingClientRect();
      if (rect.width < 2 || rect.height < 2) return false;
      const style = getComputedStyle(element);
      if (style.display === 'none' || style.visibility === 'hidden' || style.pointerEvents === 'none') return false;
      const value = normalize(element.innerText || element.textContent);
      return exactMatch ? value === target : value.includes(target);
    });
    const preferred = matches.sort((left, right) => {
      const leftInteractive = left.matches('button, [role="button"], a') ? 1 : 0;
      const rightInteractive = right.matches('button, [role="button"], a') ? 1 : 0;
      if (leftInteractive !== rightInteractive) return rightInteractive - leftInteractive;
      return (left.innerText || '').length - (right.innerText || '').length;
    })[0];
    if (!preferred) return false;
    preferred.click();
    return true;
  }, { targetText: text, exactMatch: exact });
}

async function installKlingGenerationClickFirewall(page) {
  await page.evaluate(() => {
    if (window.__holeAiKlingClickFirewallInstalled) return;
    window.__holeAiKlingClickFirewallInstalled = true;
    const blocked = /\b(generate|submit)\b/i;
    const isFacialElementControl = control => {
      let current = control;
      for (let depth = 0; current && depth < 20; depth += 1, current = current.parentElement) {
        const text = String(current.innerText || current.textContent || '').replace(/\s+/g, ' ').trim();
        if (/Create Element/i.test(text) && current.querySelector?.('input[placeholder="Enter Name"]')) return true;
      }
      return false;
    };
    const getLabel = target => {
      const control = target?.closest?.('button, [role="button"], input[type="submit"], input[type="button"]') || target;
      return String(control?.innerText || control?.textContent || control?.value || '').replace(/\s+/g, ' ').trim();
    };
    const shouldBlock = target => {
      const control = target?.closest?.('button, [role="button"], input[type="submit"], input[type="button"]') || target;
      return blocked.test(getLabel(control)) && !isFacialElementControl(control);
    };
    const disablePaidControls = () => {
      document.querySelectorAll('button, [role="button"], input[type="submit"], input[type="button"]').forEach(control => {
        if (!shouldBlock(control)) {
          if (isFacialElementControl(control) && control.dataset.holeAiGenerationBlocked === 'true') {
            control.removeAttribute('disabled');
            control.removeAttribute('aria-disabled');
            control.removeAttribute('data-holeai-generation-blocked');
            control.removeAttribute('data-hole-ai-generation-blocked');
            control.style.pointerEvents = '';
            control.style.opacity = '';
            delete control.dataset.holeAiGenerationBlocked;
          }
          return;
        }
        control.setAttribute('aria-disabled', 'true');
        control.setAttribute('data-holeai-generation-blocked', 'true');
        if ('disabled' in control) control.disabled = true;
        control.style.pointerEvents = 'none';
      });
    };
    disablePaidControls();
    new MutationObserver(disablePaidControls).observe(document.documentElement, { childList: true, subtree: true, characterData: true });
    document.addEventListener('click', event => {
      if (!shouldBlock(event.target)) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      console.warn('[HoleA.I] Kling test firewall blocked a generation click.');
    }, true);
    document.addEventListener('submit', event => {
      if (isFacialElementControl(event.target)) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      console.warn('[HoleA.I] Kling test firewall blocked a form submission.');
    }, true);
    const disableGenerationControls = () => {
      const controls = Array.from(document.querySelectorAll('button, [role="button"], input[type="submit"], input[type="button"]'));
      controls.forEach(control => {
        if (!shouldBlock(control)) {
          if (isFacialElementControl(control) && control.dataset.holeAiGenerationBlocked === 'true') {
            control.removeAttribute('disabled');
            control.removeAttribute('aria-disabled');
            control.removeAttribute('data-holeai-generation-blocked');
            control.removeAttribute('data-hole-ai-generation-blocked');
            control.style.pointerEvents = '';
            control.style.opacity = '';
            delete control.dataset.holeAiGenerationBlocked;
          }
          return;
        }
        control.setAttribute('disabled', 'true');
        control.setAttribute('aria-disabled', 'true');
        control.style.pointerEvents = 'none';
        control.style.opacity = '0.35';
        control.dataset.holeAiGenerationBlocked = 'true';
      });
    };
    disableGenerationControls();
    new MutationObserver(disableGenerationControls).observe(document.documentElement, { childList: true, subtree: true, characterData: true });
  });
}

async function clickExactKlingControl(page, label) {
  return page.evaluate(targetLabel => {
    const normalize = value => String(value || '').replace(/\s+/g, ' ').trim().toLowerCase();
    const target = normalize(targetLabel);
    const visible = element => {
      const rect = element.getBoundingClientRect();
      const style = getComputedStyle(element);
      return rect.width > 2 && rect.height > 2 && style.display !== 'none' && style.visibility !== 'hidden' && style.pointerEvents !== 'none';
    };
    const textNodes = Array.from(document.querySelectorAll('button, [role="button"], a, div, span'))
      .filter(element => visible(element) && normalize(element.innerText || element.textContent) === target);
    for (const node of textNodes) {
      const control = node.matches('button, [role="button"], a')
        ? node
        : node.closest('button, [role="button"], a, [tabindex]') || node;
      if (!visible(control)) continue;
      control.scrollIntoView({ block: 'center', inline: 'center' });
      control.click();
      return true;
    }
    return false;
  }, label);
}

async function dismissKlingAuthenticatedSessionPopups(page) {
  let dismissed = 0;
  for (let pass = 0; pass < 4; pass += 1) {
    const closed = await page.evaluate(() => {
      const visible = element => {
        const rect = element.getBoundingClientRect();
        const style = getComputedStyle(element);
        return rect.width > 2 && rect.height > 2 && style.display !== 'none' && style.visibility !== 'hidden';
      };
      const signInText = Array.from(document.querySelectorAll('h1, h2, h3, div, span'))
        .find(element => visible(element) && /Welcome to Kling AI/i.test(String(element.textContent || '')));
      if (signInText) {
        const exactClose = Array.from(document.querySelectorAll('.back-icon.right'))
          .find(element => visible(element) && element.querySelector('use[href="#icon-close"], use[xlink\\:href="#icon-close"]'));
        if (exactClose) {
          exactClose.click();
          return true;
        }
        let modal = signInText;
        for (let depth = 0; modal.parentElement && depth < 12; depth += 1) {
          const parent = modal.parentElement;
          const text = String(parent.innerText || parent.textContent || '').replace(/\s+/g, ' ').trim();
          if (/Sign in with Google/i.test(text) && /Sign in with Apple/i.test(text)) modal = parent;
          else if (modal !== signInText) break;
          else modal = parent;
        }
        const modalRect = modal.getBoundingClientRect();
        const controls = Array.from(modal.querySelectorAll('button, [role="button"], [tabindex], svg'))
          .map(element => element.closest('button, [role="button"], [tabindex]') || element)
          .filter((element, index, all) => visible(element) && all.indexOf(element) === index)
          .map(element => ({ element, rect: element.getBoundingClientRect() }))
          .filter(({ rect }) => rect.left >= modalRect.left + modalRect.width * 0.72
            && rect.top <= modalRect.top + Math.max(100, modalRect.height * 0.18));
        const close = controls.sort((left, right) => {
          const leftScore = Math.abs(left.rect.right - modalRect.right) + Math.abs(left.rect.top - modalRect.top);
          const rightScore = Math.abs(right.rect.right - modalRect.right) + Math.abs(right.rect.top - modalRect.top);
          return leftScore - rightScore;
        })[0]?.element;
        if (close) {
          close.click();
          return true;
        }
        const pointTargets = [
          document.elementFromPoint(window.innerWidth - 30, 118),
          document.elementFromPoint(window.innerWidth - 30, 90),
          document.elementFromPoint(window.innerWidth - 45, 120)
        ].filter(Boolean);
        const fallback = pointTargets.find(element => {
          const control = element.closest?.('button, [role="button"], [tabindex]') || element;
          const rect = control.getBoundingClientRect();
          return rect.width >= 20 && rect.width <= 100 && rect.height >= 20 && rect.height <= 100;
        });
        const fallbackControl = fallback?.closest?.('button, [role="button"], [tabindex]') || fallback;
        if (fallbackControl) {
          fallbackControl.click();
          return true;
        }
      }
      const candidates = Array.from(document.querySelectorAll('[role="dialog"], .el-dialog, .generic-dialog, .modal, body > div'))
        .filter(element => {
          if (!visible(element)) return false;
          const text = String(element.innerText || element.textContent || '').replace(/\s+/g, ' ').trim();
          return /sign(?:ed)? in|switch spaces|Welcome to Kling AI/i.test(text);
        })
        .sort((left, right) => {
          const leftRect = left.getBoundingClientRect();
          const rightRect = right.getBoundingClientRect();
          return leftRect.width * leftRect.height - rightRect.width * rightRect.height;
        });
      const popup = candidates[0];
      if (!popup) return false;
      const close = Array.from(popup.querySelectorAll(
        '.el-dialog__headerbtn, [aria-label="Close"], [aria-label="close"], button, [role="button"], svg'
      )).find(element => {
        if (!visible(element)) return false;
        const label = String(element.getAttribute('aria-label') || element.getAttribute('title') || element.textContent || '')
          .replace(/\s+/g, ' ').trim();
        const use = element.querySelector?.('use')?.getAttribute('href')
          || element.querySelector?.('use')?.getAttribute('xlink:href')
          || element.closest?.('button')?.querySelector?.('use')?.getAttribute('href')
          || '';
        return /^(close|×|x)$/i.test(label) || /close/i.test(use);
      });
      const control = close?.closest?.('button, [role="button"], .el-dialog__headerbtn') || close;
      if (!control) return false;
      control.click();
      return true;
    }).catch(() => false);
    if (!closed) break;
    dismissed += 1;
    await wait(500);
  }
  const signInDeadline = Date.now() + 5000;
  while (Date.now() < signInDeadline) {
    const stillOpen = await page.evaluate(() => /Welcome to Kling AI/i.test(String(document.body?.innerText || ''))).catch(() => false);
    if (!stillOpen) break;
    await page.evaluate(() => {
      const close = document.querySelector('.back-icon.right');
      if (close?.querySelector('use[href="#icon-close"], use[xlink\\:href="#icon-close"]')) close.click();
    }).catch(() => {});
    await wait(300);
  }
  return dismissed;
}

async function verifyKlingAuthenticatedSession(page) {
  for (let attempt = 1; attempt <= 3; attempt += 1) {
    await dismissKlingAuthenticatedSessionPopups(page);
    const state = await page.evaluate(() => ({
      needsLogin: Boolean(document.querySelector('.user-profile.need-login')),
      welcomePopup: /Welcome to Kling AI/i.test(String(document.body?.innerText || '')),
      hasMotionControl: (() => {
        const text = String(document.body?.innerText || '');
        return Boolean(document.querySelector('.video-motion-control'))
          || Boolean(document.querySelector('input.el-upload__input[type="file"][accept*=".mp4"]'))
          || /Motion Control/i.test(text);
      })()
    })).catch(() => ({ needsLogin: true, welcomePopup: false, hasMotionControl: false }));
    if (!state.needsLogin && !state.welcomePopup && state.hasMotionControl) return true;
    if (state.needsLogin) {
      await page.evaluate(() => {
        const signIn = document.querySelector('.user-profile.need-login .user-profile-link, .user-profile.need-login');
        signIn?.click();
      }).catch(() => {});
      await wait(1000);
      await dismissKlingAuthenticatedSessionPopups(page);
      await wait(1200);
      const recovered = await page.evaluate(() => (
        !document.querySelector('.user-profile.need-login')
        && !/Welcome to Kling AI/i.test(String(document.body?.innerText || ''))
        && (
          Boolean(document.querySelector('.video-motion-control'))
          || Boolean(document.querySelector('input.el-upload__input[type="file"][accept*=".mp4"]'))
          || /Motion Control/i.test(String(document.body?.innerText || ''))
        )
      )).catch(() => false);
      if (recovered) return true;
    }
    if (attempt < 3) {
      await page.reload({ waitUntil: 'domcontentloaded', timeoutMs: 60000 }).catch(() => {});
      await wait(1200);
    }
  }
  throw new Error('The Kling Stagehand profile is not authenticated after closing the false login popup and refreshing. Open Kling Login once.');
}

async function openKlingPrimaryReferenceImageChooser(page) {
  await dismissKlingAuthenticatedSessionPopups(page);
  const clickedCard = await page.evaluate(() => {
    const card = Array.from(document.querySelectorAll('.video-and-image-upload-area_center'))
      .find(element => /Add Front-Facing Image\/Character Video/i.test(String(element.textContent || '')));
    if (!card) return false;
    card.scrollIntoView({ block: 'center', inline: 'center' });
    card.click();
    return true;
  });
  if (!clickedCard) throw new Error('Kling primary reference upload card was not found.');
  await wait(500);
  const clickedAddImage = await page.evaluate(() => {
    const item = Array.from(document.querySelectorAll('li.el-dropdown-menu__item[role="menuitem"]'))
      .find(element => String(element.textContent || '').replace(/\s+/g, ' ').trim() === 'Add Image');
    if (!item || item.getAttribute('aria-disabled') === 'true') return false;
    item.click();
    return true;
  });
  if (!clickedAddImage) {
    throw new Error('Kling Add Image popup item did not appear after clicking the primary reference card.');
  }
}

async function openKlingCreateElementDialog(page) {
  await dismissKlingAuthenticatedSessionPopups(page);
  if (await pageContains(page, /Enter Name[\s\S]*Select Tag/i)) return;
  const clickedBind = await page.evaluate(() => {
    const button = Array.from(document.querySelectorAll('.bind-subject__button'))
      .find(element => /Bind Facial Element To Enhance Consistency/i.test(String(element.textContent || '')));
    if (!button) return false;
    button.click();
    return true;
  });
  if (!clickedBind) {
    throw new Error('Kling facial-element panel did not open after clicking Bind Facial Element.');
  }
  const panelDeadline = Date.now() + 15000;
  let createTileReady = false;
  while (Date.now() < panelDeadline) {
    createTileReady = await page.evaluate(() => Boolean(
      document.querySelector('.bind-subject-dialog__item.bind-subject-dialog__item--create')
    ));
    if (createTileReady) break;
    await wait(350);
  }
  if (!createTileReady) throw new Error('Kling facial-element library opened without a Create Element tile.');
  if (await pageContains(page, /Enter Name[\s\S]*Select Tag/i)) return;
  const clickedCreate = await page.evaluate(() => {
    const tile = Array.from(document.querySelectorAll('.bind-subject-dialog__item.bind-subject-dialog__item--create'))
      .find(element => {
        const rect = element.getBoundingClientRect();
        const style = getComputedStyle(element);
        return rect.width > 2 && rect.height > 2 && style.display !== 'none' && style.visibility !== 'hidden'
          && /Create Element/i.test(String(element.textContent || ''));
      });
    if (!tile) return false;
    tile.scrollIntoView({ block: 'center', inline: 'center' });
    tile.click();
    return true;
  });
  if (!clickedCreate) throw new Error('Kling Create Element tile was not found.');
  const dialogDeadline = Date.now() + 15000;
  let dialogReady = false;
  while (Date.now() < dialogDeadline) {
    dialogReady = await page.evaluate(() => Boolean(
      document.querySelector('input.el-input__inner[placeholder="Enter Name"]')
      && document.querySelector('.video-and-image-upload-area_center')
    ));
    if (dialogReady) break;
    await wait(350);
  }
  if (!dialogReady) {
    throw new Error('Kling Create Element dialog did not open.');
  }
}

async function clickKlingAiMultiShot(page) {
  for (let attempt = 1; attempt <= 3; attempt += 1) {
    await dismissKlingAuthenticatedSessionPopups(page);
    const buttonDeadline = Date.now() + 20000;
    let clicked = false;
    while (Date.now() < buttonDeadline) {
      clicked = await page.evaluate(() => {
        const buttons = Array.from(document.querySelectorAll('.subject-create-complete-btn'));
        const button = buttons
          .find(element => {
            const rect = element.getBoundingClientRect();
            const style = getComputedStyle(element);
            return rect.width > 2 && rect.height > 2 && style.display !== 'none' && style.visibility !== 'hidden'
              && /AI Multi-Shot/i.test(String(element.textContent || ''));
          });
        if (!button) {
          return buttons.some(element => /AI Multi-Shot/i.test(String(element.textContent || '')))
            ? 'present-hidden'
            : false;
        }
        button.scrollIntoView({ block: 'center', inline: 'center' });
        button.click();
        return 'clicked';
      });
      if (clicked === 'clicked') break;
      await dismissKlingAuthenticatedSessionPopups(page);
      await wait(500);
    }
    if (clicked !== 'clicked') {
      const brokenDialog = await page.evaluate(() => ({
        createElementOpen: Boolean(document.querySelector('input.el-input__inner[placeholder="Enter Name"]')),
        primaryImagePresent: Boolean(document.querySelector('.main-reference img, .subject-upload-container .subject-upload-item-result img')),
        multiShotButtonPresent: Boolean(document.querySelector('.subject-create-complete-btn'))
      })).catch(() => ({}));
      throw new Error(`Kling AI Multi-Shot button stayed missing for 20 seconds; hard refresh recovery required (${JSON.stringify(brokenDialog)}).`);
    }
    await wait(700);
    const dismissed = await dismissKlingAuthenticatedSessionPopups(page);
    if (!dismissed) return;
    await wait(800);
  }
  throw new Error('Kling repeatedly showed the invalid switch-spaces dialog while opening AI Multi-Shot.');
}

async function hardRefreshKlingMotionControl(page) {
  await page.evaluate(() => {
    const visible = element => {
      const rect = element.getBoundingClientRect();
      const style = getComputedStyle(element);
      return rect.width > 2 && rect.height > 2 && style.display !== 'none' && style.visibility !== 'hidden';
    };
    const createDialogInput = document.querySelector('input.el-input__inner[placeholder="Enter Name"]');
    const dialog = createDialogInput?.closest('[role="dialog"], .el-dialog') || createDialogInput?.parentElement?.parentElement?.parentElement;
    const close = Array.from(dialog?.querySelectorAll('.el-dialog__headerbtn, [aria-label="Close"], button, [role="button"], svg') || [])
      .find(element => {
        if (!visible(element)) return false;
        const use = element.querySelector?.('use')?.getAttribute('href')
          || element.querySelector?.('use')?.getAttribute('xlink:href')
          || element.closest?.('button')?.querySelector?.('use')?.getAttribute('href')
          || '';
        const label = String(element.getAttribute?.('aria-label') || element.getAttribute?.('title') || element.textContent || '').trim();
        return /close/i.test(use) || /^(close|x|×)$/i.test(label);
      });
    (close?.closest?.('button, [role="button"], .el-dialog__headerbtn') || close)?.click();
  }).catch(() => {});
  await wait(700);
  const currentUrl = String(page.url() || 'https://kling.ai/app/video-motion-control/new').split('#')[0];
  await page.reload({ waitUntil: 'domcontentloaded', timeoutMs: 60000 }).catch(async () => {
    await page.goto(currentUrl, { waitUntil: 'domcontentloaded', timeoutMs: 60000 });
  });
  await dismissKlingAuthenticatedSessionPopups(page);
  await verifyKlingAuthenticatedSession(page);
  const deadline = Date.now() + 120000;
  while (Date.now() < deadline) {
    const restored = await page.evaluate(() => (
      Boolean(document.querySelector('.video-motion-control'))
      && Boolean(document.querySelector('input.el-upload__input[type="file"][accept*=".mp4"]'))
      && Boolean(document.querySelector('input.el-upload__input[type="file"][accept*=".jpg"]'))
    )).catch(() => false);
    if (restored) return;
    await dismissKlingAuthenticatedSessionPopups(page);
    await wait(500);
  }
  throw new Error('Kling Motion Control page did not restore after hard refresh.');
}

async function getKlingMotionGenerationSnapshot(page) {
  return page.evaluate(() => {
    const cards = Array.from(document.querySelectorAll('.creation-stream-item'))
      .filter(card => /Motion Control/i.test(String(card.textContent || '')));
    return {
      count: cards.length,
      workIds: cards
        .map(card => card.querySelector('.item-container[data-work-id]')?.getAttribute('data-work-id') || '')
        .filter(Boolean)
    };
  });
}

async function configureKlingMotionGenerationSettings(page) {
  const openSettings = async () => {
    const alreadyOpen = await page.evaluate(() => Array.from(document.querySelectorAll('.setting-collect-popover'))
      .some(popover => {
        const rect = popover.getBoundingClientRect();
        const style = getComputedStyle(popover);
        return rect.width > 2 && rect.height > 2 && style.display !== 'none' && style.visibility !== 'hidden'
          && /Number of Outputs/i.test(String(popover.textContent || ''))
          && Boolean(popover.querySelector('.option-tab-item.model_mode'));
      }));
    if (alreadyOpen) return;
    const opened = await page.evaluate(() => {
      const visible = element => {
        const rect = element.getBoundingClientRect();
        const style = getComputedStyle(element);
        return rect.width > 2 && rect.height > 2 && style.display !== 'none'
          && style.visibility !== 'hidden' && style.pointerEvents !== 'none';
      };
      const controls = Array.from(document.querySelectorAll('#setting-collect-placeholder .setting-collect-box'))
        .filter(visible);
      const control = controls
        .map(box => box.querySelector('.setting-select'))
        .find(element => element && visible(element) && /\b(?:720p|1080p)\s*·\s*\d+\b/i.test(String(element.textContent || '')));
      if (!control) return false;
      control.click();
      return true;
    });
    if (!opened) throw new Error('Kling Motion Control resolution/output settings control was not found.');
    const deadline = Date.now() + 10000;
    while (Date.now() < deadline) {
      const ready = await page.evaluate(() => Array.from(document.querySelectorAll('.setting-collect-popover'))
        .some(popover => {
          const rect = popover.getBoundingClientRect();
          const style = getComputedStyle(popover);
          return rect.width > 2 && rect.height > 2 && style.display !== 'none' && style.visibility !== 'hidden'
            && /Number of Outputs/i.test(String(popover.textContent || ''))
            && Boolean(popover.querySelector('.option-tab-item.model_mode'));
        }));
      if (ready) return;
      await wait(250);
    }
    throw new Error('Kling Motion Control resolution/output settings popup did not open.');
  };

  const chooseOption = async (className, label) => {
    await openSettings();
    const clicked = await page.evaluate(({ className, label }) => {
      const visible = element => {
        const rect = element.getBoundingClientRect();
        const style = getComputedStyle(element);
        return rect.width > 2 && rect.height > 2 && style.display !== 'none' && style.visibility !== 'hidden';
      };
      const popover = Array.from(document.querySelectorAll('.setting-collect-popover'))
        .find(element => visible(element) && /Number of Outputs/i.test(String(element.textContent || ''))
          && Boolean(element.querySelector('.option-tab-item.model_mode')));
      const option = Array.from(popover?.querySelectorAll(`.option-tab-item.${className}`) || [])
        .find(element => String(element.textContent || '').replace(/\s+/g, ' ').trim() === label);
      if (!option) return false;
      option.click();
      return true;
    }, { className, label });
    if (!clicked) throw new Error(`Kling Motion Control ${label} option was not found.`);
    await wait(500);
  };

  await chooseOption('model_mode', '1080p');
  await chooseOption('imageCount', '1');
  const deadline = Date.now() + 10000;
  while (Date.now() < deadline) {
    const state = await page.evaluate(() => {
      const visible = element => {
        const rect = element.getBoundingClientRect();
        const style = getComputedStyle(element);
        return rect.width > 2 && rect.height > 2 && style.display !== 'none' && style.visibility !== 'hidden';
      };
      const summary = Array.from(document.querySelectorAll('#setting-collect-placeholder .setting-select'))
        .find(element => visible(element) && /\b(?:720p|1080p)\s*·\s*\d+\b/i.test(String(element.textContent || '')));
      return String(summary?.textContent || '').replace(/\s+/g, ' ').trim();
    });
    if (/^1080p\s*·\s*1$/i.test(state)) return state;
    await wait(250);
  }
  throw new Error('Kling Motion Control settings did not verify as 1080p · 1. Paid Generate was blocked.');
}

async function inspectKlingMotionGenerateReadiness(page) {
  return page.evaluate(() => {
    const structuralCandidates = Array.from(document.querySelectorAll('button.button-pay'));
    const candidates = structuralCandidates.filter(button => !button.disabled
      && button.getAttribute('aria-disabled') !== 'true'
      && getComputedStyle(button).pointerEvents !== 'none');
    return {
      candidateCount: candidates.length,
      structuralCandidateCount: structuralCandidates.length,
      ready: candidates.length === 1,
      structurallyReady: structuralCandidates.length === 1,
      blockedByDiagnosticFirewall: structuralCandidates.length === 1 && candidates.length === 0,
      settings: String(document.querySelector('#setting-collect-placeholder .setting-select')?.textContent || '').replace(/\s+/g, ' ').trim(),
      boundElement: Boolean(document.querySelector('.bind-subject__button img, .bind-subject__button .avatar, .bind-subject__button .subject-avatar'))
    };
  });
}

async function waitForKlingMotionGenerateReadiness(page, timeoutMs = 20000) {
  const deadline = Date.now() + timeoutMs;
  let readiness = await inspectKlingMotionGenerateReadiness(page);
  while (Date.now() < deadline && !readiness.ready) {
    await wait(350);
    readiness = await inspectKlingMotionGenerateReadiness(page);
  }
  return readiness;
}

async function clickKlingMotionControlGenerateOnce(page) {
  const finalSyncWaitMs = 8000;
  try {
    await configureKlingMotionGenerationSettings(page);
  } catch (error) {
    throw new Error(`FINAL_SUBMIT_BLOCKED: ${error?.message || error}`);
  }
  await page.evaluate(() => {
    document.body.click();
    document.querySelector('.bottom-button')?.scrollIntoView({ block: 'end', inline: 'nearest' });
  });
  await wait(500);
  const readiness = await waitForKlingMotionGenerateReadiness(page);
  if (!readiness.ready || !/^1080p\s*·\s*1$/i.test(readiness.settings) || !readiness.boundElement) {
    throw new Error(`FINAL_SUBMIT_BLOCKED: Kling final state was not ready (${JSON.stringify(readiness)}).`);
  }
  await wait(finalSyncWaitMs);
  const synchronizedReadiness = await inspectKlingMotionGenerateReadiness(page);
  const synchronizedSettings = synchronizedReadiness.settings.replace(/[^\w]+/g, ' ').trim();
  if (!synchronizedReadiness.ready || !synchronizedReadiness.boundElement
    || !/^1080p 1$/i.test(synchronizedSettings)) {
    throw new Error(`FINAL_SUBMIT_BLOCKED: Kling final state changed during the ${finalSyncWaitMs / 1000}-second synchronization wait (${JSON.stringify(synchronizedReadiness)}).`);
  }
  const before = await getKlingMotionGenerationSnapshot(page);
  const clickLock = await page.evaluate(() => {
    if (window.__holeAiMotionGenerateClicked) return false;
    window.__holeAiMotionGenerateClicked = true;
    return true;
  });
  if (!clickLock) {
    throw new Error('FINAL_SUBMIT_BLOCKED: Kling Motion Control Generate was already clicked for this page.');
  }
  const generateButton = page.locator('button.button-pay');
  if (await generateButton.count() !== 1) {
    await page.evaluate(() => { window.__holeAiMotionGenerateClicked = false; });
    throw new Error(`FINAL_SUBMIT_BLOCKED: Expected one Kling .button-pay control, found ${await generateButton.count()}.`);
  }
  try {
    await generateButton.click();
  } catch (error) {
    await page.evaluate(() => { window.__holeAiMotionGenerateClicked = false; });
    throw new Error(`FINAL_SUBMIT_BLOCKED: Trusted click on Kling .button-pay failed (${error?.message || error}).`);
  }
  const deadline = Date.now() + 30000;
  while (Date.now() < deadline) {
    await dismissKlingAuthenticatedSessionPopups(page);
    const after = await getKlingMotionGenerationSnapshot(page);
    const newWorkId = after.workIds.find(workId => !before.workIds.includes(workId)) || '';
    if (after.count > before.count || newWorkId) {
      return {
        submittedAt: Date.now(),
        submissionKey: newWorkId || `kling-motion-${Date.now()}`,
        workId: newWorkId,
        readiness: synchronizedReadiness,
        finalSyncWaitMs
      };
    }
    await wait(500);
  }
  return {
    submittedAt: null,
    pendingSubmissionKey: `kling-motion-pending-${Date.now()}`,
    workId: '',
    readiness: synchronizedReadiness,
    finalSyncWaitMs,
    confirmationPending: true,
    note: 'Generate was clicked exactly once, but Kling did not expose a new generation card before the confirmation timeout. Treat this as awaiting confirmation, not submitted.'
  };
}

async function waitForKlingMultiShotRows(page, timeoutMs = 120000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const state = await page.evaluate(() => {
      const rows = Array.from(document.querySelectorAll('.subject-create-complete-right .complete-box .complete-item'));
      const readyRows = rows.filter(row => row.querySelectorAll('.complete-item-success img.main-img').length >= 3);
      return { rowCount: rows.length, readyCount: readyRows.length };
    });
    if (state.rowCount > 0 && state.readyCount === state.rowCount) return state.rowCount;
    await wait(500);
  }
  throw new Error('Kling AI Multi-Shot rows did not finish rendering.');
}

async function selectKlingMultiShotRowAndConfirm(page, rowNumber) {
  const selected = await page.evaluate(index => {
    const rows = Array.from(document.querySelectorAll('.subject-create-complete-right .complete-box .complete-item'));
    const row = rows[index - 1];
    if (!row) return false;
    const selector = row.querySelector('.complete-item-select') || row;
    selector.scrollIntoView({ block: 'center', inline: 'center' });
    selector.click();
    return true;
  }, rowNumber);
  if (!selected) throw new Error(`Kling multi-shot row ${rowNumber} was not found.`);
  await wait(400);
  const confirmed = await page.evaluate(() => {
    const right = document.querySelector('.subject-create-complete-right');
    const root = right?.closest('[role="dialog"], .el-dialog, .subject-create-complete') || right?.parentElement?.parentElement;
    if (!root) return false;
    const button = Array.from(root.querySelectorAll('button, [role="button"]'))
      .find(element => String(element.textContent || '').replace(/\s+/g, ' ').trim() === 'Confirm'
        && !element.disabled && element.getAttribute('aria-disabled') !== 'true');
    if (!button) return false;
    button.click();
    return true;
  });
  if (!confirmed) throw new Error('Kling multi-shot Confirm button was not found.');
  const deadline = Date.now() + 15000;
  while (Date.now() < deadline) {
    const closed = await page.evaluate(() => (
      !document.querySelector('.subject-create-complete-right')
      && Boolean(document.querySelector('.subject-upload-container'))
    ));
    if (closed) return;
    await wait(350);
  }
  throw new Error('Kling AI Multi-Shot dialog did not close after confirming the selected row.');
}

async function deleteKlingRearReference(page) {
  const beforeCount = await page.evaluate(() => document.querySelectorAll('.subject-upload-container .subject-upload-item-result img').length);
  const deleted = await page.evaluate(() => {
    const items = Array.from(document.querySelectorAll('.subject-upload-container .subject-upload-item'))
      .filter(item => item.querySelector('.subject-upload-item-result img'));
    const rearItem = items[items.length - 1];
    if (!rearItem) return false;
    rearItem.dispatchEvent(new MouseEvent('mouseenter', { bubbles: true }));
    rearItem.dispatchEvent(new MouseEvent('mouseover', { bubbles: true }));
    const trashIcon = rearItem.querySelector('use[href="#icon-delete"], use[xlink\\:href="#icon-delete"]');
    const operations = Array.from(rearItem.querySelectorAll('.image-operations-list > a, .image-operations-container a'));
    const trash = trashIcon?.closest('a, button, [role="button"]') || operations[operations.length - 1];
    if (!trash) return false;
    trash.click();
    return true;
  });
  if (!deleted) throw new Error('Kling rear-reference trash control was not found.');
  const deadline = Date.now() + 15000;
  while (Date.now() < deadline) {
    const count = await page.evaluate(() => document.querySelectorAll('.subject-upload-container .subject-upload-item-result img').length);
    if (count === beforeCount - 1) return count;
    await wait(350);
  }
  throw new Error('Kling rear reference did not disappear after clicking trash.');
}

async function uploadKlingAdditionalAngle(page, filePath) {
  if (!filePath || !fs.existsSync(filePath)) throw new Error('A valid Teeth / Smile Reference is required before Kling Auto.');
  const beforeCount = await page.evaluate(() => document.querySelectorAll('.subject-upload-container .subject-upload-item-result img').length);
  const inputs = page.locator('.subject-upload-container .subject-upload-item input.el-upload__input[type="file"]');
  const count = await inputs.count();
  if (!count) throw new Error('Kling additional-angle upload input was not found.');
  await inputs.nth(count - 1).setInputFiles(filePath);
  const deadline = Date.now() + 60000;
  while (Date.now() < deadline) {
    const state = await page.evaluate(previousCount => {
      const container = document.querySelector('.subject-upload-container');
      const uploading = Array.from(container?.querySelectorAll('.uploading') || [])
        .some(element => getComputedStyle(element).display !== 'none');
      const resultCount = container?.querySelectorAll('.subject-upload-item-result img').length || 0;
      const dialogText = String(document.querySelector('input[placeholder="Enter Name"]')?.closest('.el-dialog')?.textContent || '');
      const analyzing = /Analyzing Image/i.test(dialogText);
      const auto = Array.from(document.querySelectorAll('button.generic-button.secondary.small'))
        .find(element => String(element.textContent || '').replace(/\s+/g, ' ').trim() === 'Auto');
      return { uploading, resultCount, analyzing, autoEnabled: Boolean(auto && !auto.disabled && auto.getAttribute('aria-disabled') !== 'true') };
    }, beforeCount);
    if (!state.uploading && !state.analyzing && state.resultCount === beforeCount + 1 && state.autoEnabled) {
      const receipt = await page.evaluate(({ previousCount, sourceName }) => {
        const container = document.querySelector('.subject-upload-container');
        const resultCount = container?.querySelectorAll('.subject-upload-item-result img').length || 0;
        if (!container || resultCount !== previousCount + 1) return null;
        const receipt = `${Date.now()}-${resultCount}-${sourceName}`;
        container.dataset.holeAiTeethUploadVerified = receipt;
        return { receipt, resultCount, sourceName };
      }, { previousCount: beforeCount, sourceName: path.basename(filePath) });
      if (receipt?.receipt) return receipt;
    }
    await wait(500);
  }
  throw new Error('Kling did not verify the Teeth / Smile Reference upload within 60 seconds. Auto was blocked.');
}

async function configureKlingElementFields(page, elementName, teethUploadReceipt) {
  if (!teethUploadReceipt?.receipt) throw new Error('Kling Auto was blocked because no verified teeth-upload receipt exists.');
  const receiptMatches = await page.evaluate(expected => (
    document.querySelector('.subject-upload-container')?.dataset.holeAiTeethUploadVerified === expected
  ), teethUploadReceipt.receipt);
  if (!receiptMatches) throw new Error('Kling Auto was blocked because the verified teeth-upload state was lost.');
  const nameInput = page.locator('input.el-input__inner[placeholder="Enter Name"]').first();
  if (!(await nameInput.count())) throw new Error('Kling element name input was not found.');
  await nameInput.fill(String(elementName || '').slice(0, 20));

  await clickExactKlingControl(page, 'No Voice');
  await clickExactKlingControl(page, 'Characters');

  let autoWorked = false;
  for (let attempt = 1; attempt <= 3; attempt += 1) {
    const autoDeadline = Date.now() + 60000;
    let autoReady = false;
    while (Date.now() < autoDeadline) {
      autoReady = await page.evaluate(() => {
        const button = Array.from(document.querySelectorAll('button.generic-button.secondary.small'))
          .find(element => String(element.textContent || '').replace(/\s+/g, ' ').trim() === 'Auto');
        return Boolean(button && !button.disabled && button.getAttribute('aria-disabled') !== 'true');
      });
      if (autoReady) break;
      await wait(500);
    }
    if (!autoReady) throw new Error('Kling Auto description button stayed disabled after the teeth reference upload.');
    const stillVerified = await page.evaluate(expected => (
      document.querySelector('.subject-upload-container')?.dataset.holeAiTeethUploadVerified === expected
    ), teethUploadReceipt.receipt);
    if (!stillVerified) throw new Error('Kling Auto was blocked because the teeth-upload verification disappeared.');
    const clickedAuto = await page.evaluate(() => {
      const button = Array.from(document.querySelectorAll('button.generic-button.secondary.small'))
        .find(element => String(element.textContent || '').replace(/\s+/g, ' ').trim() === 'Auto');
      if (!button || button.disabled || button.getAttribute('aria-disabled') === 'true') return false;
      button.click();
      return true;
    });
    if (!clickedAuto) throw new Error('Kling Auto description button was not found.');
    const descriptionDeadline = Date.now() + 30000;
    while (Date.now() < descriptionDeadline) {
      autoWorked = await page.evaluate(() => {
        const field = document.querySelector('textarea[placeholder*="Describe the element key features"]');
        return String(field?.value || '').trim().length >= 25;
      });
      if (autoWorked) break;
      await wait(500);
    }
    if (autoWorked) break;
  }
  if (!autoWorked) throw new Error('Kling Auto description did not generate text after three attempts.');
}

async function clickKlingCreateFacialElement(page) {
  const clicked = await page.evaluate(() => {
    const visible = element => {
      const rect = element.getBoundingClientRect();
      const style = getComputedStyle(element);
      return rect.width > 2 && rect.height > 2 && style.display !== 'none' && style.visibility !== 'hidden';
    };
    const buttons = Array.from(document.querySelectorAll('button, [role="button"]'))
      .filter(button => visible(button) && String(button.textContent || '').replace(/\s+/g, ' ').trim() === 'Generate');
    const button = buttons.find(candidate => {
      let current = candidate;
      for (let depth = 0; current && depth < 20; depth += 1, current = current.parentElement) {
        const text = String(current.innerText || current.textContent || '').replace(/\s+/g, ' ').trim();
        if (/Create Element/i.test(text) && current.querySelector?.('input[placeholder="Enter Name"]')) return true;
      }
      return false;
    });
    if (!button || button.disabled || button.getAttribute('aria-disabled') === 'true') return false;
    button.scrollIntoView({ block: 'center', inline: 'center' });
    button.click();
    return true;
  });
  if (!clicked) throw new Error('Kling facial-element Generate button was not available.');
}

async function closeKlingFacialElementPanels(page) {
  const confirmDiscard = async () => page.evaluate(() => {
    const dialogs = Array.from(document.querySelectorAll('.confirm-dialog'));
    const dialog = dialogs.find(candidate => /discard all changes[\s\S]*still close/i.test(
      String(candidate.textContent || '')
    ));
    const confirm = dialog && Array.from(dialog.querySelectorAll('button'))
      .find(button => String(button.textContent || '').replace(/\s+/g, ' ').trim() === 'Confirm');
    if (!confirm || confirm.disabled || confirm.getAttribute('aria-disabled') === 'true') return false;
    confirm.click();
    return true;
  });
  await confirmDiscard();
  await wait(300);
  await page.evaluate(() => {
    const visible = element => {
      const rect = element.getBoundingClientRect();
      const style = getComputedStyle(element);
      return rect.width > 2 && rect.height > 2 && style.display !== 'none' && style.visibility !== 'hidden';
    };
    const createDialog = document.querySelector('input.el-input__inner[placeholder="Enter Name"]')
      ?.closest('.el-overlay-dialog, [role="dialog"], .el-dialog');
    const createClose = createDialog?.querySelector('.dialog__subject-create__header .header-close')
      || (createDialog && Array.from(createDialog.querySelectorAll('svg'))
        .find(svg => visible(svg) && Array.from(svg.querySelectorAll('use'))
          .some(use => String(use.getAttribute('xlink:href') || use.getAttribute('href') || '').includes('icon-close'))));
    createClose?.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, composed: true }));
  });
  await wait(500);
  await confirmDiscard();
  await wait(700);
  await page.evaluate(() => {
    const library = document.querySelector('.bind-subject-dialog');
    library?.querySelector('.bind-subject-dialog__title svg')
      ?.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, composed: true }));
  });
  await wait(500);
}

function normalizeSavedKlingAvatar(avatar = {}) {
  const displayName = String(avatar.displayName || avatar.name || '').trim();
  const elementId = String(avatar.klingElementId || avatar.elementId || avatar.facialElementId || '').trim();
  const elementName = String(avatar.klingElementName || avatar.elementName || displayName || '').trim();
  const queries = Array.from(new Set([elementId, elementName, displayName].map(value => String(value || '').trim()).filter(Boolean)));
  return {
    id: avatar.id || '',
    displayName,
    elementId,
    elementName,
    previewPath: avatar.previewPath || avatar.sourcePath || '',
    queries
  };
}

async function openKlingFacialElementLibrary(page) {
  await dismissKlingAuthenticatedSessionPopups(page);
  await closeKlingFacialElementPanels(page);
  const bindButton = page.locator('.bind-subject__button').first();
  if (!(await bindButton.count())) throw new Error('Kling Bind Facial Element control was not found.');
  await bindButton.click();
  const libraryDeadline = Date.now() + 15000;
  while (Date.now() < libraryDeadline) {
    const ready = await page.evaluate(() => {
      const search = document.querySelector('.bind-subject-dialog__search input[placeholder="Search by element name"]');
      if (search) return true;
      const createDialog = Array.from(document.querySelectorAll('[role="dialog"], .el-dialog, .modal, div'))
        .find(element => /Create Element/i.test(String(element.textContent || '')) && /Select from History/i.test(String(element.textContent || '')));
      if (createDialog) {
        const historyControl = Array.from(createDialog.querySelectorAll('button, a, [role="button"], [tabindex], span, div'))
          .find(element => /^Select from History$/i.test(String(element.textContent || '').replace(/\s+/g, ' ').trim()));
        historyControl?.dispatchEvent(new MouseEvent('mouseenter', { bubbles: true, cancelable: true, composed: true }));
        historyControl?.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true, composed: true }));
        historyControl?.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, cancelable: true, composed: true }));
        historyControl?.click();
        return false;
      }
      return Boolean(document.querySelector('.bind-subject-dialog'));
    }).catch(() => false);
    if (ready) break;
    await wait(350);
  }
  const searchInput = page.locator('.bind-subject-dialog__search input[placeholder="Search by element name"]').first();
  if (!(await searchInput.count())) throw new Error('Kling facial-element library did not expose its search input.');
  return searchInput;
}

async function selectSavedKlingFacialElement(page, savedAvatar, onStep = async () => {}) {
  const saved = normalizeSavedKlingAvatar(savedAvatar);
  if (!saved.queries.length) throw new Error('Saved avatar missing element ID');
  await onStep('Using saved Kling element');
  await dismissKlingAuthenticatedSessionPopups(page);

  for (const query of saved.queries) {
    await onStep(`saved_avatar_dom_search:${query}`);
    const searchInput = await openKlingFacialElementLibrary(page);
    await searchInput.fill(query);
    const deadline = Date.now() + 20000;
    let match = null;
    while (Date.now() < deadline) {
      match = await page.evaluate(({ query, saved }) => {
        const normalize = value => String(value || '').replace(/\s+/g, ' ').trim();
        const lowerQuery = normalize(query).toLowerCase();
        const wanted = [saved.elementId, saved.elementName, saved.displayName, query]
          .map(normalize)
          .filter(Boolean);
        const cards = Array.from(document.querySelectorAll(
          '.bind-subject-dialog__item:not(.bind-subject-dialog__item--create)'
        ));
        const cardSummaries = cards.map((card, index) => {
          const name = normalize(card.querySelector('.bind-subject-dialog__item-name')?.textContent);
          const dataValues = [
            card.getAttribute('data-id'),
            card.getAttribute('data-element-id'),
            card.getAttribute('data-key'),
            card.dataset?.id,
            card.dataset?.elementId,
            card.dataset?.element_id,
            card.querySelector('[data-id]')?.getAttribute('data-id'),
            card.querySelector('[data-element-id]')?.getAttribute('data-element-id')
          ].map(normalize).filter(Boolean);
          const text = normalize(card.textContent);
          const haystack = [name, ...dataValues, text].filter(Boolean);
          const exact = haystack.some(value => wanted.some(target => value.toLowerCase() === target.toLowerCase()));
          const contains = haystack.some(value => value.toLowerCase().includes(lowerQuery));
          return {
            index,
            name,
            dataValues,
            text,
            avatarSrc: String(card.querySelector('img')?.src || ''),
            exact,
            contains,
            className: String(card.className || '')
          };
        });
        const summary = cardSummaries.find(item => item.exact) || cardSummaries.find(item => item.contains);
        return summary || null;
      }, { query, saved });
      if (match?.avatarSrc || match?.name) break;
      await wait(500);
    }
    if (!match) {
      await onStep(`saved_avatar_dom_search_miss:${query}`);
      await closeKlingFacialElementPanels(page);
      continue;
    }

    await onStep(`saved_avatar_dom_select:${match.name || query}`);
    const clickResult = await page.evaluate(({ index }) => {
      const cards = Array.from(document.querySelectorAll(
        '.bind-subject-dialog__item:not(.bind-subject-dialog__item--create)'
      ));
      const card = cards[index];
      if (!card) return { clicked: false, reason: 'card-missing' };
      card.scrollIntoView({ block: 'center', inline: 'center' });
      const target = card.querySelector('.bind-subject-dialog__item-checkbox')
        || card.querySelector('button, [role="button"], [tabindex]')
        || card;
      target.click();
      return {
        clicked: true,
        name: String(card.querySelector('.bind-subject-dialog__item-name')?.textContent || '').replace(/\s+/g, ' ').trim(),
        avatarSrc: String(card.querySelector('img')?.src || ''),
        elementId: card.getAttribute('data-element-id') || card.dataset?.elementId || card.getAttribute('data-id') || card.dataset?.id || ''
      };
    }, { index: match.index });
    if (!clickResult.clicked) {
      await closeKlingFacialElementPanels(page);
      continue;
    }
    await wait(500);
    await page.evaluate(() => {
      document.querySelector('.bind-subject-dialog .bind-subject-dialog__title svg')
        ?.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, composed: true }));
    }).catch(() => {});
    const boundDeadline = Date.now() + 15000;
    while (Date.now() < boundDeadline) {
      const bound = await page.evaluate(expectedSrc => {
        const boundImage = document.querySelector(
          '.bind-subject__button img, .bind-subject__button .avatar img, .bind-subject__button .subject-avatar img'
        );
        return {
          hasBoundImage: Boolean(boundImage),
          boundSrc: String(boundImage?.src || ''),
          matches: Boolean(boundImage?.src && expectedSrc && boundImage.src === expectedSrc)
        };
      }, clickResult.avatarSrc || match.avatarSrc).catch(() => ({ hasBoundImage: false, matches: false }));
      if (bound.matches || (bound.hasBoundImage && !clickResult.avatarSrc && !match.avatarSrc)) {
        await closeKlingFacialElementPanels(page);
        return {
          savedAvatarId: saved.id,
          displayName: saved.displayName,
          elementId: saved.elementId || clickResult.elementId || match.dataValues?.[0] || '',
          elementName: saved.elementName || clickResult.name || match.name || query,
          avatarSrc: clickResult.avatarSrc || match.avatarSrc || bound.boundSrc || '',
          query,
          selectedFromDom: true,
          createdNewElement: false
        };
      }
      await wait(400);
    }
    await closeKlingFacialElementPanels(page);
  }
  throw new Error('Kling element not found');
}

async function isKlingSavedElementStillBound(page) {
  return page.evaluate(() => {
    const boundImage = document.querySelector(
      '.bind-subject__button img, .bind-subject__button .avatar img, .bind-subject__button .subject-avatar img'
    );
    const bindButton = document.querySelector('.bind-subject__button');
    const text = String(bindButton?.innerText || bindButton?.textContent || '').replace(/\s+/g, ' ').trim();
    return Boolean(boundImage || (bindButton && !/Bind Facial Element|Add/i.test(text)));
  }).catch(() => false);
}

async function captureKlingGenerationCards(page, preferredWorkId = '') {
  const snapshot = await page.evaluate((preferredWorkId) => {
    const clean = value => String(value || '').replace(/\s+/g, ' ').trim();
    const cards = Array.from(document.querySelectorAll('.creation-stream-item'))
      .filter(card => /Motion Control/i.test(String(card.textContent || '')));
    const items = cards.map((card, index) => {
      const item = card.querySelector('.item-container[data-work-id]');
      const workId = item?.getAttribute('data-work-id') || '';
      const video = card.querySelector('.video-container video');
      const text = clean(card.textContent).slice(0, 800);
      const html = String(card.outerHTML || '').slice(0, 180000);
      const pending = /queueing|creating|estimated wait|generating/i.test(text);
      return {
        index,
        workId,
        complete: Boolean(item && video && !pending),
        hasVideo: Boolean(video),
        text,
        html
      };
    });
    const preferred = items.find(item => preferredWorkId && item.workId === preferredWorkId)
      || items.find(item => item.complete)
      || items[items.length - 1]
      || null;
    return { capturedAt: Date.now(), preferredWorkId, count: items.length, preferred, items: items.slice(-12) };
  }, String(preferredWorkId || '')).catch(error => ({ capturedAt: Date.now(), preferredWorkId: String(preferredWorkId || ''), count: 0, error: error?.message || String(error), items: [] }));
  return snapshot;
}

function persistKlingGenerationCardSnapshot(job, snapshot = null, label = 'generation') {
  if (!job?.sourcePath || !snapshot) return snapshot;
  const workspace = path.dirname(job.sourcePath);
  fs.mkdirSync(workspace, { recursive: true });
  const preferred = snapshot.preferred || snapshot.items?.[snapshot.items.length - 1] || null;
  const stamp = new Date(Date.now()).toISOString().replace(/[:.]/g, '-');
  const base = safeFileName(`kling-${label}-${preferred?.workId || snapshot.preferredWorkId || stamp}`) || `kling-${label}`;
  const cardsDir = path.join(workspace, `${base}-cards`);
  const writeCardHtml = (item, index, suffix = '') => {
    if (!item?.html) return '';
    fs.mkdirSync(cardsDir, { recursive: true });
    const itemBase = safeFileName(`${String(index + 1).padStart(2, '0')}-${item.workId || 'card'}${suffix}`) || `${index + 1}-card`;
    const itemPath = path.join(cardsDir, `${itemBase}.html`);
    fs.writeFileSync(itemPath, item.html, 'utf8');
    return itemPath;
  };
  const itemHtmlPaths = new Map();
  (snapshot.items || []).forEach((item, index) => {
    const itemPath = writeCardHtml(item, index);
    if (itemPath) itemHtmlPaths.set(item, itemPath);
  });
  let htmlPath = preferred ? itemHtmlPaths.get(preferred) || '' : '';
  if (!htmlPath && preferred?.html) htmlPath = writeCardHtml(preferred, snapshot.items?.length || 0, '-preferred');
  const lightSnapshot = {
    ...snapshot,
    cardsDir: fs.existsSync(cardsDir) ? cardsDir : '',
    preferred: preferred ? { ...preferred, html: undefined, htmlPath } : null,
    items: (snapshot.items || []).map(item => ({
      ...item,
      htmlPath: itemHtmlPaths.get(item) || '',
      html: undefined
    }))
  };
  const jsonPath = path.join(workspace, `${base}.json`);
  writeJsonFile(jsonPath, lightSnapshot);
  return { ...lightSnapshot, htmlPath, jsonPath };
}

async function ensureKlingFacialElementBound(page, elementName) {
  const expectedName = String(elementName || '').trim();
  if (!expectedName) throw new Error('Kling facial-element binding requires the generated element name.');
  for (let attempt = 1; attempt <= 3; attempt += 1) {
    await dismissKlingAuthenticatedSessionPopups(page);
    await closeKlingFacialElementPanels(page);
    const bindButton = page.locator('.bind-subject__button').first();
    if (!(await bindButton.count())) throw new Error('Kling Bind Facial Element control was not found.');
    await bindButton.click();
    const libraryDeadline = Date.now() + 15000;
    while (Date.now() < libraryDeadline) {
      if (await page.locator('.bind-subject-dialog__search input[placeholder="Search by element name"]').count()) break;
      await wait(350);
    }
    const searchInput = page.locator('.bind-subject-dialog__search input[placeholder="Search by element name"]').first();
    if (!(await searchInput.count())) {
      if (attempt < 3) {
        await wait(1500);
        continue;
      }
      throw new Error('Kling facial-element library did not expose its search input.');
    }
    await searchInput.fill(expectedName);
    const cardDeadline = Date.now() + 20000;
    let cardIndex = -1;
    let expectedAvatarSrc = '';
    let cardSelection = null;
    while (Date.now() < cardDeadline) {
      const match = await page.evaluate(name => {
        const normalize = value => String(value || '').replace(/\s+/g, ' ').trim();
        const cards = Array.from(document.querySelectorAll(
          '.bind-subject-dialog__item:not(.bind-subject-dialog__item--create)'
        ));
        const index = cards.findIndex(card => normalize(
          card.querySelector('.bind-subject-dialog__item-name')?.textContent
        ) === name);
        const card = index >= 0 ? cards[index] : null;
        const avatarSrc = String(card?.querySelector('img')?.src || '');
        const checkbox = card?.querySelector('.bind-subject-dialog__item-checkbox');
        const checkboxStyle = checkbox ? getComputedStyle(checkbox) : null;
        const checkUse = checkbox?.querySelector('use');
        const checkIcon = String(
          checkUse?.getAttribute('xlink:href') || checkUse?.getAttribute('href') || ''
        );
        const boundImage = document.querySelector(
          '.bind-subject__button img, .bind-subject__button .avatar img, .bind-subject__button .subject-avatar img'
        );
        const boundSrc = String(boundImage?.src || '');
        const checkboxVisible = Boolean(
          checkbox
          && checkboxStyle?.display !== 'none'
          && checkboxStyle?.visibility !== 'hidden'
          && checkbox.getBoundingClientRect().width > 0
        );
        const visuallySelected = Boolean(
          card
          && (
            checkboxVisible
            || /checked-true|selected|active/i.test(checkIcon)
            || card.getAttribute('aria-selected') === 'true'
            || card.getAttribute('aria-checked') === 'true'
            || /(?:^|\s)(?:is-)?(?:selected|checked|active)(?:\s|$)/i.test(String(card.className || ''))
          )
        );
        const dataValues = [
          card?.getAttribute('data-id'),
          card?.getAttribute('data-element-id'),
          card?.dataset?.id,
          card?.dataset?.elementId,
          card?.dataset?.element_id
        ].map(value => String(value || '').trim()).filter(Boolean);
        return {
          index,
          elementId: dataValues[0] || '',
          elementName: name,
          dataValues,
          avatarSrc,
          boundSrc,
          boundMatches: Boolean(avatarSrc && boundSrc && avatarSrc === boundSrc),
          visuallySelected,
          checkboxVisible,
          checkIcon,
          cardClass: String(card?.className || '')
        };
      }, expectedName);
      cardIndex = match.index;
      expectedAvatarSrc = match.avatarSrc;
      cardSelection = match;
      if (cardIndex >= 0 && expectedAvatarSrc) break;
      await wait(500);
    }
    if (cardIndex < 0 || !expectedAvatarSrc) {
      await closeKlingFacialElementPanels(page);
      if (attempt < 3) {
        await wait(2000);
        continue;
      }
      throw new Error(`Kling created facial element "${expectedName}" did not appear in the library.`);
    }
    const alreadySelected = Boolean(cardSelection?.boundMatches || cardSelection?.visuallySelected);
    const clickResult = alreadySelected ? {
      clicked: false,
      skippedAlreadySelected: true,
      reason: cardSelection.boundMatches ? 'bound-avatar-match' : 'green-check-visible',
      obstructed: false,
      hitClass: '',
      avatarSrc: expectedAvatarSrc
    } : await page.evaluate(name => {
      const normalize = value => String(value || '').replace(/\s+/g, ' ').trim();
      const cards = Array.from(document.querySelectorAll(
        '.bind-subject-dialog__item:not(.bind-subject-dialog__item--create)'
      ));
      const card = cards.find(candidate => normalize(
        candidate.querySelector('.bind-subject-dialog__item-name')?.textContent
      ) === name);
      if (!card) return { clicked: false, reason: 'card-missing' };
      const rect = card.getBoundingClientRect();
      const hit = document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2);
      const obstructed = Boolean(hit && hit !== card && !card.contains(hit));
      card.scrollIntoView({ block: 'center', inline: 'center' });
      card.click();
      return {
        clicked: true,
        obstructed,
        hitClass: String(hit?.className || ''),
        avatarSrc: String(card.querySelector('img')?.src || '')
      };
    }, expectedName);
    if (!clickResult.clicked && !clickResult.skippedAlreadySelected) {
      if (attempt < 3) continue;
      throw new Error(`FACIAL_BIND_BLOCKED: Kling could not click facial element "${expectedName}" (${clickResult.reason}).`);
    }
    await wait(500);
    await page.evaluate(() => {
      document.querySelector('.bind-subject-dialog .bind-subject-dialog__title svg')
        ?.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, composed: true }));
    });
    const boundDeadline = Date.now() + 15000;
    while (Date.now() < boundDeadline) {
      const state = await page.evaluate(expectedSrc => {
        const dialogOpen = Boolean(document.querySelector('.bind-subject-dialog'));
        const boundImage = document.querySelector(
          '.bind-subject__button img, .bind-subject__button .avatar img, .bind-subject__button .subject-avatar img'
        );
        return {
          dialogOpen,
          boundSrc: String(boundImage?.src || ''),
          matches: Boolean(boundImage?.src && expectedSrc && boundImage.src === expectedSrc)
        };
      }, expectedAvatarSrc);
      if (state.matches || alreadySelected) {
        await closeKlingFacialElementPanels(page);
        return {
          elementName: expectedName,
          elementId: cardSelection?.elementId || '',
          avatarSrc: expectedAvatarSrc,
          bindingAttempt: attempt,
          alreadySelected,
          selectionEvidence: clickResult.reason,
          checkboxVisible: Boolean(cardSelection?.checkboxVisible),
          checkIcon: String(cardSelection?.checkIcon || ''),
          obstructedTrustedClick: clickResult.obstructed,
          obstructingClass: clickResult.hitClass
        };
      }
      await wait(400);
    }
    if (attempt < 3) await wait(1500);
  }
  throw new Error(`FACIAL_BIND_BLOCKED: Kling did not bind the newly generated facial element "${expectedName}" after three attempts.`);
}

async function scrollKlingGenerationCardIntoView(page, preferredWorkId = '', maxScrolls = 12) {
  const targetWorkId = String(preferredWorkId || '').trim();
  if (!targetWorkId) return false;
  for (let attempt = 0; attempt <= maxScrolls; attempt += 1) {
    const state = await page.evaluate((targetWorkId) => {
      const clean = value => String(value || '').trim();
      const item = Array.from(document.querySelectorAll('.item-container[data-work-id]'))
        .find(candidate => clean(candidate.getAttribute('data-work-id')) === targetWorkId);
      const card = item?.closest('.creation-stream-item');
      if (card) {
        card.scrollIntoView({ block: 'center', inline: 'nearest' });
        return { found: true, y: window.scrollY };
      }
      const scroller = document.scrollingElement || document.documentElement || document.body;
      const before = scroller.scrollTop;
      scroller.scrollBy({ top: Math.max(600, Math.floor(window.innerHeight * 0.85)), behavior: 'instant' });
      return { found: false, y: scroller.scrollTop, moved: scroller.scrollTop !== before };
    }, targetWorkId).catch(() => ({ found: false, moved: false }));
    if (state?.found) {
      await wait(350);
      return true;
    }
    if (attempt > 0 && !state?.moved) break;
    await wait(500);
  }
  return false;
}

async function inspectLatestKlingGenerationCard(page, preferredWorkId = '') {
  await scrollKlingGenerationCardIntoView(page, preferredWorkId).catch(() => false);
  return page.evaluate((preferredWorkId) => {
    const cards = Array.from(document.querySelectorAll('.creation-stream-item'));
    const motionCards = cards.filter(card => /Motion Control/i.test(String(card.textContent || '')));
    const card = motionCards.find(candidate => {
      const item = candidate.querySelector('.item-container[data-work-id]');
      return preferredWorkId && item?.getAttribute('data-work-id') === preferredWorkId;
    }) || motionCards[motionCards.length - 1];
    if (!card) return { found: false, complete: false, workId: '', summary: '' };
    const item = card.querySelector('.item-container[data-work-id]');
    const video = card.querySelector('.video-container video');
    const text = String(card.textContent || '').replace(/\s+/g, ' ').trim();
    const pending = /queueing|creating|estimated wait|generating/i.test(text);
    return {
      found: true,
      complete: Boolean(item && video && !pending),
      workId: item?.getAttribute('data-work-id') || '',
      summary: text.slice(0, 500)
    };
  }, String(preferredWorkId || ''));
}

async function downloadLatestKlingGeneration(page, downloadsPath, preferredWorkId = '') {
  await scrollKlingGenerationCardIntoView(page, preferredWorkId).catch(() => false);
  const before = new Set(listDownloadedFiles(downloadsPath).map(file => file.filePath));
  const opened = await page.evaluate((preferredWorkId) => {
    const iconUse = (root, name) => Array.from(root.querySelectorAll('use'))
      .find(use => [use.getAttribute('href'), use.getAttribute('xlink:href')]
        .some(value => String(value || '') === name));
    const visible = element => {
      const rect = element.getBoundingClientRect();
      const style = getComputedStyle(element);
      return rect.width > 2 && rect.height > 2 && style.display !== 'none' && style.visibility !== 'hidden';
    };
    const cards = Array.from(document.querySelectorAll('.creation-stream-item'))
      .filter(card => /Motion Control/i.test(String(card.textContent || '')) && card.querySelector('.item-container[data-work-id]'));
    const card = cards.find(candidate => {
      const item = candidate.querySelector('.item-container[data-work-id]');
      return preferredWorkId && item?.getAttribute('data-work-id') === preferredWorkId;
    }) || cards[cards.length - 1];
    if (!card) return false;
    const use = iconUse(card, '#icon-download');
    const button = use?.closest('button, [role="button"], .el-tooltip__trigger');
    let trigger = button?.closest('[role="button"][aria-haspopup="menu"], .el-dropdown [role="button"]') || button;
    if (!trigger) {
      trigger = Array.from(card.querySelectorAll('[role="button"][aria-haspopup="menu"], button, .el-tooltip__trigger'))
        .filter(visible)
        .find(element => iconUse(element, '#icon-download') || /download/i.test(String(element.textContent || element.getAttribute('aria-label') || element.getAttribute('title') || '')));
    }
    if (!trigger) return false;
    trigger.scrollIntoView({ block: 'center', inline: 'center' });
    trigger.dispatchEvent(new MouseEvent('mouseenter', { bubbles: true, cancelable: true, composed: true }));
    trigger.dispatchEvent(new MouseEvent('mouseover', { bubbles: true, cancelable: true, composed: true }));
    trigger.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, cancelable: true, composed: true }));
    trigger.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, cancelable: true, composed: true }));
    trigger.click();
    return true;
  }, String(preferredWorkId || ''));
  if (!opened) throw new Error(preferredWorkId ? `Kling download button was not found on work ${preferredWorkId}.` : 'Kling download button was not found on the latest Motion Control card.');
  await wait(500);
  const selected = await page.evaluate(async () => {
    const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
    const clean = value => String(value || '').replace(/\s+/g, ' ').trim();
    const isChecked = element => {
      if (!element) return false;
      const input = element.matches?.('input[type="checkbox"]') ? element : element.querySelector?.('input[type="checkbox"]');
      if (input) return !!input.checked;
      const switchEl = element.matches?.('[role="switch"]') ? element : element.querySelector?.('[role="switch"]');
      if (switchEl) return String(switchEl.getAttribute('aria-checked') || '').toLowerCase() === 'true';
      return /\bis-checked\b|\bchecked\b/i.test(String(element.className || ''));
    };
    const findVisibleMenu = () => {
      const menus = Array.from(document.querySelectorAll('ul.download-dropdown[role="menu"], .download-dropdown[role="menu"]'));
      return menus.find(menu => {
        const rect = menu.getBoundingClientRect();
        const style = getComputedStyle(menu);
        const popper = menu.closest('.el-popper, .el-dropdown__popper');
        const popperStyle = popper ? getComputedStyle(popper) : null;
        return rect.width > 0
          && rect.height > 0
          && style.display !== 'none'
          && style.visibility !== 'hidden'
          && (!popperStyle || (popperStyle.display !== 'none' && popperStyle.visibility !== 'hidden'));
      });
    };
    let visibleMenu = null;
    for (let attempt = 0; attempt < 10; attempt += 1) {
      visibleMenu = findVisibleMenu();
      if (visibleMenu) break;
      await wait(200);
    }
    const root = visibleMenu || document;
    const watermarkItem = Array.from(root.querySelectorAll('li[role="menuitem"], .download-option-item-wrapper, div, label'))
      .find(item => /Without\s+Watermark/i.test(clean(item.textContent || item.innerText || '')));
    if (watermarkItem && watermarkItem.getAttribute('aria-disabled') !== 'true') {
      const switchTarget = watermarkItem.querySelector('[role="switch"], input[type="checkbox"], .el-switch, .el-switch__core')
        || watermarkItem.closest('[role="menuitem"]')
        || watermarkItem;
      if (!isChecked(watermarkItem) && !isChecked(switchTarget)) {
        switchTarget.dispatchEvent(new MouseEvent('mouseenter', { bubbles: true, cancelable: true, composed: true }));
        switchTarget.click();
        await wait(300);
      }
    }
    const videoItem = Array.from(root.querySelectorAll('.download-option-item-wrapper[role="menuitem"], li[role="menuitem"], .download-option-item-wrapper'))
      .find(item => {
        const text = clean(item.textContent || '');
        const lower = text.toLowerCase();
        return lower.includes('video') && lower.includes('mp4') && !/Before\s*&\s*After/i.test(text);
      });
    if (!videoItem || videoItem.getAttribute('aria-disabled') === 'true') return { selected: false, watermarkFound: Boolean(watermarkItem) };
    videoItem.scrollIntoView({ block: 'center', inline: 'center' });
    videoItem.dispatchEvent(new MouseEvent('mouseenter', { bubbles: true, cancelable: true, composed: true }));
    const rect = videoItem.getBoundingClientRect();
    return {
      selected: true,
      click: { x: Math.round(rect.left + rect.width / 2), y: Math.round(rect.top + rect.height / 2) },
      watermarkFound: Boolean(watermarkItem),
      watermarkChecked: watermarkItem ? isChecked(watermarkItem) : null
    };
  });
  if (!selected?.selected) throw new Error('Kling Video MP4 download menu item was not found.');
  if (selected.click && typeof page.click === 'function') {
    await page.click(selected.click.x, selected.click.y);
  } else {
    await page.evaluate(() => {
      const clean = value => String(value || '').replace(/\s+/g, ' ').trim().toLowerCase();
      const videoItem = Array.from(document.querySelectorAll('.download-option-item-wrapper[role="menuitem"], li[role="menuitem"], .download-option-item-wrapper'))
        .find(item => {
          const text = clean(item.textContent || '');
          return text.includes('video') && text.includes('mp4') && !/before\s*&\s*after/i.test(text);
        });
      videoItem?.click?.();
    }).catch(() => {});
  }
  return waitForKlingDownload(downloadsPath, before);
}

async function uploadThroughInterceptedFileChooser(stagehand, page, filePath, clickInstruction) {
  if (!filePath || !fs.existsSync(filePath)) throw new Error(`Upload file is unavailable: ${filePath}`);
  const targets = await stagehand.context.conn.getTargets();
  const pageUrl = String(page.url() || '');
  const target = targets.find(item => item.type === 'page' && item.url === pageUrl)
    || targets.find(item => item.type === 'page' && pageUrl && item.url.startsWith(pageUrl.split('?')[0]))
    || targets.find(item => item.type === 'page');
  if (!target) throw new Error('Could not attach to the Kling page for file upload.');
  const session = await stagehand.context.conn.attachToTarget(target.targetId);
  let chooserHandler = null;
  try {
    await session.send('Page.enable');
    await session.send('Page.setInterceptFileChooserDialog', { enabled: true });
    const chooser = new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error('Kling did not open the expected file chooser within 15 seconds.')), 15000);
      chooserHandler = event => {
        clearTimeout(timer);
        resolve(event);
      };
      session.on('Page.fileChooserOpened', chooserHandler);
    });
    const clicked = await page.evaluate(instruction => {
      const normalize = value => String(value || '').replace(/\s+/g, ' ').trim().toLowerCase();
      const visible = element => {
        const rect = element.getBoundingClientRect();
        const style = getComputedStyle(element);
        return rect.width > 2 && rect.height > 2 && style.display !== 'none' && style.visibility !== 'hidden' && style.pointerEvents !== 'none';
      };
      let pattern = '';
      if (/Add video of character actions/i.test(instruction)) pattern = 'add video of character actions to mimic';
      else if (/Add Character image/i.test(instruction)) pattern = 'add character image';
      else if (/Add additional angles/i.test(instruction)) pattern = 'add additional angles';
      if (!pattern) return false;
      const candidates = Array.from(document.querySelectorAll('button, [role="button"], [tabindex], div'))
        .filter(element => visible(element) && normalize(element.innerText || element.textContent).includes(pattern))
        .sort((left, right) => {
          const leftRect = left.getBoundingClientRect();
          const rightRect = right.getBoundingClientRect();
          return leftRect.width * leftRect.height - rightRect.width * rightRect.height;
        });
      const control = candidates[0];
      if (!control) return false;
      control.scrollIntoView({ block: 'center', inline: 'center' });
      control.click();
      return true;
    }, clickInstruction);
    if (!clicked) throw new Error(`Kling upload control was not found for: ${clickInstruction}`);
    const event = await chooser;
    await session.send('DOM.setFileInputFiles', { files: [filePath], backendNodeId: event.backendNodeId });
    await wait(800);
  } finally {
    if (chooserHandler) session.off('Page.fileChooserOpened', chooserHandler);
    await session.send('Page.setInterceptFileChooserDialog', { enabled: false }).catch(() => {});
    await session.close().catch(() => {});
  }
}

async function uploadKlingPrimaryReferenceImage(stagehand, page, filePath) {
  if (!filePath || !fs.existsSync(filePath)) throw new Error(`Upload file is unavailable: ${filePath}`);
  await openKlingPrimaryReferenceImageChooser(page);
  const input = page.locator('.main-reference input.el-upload__input[type="file"][accept*=".jpg"]').first();
  if (!(await input.count())) {
    throw new Error('Kling frontal-image input was not found after clicking Add Image.');
  }
  await input.setInputFiles(filePath);
  const deadline = Date.now() + 30000;
  while (Date.now() < deadline) {
    const ready = await page.evaluate(() => {
      const reference = document.querySelector('.main-reference');
      if (!reference) return false;
      const uploading = reference.querySelector('.uploading');
      const uploadingVisible = uploading && getComputedStyle(uploading).display !== 'none';
      const result = reference.querySelector('.upload-result img, .subject-upload-item-result img, img[src*="kimg"]');
      return !uploadingVisible && Boolean(result);
    });
    if (ready) return;
    await wait(400);
  }
  throw new Error('Kling did not finish the frontal-image upload within 30 seconds.');
}

async function clearKlingMotionUploadInputs(page, onStep = async () => {}, { clearVideo = true, clearImage = true } = {}) {
  await onStep(clearImage ? 'clearing_previous_motion_inputs' : 'clearing_previous_motion_video');
  const wrappers = await page.evaluate(options => {
    const selectors = [
      options.clearVideo ? '.motion-video-upload-wrapper' : '',
      options.clearImage ? '.human-image-upload-wrapper' : ''
    ].filter(Boolean);
    return selectors.flatMap(selector => Array.from(document.querySelectorAll(selector)).map(wrapper => {
    wrapper.scrollIntoView({ block: 'center', inline: 'center' });
    const hoverTarget = wrapper.querySelector('.result, video, img.preview-background, img:not(.effect-wrapper)') || wrapper;
    const rect = hoverTarget.getBoundingClientRect();
    const wrapperRect = wrapper.getBoundingClientRect();
    return {
      selector,
      index: Array.from(document.querySelectorAll(selector)).indexOf(wrapper),
      wrapper: String(wrapper.className || ''),
      hasUpload: Boolean(wrapper.querySelector('.result img, .result video, video, img.preview-background')),
      x: Math.round(rect.left + rect.width / 2),
      y: Math.round(rect.top + Math.min(Math.max(20, rect.height / 2), Math.max(20, rect.height - 12))),
      fallbackX: Math.round(wrapperRect.left + wrapperRect.width / 2),
      fallbackY: Math.round(wrapperRect.top + Math.min(28, Math.max(18, wrapperRect.height / 3))),
      toolbarX: Math.round(wrapperRect.right - 24),
      toolbarY: Math.round(wrapperRect.top + 24)
    };
    }));
  }, { clearVideo, clearImage }).catch(() => []);
  const clicked = [];
  for (const target of wrappers) {
    if (!target?.hasUpload) {
      clicked.push({ wrapper: target?.wrapper || '', clicked: false, reason: 'empty' });
      continue;
    }
    await page.mouse?.move?.(target.x || target.fallbackX, target.y || target.fallbackY).catch(() => {});
    await wait(120);
    await page.mouse?.move?.(target.toolbarX || target.x || target.fallbackX, target.toolbarY || target.y || target.fallbackY).catch(() => {});
    await wait(250);
    let result = await page.evaluate(target => {
      const wrapper = Array.from(document.querySelectorAll(target.selector))[target.index];
      if (!wrapper) return { clicked: false, reason: 'wrapper-missing' };
      for (const type of ['mouseenter', 'mouseover', 'mousemove']) {
        wrapper.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, composed: true }));
      }
      const visible = element => {
        const rect = element.getBoundingClientRect();
        const style = getComputedStyle(element);
        return rect.width > 2 && rect.height > 2 && style.display !== 'none' && style.visibility !== 'hidden';
      };
      const wrapperRect = wrapper.getBoundingClientRect();
      const trashPathPattern = /M8\.23328 1\.40002|L6\.62687 3\.90002|V17\.5C/i;
      const isDeleteControl = element => {
        const label = `${element.getAttribute('aria-label') || ''} ${element.getAttribute('title') || ''} ${element.className || ''}`;
        const useValues = Array.from(element.querySelectorAll('use'))
          .flatMap(use => [use.getAttribute('href'), use.getAttribute('xlink:href')])
          .filter(Boolean);
        const pathText = Array.from(element.querySelectorAll('path'))
          .map(path => path.getAttribute('d') || '')
          .join(' ');
        return useValues.includes('#icon-delete') || /delete|trash|remove/i.test(label) || trashPathPattern.test(pathText);
      };
      const deleteUse = Array.from(wrapper.querySelectorAll('use'))
        .filter(use => [use.getAttribute('href'), use.getAttribute('xlink:href')]
          .some(value => String(value || '') === '#icon-delete'))
        .pop();
      let deleteControl = deleteUse?.closest('a, button, [role="button"], [tabindex]');
      if (!deleteControl) {
        deleteControl = Array.from(wrapper.querySelectorAll('a, button, [role="button"], [tabindex], .el-tooltip__trigger'))
          .filter(element => visible(element) && isDeleteControl(element))
          .sort((left, right) => right.getBoundingClientRect().right - left.getBoundingClientRect().right)[0];
      }
      if (!deleteControl) {
        deleteControl = Array.from(wrapper.querySelectorAll('a, button, [role="button"], [tabindex], .el-tooltip__trigger'))
          .filter(element => {
            if (!visible(element)) return false;
            const rect = element.getBoundingClientRect();
            const isTopToolbar = rect.top <= wrapperRect.top + 72 && rect.right >= wrapperRect.right - 96;
            return isTopToolbar && Array.from(element.querySelectorAll('path')).some(path => trashPathPattern.test(path.getAttribute('d') || ''));
          })
          .sort((left, right) => right.getBoundingClientRect().right - left.getBoundingClientRect().right)[0];
      }
      if (!deleteControl) return { clicked: false, reason: 'delete-missing', wrapper: String(wrapper.className || '') };
      deleteControl.dispatchEvent(new MouseEvent('mouseenter', { bubbles: true, cancelable: true, composed: true }));
      deleteControl.click();
      return { clicked: true, wrapper: String(wrapper.className || '') };
    }, target).catch(error => ({ clicked: false, reason: error?.message || String(error), wrapper: target.wrapper }));
    if (!result.clicked && /motion-video-upload-wrapper/.test(String(target.wrapper || ''))) {
      await page.mouse?.move?.(target.toolbarX, target.toolbarY).catch(() => {});
      await wait(120);
      await page.mouse?.click?.(target.toolbarX, target.toolbarY).catch(() => {});
      await wait(500);
      const cleared = await page.evaluate(() => {
        const wrapper = document.querySelector('.motion-video-upload-wrapper');
        if (!wrapper) return false;
        const uploading = Array.from(wrapper.querySelectorAll('.uploading'))
          .some(element => getComputedStyle(element).display !== 'none');
        const hasResult = Boolean(wrapper.querySelector('.result video, video, .upload__placeholder__result'));
        const hasPlaceholder = /Add video of character actions/i.test(String(wrapper.textContent || ''));
        return !uploading && (hasPlaceholder || !hasResult);
      }).catch(() => false);
      result = cleared
        ? { clicked: true, wrapper: target.wrapper, fallback: 'coordinate_video_trash' }
        : { ...result, fallback: 'coordinate_video_trash_failed' };
    }
    clicked.push(result);
    if (result.clicked) await wait(400);
  }
  if (!clicked.some(item => item.clicked)) return clicked;
  const deadline = Date.now() + 12000;
  while (Date.now() < deadline) {
    const state = await page.evaluate(() => {
      const countReady = selector => {
        const wrapper = document.querySelector(selector);
        if (!wrapper) return { exists: false, hasResult: false, hasPlaceholder: false };
        const hasResult = Boolean(wrapper.querySelector('.result img, .result video, video, img.preview-background'));
        const hasPlaceholder = /Add video of character actions|Add character image/i.test(String(wrapper.textContent || ''));
        const uploading = Array.from(wrapper.querySelectorAll('.uploading'))
          .some(element => getComputedStyle(element).display !== 'none');
        return { exists: true, hasResult, hasPlaceholder, uploading };
      };
      return {
        video: countReady('.motion-video-upload-wrapper'),
        image: countReady('.human-image-upload-wrapper')
      };
    }).catch(() => null);
    if (!state) break;
    const videoReady = !state.video.exists || (!state.video.uploading && (state.video.hasPlaceholder || !state.video.hasResult));
      const imageReady = !clearImage || !state.image.exists || (!state.image.uploading && (state.image.hasPlaceholder || !state.image.hasResult));
    if (videoReady && imageReady) break;
    await wait(350);
  }
  await wait(500);
  return clicked;
}

async function positionKlingMultiShotRows(page, position) {
  return page.evaluate(targetPosition => {
    const visible = element => {
      const rect = element.getBoundingClientRect();
      const style = getComputedStyle(element);
      return rect.width > 300 && rect.height > 250 && style.display !== 'none' && style.visibility !== 'hidden';
    };
    const right = document.querySelector('.subject-create-complete-right');
    const rows = Array.from(document.querySelectorAll('.subject-create-complete-right .complete-box .complete-item'));
    const explicitCandidates = [
      document.querySelector('.subject-create-complete-right .complete-default-box'),
      document.querySelector('.subject-create-complete-right .complete-box')?.parentElement,
      right
    ].filter(Boolean);
    const scrollables = Array.from(new Set([...explicitCandidates, ...document.querySelectorAll('div')])).filter(element => {
      if (!visible(element) || element.scrollHeight <= element.clientHeight + 8) return false;
      const ancestorText = String(element.closest('[role="dialog"]')?.innerText || element.parentElement?.parentElement?.parentElement?.parentElement?.innerText || '');
      return /AI Multi-Shot/i.test(ancestorText) && element.querySelectorAll('.complete-item').length >= 2;
    });
    const rowsBox = scrollables.sort((left, right) => {
      const score = element => element.querySelectorAll('img').length * 1000 + element.querySelectorAll('input[type="checkbox"], [role="checkbox"]').length * 500 - element.clientWidth * element.clientHeight / 10000;
      return score(right) - score(left);
    })[0];
    if (!rowsBox) {
      const firstRect = rows[0]?.getBoundingClientRect();
      const lastRect = rows[rows.length - 1]?.getBoundingClientRect();
      return {
        found: false,
        rowCount: rows.length,
        allRowsVisible: Boolean(firstRect && lastRect && firstRect.top >= 0 && lastRect.bottom <= innerHeight)
      };
    }
    const before = rowsBox.scrollTop;
    const maxScrollTop = Math.max(0, rowsBox.scrollHeight - rowsBox.clientHeight);
    rowsBox.scrollTop = targetPosition === 'bottom' ? maxScrollTop : 0;
    const firstRect = rows[0]?.getBoundingClientRect();
    const lastRect = rows[rows.length - 1]?.getBoundingClientRect();
    return {
      found: true,
      rowCount: rows.length,
      before,
      after: rowsBox.scrollTop,
      maxScrollTop,
      scrollHeight: rowsBox.scrollHeight,
      clientHeight: rowsBox.clientHeight,
      firstRowTop: firstRect?.top ?? null,
      lastRowBottom: lastRect?.bottom ?? null
    };
  }, position);
}

async function chooseBestKlingMultiShotRow(page) {
  const topPosition = await positionKlingMultiShotRows(page, 'top');
  const availableRowCount = Math.max(
    Number(topPosition?.rowCount || 0),
    Number((await page.evaluate(() => document.querySelectorAll(
      '.subject-create-complete-right .complete-box .complete-item'
    ).length)) || 0)
  );
  if (availableRowCount < 1) throw new Error('Kling Multi-Shot did not expose any candidate rows to judge.');
  await wait(800);
  const topScreenshot = await page.screenshot({ type: 'png' });
  const bottomPosition = await positionKlingMultiShotRows(page, 'bottom');
  await wait(800);
  const candidateBottomScreenshot = await page.screenshot({ type: 'png' });
  const topHash = crypto.createHash('sha256').update(topScreenshot).digest('hex');
  const bottomHash = crypto.createHash('sha256').update(candidateBottomScreenshot).digest('hex');
  const actuallyScrolled = Boolean(
    bottomPosition.found
    && bottomPosition.maxScrollTop > 8
    && bottomPosition.after > 8
    && bottomPosition.after !== topPosition.after
  );
  if (!bottomPosition.found && !bottomPosition.allRowsVisible) {
    throw new Error(`Kling Multi-Shot lower rows are cut off, but no valid rows scroll container was found (${JSON.stringify(bottomPosition)}).`);
  }
  if (bottomPosition.found && bottomPosition.maxScrollTop > 8 && !actuallyScrolled) {
    throw new Error(`Kling Multi-Shot rows did not actually scroll to the bottom (${JSON.stringify({ topPosition, bottomPosition })}).`);
  }
  if (actuallyScrolled && topHash === bottomHash) {
    throw new Error('Kling Multi-Shot top and bottom screenshots were identical after verified scrolling.');
  }
  const bottomScreenshot = actuallyScrolled ? candidateBottomScreenshot : null;
  const automationSettings = readJsonFile(automationSettingsPath(), {});
  const scrollContext = bottomScreenshot
    ? `The second image is a distinct screenshot captured after the rows box actually scrolled from ${topPosition.after ?? 0}px to ${bottomPosition.after}px, exposing the lower/final rows.`
    : 'All candidate rows fit in the first viewport, so no distinct lower screenshot was required.';
  const judgePrompt = fillPromptTemplate(
    automationSettings.klingMultiShotJudgePrompt || DEFAULT_KLING_MULTISHOT_JUDGE_PROMPT,
    { availableRowCount, scrollContext }
  );
  const openAiPayload = {
      model: 'gpt-5.4-mini',
      reasoning: { effort: 'low' },
      input: [{
        role: 'user',
        content: [
          { type: 'input_text', text: judgePrompt },
          { type: 'input_image', image_url: `data:image/png;base64,${topScreenshot.toString('base64')}` },
          ...(bottomScreenshot ? [{ type: 'input_image', image_url: `data:image/png;base64,${bottomScreenshot.toString('base64')}` }] : [])
        ]
      }],
      text: {
        format: {
          type: 'json_schema',
          name: 'kling_multishot_row',
          strict: true,
          schema: {
            type: 'object',
            additionalProperties: false,
            required: ['rowNumber', 'summary'],
            properties: { rowNumber: { type: 'integer', minimum: 1, maximum: availableRowCount }, summary: { type: 'string' } }
          }
        }
      }
    };
  const klingJudgeKey = crypto.createHash('sha256')
    .update(JSON.stringify({ availableRowCount, judgePrompt, topHash, bottomHash: bottomScreenshot ? bottomHash : '' }))
    .digest('hex');
  const json = await runDeduplicatedOpenAiResponse(openAiPayload, { purpose: 'kling_multishot_judge', dedupeKey: klingJudgeKey });
  const outputText = (json.output || []).flatMap(item => item.content || []).map(item => item.text || '').join('');
  await positionKlingMultiShotRows(page, 'top');
  const selection = JSON.parse(outputText);
  if (!Number.isInteger(selection.rowNumber) || selection.rowNumber < 1 || selection.rowNumber > availableRowCount) {
    throw new Error(`OpenAI selected invalid Kling Multi-Shot row ${selection.rowNumber}; available rows: ${availableRowCount}.`);
  }
  return {
    ...selection,
    visionCapture: {
      imagesSent: bottomScreenshot ? 2 : 1,
      topHash,
      bottomHash: bottomScreenshot ? bottomHash : null,
      topPosition,
      bottomPosition,
      actuallyScrolled
    }
  };
}

async function uploadKlingMotionInputs(stagehand, page, finalImagePath, sourceVideoPath, onStep = async () => {}, { preserveCharacterImage = false } = {}) {
  await page.bringToFront?.().catch(() => {});
  await dismissKlingAuthenticatedSessionPopups(page);
  await verifyKlingAuthenticatedSession(page);
  const deadline = Date.now() + 60000;
  while (Date.now() < deadline) {
    const counts = await page.evaluate(() => ({
      videos: document.querySelectorAll('input.el-upload__input[type="file"][accept*=".mp4"]').length,
      images: document.querySelectorAll('input.el-upload__input[type="file"][accept*=".jpg"]').length
    }));
    if (counts.videos > 0 && counts.images > 0) break;
    await dismissKlingAuthenticatedSessionPopups(page);
    await wait(500);
  }
  const existingCharacterImageReady = preserveCharacterImage && await page.evaluate(() => {
    const wrapper = document.querySelector('.human-image-upload-wrapper');
    if (!wrapper) return false;
    const uploading = Array.from(wrapper.querySelectorAll('.uploading'))
      .some(element => getComputedStyle(element).display !== 'none');
    return !uploading && Boolean(wrapper.querySelector('.result img, img.preview-background'));
  }).catch(() => false);
  const directMotionReplace = preserveCharacterImage && existingCharacterImageReady;
  if (directMotionReplace) {
    await onStep('replacing_motion_video_in_avatar_lane');
  } else {
    await clearKlingMotionUploadInputs(page, onStep, { clearVideo: true, clearImage: !existingCharacterImageReady });
  }
  const videoInput = page.locator('input.el-upload__input[type="file"][accept*=".mp4"]').first();
  const imageInput = page.locator('input.el-upload__input[type="file"][accept*=".jpg"]').first();
  if (!(await videoInput.count())) throw new Error('Kling motion-video input was not found by accept=".mp4,.mov".');
  if (!(await imageInput.count())) throw new Error('Kling character-image input was not found by accept=".jpg,.jpeg,.png".');
  const sourceVideoName = path.basename(sourceVideoPath);
  const finalImageName = path.basename(finalImagePath);
  const setUploadFileWithRetries = async (locator, filePath, label) => {
    let lastError = null;
    for (let attempt = 1; attempt <= 3; attempt += 1) {
      try {
        await onStep(`${label}_set_file_attempt_${attempt}`);
        await locator.setInputFiles(filePath);
        return;
      } catch (error) {
        lastError = error;
        if (attempt < 3) await wait(1200 * attempt);
      }
    }
    throw new Error(`${label} upload input failed after 3 attempt(s): ${lastError?.message || lastError}`);
  };
  await setUploadFileWithRetries(videoInput, sourceVideoPath, 'motion_video');
  if (directMotionReplace) await wait(2500);
  if (!existingCharacterImageReady) await setUploadFileWithRetries(imageInput, finalImagePath, 'character_image');
  const inspectUploadState = async () => page.evaluate(({ sourceVideoName, finalImageName, existingCharacterImageReady }) => {
    const visible = element => {
      if (!element) return false;
      const rect = element.getBoundingClientRect();
      const style = getComputedStyle(element);
      return rect.width > 1 && rect.height > 1 && style.display !== 'none' && style.visibility !== 'hidden';
    };
    const slotForInput = input => {
      let root = input;
      for (let index = 0; index < 7 && root?.parentElement; index += 1) {
        root = root.parentElement;
        const text = String(root.textContent || '');
        const hasResult = Boolean(root.querySelector('.upload__placeholder__result, .el-upload-list__item, .result, .preview-background, video, img'));
        const hasUploading = Array.from(root.querySelectorAll('.uploading, .el-loading-mask, .is-loading, [class*="uploading"], [class*="loading"]')).some(visible);
        if (hasResult || hasUploading || /upload|replace|drag|drop|mp4|mov|jpg|png|jpeg/i.test(text)) {
          return { root, text: text.replace(/\s+/g, ' ').trim().slice(0, 500), hasResult, hasUploading };
        }
      }
      return { root: input.parentElement || input, text: '', hasResult: false, hasUploading: false };
    };
    const fileNames = input => Array.from(input?.files || []).map(file => file.name);
    const videoInput = document.querySelector('input.el-upload__input[type="file"][accept*=".mp4"]');
    const imageInput = document.querySelector('input.el-upload__input[type="file"][accept*=".jpg"]');
    const videoSlot = slotForInput(videoInput);
    const imageSlot = slotForInput(imageInput);
    const globalUploading = Array.from(document.querySelectorAll('.uploading, .el-loading-mask, .is-loading, [class*="uploading"], [class*="loading"]')).some(visible);
    const bindReady = Boolean(document.querySelector('.bind-subject__button'));
    const boundElement = Boolean(document.querySelector('.bind-subject__button img, .bind-subject__button .avatar, .bind-subject__button .subject-avatar'));
    const videoFiles = fileNames(videoInput);
    const imageFiles = fileNames(imageInput);
    const videoNamePresent = videoFiles.some(name => name === sourceVideoName) || videoSlot.text.includes(sourceVideoName);
    const imageNamePresent = imageFiles.some(name => name === finalImageName) || imageSlot.text.includes(finalImageName);
    return {
      bindReady,
      boundElement,
      globalUploading,
      video: {
        files: videoFiles,
        namePresent: videoNamePresent,
        hasResult: videoSlot.hasResult,
        hasUploading: videoSlot.hasUploading,
        text: videoSlot.text
      },
      image: {
        files: imageFiles,
        namePresent: imageNamePresent,
        hasResult: imageSlot.hasResult,
        hasUploading: imageSlot.hasUploading,
        preservedExisting: !!existingCharacterImageReady,
        text: imageSlot.text
      }
    };
  }, { sourceVideoName, finalImageName, existingCharacterImageReady });
  const readyDeadline = Date.now() + 120000;
  let lastState = null;
  const minReadyAt = Date.now() + (directMotionReplace ? 6500 : 2500);
  while (Date.now() < readyDeadline) {
    await dismissKlingAuthenticatedSessionPopups(page);
    const state = await inspectUploadState().catch(() => ({
      bindReady: false,
      globalUploading: true,
      video: { files: [], namePresent: false, hasResult: false, hasUploading: true, text: '' },
      image: { files: [], namePresent: false, hasResult: false, hasUploading: true, preservedExisting: false, text: '' }
    }));
    lastState = state;
    const videoAccepted = state.video.namePresent || state.video.hasResult || state.video.files.length > 0;
    const imageAccepted = existingCharacterImageReady || state.image.namePresent || state.image.hasResult || state.image.files.length > 0;
    if (Date.now() >= minReadyAt && state.bindReady && videoAccepted && imageAccepted && !state.video.hasUploading && !state.image.hasUploading) return;
    await wait(500);
  }
  throw new Error(`Kling did not finish processing the motion video and character image within 120 seconds. Last upload state: ${JSON.stringify(lastState || {})}`);
}

async function uploadKlingMotionInputsWithRecovery(stagehand, page, finalImagePath, sourceVideoPath, onStep = async () => {}, { attempts = 3, preserveCharacterImage = false } = {}) {
  let lastError = null;
  for (let attempt = 1; attempt <= attempts; attempt += 1) {
    try {
      await onStep(`attempt_${attempt}_uploading_motion_inputs`);
      await page.bringToFront?.().catch(() => {});
      await uploadKlingMotionInputs(stagehand, page, finalImagePath, sourceVideoPath, onStep, { preserveCharacterImage });
      return { attempt };
    } catch (error) {
      lastError = error;
      if (attempt >= attempts) break;
      await onStep(`attempt_${attempt}_recovering_motion_upload`);
      await hardRefreshKlingMotionControl(page).catch(() => {});
      await cleanupKlingBlankTabs(stagehand, { keepPage: page, reason: 'recover_motion_upload' }).catch(() => {});
      await wait(1200);
    }
  }
  throw lastError || new Error('Kling motion upload failed.');
}

async function waitForKlingMotionControlShell(page, timeoutMs = 45000) {
  const deadline = Date.now() + timeoutMs;
  let lastState = null;
  while (Date.now() < deadline) {
    lastState = await page.evaluate(() => {
      const text = String(document.body?.innerText || '');
      const hasMotionControl = Boolean(document.querySelector('.video-motion-control'));
      const hasMotionVideoInput = Boolean(document.querySelector('input.el-upload__input[type="file"][accept*=".mp4"]'));
      const hasCharacterImageInput = Boolean(document.querySelector('input.el-upload__input[type="file"][accept*=".jpg"], input.el-upload__input[type="file"][accept*=".png"], input.el-upload__input[type="file"][accept*="image"]'));
      return {
        ready: hasMotionControl || (hasMotionVideoInput && hasCharacterImageInput) || /Motion Control/i.test(text),
        needsLogin: Boolean(document.querySelector('.user-profile.need-login')) || /sign in|log in/i.test(text),
        hasMotionControl,
        hasMotionVideoInput,
        hasCharacterImageInput,
        textSample: text.replace(/\s+/g, ' ').slice(0, 160)
      };
    }).catch(error => ({ ready: false, error: error?.message || String(error) }));
    if (lastState?.ready) return lastState;
    await dismissKlingAuthenticatedSessionPopups(page).catch(() => {});
    await wait(500);
  }
  return lastState || { ready: false };
}

async function gotoKlingMotionControlWithRecovery(stagehand, page, motionControlUrl, onStep = async () => {}, { attempts = 3 } = {}) {
  let lastError = null;
  for (let attempt = 1; attempt <= attempts; attempt += 1) {
    try {
      await onStep(`attempt_${attempt}_loading_motion_control`);
      await page.bringToFront?.().catch(() => {});
      let navigationError = null;
      try {
        await page.goto(motionControlUrl, { waitUntil: 'commit', timeoutMs: 45000 });
      } catch (error) {
        navigationError = error;
      }
      await dismissKlingAuthenticatedSessionPopups(page).catch(() => {});
      const shellState = await waitForKlingMotionControlShell(page, navigationError ? 20000 : 45000);
      if (!shellState?.ready) {
        if (navigationError) throw navigationError;
        throw new Error(`Kling Motion Control shell was not visible after navigation (${JSON.stringify(shellState || {})}).`);
      }
      await verifyKlingAuthenticatedSession(page);
      return { attempt };
    } catch (error) {
      lastError = error;
      if (/login|authenticated|sign in/i.test(String(error?.message || error))) throw error;
      if (attempt >= attempts) break;
      await onStep(`attempt_${attempt}_recovering_page_load`);
      await cleanupKlingBlankTabs(stagehand, { keepPage: page, reason: 'recover_page_load' }).catch(() => {});
      await wait(1200);
      await page.goto?.('about:blank', { waitUntil: 'commit', timeoutMs: 15000 }).catch(() => {});
    }
  }
  throw new Error(`Kling Motion Control page did not load after ${attempts} attempt(s): ${lastError?.message || lastError || 'unknown error'}`);
}

async function createFreshKlingFacialElement({ stagehand, page, references, teethReference, elementName, finalImagePath, sourceVideoPath, dryRun = false, autoSubmit = false, onStep = async () => {} }) {
  if (!finalImagePath || !fs.existsSync(finalImagePath)) throw new Error('The selected approved face-swap is unavailable for the Kling element.');
  if (!teethReference || !fs.existsSync(teethReference)) throw new Error('Upload a Teeth / Smile Reference before starting Kling Stagehand. Auto cannot run without it.');
  for (let recoveryAttempt = 1; recoveryAttempt <= 3; recoveryAttempt += 1) {
    try {
      await uploadKlingMotionInputsWithRecovery(stagehand, page, finalImagePath, sourceVideoPath, onStep, { attempts: 3 });
      await wait(2500);
      await onStep(`attempt_${recoveryAttempt}_opening_facial_element`);
      await openKlingCreateElementDialog(page);
      await onStep(`attempt_${recoveryAttempt}_uploading_primary_reference`);
      await uploadKlingPrimaryReferenceImage(stagehand, page, finalImagePath);
      await wait(2500);
      await onStep(`attempt_${recoveryAttempt}_generating_multishot`);
      await clickKlingAiMultiShot(page);
      await waitForKlingMultiShotRows(page);
      await onStep(`attempt_${recoveryAttempt}_judging_multishot`);
      const bestRow = await chooseBestKlingMultiShotRow(page);
      await selectKlingMultiShotRowAndConfirm(page, bestRow.rowNumber);
      await wait(1800);
      await onStep(`attempt_${recoveryAttempt}_preparing_element_references`);
      await deleteKlingRearReference(page);
      const teethUploadReceipt = await uploadKlingAdditionalAngle(page, teethReference);
      const uniqueElementName = createUniqueKlingElementName(elementName);
      await configureKlingElementFields(page, uniqueElementName, teethUploadReceipt);
      await onStep(`attempt_${recoveryAttempt}_creating_facial_element`);
      await clickKlingCreateFacialElement(page);
      await wait(2500);
      let facialElementBinding;
      try {
        await onStep(`attempt_${recoveryAttempt}_binding_facial_element`);
        facialElementBinding = await ensureKlingFacialElementBound(page, uniqueElementName);
      } catch (error) {
        throw new Error(`FACIAL_BIND_BLOCKED: ${String(error?.message || error).replace(/^FACIAL_BIND_BLOCKED:\s*/i, '')}`);
      }
      if (!autoSubmit || dryRun) {
        return {
          bestRow,
          recoveryAttempt,
          dryRun: !!dryRun,
          preparedOnly: true,
          facialElementCreated: true,
          facialElementBinding,
          elementName: uniqueElementName,
          stoppedAt: 'facial_element_created_before_motion_control_generate',
          generationBlocked: !!dryRun
        };
      }
      await onStep(`attempt_${recoveryAttempt}_submitting_motion_control`);
      const submission = await clickKlingMotionControlGenerateOnce(page);
      await onStep(`attempt_${recoveryAttempt}_motion_control_submitted`);
      return {
        bestRow,
        recoveryAttempt,
        dryRun: !!dryRun,
        preparedOnly: false,
        facialElementCreated: true,
        facialElementBinding,
        elementName: uniqueElementName,
        submitted: true,
        ...submission
      };
    } catch (error) {
      if (recoveryAttempt >= 3 || /FINAL_SUBMIT|FACIAL_BIND_BLOCKED|clicked once, but no new generation card appeared|already-clicked/i.test(String(error?.message || error))) {
        throw error;
      }
      await onStep(`attempt_${recoveryAttempt}_recovering_after_error`);
      await hardRefreshKlingMotionControl(page);
      await wait(1000);
    }
  }
  throw new Error('Could not create the Kling facial element.');
}

function listJsonFiles(dir) {
  if (!fs.existsSync(dir)) return [];
  return fs.readdirSync(dir)
    .filter(name => name.toLowerCase().endsWith('.json'))
    .map(name => readJsonFile(path.join(dir, name), null))
    .filter(Boolean);
}

// Some Windows PCs render Electron as a black window because of GPU driver
// problems. Keep GPU enabled by default for canvas/webview performance, and
// allow software mode only when explicitly requested for that PC.
if (process.env.HOLEAI_DISABLE_GPU === '1') {
  app.disableHardwareAcceleration();
  app.commandLine.appendSwitch('disable-gpu-compositing');
}

// Normal source launches use the built renderer. Opt into Vite explicitly.
const isDev = !app.isPackaged && process.env.HOLEAI_DEV_SERVER === '1';

function startupLogPath() {
  try {
    return path.join(app.getPath('userData'), 'startup.log');
  } catch (_err) {
    return path.join(__dirname, 'startup.log');
  }
}

function writeStartupLog(message, error) {
  try {
    const line = `[${new Date().toISOString()}] ${message}${error ? `\n${error.stack || error.message || error}` : ''}\n`;
    fs.mkdirSync(path.dirname(startupLogPath()), { recursive: true });
    fs.appendFileSync(startupLogPath(), line);
  } catch (_err) {
    // Logging must never block launch.
  }
}

function escapeHtml(value) {
  return String(value || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

function showStartupFallback(mainWindow, title, details) {
  if (!mainWindow || mainWindow.isDestroyed?.()) {
    writeStartupLog(`Startup fallback skipped because the window was already destroyed: ${title}`, details);
    return;
  }
  const logPath = startupLogPath();
  mainWindow.loadURL(`data:text/html;charset=utf-8,${encodeURIComponent(`<!doctype html>
<html>
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>HoleA.I startup error</title>
    <style>
      body { margin: 0; min-height: 100vh; background: #02030a; color: #e5e7eb; font: 14px system-ui, -apple-system, Segoe UI, sans-serif; display: grid; place-items: center; padding: 32px; box-sizing: border-box; }
      .panel { width: min(920px, 100%); border: 1px solid #7f1d1d; background: #09090b; border-radius: 18px; padding: 24px; box-shadow: 0 24px 80px rgba(0,0,0,.35); }
      h1 { color: #f87171; margin: 0 0 12px; font-size: 22px; }
      p { color: #a1a1aa; line-height: 1.55; margin: 0 0 14px; }
      pre { white-space: pre-wrap; background: #18181b; color: #fecaca; padding: 16px; border-radius: 12px; font-size: 12px; overflow: auto; max-height: 48vh; }
      .path { color: #facc15; user-select: all; }
    </style>
  </head>
  <body>
    <section class="panel">
      <h1>${escapeHtml(title)}</h1>
      <p>HoleA.I could not finish loading on this PC. This fallback is intentional so the window does not stay black.</p>
      <p>Startup log: <span class="path">${escapeHtml(logPath)}</span></p>
      <pre>${escapeHtml(details)}</pre>
    </section>
</body>
</html>`)}`).catch(error => writeStartupLog('Startup fallback failed to load.', error));
}

function safeFileName(name) {
  return String(name || 'download')
    .replace(/[<>:"/\\|?*\x00-\x1F]/g, '-')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 160) || 'download';
}

function uniqueSavePath(dir, filename) {
  const ext = path.extname(filename);
  const base = path.basename(filename, ext) || 'download';
  let candidate = path.join(dir, filename);
  let index = 1;
  while (fs.existsSync(candidate)) {
    candidate = path.join(dir, `${base}-${index}${ext}`);
    index += 1;
  }
  return candidate;
}

function parseNetscapeCookieFile(cookiePath) {
  const cleanPath = String(cookiePath || '').trim();
  if (!cleanPath || !fs.existsSync(cleanPath)) return [];
  return String(fs.readFileSync(cleanPath, 'utf8') || '')
    .split(/\r?\n/)
    .map(line => line.trim())
    .filter(line => line && (!line.startsWith('#') || line.startsWith('#HttpOnly_')))
    .map(line => {
      const parts = line.replace(/^#HttpOnly_/, '').split('\t');
      if (parts.length < 7) return null;
      const [domain, includeSubdomains, pathPart, secure, expires, name, ...valueParts] = parts;
      const value = valueParts.join('\t');
      if (!domain || !name || value === undefined) return null;
      const expirationDate = Number(expires) || undefined;
      if (expirationDate && expirationDate * 1000 < Date.now()) return null;
      const normalizedDomain = String(domain).replace(/^\./, '');
      return {
        url: `${String(secure).toUpperCase() === 'TRUE' ? 'https' : 'http'}://${normalizedDomain}${pathPart || '/'}`,
        domain,
        path: pathPart || '/',
        secure: String(secure).toUpperCase() === 'TRUE',
        httpOnly: line.startsWith('#HttpOnly_'),
        expirationDate,
        name,
        value,
        includeSubdomains: String(includeSubdomains).toUpperCase() === 'TRUE'
      };
    })
    .filter(Boolean);
}

async function applyNetscapeCookiesToSession(targetSession, cookiePath, domainNeedles = []) {
  const needles = domainNeedles.map(value => String(value || '').toLowerCase()).filter(Boolean);
  const cookies = parseNetscapeCookieFile(cookiePath).filter(cookie => {
    const domain = String(cookie.domain || '').toLowerCase();
    return needles.length === 0 || needles.some(needle => domain.includes(needle));
  });
  for (const cookie of cookies) {
    const payload = {
      url: cookie.url,
      name: cookie.name,
      value: cookie.value,
      domain: cookie.domain,
      path: cookie.path,
      secure: cookie.secure,
      httpOnly: cookie.httpOnly
    };
    if (cookie.expirationDate) payload.expirationDate = cookie.expirationDate;
    await targetSession.cookies.set(payload).catch(() => {});
  }
  return cookies.length;
}

function normalizeSocialProfileTarget(sourceUrl = '') {
  const raw = String(sourceUrl || '').trim();
  if (!raw) throw new Error('Enter an X, Threads, or TikTok profile URL.');
  const withProtocol = /^https?:\/\//i.test(raw)
    ? raw
    : raw.startsWith('@')
      ? `https://x.com/${raw.replace(/^@/, '')}`
      : `https://${raw}`;
  const url = new URL(withProtocol);
  const host = url.hostname.toLowerCase().replace(/^www\./, '');
  const segments = url.pathname.split('/').filter(Boolean);
  if (host === 'twitter.com' || host.endsWith('.twitter.com') || host === 'x.com' || host.endsWith('.x.com')) {
    const username = (segments[0] || '').replace(/^@/, '');
    if (!username) throw new Error('X profile URL is missing a handle.');
    return {
      platform: 'X',
      username,
      profileUrl: `https://x.com/${username}`,
      sections: [
        { kind: 'posts', url: `https://x.com/${username}` },
        { kind: 'replies', url: `https://x.com/${username}/with_replies` }
      ],
      cookieDomains: ['x.com', 'twitter.com']
    };
  }
  if (host === 'threads.com' || host.endsWith('.threads.com') || host === 'threads.net' || host.endsWith('.threads.net')) {
    const username = (segments[0] || '').replace(/^@/, '');
    if (!username) throw new Error('Threads profile URL is missing a handle.');
    return {
      platform: 'Threads',
      username,
      profileUrl: `https://www.threads.com/@${username}`,
      sections: [
        { kind: 'posts', url: `https://www.threads.com/@${username}` },
        { kind: 'replies', url: `https://www.threads.com/@${username}/replies` }
      ],
      cookieDomains: ['threads.com', 'threads.net', 'instagram.com']
    };
  }
  if (host === 'tiktok.com' || host.endsWith('.tiktok.com')) {
    const username = (segments[0] || '').replace(/^@/, '');
    if (!username) throw new Error('TikTok profile URL is missing a handle.');
    return {
      platform: 'TikTok',
      username,
      profileUrl: `https://www.tiktok.com/@${username}`,
      sections: [
        { kind: 'posts', url: `https://www.tiktok.com/@${username}` }
      ],
      cookieDomains: ['tiktok.com']
    };
  }
  throw new Error('Social scraper currently supports X/Twitter, Threads, and TikTok profile URLs.');
}

function getSocialMediaExtension(url = '', contentType = '') {
  const type = String(contentType || '').toLowerCase();
  if (type.includes('jpeg') || type.includes('jpg')) return '.jpg';
  if (type.includes('png')) return '.png';
  if (type.includes('webp')) return '.webp';
  if (type.includes('gif')) return '.gif';
  if (type.includes('mp4')) return '.mp4';
  try {
    const parsed = new URL(url);
    const format = parsed.searchParams.get('format');
    if (format && /^[a-z0-9]+$/i.test(format)) return `.${format.toLowerCase() === 'jpeg' ? 'jpg' : format.toLowerCase()}`;
    const ext = path.extname(parsed.pathname);
    if (ext && ext.length <= 6) return ext;
  } catch (_error) {}
  return '.jpg';
}

async function downloadSocialMediaUrl(mediaUrl, targetPath, headers = {}) {
  try {
    const response = await net.fetch(mediaUrl, { headers });
    if (!response.ok) throw new Error(`media download failed with HTTP ${response.status}`);
    const contentType = response.headers.get('content-type') || '';
    const buffer = Buffer.from(await response.arrayBuffer());
    fs.writeFileSync(targetPath, buffer);
    return { contentType, size: buffer.length };
  } catch (error) {
    if (typeof fetch !== 'function') throw error;
    const response = await fetch(mediaUrl, { headers });
    if (!response.ok) throw new Error(`media download failed with HTTP ${response.status}`);
    const contentType = response.headers.get('content-type') || '';
    const buffer = Buffer.from(await response.arrayBuffer());
    fs.writeFileSync(targetPath, buffer);
    return { contentType, size: buffer.length };
  }
}

function socialScraperExtractScript(platform, sectionKind) {
  const platformJson = JSON.stringify(platform);
  const sectionJson = JSON.stringify(sectionKind);
  return `(() => {
    const platform = ${platformJson};
    const sectionKind = ${sectionJson};
    const absoluteUrl = (href) => {
      try { return new URL(href, location.origin).toString(); } catch (_error) { return ''; }
    };
    const cleanText = (value) => String(value || '')
      .split('\\n')
      .map(line => line.trim())
      .filter(Boolean)
      .filter(line => !/^(like|reply|repost|quote|share|more|translate|view activity|follow|following)$/i.test(line))
      .join('\\n')
      .slice(0, 4000);
    const numberFromLabel = (root, testid) => {
      const node = root.querySelector('button[data-testid="' + testid + '"]');
      const label = node?.getAttribute('aria-label') || '';
      const match = label.match(/([\\d,.]+)\\s/i);
      return match ? match[1].replace(/,/g, '') : '';
    };
    const uniq = (items) => Array.from(new Set(items.filter(Boolean)));
    const posts = [];
    const profile = {
      title: document.querySelector('meta[property="og:title"]')?.content || document.title || '',
      description: document.querySelector('meta[property="og:description"]')?.content || '',
      image: document.querySelector('meta[property="og:image"]')?.content || ''
    };
    if (platform === 'X') {
      for (const article of Array.from(document.querySelectorAll('article[role="article"]'))) {
        const statusLink = Array.from(article.querySelectorAll('a[href*="/status/"]'))
          .map(a => a.getAttribute('href') || '')
          .map(absoluteUrl)
          .find(Boolean) || '';
        const idMatch = statusLink.match(/\\/status\\/(\\d+)/);
        const id = idMatch ? idMatch[1] : '';
        const handleMatch = statusLink.match(/x\\.com\\/([^/]+)\\/status\\//i) || statusLink.match(/twitter\\.com\\/([^/]+)\\/status\\//i);
        const handle = handleMatch ? handleMatch[1] : '';
        const text = cleanText(article.querySelector('div[data-testid="tweetText"]')?.innerText || article.innerText || '');
        const imageUrls = Array.from(article.querySelectorAll('img[src], img[data-src]'))
          .map(img => img.getAttribute('src') || img.getAttribute('data-src') || '')
          .filter(src => /pbs\\.twimg\\.com\\/(media|ext_tw_video_thumb|amplify_video_thumb)\\//i.test(src))
          .filter(src => !/profile_images|emoji/i.test(src));
        const videoPosters = Array.from(article.querySelectorAll('video'))
          .map(video => video.poster || video.getAttribute('data-poster') || '')
          .filter(src => /pbs\\.twimg\\.com|video_thumb|amplify_video_thumb/i.test(src));
        const mediaEntries = [
          ...uniq(imageUrls).map(url => ({ url, kind: /video_thumb|amplify_video_thumb|ext_tw_video_thumb/i.test(url) ? 'video_thumbnail' : 'image' })),
          ...uniq(videoPosters).map(url => ({ url, kind: 'video_thumbnail' }))
        ];
        if (!id && !text && imageUrls.length === 0 && videoPosters.length === 0) continue;
        posts.push({
          platform,
          sectionKind,
          kind: sectionKind === 'replies' ? 'reply' : 'post',
          id: id || String(posts.length + 1),
          username: handle,
          url: statusLink,
          text,
          createdAt: article.querySelector('time')?.getAttribute('datetime') || '',
          mediaUrls: uniq([...imageUrls, ...videoPosters]),
          mediaEntries,
          stats: {
            replies: numberFromLabel(article, 'reply'),
            reposts: numberFromLabel(article, 'retweet') || numberFromLabel(article, 'unretweet'),
            likes: numberFromLabel(article, 'like') || numberFromLabel(article, 'unlike'),
            bookmarks: numberFromLabel(article, 'bookmark') || numberFromLabel(article, 'removeBookmark'),
            views: Array.from(article.querySelectorAll('a[aria-label]')).map(a => a.getAttribute('aria-label') || '').find(label => /views/i.test(label)) || ''
          }
        });
      }
    } else if (platform === 'TikTok') {
      const metricNumber = (value) => {
        const clean = String(value ?? '').toLowerCase().replace(/,/g, '').trim();
        const match = clean.match(/([\\d.]+)\\s*([km])?/);
        if (!match) return '';
        const base = Number(match[1]) || 0;
        const mult = match[2] === 'm' ? 1000000 : match[2] === 'k' ? 1000 : 1;
        return String(Math.round(base * mult));
      };
      const pickUrl = (value) => {
        if (!value) return '';
        if (typeof value === 'string') return /^https?:/i.test(value) ? value : '';
        if (Array.isArray(value)) return value.map(pickUrl).find(Boolean) || '';
        if (typeof value === 'object') return pickUrl(value.urlList || value.url_list || value.uri || value.url || value.urls);
        return '';
      };
      const imagePostUrls = (imagePost) => {
        const images = imagePost?.images || imagePost?.imagePostInfo?.images || [];
        return Array.isArray(images) ? images.map(image => pickUrl(image?.imageURL || image?.imageUrl || image?.displayImage || image)).filter(Boolean) : [];
      };
      const addTikTokItem = (item) => {
        if (!item || typeof item !== 'object') return;
        const id = String(item.id || item.awemeId || item.itemId || '');
        const authorObj = item.author || item.authorStats || item.authorInfo || {};
        const handle = String(authorObj.uniqueId || authorObj.unique_id || item.authorId || '').replace(/^@/, '');
        const desc = cleanText(item.desc || item.description || item.textExtra?.map?.(entry => entry?.hashtagName || entry?.userUniqueId || '').join(' ') || '');
        const video = item.video || item.videoInfo || {};
        const imageUrls = uniq([
          ...imagePostUrls(item.imagePost || item.imagePostInfo),
          pickUrl(item.imageUrl),
          pickUrl(item.cover)
        ]).filter(Boolean);
        const poster = pickUrl(video.cover || video.dynamicCover || video.originCover || video.aiDynamicCover || video.animatedCover);
        const mediaEntries = [
          ...imageUrls.map(url => ({ url, kind: 'image' })),
          ...(poster && imageUrls.length === 0 ? [{ url: poster, kind: 'video_thumbnail' }] : [])
        ];
        if (!id && !desc && mediaEntries.length === 0) return;
        const url = item.webVideoUrl || item.shareUrl || item.share_url || (id ? 'https://www.tiktok.com/@' + (handle || '') + '/video/' + id : '');
        const stats = item.stats || item.statsV2 || item.statistics || {};
        posts.push({
          platform,
          sectionKind,
          kind: 'post',
          id: id || String(posts.length + 1),
          username: handle,
          url,
          text: desc,
          createdAt: item.createTime ? new Date(Number(item.createTime) * 1000).toISOString() : '',
          mediaUrls: mediaEntries.map(entry => entry.url),
          mediaEntries,
          stats: {
            likes: metricNumber(stats.diggCount || stats.likeCount || stats.likes),
            replies: metricNumber(stats.commentCount || stats.comments),
            reposts: metricNumber(stats.shareCount || stats.shares),
            bookmarks: metricNumber(stats.collectCount || stats.collects),
            views: metricNumber(stats.playCount || stats.viewCount || stats.views)
          }
        });
      };
      const walkJson = (value, depth = 0) => {
        if (!value || depth > 14) return;
        if (Array.isArray(value)) {
          value.forEach(item => walkJson(item, depth + 1));
          return;
        }
        if (typeof value !== 'object') return;
        if ((value.id || value.awemeId || value.itemId) && (value.video || value.imagePost || value.imagePostInfo || value.desc || value.stats || value.statsV2)) addTikTokItem(value);
        Object.values(value).forEach(item => walkJson(item, depth + 1));
      };
      for (const script of Array.from(document.querySelectorAll('script'))) {
        const text = (script.textContent || '').trim();
        if (!text || !/(ItemModule|itemStruct|__DEFAULT_SCOPE__|webapp|SIGI_STATE|aweme)/i.test(text)) continue;
        try { walkJson(JSON.parse(text)); } catch (_error) {}
      }
      const seen = new Set(posts.map(post => post.url || post.id));
      for (const anchor of Array.from(document.querySelectorAll('a[href*="/video/"], a[href*="/photo/"]'))) {
        const href = absoluteUrl(anchor.getAttribute('href') || '');
        if (!href || seen.has(href)) continue;
        const match = href.match(/\\/(@[^/]+)\\/(video|photo)\\/([^/?#]+)/i);
        const id = match ? match[3] : '';
        const handle = match ? match[1].replace(/^@/, '') : '';
        const container = anchor.closest('div, article, [role="article"]') || anchor;
        const imageUrls = Array.from(container.querySelectorAll('img[src], img[data-src]'))
          .filter(img => (img.naturalWidth || img.width || 0) >= 80 && (img.naturalHeight || img.height || 0) >= 80)
          .map(img => img.currentSrc || img.src || img.getAttribute('src') || img.getAttribute('data-src') || '')
          .filter(src => /^https?:/i.test(src) && !/avatar|profile|emoji|static/i.test(src));
        const text = cleanText(anchor.getAttribute('title') || anchor.getAttribute('aria-label') || container.innerText || '');
        posts.push({
          platform,
          sectionKind,
          kind: 'post',
          id: id || String(posts.length + 1),
          username: handle,
          url: href,
          text,
          createdAt: '',
          mediaUrls: uniq(imageUrls),
          mediaEntries: uniq(imageUrls).map(url => ({ url, kind: match?.[2] === 'photo' ? 'image' : 'video_thumbnail' })),
          stats: {}
        });
        seen.add(href);
      }
    } else {
      const anchors = Array.from(document.querySelectorAll('a[href*="/post/"]'));
      const seenContainers = new Set();
      for (const anchor of anchors) {
        const href = absoluteUrl(anchor.getAttribute('href') || '');
        const match = href.match(/\\/(@[^/]+)\\/post\\/([^/?#]+)/i);
        const id = match ? match[2] : '';
        const handle = match ? match[1].replace(/^@/, '') : '';
        let container = anchor.closest('article, [role="article"]') || anchor;
        for (let depth = 0; depth < 10 && container?.parentElement; depth += 1) {
          const parent = container.parentElement;
          const parentTextLength = (parent.innerText || '').length;
          if (parentTextLength > 0 && parentTextLength < 5000 && parent.querySelector('a[href*="/post/"]')) container = parent;
        }
        if (!container || seenContainers.has(container)) continue;
        seenContainers.add(container);
        const imageUrls = Array.from(container.querySelectorAll('img[src], img[data-src]'))
            .filter(img => (img.naturalWidth || img.width || 0) >= 80 && (img.naturalHeight || img.height || 0) >= 80)
            .map(img => img.currentSrc || img.src || img.getAttribute('src') || img.getAttribute('data-src') || '')
            .filter(src => /^https?:/i.test(src) && !/profile_pic|emoji|static/i.test(src));
        const videoPosters = Array.from(container.querySelectorAll('video'))
          .map(video => video.poster || video.getAttribute('poster') || '')
          .filter(src => /^https?:/i.test(src));
        const mediaUrls = uniq([...imageUrls, ...videoPosters]);
        const mediaEntries = [
          ...uniq(imageUrls).map(url => ({ url, kind: 'image' })),
          ...uniq(videoPosters).map(url => ({ url, kind: 'video_thumbnail' }))
        ];
        const text = cleanText(container.innerText || '');
        if (!id && !text && mediaUrls.length === 0) continue;
        posts.push({
          platform,
          sectionKind,
          kind: sectionKind === 'replies' ? 'reply' : 'post',
          id: id || String(posts.length + 1),
          username: handle,
          url: href,
          text,
          createdAt: '',
          mediaUrls,
          mediaEntries,
          stats: {}
        });
      }
    }
    return { profile, posts };
  })()`;
}

async function scrapeSocialSection(pageWindow, target, section, { maxPosts = 30, onLog = null } = {}) {
  const log = (message) => {
    if (typeof onLog === 'function') onLog(String(message || ''));
  };
  await pageWindow.loadURL(section.url);
  await new Promise(resolve => setTimeout(resolve, target.platform === 'TikTok' ? 6500 : 2500));
  const found = new Map();
  let profile = {};
  const scrollRounds = Math.max(2, Math.min(16, Math.ceil(Math.max(1, Number(maxPosts) || 30) / 4)));
  for (let index = 0; index < scrollRounds; index += 1) {
    const result = await pageWindow.webContents.executeJavaScript(socialScraperExtractScript(target.platform, section.kind), true).catch(() => null);
    if (result?.profile) profile = { ...profile, ...result.profile };
    for (const post of result?.posts || []) {
      const ownerMatches = !post.username || String(post.username).toLowerCase() === String(target.username).toLowerCase();
      if (!ownerMatches && target.platform === 'Threads') continue;
      const key = `${post.platform}:${post.id || crypto.createHash('sha1').update(`${post.text}:${post.url}`).digest('hex')}:${post.sectionKind}`;
      if (!found.has(key)) found.set(key, post);
    }
    if (found.size >= Number(maxPosts || 30)) break;
    await pageWindow.webContents.executeJavaScript('window.scrollBy(0, Math.max(700, window.innerHeight * 1.25)); true;', true).catch(() => {});
    await new Promise(resolve => setTimeout(resolve, 1200));
  }
  log(`${target.platform} ${section.kind}: found ${found.size} candidate post(s).`);
  return { profile, posts: Array.from(found.values()).slice(0, Math.max(1, Number(maxPosts) || 30)) };
}

async function scrapeSocialProfile(payload = {}) {
  const target = normalizeSocialProfileTarget(payload.sourceUrl);
  const rawDir = String(payload.rawDir || '').trim();
  if (!rawDir) throw new Error('Social scraper needs a raw output folder.');
  fs.mkdirSync(rawDir, { recursive: true });

  const maxPosts = Math.max(1, Math.min(500, Number(payload.maxPosts) || 30));
  const partition = payload.ephemeralSession
    ? `holeai-social-${target.platform.toLowerCase()}-${Date.now()}-${Math.random().toString(16).slice(2)}`
    : `persist:holeai-social-${target.platform.toLowerCase()}`;
  const targetSession = session.fromPartition(partition);
  const appliedCookies = await applyNetscapeCookiesToSession(targetSession, payload.cookiesFile, target.cookieDomains);
  const userAgent = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36';
  const log = (message) => {
    if (payload.debug) console.log(`[social-scraper] ${message}`);
  };
  log(`${target.platform}: applied ${appliedCookies} cookie(s).`);

  const pageWindow = new BrowserWindow({
    width: 1280,
    height: 1600,
    show: false,
    autoHideMenuBar: true,
    webPreferences: {
      partition,
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      images: true
    }
  });
  pageWindow.webContents.setUserAgent(userAgent);

  const sections = [];
  try {
    for (const section of target.sections) {
      const result = await scrapeSocialSection(pageWindow, target, section, { maxPosts, onLog: log });
      sections.push({ ...section, ...result });
    }
  } finally {
    if (!pageWindow.isDestroyed()) pageWindow.destroy();
  }

  const postsByKey = new Map();
  const profileInfo = sections.map(section => section.profile || {}).find(info => info.title || info.description || info.image) || {};
  for (const section of sections) {
    for (const post of section.posts || []) {
      const key = `${post.id || post.url || post.text}:${post.kind}`;
      if (!postsByKey.has(key)) postsByKey.set(key, post);
    }
  }
  const combinedLimit = Math.max(1, maxPosts * Math.max(1, target.sections.length));
  const posts = Array.from(postsByKey.values()).slice(0, combinedLimit);
  const platformDir = path.join(rawDir, target.platform.toLowerCase(), safeFileName(target.username));
  fs.mkdirSync(platformDir, { recursive: true });

  const downloaded = [];
  const savedMediaByPost = new Map();
  for (const post of posts) {
    const sectionFolder = post.kind === 'reply' ? 'replies' : 'posts';
    const postKey = post.id || crypto.createHash('sha1').update(`${post.url || ''}:${post.text || ''}`).digest('hex').slice(0, 16);
    const outDir = path.join(platformDir, sectionFolder, safeFileName(postKey || 'post'));
    fs.mkdirSync(outDir, { recursive: true });
    const mediaEntries = (Array.isArray(post.mediaEntries) && post.mediaEntries.length
      ? post.mediaEntries
      : (post.mediaUrls || []).map(url => ({ url, kind: 'image' })))
      .filter(entry => /^https?:\/\//i.test(String(entry?.url || '')));
    const uniqueEntries = [];
    const seenMediaUrls = new Set();
    for (const entry of mediaEntries) {
      const mediaUrl = String(entry.url || '');
      if (seenMediaUrls.has(mediaUrl)) continue;
      seenMediaUrls.add(mediaUrl);
      uniqueEntries.push({ url: mediaUrl, kind: entry.kind === 'video_thumbnail' ? 'video_thumbnail' : 'image' });
    }
    const mediaUrls = uniqueEntries.slice(0, 12);
    const postManifest = {
      ...post,
      source: 'hole-ai-social-profile-scraper',
      scrapedAt: new Date().toISOString()
    };
    writeJsonFile(path.join(outDir, 'post.json'), postManifest);
    for (let index = 0; index < mediaUrls.length; index += 1) {
      const mediaEntry = mediaUrls[index];
      const mediaUrl = mediaEntry.url;
      const isVideoThumbnail = mediaEntry.kind === 'video_thumbnail';
      try {
        const tempExt = getSocialMediaExtension(mediaUrl);
        const baseName = `${safeFileName(postKey || sectionFolder)}_${String(index + 1).padStart(2, '0')}`;
        let targetPath = uniqueSavePath(outDir, `${baseName}${tempExt}`);
        const download = await downloadSocialMediaUrl(mediaUrl, targetPath, { 'user-agent': userAgent, referer: post.url || target.profileUrl });
        const realExt = getSocialMediaExtension(mediaUrl, download.contentType);
        if (realExt !== path.extname(targetPath).toLowerCase()) {
          const renamed = uniqueSavePath(outDir, `${baseName}${realExt}`);
          fs.renameSync(targetPath, renamed);
          targetPath = renamed;
        }
        const metadata = {
          type: isVideoThumbnail ? 'video_thumbnail' : (post.kind === 'reply' ? 'reply' : (mediaUrls.length > 1 ? 'carousel' : 'post')),
          media_note: isVideoThumbnail ? 'Video thumbnail only. Original video is not downloaded.' : 'Photo media.',
          platform: target.platform,
          username: target.username,
          author_username: post.username || target.username,
          post_id: post.id || postKey || `${sectionFolder}-${downloaded.length + 1}`,
          media_id: `${post.id || postKey || sectionFolder}_${index + 1}`,
          num: index + 1,
          display_url: mediaUrl,
          post_url: post.url || '',
          video_url: isVideoThumbnail ? (post.url || '') : '',
          caption: post.text || '',
          text: post.text || '',
          created_at: post.createdAt || '',
          stats: post.stats || {},
          source: 'hole-ai-social-profile-scraper'
        };
        writeJsonFile(path.join(outDir, `${path.basename(targetPath, path.extname(targetPath))}.json`), metadata);
        downloaded.push(targetPath);
        if (!savedMediaByPost.has(postKey)) savedMediaByPost.set(postKey, []);
        savedMediaByPost.get(postKey).push({ path: targetPath, url: mediaUrl, kind: mediaEntry.kind });
      } catch (error) {
        writeJsonFile(path.join(outDir, `media-${index + 1}-error.json`), { url: mediaUrl, error: error?.message || String(error) });
      }
    }
  }

  const records = posts.map((post, index) => {
    const postKey = post.id || crypto.createHash('sha1').update(`${post.url || ''}:${post.text || ''}`).digest('hex').slice(0, 16);
    const saved = savedMediaByPost.get(postKey) || [];
    const mediaEntries = (post.mediaEntries || []).filter(entry => /^https?:\/\//i.test(String(entry?.url || '')));
    const hasVideoThumb = mediaEntries.some(entry => entry.kind === 'video_thumbnail') || saved.some(entry => entry.kind === 'video_thumbnail');
    const imageCount = mediaEntries.filter(entry => entry.kind !== 'video_thumbnail').length;
    return {
      id: `${target.platform.toLowerCase()}_${target.username}_${post.kind}_${post.id || postKey || index}`,
      platform: target.platform,
      username: target.username,
      authorUsername: post.username || target.username,
      postId: post.id || '',
      postUrl: post.url || '',
      caption: post.text || '',
      text: post.text || '',
      feedSection: post.kind === 'reply' ? 'replies' : 'posts',
      sectionKind: post.sectionKind || (post.kind === 'reply' ? 'replies' : 'posts'),
      isReply: post.kind === 'reply',
      type: hasVideoThumb ? 'video' : imageCount > 1 ? 'carousel' : imageCount === 1 ? 'photo' : post.kind === 'reply' ? 'reply' : 'text',
      mediaKind: hasVideoThumb ? 'video_thumbnail' : imageCount > 0 ? 'image' : 'text',
      localPreviewPath: saved[0]?.path || '',
      thumbnailUrl: saved[0]?.url || mediaEntries[0]?.url || '',
      mediaUrls: mediaEntries.map(entry => entry.url),
      mediaCount: mediaEntries.length,
      postedAt: post.createdAt || '',
      scanTimestamp: new Date().toISOString(),
      stats: post.stats || {},
      likes: Number(post.stats?.likes) || 0,
      comments: Number(post.stats?.replies) || 0,
      reposts: Number(post.stats?.reposts) || 0,
      views: Number(String(post.stats?.views || '').match(/[\d,.]+/)?.[0]?.replace(/,/g, '') || 0),
      status: 'new',
      source: 'hole-ai-social-profile-scraper'
    };
  });

  writeJsonFile(path.join(rawDir, 'profile-studio-info.json'), {
    username: target.username,
    full_name: String(profileInfo.title || '').replace(/\s*\(@.*?\).*$/, '').replace(/\s*on\s+(X|Threads).*$/i, '').trim(),
    biography: profileInfo.description || '',
    profile_pic_url: profileInfo.image || '',
    edge_followed_by: { count: null },
    edge_follow: { count: null },
    media_count: posts.length,
    platform: target.platform,
    source_url: target.profileUrl
  });
  writeJsonFile(path.join(rawDir, 'social-scrape-manifest.json'), {
    platform: target.platform,
    username: target.username,
    sourceUrl: target.profileUrl,
    cookiesApplied: appliedCookies,
    postCount: posts.length,
    mediaCount: downloaded.length,
    posts,
    records,
    files: downloaded,
    scrapedAt: new Date().toISOString()
  });

  if (downloaded.length === 0 && !payload.allowTextOnly) {
    throw new Error(`${target.platform} scrape found ${posts.length} post(s), but no downloadable media. Open the profile in a browser to confirm it has public images, or try fresh cookies.`);
  }
  return {
    ok: true,
    platform: target.platform,
    username: target.username,
    sourceUrl: target.profileUrl,
    postCount: posts.length,
    mediaCount: downloaded.length,
    files: downloaded,
    records
  };
}

async function runSocialScraperSmokeTest() {
  const baseDir = path.resolve(process.env.HOLEAI_SOCIAL_TEST_OUTPUT || path.join(os.tmpdir(), `holeai-social-scraper-${Date.now()}`));
  fs.mkdirSync(baseDir, { recursive: true });
  const maxPosts = Math.max(1, Math.min(30, Number(process.env.HOLEAI_SOCIAL_TEST_MAX) || 6));
  const testCases = [
    {
      platform: 'X',
      sourceUrl: process.env.HOLEAI_X_TEST_URL || 'https://x.com/anujcodes_21',
      cookiesFile: process.env.HOLEAI_X_COOKIE || 'C:\\Users\\Administrator\\Desktop\\X cookie.txt'
    },
    {
      platform: 'Threads',
      sourceUrl: process.env.HOLEAI_THREADS_TEST_URL || 'https://www.threads.com/@scarlett.i.rose',
      cookiesFile: process.env.HOLEAI_THREADS_COOKIE || 'C:\\Users\\Administrator\\Desktop\\threads cookie.txt'
    },
    {
      platform: 'TikTok',
      sourceUrl: process.env.HOLEAI_TIKTOK_TEST_URL || 'https://www.tiktok.com/@tiktok',
      cookiesFile: process.env.HOLEAI_TIKTOK_COOKIE || ''
    }
  ];
  const results = [];
  for (const testCase of testCases) {
    const rawDir = path.join(baseDir, testCase.platform.toLowerCase());
    const startedAt = Date.now();
    try {
      const result = await scrapeSocialProfile({
        sourceUrl: testCase.sourceUrl,
        rawDir,
        cookiesFile: testCase.cookiesFile,
        maxPosts,
        allowTextOnly: true,
        ephemeralSession: true,
        debug: true
      });
      const fileChecks = (result.files || []).slice(0, 20).map(filePath => {
        let size = 0;
        try { size = fs.statSync(filePath).size; } catch (_error) {}
        return { filePath, exists: fs.existsSync(filePath), size };
      });
      results.push({
        platform: testCase.platform,
        ok: true,
        sourceUrl: testCase.sourceUrl,
        outputDir: rawDir,
        postCount: result.postCount,
        mediaCount: result.mediaCount,
        downloadOkCount: fileChecks.filter(item => item.exists && item.size > 0).length,
        downloadBadCount: fileChecks.filter(item => !item.exists || item.size <= 0).length,
        sampleRecords: (result.records || []).slice(0, 3).map(record => ({
          type: record.type,
          mediaKind: record.mediaKind,
          username: record.username,
          postUrl: record.postUrl,
          hasCaption: Boolean(record.caption || record.text),
          hasPreview: Boolean(record.localPreviewPath || record.thumbnailUrl)
        })),
        elapsedMs: Date.now() - startedAt
      });
    } catch (error) {
      results.push({
        platform: testCase.platform,
        ok: false,
        sourceUrl: testCase.sourceUrl,
        outputDir: rawDir,
        error: error?.message || String(error),
        elapsedMs: Date.now() - startedAt
      });
    }
  }
  return {
    ok: results.every(result => result.ok && (Number(result.postCount) > 0 || Number(result.mediaCount) > 0)),
    outputDir: baseDir,
    maxPosts,
    results
  };
}

function runNativeProcess(command, args, { timeoutMs = 10 * 60 * 1000, label = 'process', cwd = undefined, env = undefined } = {}) {
  return new Promise((resolve, reject) => {
    let stdout = '';
    let stderr = '';
    const child = childProcess.spawn(command, args, {
      cwd,
      env: env ? { ...process.env, ...env } : process.env,
      windowsHide: true
    });
    const timer = setTimeout(() => {
      try { child.kill('SIGKILL'); } catch (_error) {}
      reject(new Error(`${label} timed out.`));
    }, timeoutMs);
    child.stdout?.on('data', chunk => {
      stdout = `${stdout}${String(chunk)}`.slice(-120000);
    });
    child.stderr?.on('data', chunk => {
      stderr = `${stderr}${String(chunk)}`.slice(-120000);
    });
    child.on('error', error => {
      clearTimeout(timer);
      reject(new Error(`Could not start ${label}: ${error?.message || error}`));
    });
    child.on('close', code => {
      clearTimeout(timer);
      if (code === 0) resolve({ stdout, stderr });
      else reject(new Error((stderr || stdout || `${label} exited with code ${code}`).split(/\r?\n/).filter(Boolean).slice(-8).join('\n')));
    });
  });
}

function runCommandProbe(command, args = [], timeoutMs = 8000) {
  try {
    const result = childProcess.spawnSync(command, args, {
      encoding: 'utf8',
      timeout: timeoutMs,
      windowsHide: true
    });
    return {
      ok: !result.error && result.status === 0,
      status: result.status,
      stdout: String(result.stdout || ''),
      stderr: String(result.stderr || ''),
      error: result.error ? String(result.error.message || result.error) : ''
    };
  } catch (error) {
    return { ok: false, status: null, stdout: '', stderr: '', error: String(error?.message || error) };
  }
}

function commandText(result) {
  return `${result?.stdout || ''}\n${result?.stderr || ''}\n${result?.error || ''}`;
}

function normalizeRunner(command, args = []) {
  return { command, args: Array.isArray(args) ? args : [] };
}

function isRealPythonRunner(runner) {
  if (!runner) return false;
  const result = runCommandProbe(runner.command, [...runner.args, '--version'], 5000);
  const text = commandText(result).toLowerCase();
  if (text.includes('no installed python') || text.includes('microsoft store') || text.includes('app execution alias')) return false;
  return result.ok && /\bpython\s+3\./i.test(commandText(result));
}

function findPythonRunner() {
  const env = process.env || {};
  const windir = env.WINDIR || env.SystemRoot || 'C:\\Windows';
  const pyLauncher = process.platform === 'win32' ? path.join(windir, 'py.exe') : '';
  const commandCandidates = [
    ...(pyLauncher && fs.existsSync(pyLauncher) ? [
      normalizeRunner(pyLauncher, ['-3.11']),
      normalizeRunner(pyLauncher, ['-3'])
    ] : []),
    normalizeRunner('py', ['-3.11']),
    normalizeRunner('py', ['-3']),
    normalizeRunner('python', []),
    normalizeRunner('python3', [])
  ];
  const localAppData = env.LOCALAPPDATA || '';
  const programFiles = env.ProgramFiles || 'C:\\Program Files';
  const programFilesX86 = env['ProgramFiles(x86)'] || 'C:\\Program Files (x86)';
  const directExeCandidates = [];
  if (process.platform === 'win32') {
    ['Python311', 'Python312', 'Python313', 'Python310'].forEach(folder => {
      if (localAppData) directExeCandidates.push(path.join(localAppData, 'Programs', 'Python', folder, 'python.exe'));
      if (programFiles) directExeCandidates.push(path.join(programFiles, folder, 'python.exe'));
      if (programFilesX86) directExeCandidates.push(path.join(programFilesX86, folder, 'python.exe'));
    });
    try {
      const packagesRoot = localAppData ? path.join(localAppData, 'Microsoft', 'WinGet', 'Packages') : '';
      if (packagesRoot && fs.existsSync(packagesRoot)) {
        fs.readdirSync(packagesRoot, { withFileTypes: true }).forEach(entry => {
          if (entry.isDirectory() && entry.name.toLowerCase().includes('python.python.3.11')) {
            directExeCandidates.push(path.join(packagesRoot, entry.name, 'python.exe'));
          }
        });
      }
    } catch (_error) {}
  }
  const directRunners = directExeCandidates
    .filter(candidate => {
      try { return candidate && fs.existsSync(candidate) && !String(candidate).toLowerCase().includes('windowsapps'); } catch (_error) { return false; }
    })
    .map(candidate => normalizeRunner(candidate, []));
  const runners = [
    ...commandCandidates,
    ...directRunners
  ];
  return runners.find(isRealPythonRunner) || null;
}

async function installPythonWithWinget() {
  if (process.platform !== 'win32') {
    throw new Error('No real Python 3 install found. Install Python 3.11+ with pip, then restart HoleA.I.');
  }
  const wingetProbe = runCommandProbe('winget', ['--version'], 5000);
  if (!wingetProbe.ok) {
    throw new Error('No real Python 3 install found and winget is unavailable. Install Python 3.11+ from python.org, tick "Add Python to PATH", then restart HoleA.I.');
  }
  const wingetArgs = [
    'install',
    '-e',
    '--id', 'Python.Python.3.11',
    '--accept-source-agreements',
    '--accept-package-agreements',
    '--scope', 'user'
  ];
  try {
    await runNativeProcess('winget', [...wingetArgs, '--silent'], { timeoutMs: 10 * 60 * 1000, label: 'Python installer' });
  } catch (_error) {
    await runNativeProcess('winget', wingetArgs, { timeoutMs: 10 * 60 * 1000, label: 'Python installer' });
  }
  await wait(1500);
  const runner = findPythonRunner();
  if (runner) return runner;
  throw new Error('Python installer finished, but HoleA.I still cannot find real Python. Fully close HoleA.I and reopen it, then retry Audio Isolation.');
}

async function ensurePythonRunner() {
  return findPythonRunner() || await installPythonWithWinget();
}

function pythonImportWorks(pythonRunner, moduleName) {
  if (!pythonRunner) return false;
  const result = runCommandProbe(pythonRunner.command, [...pythonRunner.args, '-c', `import ${moduleName}; print("OK")`], 15000);
  return result.ok && commandText(result).includes('OK');
}

async function runPythonModule(pythonRunner, moduleName, moduleArgs = [], timeoutMs = 4 * 60 * 1000, label = 'python module') {
  return runNativeProcess(pythonRunner.command, [...pythonRunner.args, '-m', moduleName, ...moduleArgs], { timeoutMs, label });
}

async function ensureAudioSeparatorPython() {
  const pythonRunner = await ensurePythonRunner();
  if (pythonImportWorks(pythonRunner, 'audio_separator')) return pythonRunner;
  let lastError = null;
  try {
    await runPythonModule(pythonRunner, 'ensurepip', ['--upgrade'], 2 * 60 * 1000, 'Python pip bootstrap');
  } catch (error) {
    lastError = error;
  }
  const pipCommands = [
    ['install', '--disable-pip-version-check', '--upgrade', 'pip', 'setuptools', 'wheel'],
    ['install', '--disable-pip-version-check', '--user', '--upgrade', 'audio-separator[cpu]'],
    ['install', '--disable-pip-version-check', '--upgrade', 'audio-separator[cpu]']
  ];
  for (const args of pipCommands) {
    try {
      await runPythonModule(
        pythonRunner,
        'pip',
        args,
        args.includes('audio-separator[cpu]') ? 30 * 60 * 1000 : 8 * 60 * 1000,
        args.includes('audio-separator[cpu]') ? 'audio-separator installer' : 'pip updater'
      );
      if (pythonImportWorks(pythonRunner, 'audio_separator')) return pythonRunner;
    } catch (error) {
      lastError = error;
    }
  }
  throw new Error(lastError?.message || 'Could not install audio-separator into the detected Python.');
}

function addExecutableCandidate(candidates, candidate) {
  const clean = String(candidate || '').replace(/^"|"$/g, '').trim();
  if (clean && !candidates.includes(clean)) candidates.push(clean);
}

function findNativeTool(toolName, windowsExeName = `${toolName}.exe`, extraCandidates = []) {
  const exe = process.platform === 'win32' ? windowsExeName : toolName;
  const candidates = [];
  extraCandidates.forEach(candidate => addExecutableCandidate(candidates, candidate));
  try { if (process.resourcesPath) addExecutableCandidate(candidates, path.join(process.resourcesPath, 'tools', exe)); } catch (_error) {}
  try { if (process.resourcesPath) addExecutableCandidate(candidates, path.join(process.resourcesPath, 'bin', exe)); } catch (_error) {}
  try { if (process.resourcesPath) addExecutableCandidate(candidates, path.join(process.resourcesPath, 'app.asar.unpacked', 'node_modules', 'ffmpeg-static', exe)); } catch (_error) {}
  try { addExecutableCandidate(candidates, path.join(__dirname, 'tools', exe)); } catch (_error) {}
  try { addExecutableCandidate(candidates, path.join(__dirname, 'bin', exe)); } catch (_error) {}
  try { addExecutableCandidate(candidates, path.join(__dirname, 'node_modules', 'ffmpeg-static', exe)); } catch (_error) {}

  if (process.platform === 'win32') {
    const localAppData = process.env.LOCALAPPDATA || '';
    const programFiles = process.env.ProgramFiles || 'C:\\Program Files';
    const programFilesX86 = process.env['ProgramFiles(x86)'] || 'C:\\Program Files (x86)';
    const chocolatey = process.env.ChocolateyInstall || 'C:\\ProgramData\\chocolatey';
    [
      path.join(localAppData, 'Microsoft', 'WinGet', 'Links', exe),
      path.join(programFiles, 'ffmpeg', 'bin', exe),
      path.join(programFilesX86, 'ffmpeg', 'bin', exe),
      path.join('C:\\', 'ffmpeg', 'bin', exe),
      path.join(chocolatey, 'bin', exe)
    ].forEach(candidate => addExecutableCandidate(candidates, candidate));
  }

  try {
    const finder = process.platform === 'win32' ? 'where.exe' : 'which';
    const found = childProcess.execFileSync(finder, [toolName], { encoding: 'utf8', timeout: 2500, windowsHide: true });
    String(found || '').split(/\r?\n/).filter(Boolean).forEach(line => addExecutableCandidate(candidates, line));
  } catch (_error) {}

  const found = candidates.find(candidate => {
    try { return candidate && fs.existsSync(candidate) && (!candidate.includes('app.asar') || candidate.includes('app.asar.unpacked')); } catch (_error) { return false; }
  });
  if (found) return found;
  try {
    const probe = childProcess.spawnSync(toolName, ['-version'], { encoding: 'utf8', timeout: 3500, windowsHide: true });
    if (!probe.error && (probe.status === 0 || probe.stdout || probe.stderr)) return toolName;
  } catch (_error) {}
  return '';
}

function getFfmpegPath() {
  const candidates = [];
  try { addExecutableCandidate(candidates, require('ffmpeg-static')); } catch (_error) {}
  const found = findNativeTool('ffmpeg', 'ffmpeg.exe', candidates);
  if (!found) throw new Error('ffmpeg was not found. Install ffmpeg on PATH or rebuild HoleA.I with ffmpeg-static bundled.');
  return found;
}

function getFfprobePath() {
  return findNativeTool('ffprobe', 'ffprobe.exe', []);
}

function getAudioIsolationRunnerPath() {
  const candidates = [
    path.join(process.resourcesPath || '', 'tools', 'audio_isolation_runner.py'),
    path.join(process.resourcesPath || '', 'app.asar.unpacked', 'tools', 'audio_isolation_runner.py'),
    path.join(__dirname, 'tools', 'audio_isolation_runner.py')
  ];
  const found = candidates.find(candidate => {
    try {
      return candidate && fs.existsSync(candidate) && (!candidate.includes('app.asar') || candidate.includes('app.asar.unpacked'));
    } catch (_error) {
      return false;
    }
  });
  if (!found) throw new Error('Audio isolation runner is missing from the HoleA.I tools folder.');
  return found;
}

function buildAudioIsolationEnv(ffmpegPath) {
  const env = { ...process.env };
  const ffmpegDir = ffmpegPath ? path.dirname(ffmpegPath) : '';
  if (ffmpegDir) {
    const delimiter = process.platform === 'win32' ? ';' : ':';
    env.PATH = `${ffmpegDir}${delimiter}${env.PATH || ''}`;
  }
  env.PYTHONIOENCODING = 'utf-8';
  env.PYTHONUNBUFFERED = '1';
  return env;
}

async function runAudioIsolationJob(payload = {}, onProgress = () => {}) {
  const inputPath = String(payload.inputPath || '').trim();
  if (!inputPath || !fs.existsSync(inputPath)) throw new Error('Choose an audio or video file before running Audio Isolation.');
  const stat = fs.statSync(inputPath);
  if (!stat.isFile() || stat.size <= 0) throw new Error('The selected audio file is unavailable or empty.');

  const outputFormat = String(payload.outputFormat || 'MP3').toUpperCase().replace(/[^A-Z0-9]/g, '') || 'MP3';
  const model = String(payload.model || 'MDX23C-8KFFT-InstVoc_HQ.ckpt').trim() || 'MDX23C-8KFFT-InstVoc_HQ.ckpt';
  const dereverbModel = String(payload.dereverbModel || 'UVR-DeEcho-DeReverb.pth').trim() || 'UVR-DeEcho-DeReverb.pth';
  const baseOutputDir = String(payload.outputDir || '').trim() || path.join(app.getPath('music'), 'HoleAI-Audio-Isolation');
  fs.mkdirSync(baseOutputDir, { recursive: true });
  const stemBase = safeFileName(path.basename(inputPath, path.extname(inputPath))) || 'audio';
  const runDir = path.join(baseOutputDir, `${stemBase}-${new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19)}`);
  fs.mkdirSync(runDir, { recursive: true });

  const ffmpegPath = getFfmpegPath();
  const pythonRunner = await ensureAudioSeparatorPython();
  const scriptPath = getAudioIsolationRunnerPath();
  const modelDir = path.join(app.getPath('userData'), 'audio-separator-models');
  fs.mkdirSync(modelDir, { recursive: true });

  const args = [
    ...pythonRunner.args,
    scriptPath,
    '--input', inputPath,
    '--output-dir', runDir,
    '--format', outputFormat,
    '--model', model,
    '--dereverb-model', dereverbModel,
    '--model-dir', modelDir
  ];
  if (payload.dereverb !== false) args.push('--dereverb');
  if (payload.vocalsOnly !== false) args.push('--vocals-only');

  onProgress({
    step: 'starting',
    message: 'Starting audio isolation',
    inputPath,
    outputDir: runDir,
    model,
    dereverb: payload.dereverb !== false
  });

  return new Promise((resolve, reject) => {
    let stdoutBuffer = '';
    let stderr = '';
    let finalPayload = null;
    const child = childProcess.spawn(pythonRunner.command, args, {
      cwd: runDir,
      env: buildAudioIsolationEnv(ffmpegPath),
      windowsHide: true
    });
    const timeout = setTimeout(() => {
      try { child.kill('SIGKILL'); } catch (_error) {}
      reject(new Error('Audio isolation timed out.'));
    }, Math.max(30 * 60 * 1000, Number(payload.timeoutMs) || 90 * 60 * 1000));

    const handleLine = (line) => {
      const clean = String(line || '').trim();
      if (!clean) return;
      try {
        const event = JSON.parse(clean);
        const step = String(event.event || event.step || 'progress');
        if (step === 'complete') finalPayload = event;
        onProgress({
          step,
          message: step.replace(/_/g, ' '),
          ...event
        });
      } catch (_error) {
        onProgress({ step: 'log', message: clean });
      }
    };

    child.stdout?.on('data', chunk => {
      stdoutBuffer += String(chunk);
      const lines = stdoutBuffer.split(/\r?\n/);
      stdoutBuffer = lines.pop() || '';
      lines.forEach(handleLine);
    });
    child.stderr?.on('data', chunk => {
      const text = String(chunk);
      stderr = `${stderr}${text}`.slice(-120000);
      text.split(/\r?\n/).filter(Boolean).slice(-5).forEach(line => onProgress({ step: 'log', message: line }));
    });
    child.on('error', error => {
      clearTimeout(timeout);
      reject(new Error(`Could not start Audio Isolation: ${error?.message || error}`));
    });
    child.on('close', code => {
      clearTimeout(timeout);
      if (stdoutBuffer.trim()) handleLine(stdoutBuffer);
      if (code !== 0) {
        reject(new Error((stderr || 'Audio isolation failed.').split(/\r?\n/).filter(Boolean).slice(-10).join('\n')));
        return;
      }
      const files = (finalPayload?.files || []).map(file => {
        const filePath = String(file.path || '').trim();
        return {
          ...file,
          path: filePath,
          filename: file.filename || path.basename(filePath),
          size: fs.existsSync(filePath) ? fs.statSync(filePath).size : Number(file.size) || 0
        };
      }).filter(file => file.path && file.size > 0);
      resolve({
        ...(finalPayload || {}),
        ok: true,
        outputDir: runDir,
        files,
        vocalStemPath: finalPayload?.vocalStemPath || files.find(file => /vocal/i.test(file.filename))?.path || '',
        dryVocalPath: finalPayload?.dryVocalPath || files.find(file => /no reverb|dereverb|dry/i.test(file.filename))?.path || ''
      });
    });
  });
}

function getCaptionFontDir() {
  const weightFiles = [300, 400, 500, 600, 700, 800, 900].map(weight => `TikTokSans36pt-W${weight}.ttf`);
  const candidates = [
    path.join(__dirname, 'assets', 'fonts'),
    path.join(process.resourcesPath || '', 'assets', 'fonts'),
    path.join(process.resourcesPath || '', 'app.asar.unpacked', 'assets', 'fonts')
  ];
  return candidates.find(candidate => {
    try {
      return candidate
        && weightFiles.every(fileName => fs.existsSync(path.join(candidate, fileName)));
    } catch (_error) { return false; }
  }) || '';
}

function ffmpegFilterPath(filePath) {
  return String(filePath || '').replace(/\\/g, '/').replace(/:/g, '\\:').replace(/'/g, "\\'");
}

function mediaMimeFromPath(filePath) {
  const ext = path.extname(filePath).toLowerCase();
  if (ext === '.mp3') return 'audio/mpeg';
  if (ext === '.wav') return 'audio/wav';
  if (ext === '.m4a') return 'audio/mp4';
  if (ext === '.mp4') return 'video/mp4';
  if (ext === '.jpg' || ext === '.jpeg') return 'image/jpeg';
  if (ext === '.png') return 'image/png';
  return 'application/octet-stream';
}

function parseFfmpegDuration(text) {
  const match = String(text || '').match(/Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)/i);
  if (!match) return 0;
  return Number(match[1]) * 3600 + Number(match[2]) * 60 + Number(match[3]);
}

async function probeVideo(filePath) {
  const ffprobe = getFfprobePath();
  if (ffprobe) {
    try {
      const result = await runNativeProcess(ffprobe, [
        '-v', 'error',
        '-show_entries', 'format=duration,start_time:stream=index,codec_type,width,height,duration,start_time,codec_name,pix_fmt,avg_frame_rate,color_range,color_space,color_transfer,color_primaries',
        '-of', 'json',
        filePath
      ], { timeoutMs: 30000, label: 'ffprobe' });
      const parsed = JSON.parse(result.stdout || '{}');
      const streams = Array.isArray(parsed.streams) ? parsed.streams : [];
      const stream = streams.find(item => item?.codec_type === 'video' && Number(item?.width) > 0) || streams.find(item => item?.codec_type === 'video') || {};
      const audioStream = streams.find(item => item?.codec_type === 'audio') || {};
      const formatDuration = Number(parsed.format?.duration);
      const formatStartTime = Number(parsed.format?.start_time);
      const videoStartTime = Number.isFinite(Number(stream.start_time))
        ? Number(stream.start_time)
        : Number.isFinite(formatStartTime) ? formatStartTime : 0;
      const audioStartTime = Number.isFinite(Number(audioStream.start_time))
        ? Number(audioStream.start_time)
        : videoStartTime;
      const audioOffsetSeconds = Math.max(-10, Math.min(10, audioStartTime - videoStartTime));
      return {
        width: Number(stream.width) || 1080,
        height: Number(stream.height) || 1920,
        duration: Number(stream.duration) || (Number.isFinite(formatDuration) ? formatDuration : 0),
        codecName: String(stream.codec_name || ''),
        pixelFormat: String(stream.pix_fmt || ''),
        frameRate: String(stream.avg_frame_rate || ''),
        frameRateNumber: reelCaptionTiming.parseFrameRate(stream.avg_frame_rate, 30),
        videoStartTime,
        audioStartTime,
        audioOffsetSeconds,
        hasAudio: Boolean(audioStream.codec_type),
        colorRange: String(stream.color_range || ''),
        colorSpace: String(stream.color_space || ''),
        colorTransfer: String(stream.color_transfer || ''),
        colorPrimaries: String(stream.color_primaries || '')
      };
    } catch (_error) {}
  }
  try {
    const result = await runNativeProcess(getFfmpegPath(), ['-i', filePath, '-f', 'null', '-'], { timeoutMs: 45000, label: 'ffmpeg probe' });
    return { width: 1080, height: 1920, duration: parseFfmpegDuration(`${result.stderr}\n${result.stdout}`) || 0, codecName: '', pixelFormat: '', frameRate: '', frameRateNumber: 30, videoStartTime: 0, audioStartTime: 0, audioOffsetSeconds: 0, hasAudio: true, colorRange: '', colorSpace: '', colorTransfer: '', colorPrimaries: '' };
  } catch (error) {
    return { width: 1080, height: 1920, duration: parseFfmpegDuration(error?.message || '') || 0, codecName: '', pixelFormat: '', frameRate: '', frameRateNumber: 30, videoStartTime: 0, audioStartTime: 0, audioOffsetSeconds: 0, hasAudio: true, colorRange: '', colorSpace: '', colorTransfer: '', colorPrimaries: '' };
  }
}

async function uploadFileToWaveSpeed(filePath, apiKey) {
  if (!String(apiKey || '').trim()) throw new Error('Add your WaveSpeed API key in Settings first.');
  const data = fs.readFileSync(filePath);
  const formData = new FormData();
  formData.append('file', new Blob([data], { type: mediaMimeFromPath(filePath) }), path.basename(filePath));
  const response = await fetchWithRetries(`${WAVESPEED_API_BASE}/media/upload/binary`, {
    method: 'POST',
    headers: { Authorization: `Bearer ${String(apiKey).trim()}` },
    body: formData
  }, { attempts: 4, label: 'WaveSpeed media upload' });
  const result = await response.json().catch(() => ({}));
  const url = result?.data?.download_url || result?.data?.url || result?.download_url || result?.url;
  if (!response.ok || !url) throw new Error(result?.message || result?.msg || `WaveSpeed media upload failed. HTTP ${response.status}`);
  return url;
}

function extractWaveSpeedRawOutputs(result = {}) {
  const outputs = result.outputs || result.data?.outputs || result.output || result.data?.output || [];
  return Array.isArray(outputs) ? outputs.filter(Boolean) : [outputs].filter(Boolean);
}

function extractWaveSpeedOutputUrls(result = {}) {
  return extractWaveSpeedRawOutputs(result).map(item => {
    if (!item) return null;
    if (typeof item === 'string') return item;
    return item.url || item.audio || item.audio_url || item.downloadUrl || item.download_url || item.uri || null;
  }).filter(Boolean);
}

function getWaveSpeedPredictionId(result = {}) {
  return result.id || result.request_id || result.prediction_id || result.data?.id || result.data?.request_id || result.data?.prediction_id;
}

function getWaveSpeedResultUrl(result = {}) {
  const predictionId = getWaveSpeedPredictionId(result);
  return result.urls?.get ||
    result.urls?.result ||
    result.data?.urls?.get ||
    result.data?.urls?.result ||
    (predictionId ? `${WAVESPEED_RESULT_URL_BASE}/${predictionId}/result` : null);
}

function isWaveSpeedComplete(result = {}) {
  const status = String(result.status || result.data?.status || '').toLowerCase();
  return status === 'completed' || status === 'succeeded' || status === 'success';
}

function isWaveSpeedFailed(result = {}) {
  const status = String(result.status || result.data?.status || '').toLowerCase();
  return status === 'failed' || status === 'error' || status === 'canceled' || status === 'cancelled';
}

function isTransientNetworkError(errorOrStatus) {
  const text = typeof errorOrStatus === 'number'
    ? `HTTP ${errorOrStatus}`
    : String(errorOrStatus?.message || errorOrStatus || '').toLowerCase();
  if (typeof errorOrStatus === 'number') return [408, 409, 425, 429, 500, 502, 503, 504, 520, 522, 524].includes(errorOrStatus);
  return /fetch failed|network|socket|timeout|timed out|econnreset|etimedout|eai_again|enotfound|bad gateway|service unavailable|gateway timeout|temporar|rate limit|too many requests/.test(text);
}

async function fetchWithRetries(url, options = {}, retryOptions = {}) {
  const attempts = Math.max(1, Math.min(8, Number(retryOptions.attempts) || 4));
  const baseDelayMs = Math.max(250, Number(retryOptions.baseDelayMs) || 1200);
  const label = retryOptions.label || 'network request';
  let lastError = null;
  for (let attempt = 1; attempt <= attempts; attempt += 1) {
    try {
      const response = await fetch(url, options);
      if (!response.ok && isTransientNetworkError(response.status) && attempt < attempts) {
        lastError = new Error(`${label} failed with HTTP ${response.status}`);
        await wait(baseDelayMs * attempt);
        continue;
      }
      return response;
    } catch (error) {
      lastError = error;
      if (!isTransientNetworkError(error) || attempt >= attempts) break;
      await wait(baseDelayMs * attempt);
    }
  }
  const message = lastError?.message || String(lastError || 'unknown network error');
  throw new Error(`${label} failed after ${attempts} attempt(s): ${message}`);
}

async function runWaveSpeedPredictionMain(modelPath, payload, apiKey, options = {}) {
  const cleanModelPath = String(modelPath || '').replace(/^\/+/, '');
  const response = await fetchWithRetries(`${WAVESPEED_API_BASE}/${cleanModelPath}`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${String(apiKey || '').trim()}`,
      'Content-Type': 'application/json'
    },
    body: JSON.stringify(payload || {})
  }, { attempts: 4, label: 'WaveSpeed request' });
  const rawText = await response.text();
  let result = {};
  try { result = rawText ? JSON.parse(rawText) : {}; } catch (_error) { result = { message: rawText }; }
  if (!response.ok) throw new Error(result?.error?.message || result?.message || result?.msg || `WaveSpeed request failed. HTTP ${response.status}`);
  if (isWaveSpeedComplete(result) && extractWaveSpeedOutputUrls(result).length > 0) return result;
  const resultUrl = getWaveSpeedResultUrl(result);
  if (!resultUrl) {
    if (extractWaveSpeedOutputUrls(result).length > 0) return result;
    throw new Error('WaveSpeed returned no prediction id/result URL.');
  }
  const maxAttempts = Number(options.maxAttempts) || 180;
  const pollMs = Number(options.pollMs) || 2000;
  for (let attempt = 0; attempt < maxAttempts; attempt++) {
    await new Promise(resolve => setTimeout(resolve, pollMs));
    const pollResponse = await fetchWithRetries(resultUrl, { headers: { Authorization: `Bearer ${String(apiKey || '').trim()}` } }, { attempts: 3, baseDelayMs: 1000, label: 'WaveSpeed polling request' });
    const pollRaw = await pollResponse.text();
    let pollResult = {};
    try { pollResult = pollRaw ? JSON.parse(pollRaw) : {}; } catch (_error) { pollResult = { message: pollRaw }; }
    if (!pollResponse.ok) {
      if (attempt < 2) continue;
      throw new Error(pollResult?.error?.message || pollResult?.message || pollResult?.msg || `WaveSpeed polling failed. HTTP ${pollResponse.status}`);
    }
    if (isWaveSpeedComplete(pollResult) && extractWaveSpeedOutputUrls(pollResult).length > 0) return pollResult;
    if (isWaveSpeedFailed(pollResult)) throw new Error(pollResult.error?.message || pollResult.message || pollResult.msg || 'WaveSpeed generation failed.');
    if (extractWaveSpeedOutputUrls(pollResult).length > 0 && !String(pollResult.status || pollResult.data?.status || '').trim()) return pollResult;
  }
  throw new Error('WaveSpeed voice changer timed out.');
}

async function downloadUrlToFile(url, filePath) {
  const response = await fetchWithRetries(url, {}, { attempts: 4, label: 'Reel Finisher media download' });
  if (!response.ok) throw new Error(`Download failed. HTTP ${response.status}`);
  const data = Buffer.from(await response.arrayBuffer());
  fs.mkdirSync(path.dirname(filePath), { recursive: true });
  fs.writeFileSync(filePath, data);
  return filePath;
}

function elevenLabsErrorMessage(rawText, status) {
  let parsed = {};
  try { parsed = rawText ? JSON.parse(rawText) : {}; } catch (_error) { parsed = {}; }
  const detail = parsed?.detail;
  const message = detail?.message || detail?.status || parsed?.message || (typeof detail === 'string' ? detail : '') || rawText;
  const cleanMessage = String(message || '').replace(/\s+/g, ' ').trim().slice(0, 700);
  return cleanMessage || `ElevenLabs voice changer failed. HTTP ${status}`;
}

async function changeVoiceWithElevenLabs(audioPath, outputPath, options = {}) {
  const apiKey = readElevenLabsKey();
  const voiceId = String(options.voiceId || REEL_FINISHER_DEFAULT_VOICE_ID).trim();
  const modelId = String(options.modelId || REEL_FINISHER_DEFAULT_VOICE_MODEL).trim();
  const requestedOutputFormat = String(options.outputFormat || REEL_FINISHER_DEFAULT_VOICE_OUTPUT_FORMAT).trim();
  const outputFormat = REEL_FINISHER_VOICE_OUTPUT_FORMATS.has(requestedOutputFormat)
    ? requestedOutputFormat
    : REEL_FINISHER_DEFAULT_VOICE_OUTPUT_FORMAT;
  if (!apiKey) throw new Error('Add your ElevenLabs API key in Settings first, or turn Voice change off.');
  if (!voiceId) throw new Error('Add an ElevenLabs voice ID first, or turn Voice change off.');
  if (!modelId) throw new Error('Choose an ElevenLabs speech-to-speech model first.');
  if (!audioPath || !fs.existsSync(audioPath)) throw new Error('The extracted reel audio is unavailable.');

  const formData = new FormData();
  formData.append('audio', new Blob([fs.readFileSync(audioPath)], { type: mediaMimeFromPath(audioPath) }), path.basename(audioPath));
  formData.append('model_id', modelId);
  formData.append('remove_background_noise', String(options.removeBackgroundNoise !== false));
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 12 * 60 * 1000);
  try {
    const response = await fetchWithRetries(
      `${ELEVENLABS_API_BASE}/speech-to-speech/${encodeURIComponent(voiceId)}?output_format=${encodeURIComponent(outputFormat)}`,
      {
        method: 'POST',
        headers: { 'xi-api-key': apiKey },
        body: formData,
        signal: controller.signal
      },
      { attempts: 3, baseDelayMs: 1500, label: 'ElevenLabs voice changer' }
    );
    if (!response.ok) {
      const rawText = await response.text().catch(() => '');
      throw new Error(elevenLabsErrorMessage(rawText, response.status));
    }
    const data = Buffer.from(await response.arrayBuffer());
    if (!data.length) throw new Error('ElevenLabs returned an empty voice-changed audio file.');
    fs.mkdirSync(path.dirname(outputPath), { recursive: true });
    fs.writeFileSync(outputPath, data);
    return { outputPath, outputFormat, modelId, voiceId };
  } finally {
    clearTimeout(timeout);
  }
}

async function buildCaptionWaveform(audioPath, workDir, mediaDurationSeconds = 0, timelineOffsetSeconds = 0, requestedBins = 280) {
  const sampleRate = 4000;
  const binCount = Math.max(120, Math.min(480, Math.round(Number(requestedBins) || 280)));
  const mediaDuration = Math.max(0.1, Number(mediaDurationSeconds) || 0.1);
  const timelineOffset = Math.max(-10, Math.min(10, Number(timelineOffsetSeconds) || 0));
  const rawPath = path.join(workDir, 'caption-waveform.s16le');
  await runNativeProcess(getFfmpegPath(), [
    '-y',
    '-i', audioPath,
    '-vn',
    '-ac', '1',
    '-ar', String(sampleRate),
    '-f', 's16le',
    rawPath
  ], { timeoutMs: 4 * 60 * 1000, label: 'ffmpeg caption waveform analysis' });
  const pcm = fs.readFileSync(rawPath);
  const sampleCount = Math.floor(pcm.length / 2);
  if (!sampleCount) return [];
  const energy = Array.from({ length: binCount }, (_unused, index) => {
    const videoStart = mediaDuration * index / binCount;
    const videoEnd = mediaDuration * (index + 1) / binCount;
    const audioStart = videoStart - timelineOffset;
    const audioEnd = videoEnd - timelineOffset;
    const firstSample = Math.max(0, Math.floor(audioStart * sampleRate));
    const lastSample = Math.min(sampleCount, Math.ceil(audioEnd * sampleRate));
    if (audioEnd <= 0 || audioStart >= sampleCount / sampleRate || lastSample <= firstSample) return 0;
    let sumSquares = 0;
    let measured = 0;
    const stride = Math.max(1, Math.floor((lastSample - firstSample) / 160));
    for (let sampleIndex = firstSample; sampleIndex < lastSample; sampleIndex += stride) {
      const sample = pcm.readInt16LE(sampleIndex * 2) / 32768;
      sumSquares += sample * sample;
      measured += 1;
    }
    return measured ? Math.sqrt(sumSquares / measured) : 0;
  });
  const nonZero = energy.filter(value => value > 0).sort((left, right) => left - right);
  const reference = nonZero.length ? nonZero[Math.min(nonZero.length - 1, Math.floor(nonZero.length * 0.95))] : 1;
  return energy.map(value => Number(Math.pow(Math.max(0, Math.min(1, value / Math.max(reference, 0.00001))), 0.62).toFixed(3)));
}

async function buildCaptionTimelineFilmstrip(videoPath, workDir, mediaDurationSeconds = 0, requestedFrames = 12) {
  const duration = Math.max(0.1, Number(mediaDurationSeconds) || 0.1);
  const frameCount = Math.max(6, Math.min(20, Math.round(Number(requestedFrames) || 12)));
  const outputPath = path.join(workDir, 'caption-timeline-filmstrip.jpg');
  const sampleRate = Math.max(0.05, frameCount / duration);
  await runNativeProcess(getFfmpegPath(), [
    '-y',
    '-i', videoPath,
    '-vf', `fps=${sampleRate.toFixed(6)},scale=-1:96:flags=lanczos,tile=${frameCount}x1`,
    '-frames:v', '1',
    '-q:v', '4',
    outputPath
  ], { timeoutMs: 4 * 60 * 1000, label: 'ffmpeg caption timeline filmstrip' });
  if (!fs.existsSync(outputPath)) return '';
  return `data:image/jpeg;base64,${fs.readFileSync(outputPath).toString('base64')}`;
}

async function transcribeAudioWords(audioPath, durationSeconds = 0, options = {}) {
  const apiKey = readOpenAiKey();
  if (!apiKey) throw new Error('Add your OpenAI API key in Settings first.');
  const formData = new FormData();
  formData.append('file', new Blob([fs.readFileSync(audioPath)], { type: mediaMimeFromPath(audioPath) }), path.basename(audioPath));
  formData.append('model', 'whisper-1');
  formData.append('response_format', 'verbose_json');
  formData.append('timestamp_granularities[]', 'word');
  formData.append('timestamp_granularities[]', 'segment');
  formData.append('temperature', '0');
  if (String(options.language || '').trim() && String(options.language).trim().toLowerCase() !== 'auto') {
    formData.append('language', String(options.language).trim().toLowerCase());
  }
  const response = await fetchWithRetries('https://api.openai.com/v1/audio/transcriptions', {
    method: 'POST',
    headers: { Authorization: `Bearer ${apiKey}` },
    body: formData
  }, { attempts: 4, label: 'OpenAI transcription request' });
  const rawText = await response.text();
  let result = {};
  try { result = rawText ? JSON.parse(rawText) : {}; } catch (_error) { result = { text: rawText }; }
  if (!response.ok) throw new Error(result?.error?.message || rawText || `OpenAI transcription failed. HTTP ${response.status}`);
  const rawWords = (result.words || []).map(item => ({
    word: String(item.word || '').trim(),
    start: Number(item.start),
    end: Number(item.end)
  })).filter(item => item.word && Number.isFinite(item.start) && Number.isFinite(item.end));
  const rawSegments = (result.segments || []).map((item, index) => ({
    id: Number.isFinite(Number(item.id)) ? Number(item.id) : index,
    text: String(item.text || '').trim(),
    start: Number(item.start),
    end: Number(item.end)
  })).filter(item => Number.isFinite(item.start) && Number.isFinite(item.end) && item.end > item.start);
  if (rawWords.length > 0) {
    const normalized = reelCaptionTiming.normalizeWhisperTiming(rawWords, rawSegments, durationSeconds, {
      responseDuration: Number(result.duration) || 0,
      timelineOffsetSeconds: Number(options.timelineOffsetSeconds) || 0
    });
    return {
      text: result.text || normalized.words.map(item => item.word).join(' '),
      words: normalized.words,
      segments: normalized.segments,
      timingDiagnostics: normalized.diagnostics
    };
  }
  const fallbackWords = String(result.text || '').split(/\s+/).filter(Boolean);
  const responseDuration = Math.max(1, Number(result.duration) || Number(durationSeconds) || fallbackWords.length * 0.35);
  const rawFallbackWords = fallbackWords.map((word, index) => ({
    word,
    start: responseDuration * index / Math.max(1, fallbackWords.length),
    end: responseDuration * (index + 1) / Math.max(1, fallbackWords.length)
  }));
  const normalized = reelCaptionTiming.normalizeWhisperTiming(rawFallbackWords, rawSegments, durationSeconds, {
    responseDuration,
    timelineOffsetSeconds: Number(options.timelineOffsetSeconds) || 0
  });
  return {
    text: result.text || fallbackWords.join(' '),
    words: normalized.words,
    segments: normalized.segments,
    timingDiagnostics: { ...normalized.diagnostics, source: 'Transcript duration fallback' }
  };
}

function cleanCaptionWord(word) {
  return String(word || '').replace(/\s+/g, ' ').trim();
}

function buildCaptionChunks(words, durationSeconds = 0) {
  return reelCaptionTiming.buildCaptionChunks(words, durationSeconds);
}

function buildCaptionChunksFromText(text, durationSeconds = 0, timingWords = []) {
  return reelCaptionTiming.buildCaptionChunksFromText(text, durationSeconds, timingWords);
}

function normalizeApprovedCaptionChunks(input = [], durationSeconds = 0) {
  const duration = Math.max(0.1, Number(durationSeconds) || Number.MAX_SAFE_INTEGER);
  const chunks = (Array.isArray(input) ? input : [])
    .slice(0, 1000)
    .map((item, index) => {
      const text = String(item?.text || '').replace(/\s+/g, ' ').trim().slice(0, 500);
      const start = Math.max(0, Math.min(duration, Number(item?.start)));
      const requestedEnd = Number(item?.end);
      const end = Math.max(start + 0.05, Math.min(duration, Number.isFinite(requestedEnd) ? requestedEnd : start + 0.8));
      return { id: String(item?.id || `caption-${index + 1}`), text, start: Number(start.toFixed(3)), end: Number(end.toFixed(3)) };
    })
    .filter(item => item.text && Number.isFinite(item.start) && Number.isFinite(item.end) && item.start < duration && item.end > item.start)
    .sort((left, right) => left.start - right.start || left.end - right.end);
  for (let index = 1; index < chunks.length; index += 1) {
    if (chunks[index].start < chunks[index - 1].end - 0.01) {
      throw new Error(`Caption ${index + 1} starts before caption ${index} ends. Fix the highlighted timestamps before approving.`);
    }
  }
  return chunks;
}

function normalizeApprovedCaptionAnchor(input = {}, metadata = {}) {
  const width = Math.max(2, Number(metadata.width) || 1080);
  const height = Math.max(2, Number(metadata.height) || 1920);
  const x = Number(input?.x);
  const y = Number(input?.y);
  return {
    x: Math.round(Number.isFinite(x) ? Math.max(0, Math.min(width, x)) : width / 2),
    y: Math.round(Number.isFinite(y) ? Math.max(0, Math.min(height, y)) : height * 0.56),
    source: String(input?.source || 'human_review')
  };
}

function assTime(seconds, edge = 'start') {
  return reelCaptionTiming.assTime(seconds, edge);
}

function escapeAssText(text) {
  return String(text || '')
    .replace(/\\/g, '\\\\')
    .replace(/\{/g, '\\{')
    .replace(/\}/g, '\\}')
    .replace(/\r?\n/g, '\\N');
}

async function extractFrame(videoPath, outputPath, atSeconds) {
  await runNativeProcess(getFfmpegPath(), [
    '-y',
    '-ss', String(Math.max(0, Number(atSeconds) || 0)),
    '-i', videoPath,
    '-frames:v', '1',
    '-q:v', '3',
    outputPath
  ], { timeoutMs: 60000, label: 'ffmpeg frame extract' });
  return outputPath;
}

function parseJsonObjectFromText(text) {
  const raw = String(text || '').trim();
  try { return JSON.parse(raw); } catch (_error) {}
  const match = raw.match(/\{[\s\S]*\}/);
  if (match) {
    try { return JSON.parse(match[0]); } catch (_error) {}
  }
  return null;
}

function extractResponseText(result) {
  if (result?.output_text) return String(result.output_text);
  return (result?.output || []).flatMap(item => item?.content || []).map(item => item?.text || item?.output_text || '').filter(Boolean).join('\n');
}

function extractGeminiText(result) {
  return (result?.candidates || [])
    .flatMap(candidate => candidate?.content?.parts || [])
    .map(part => part?.text || '')
    .filter(Boolean)
    .join('\n')
    .trim();
}

async function uploadFileToGemini(filePath, mimeType = '') {
  const apiKey = readGeminiKey();
  if (!apiKey) throw new Error('Add your Gemini API key in Settings first.');
  const sourcePath = String(filePath || '').trim();
  if (!sourcePath || !fs.existsSync(sourcePath)) throw new Error('Gemini upload file is missing.');
  const mediaType = mimeType || mediaMimeFromPath(sourcePath);
  const data = fs.readFileSync(sourcePath);
  const startResponse = await fetch('https://generativelanguage.googleapis.com/upload/v1beta/files', {
    method: 'POST',
    headers: {
      'x-goog-api-key': apiKey,
      'X-Goog-Upload-Protocol': 'resumable',
      'X-Goog-Upload-Command': 'start',
      'X-Goog-Upload-Header-Content-Length': String(data.length),
      'X-Goog-Upload-Header-Content-Type': mediaType,
      'Content-Type': 'application/json'
    },
    body: JSON.stringify({ file: { display_name: path.basename(sourcePath) } })
  });
  const uploadUrl = startResponse.headers.get('x-goog-upload-url');
  const startText = await startResponse.text();
  if (!startResponse.ok || !uploadUrl) throw new Error(startText || `Gemini upload start failed. HTTP ${startResponse.status}`);
  const uploadResponse = await fetch(uploadUrl, {
    method: 'POST',
    headers: {
      'Content-Length': String(data.length),
      'X-Goog-Upload-Offset': '0',
      'X-Goog-Upload-Command': 'upload, finalize'
    },
    body: data
  });
  const uploadText = await uploadResponse.text();
  let uploadResult = {};
  try { uploadResult = uploadText ? JSON.parse(uploadText) : {}; } catch (_error) { uploadResult = { text: uploadText }; }
  if (!uploadResponse.ok) throw new Error(uploadResult?.error?.message || uploadText || `Gemini upload failed. HTTP ${uploadResponse.status}`);
  let file = uploadResult.file || uploadResult;
  const name = file.name || '';
  for (let attempt = 0; attempt < 30 && name; attempt += 1) {
    const state = String(file.state || '').toUpperCase();
    if (!state || state === 'ACTIVE') break;
    if (state === 'FAILED') throw new Error('Gemini file processing failed.');
    await new Promise(resolve => setTimeout(resolve, 2000));
    const pollResponse = await fetch(`https://generativelanguage.googleapis.com/v1beta/${name}`, {
      headers: { 'x-goog-api-key': apiKey }
    });
    const pollText = await pollResponse.text();
    let pollResult = {};
    try { pollResult = pollText ? JSON.parse(pollText) : {}; } catch (_error) { pollResult = { text: pollText }; }
    if (!pollResponse.ok) throw new Error(pollResult?.error?.message || pollText || `Gemini file polling failed. HTTP ${pollResponse.status}`);
    file = pollResult.file || pollResult;
  }
  return {
    name: file.name,
    uri: file.uri || file.fileUri,
    mimeType: file.mimeType || file.mime_type || mediaType,
    sizeBytes: data.length,
    state: file.state || ''
  };
}

async function transcribeVideoForSeedanceAi(videoPath, workDir) {
  const sourcePath = String(videoPath || '').trim();
  if (!sourcePath || !fs.existsSync(sourcePath)) throw new Error('Choose a source video that still exists on disk.');
  const metadata = await probeVideo(sourcePath);
  const audioPath = path.join(workDir, 'seedance-ai-audio.wav');
  await runNativeProcess(getFfmpegPath(), [
    '-y',
    '-i', sourcePath,
    '-vn',
    '-ac', '1',
    '-ar', '16000',
    '-c:a', 'pcm_s16le',
    audioPath
  ], { timeoutMs: 8 * 60 * 1000, label: 'ffmpeg Seedance AI audio extract' });
  const transcript = await transcribeAudioWords(audioPath, metadata.duration);
  return { transcript, metadata };
}

async function extractSeedanceAiFrames(videoPath, options = {}) {
  const sourcePath = String(videoPath || '').trim();
  if (!sourcePath || !fs.existsSync(sourcePath)) throw new Error('Choose a source video that still exists on disk.');
  const metadata = await probeVideo(sourcePath);
  const duration = Math.max(1, Number(metadata.duration) || 1);
  const count = Math.max(4, Math.min(12, Number(options.count) || 8));
  const workDir = options.workDir || fs.mkdtempSync(path.join(os.tmpdir(), 'holeai-seedance-ai-frames-'));
  fs.mkdirSync(workDir, { recursive: true });
  const sampleTimes = Array.from({ length: count }, (_unused, index) => {
    const ratio = count === 1 ? 0.5 : (index + 0.5) / count;
    return Number(Math.min(duration - 0.1, Math.max(0.15, duration * ratio)).toFixed(2));
  });
  const frames = [];
  for (let index = 0; index < sampleTimes.length; index += 1) {
    const framePath = path.join(workDir, `frame-${String(index + 1).padStart(2, '0')}.jpg`);
    await extractFrame(sourcePath, framePath, sampleTimes[index]);
    frames.push({ index: index + 1, time: sampleTimes[index], path: framePath });
  }
  return { metadata, frames, workDir };
}

async function callGeminiForSeedanceAi({ videoPath, transcriptText, frames, model, userContext, sendVideo = true }) {
  const apiKey = readGeminiKey();
  if (!apiKey) throw new Error('Add your Gemini API key in Settings first.');
  const cleanModel = String(model || 'gemini-3.1-pro-preview').trim() || 'gemini-3.1-pro-preview';
  const prompt = `You are the Gemini step from a Seedance viral-video recreation workflow.
I want you to describe this uploaded video frame by frame, scene by scene.
Use an accurate description of the story and what happens.
The goal is to help recreate the sequence with a different consented/synthetic model, not to copy the original person's identity.

Rules:
- Extract the full story, shot order, visual actions, setting, camera grammar, pacing, framing, lighting, captions/text overlays, dialogue, sound design, costume/props, transitions, and emotional arc.
- Break it down like the guide example: Scene 1, Scene 2, etc. Each scene should include Visuals & Actions, setting, action, transition, camera, sound/caption notes, and anything Seedance must preserve.
- Do not instruct copying the real person's identity or likeness.
- If a video is attached, analyze the video directly. If sampled frames are attached, use them as chronological anchors.
- Return strict JSON only.

Optional user context:
${String(userContext || '').trim() || 'None'}

Transcript:
${String(transcriptText || '').slice(0, 24000)}

JSON shape:
{
  "summary": "one paragraph",
  "durationSeconds": number,
  "aspectRatio": "string",
  "hook": "string",
  "setting": "string",
  "cameraStyle": "string",
  "lighting": "string",
  "subjectActions": "string",
  "emotionalArc": "string",
  "beatTimeline": [{"start": number, "end": number, "visual": "string", "dialogue": "string", "purpose": "string"}],
  "storyboardGuidance": [{"frame": number, "time": "string", "shot": "string", "action": "string", "camera": "string", "captionOrDialogue": "string"}],
  "storyboardSheetGuidance": "instructions for making one 8-panel storyboard sheet image",
  "seedanceNotes": "string",
  "riskNotes": "string"
}`;
  const parts = [];
  let uploadedVideo = null;
  if (sendVideo && videoPath) {
    uploadedVideo = await uploadFileToGemini(videoPath, mediaMimeFromPath(videoPath));
    if (!uploadedVideo.uri) throw new Error('Gemini uploaded the video but returned no file URI.');
    parts.push({ fileData: { fileUri: uploadedVideo.uri, mimeType: uploadedVideo.mimeType || mediaMimeFromPath(videoPath) } });
  }
  parts.push({ text: prompt });
  if (!uploadedVideo) {
    for (const frame of frames || []) {
      const data = fs.readFileSync(frame.path).toString('base64');
      parts.push({ text: `Frame ${frame.index} at ${frame.time}s` });
      parts.push({ inlineData: { mimeType: 'image/jpeg', data } });
    }
  }
  const payload = {
    contents: [{ role: 'user', parts }],
    generationConfig: { responseMimeType: 'application/json' }
  };
  const response = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(cleanModel)}:generateContent`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'x-goog-api-key': apiKey
    },
    body: JSON.stringify(payload)
  });
  const rawText = await response.text();
  let result = {};
  try { result = rawText ? JSON.parse(rawText) : {}; } catch (_error) { result = { text: rawText }; }
  if (!response.ok) throw new Error(result?.error?.message || rawText || `Gemini analysis failed. HTTP ${response.status}`);
  const text = extractGeminiText(result);
  return { raw: result, text, parsed: parseJsonObjectFromText(text), uploadedVideo, sourceMode: uploadedVideo ? 'video' : 'frames' };
}

async function stitchSeedanceAiClips(videoPaths = [], outputPath = '') {
  const clips = (videoPaths || []).map(item => String(item || '').trim()).filter(Boolean);
  if (clips.length < 2) throw new Error('Choose at least two clips to stitch.');
  for (const clip of clips) {
    if (!fs.existsSync(clip)) throw new Error(`Clip does not exist: ${clip}`);
  }
  const outPath = String(outputPath || '').trim() || path.join(app.getPath('videos'), `holeai-seedance-ai-${Date.now()}.mp4`);
  const workDir = fs.mkdtempSync(path.join(os.tmpdir(), 'holeai-seedance-ai-stitch-'));
  const ffmpeg = getFfmpegPath();
  try {
    const normalized = [];
    for (let index = 0; index < clips.length; index += 1) {
      const target = path.join(workDir, `norm-${index + 1}.mp4`);
      await runNativeProcess(ffmpeg, [
        '-y',
        '-i', clips[index],
        '-vf', 'scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:(ow-iw)/2:(oh-ih)/2',
        '-c:v', 'libx264',
        '-c:a', 'aac',
        '-r', '30',
        target
      ], { timeoutMs: 10 * 60 * 1000, label: 'ffmpeg Seedance AI normalize' });
      normalized.push(target);
    }
    const concatPath = path.join(workDir, 'concat.txt');
    fs.writeFileSync(concatPath, normalized.map(filePath => `file '${filePath.replace(/'/g, "'\\''")}'`).join('\n'), 'utf8');
    fs.mkdirSync(path.dirname(outPath), { recursive: true });
    await runNativeProcess(ffmpeg, [
      '-y',
      '-f', 'concat',
      '-safe', '0',
      '-i', concatPath,
      '-c:v', 'libx264',
      '-c:a', 'aac',
      outPath
    ], { timeoutMs: 20 * 60 * 1000, label: 'ffmpeg Seedance AI stitch' });
    return { outputPath: outPath, size: fs.statSync(outPath).size };
  } finally {
    try { fs.rmSync(workDir, { recursive: true, force: true }); } catch (_error) {}
  }
}

async function estimateCaptionAnchor(videoPath, metadata, workDir) {
  const width = Number(metadata.width) || 1080;
  const height = Number(metadata.height) || 1920;
  const fallback = { x: Math.round(width / 2), y: Math.round(height * 0.56), source: 'fallback' };
  try {
    const framePath = path.join(workDir, 'caption-anchor.jpg');
    await extractFrame(videoPath, framePath, Math.min(Math.max(0.5, (Number(metadata.duration) || 1) * 0.35), 4));
    const frameBase64 = fs.readFileSync(framePath).toString('base64');
    const payload = {
      model: 'gpt-5.4-mini',
      reasoning: { effort: 'low' },
      input: [{
        role: 'user',
        content: [
          {
            type: 'input_text',
            text: `Find the best caption anchor for TikTok-style captions on this vertical reel frame.
Return JSON only. Put the caption at chest/upper-torso level, centered on the person, below the mouth and above the waist. Avoid covering the face. Coordinates are pixels in a ${width}x${height} frame.
If the person is not detectable, use lower-middle chest-style placement.`
          },
          { type: 'input_image', image_url: `data:image/jpeg;base64,${frameBase64}` }
        ]
      }],
      text: {
        format: {
          type: 'json_schema',
          name: 'caption_anchor',
          strict: true,
          schema: {
            type: 'object',
            additionalProperties: false,
            required: ['x', 'y', 'confidence', 'reason'],
            properties: {
              x: { type: 'integer', minimum: 0, maximum: width },
              y: { type: 'integer', minimum: 0, maximum: height },
              confidence: { type: 'number' },
              reason: { type: 'string' }
            }
          }
        }
      }
    };
    const result = await runDeduplicatedOpenAiResponse(payload, { purpose: 'reel_finisher_caption_anchor', dedupeKey: `caption-anchor:${crypto.createHash('sha1').update(fs.readFileSync(framePath)).digest('hex')}` });
    const parsed = parseJsonObjectFromText(extractResponseText(result)) || parseJsonObjectFromText(JSON.stringify(result));
    const x = Math.round(Number(parsed?.x));
    const y = Math.round(Number(parsed?.y));
    if (Number.isFinite(x) && Number.isFinite(y)) {
      return {
        x: Math.max(80, Math.min(width - 80, x)),
        y: Math.max(Math.round(height * 0.38), Math.min(Math.round(height * 0.76), y)),
        source: 'vision'
      };
    }
  } catch (_error) {}
  return fallback;
}

async function analyzeSourceVideoCaptions(videoPath, options = {}) {
  const sourcePath = String(videoPath || '').trim();
  if (!sourcePath || !fs.existsSync(sourcePath)) throw new Error('Choose a source video that still exists on disk.');
  const metadata = await probeVideo(sourcePath);
  const duration = Math.max(1, Number(metadata.duration) || 1);
  const sampleTimes = Array.from(new Set([
    Math.min(duration - 0.1, Math.max(0.25, duration * 0.12)),
    Math.min(duration - 0.1, Math.max(0.5, duration * 0.28)),
    Math.min(duration - 0.1, Math.max(0.75, duration * 0.46)),
    Math.min(duration - 0.1, Math.max(1, duration * 0.64)),
    Math.min(duration - 0.1, Math.max(1.25, duration * 0.82))
  ].map(value => Number(value.toFixed(2))).filter(value => Number.isFinite(value) && value >= 0)));
  const workDir = fs.mkdtempSync(path.join(os.tmpdir(), 'holeai-source-caption-flow-'));
  try {
    const frameParts = [];
    for (let index = 0; index < sampleTimes.length; index += 1) {
      const framePath = path.join(workDir, `frame-${index + 1}.jpg`);
      await extractFrame(sourcePath, framePath, sampleTimes[index]);
      frameParts.push({
        type: 'input_image',
        image_url: `data:image/jpeg;base64,${fs.readFileSync(framePath).toString('base64')}`
      });
    }
    const stat = fs.statSync(sourcePath);
    const dedupeKey = `source-caption-flow:${crypto.createHash('sha1').update(`${sourcePath}:${stat.size}:${stat.mtimeMs}:${sampleTimes.join(',')}`).digest('hex')}`;
    const payload = {
      model: options.model || 'gpt-5.4-mini',
      reasoning: { effort: 'low' },
      input: [{
        role: 'user',
        content: [
          {
            type: 'input_text',
            text: `Analyze these sampled frames from a short social reel source video.
Detect whether there are visible burned-in captions/subtitles/text bars intended as spoken captions.
Ignore UI chrome, watermarks, usernames, tiny logos, and decorative text.
If captions exist, reconstruct the caption/content flow from the visible words in chronological order. Use lowercase for caption text.
Return JSON only.`
          },
          ...frameParts
        ]
      }],
      text: {
        format: {
          type: 'json_schema',
          name: 'source_caption_flow',
          strict: true,
          schema: {
            type: 'object',
            additionalProperties: false,
            required: ['hasCaptions', 'confidence', 'captionStyle', 'detectedLines', 'reconstructedCaption', 'flowSummary', 'notes'],
            properties: {
              hasCaptions: { type: 'boolean' },
              confidence: { type: 'number' },
              captionStyle: { type: 'string' },
              detectedLines: {
                type: 'array',
                items: {
                  type: 'object',
                  additionalProperties: false,
                  required: ['frameIndex', 'timeSeconds', 'text'],
                  properties: {
                    frameIndex: { type: 'integer' },
                    timeSeconds: { type: 'number' },
                    text: { type: 'string' }
                  }
                }
              },
              reconstructedCaption: { type: 'string' },
              flowSummary: { type: 'string' },
              notes: { type: 'string' }
            }
          }
        }
      }
    };
    const result = await runDeduplicatedOpenAiResponse(payload, { purpose: 'content_mode_source_caption_flow', dedupeKey });
    const parsed = parseJsonObjectFromText(extractResponseText(result)) || parseJsonObjectFromText(JSON.stringify(result)) || {};
    const lines = Array.isArray(parsed.detectedLines) ? parsed.detectedLines.map((line, index) => ({
      frameIndex: Math.max(1, Math.min(sampleTimes.length, Number(line.frameIndex) || index + 1)),
      timeSeconds: Number.isFinite(Number(line.timeSeconds)) ? Number(line.timeSeconds) : sampleTimes[index] || 0,
      text: String(line.text || '').toLowerCase().replace(/\s+/g, ' ').trim()
    })).filter(line => line.text) : [];
    return {
      hasCaptions: Boolean(parsed.hasCaptions),
      confidence: Math.max(0, Math.min(1, Number(parsed.confidence) || 0)),
      captionStyle: String(parsed.captionStyle || '').trim(),
      detectedLines: lines,
      reconstructedCaption: String(parsed.reconstructedCaption || '').toLowerCase().replace(/\s+/g, ' ').trim(),
      flowSummary: String(parsed.flowSummary || '').trim(),
      notes: String(parsed.notes || '').trim(),
      duration,
      sampledTimes: sampleTimes,
      frameCount: frameParts.length
    };
  } finally {
    try { fs.rmSync(workDir, { recursive: true, force: true }); } catch (_error) {}
  }
}

function normalizeCaptionHexColor(value, fallback = '#ffffff') {
  const raw = String(value || '').trim();
  if (/^#[0-9a-f]{6}$/i.test(raw)) return raw.toLowerCase();
  if (/^#[0-9a-f]{3}$/i.test(raw)) return `#${raw.slice(1).split('').map(char => `${char}${char}`).join('')}`.toLowerCase();
  return fallback;
}

function clampCaptionStyleNumber(value, fallback, minimum, maximum) {
  const parsed = Number(value);
  return Math.max(minimum, Math.min(maximum, Number.isFinite(parsed) ? parsed : fallback));
}

function normalizeCaptionStyle(input = {}, metadata = {}, anchor = {}) {
  const width = Math.max(2, Number(metadata.width) || 1080);
  const height = Math.max(2, Number(metadata.height) || 1920);
  const alignment = ['left', 'center', 'right'].includes(String(input.alignment || '').toLowerCase())
    ? String(input.alignment).toLowerCase()
    : 'center';
  const caseMode = ['preserve', 'lower', 'upper', 'title'].includes(String(input.caseMode || '').toLowerCase())
    ? String(input.caseMode).toLowerCase()
    : 'lower';
  const autoPosition = input.autoPosition !== false;
  const fallbackWeight = input.bold === false ? 400 : 700;
  const fontWeight = Math.round(clampCaptionStyleNumber(input.fontWeight, fallbackWeight, 300, 900) / 100) * 100;
  return {
    fontFamily: 'TikTok Sans',
    fontWeight,
    fontScale: clampCaptionStyleNumber(input.fontScale, 1, 0.55, 2),
    bold: fontWeight >= 700,
    italic: input.italic === true,
    underline: input.underline === true,
    caseMode,
    alignment,
    letterSpacing: clampCaptionStyleNumber(input.letterSpacing, 0, -5, 20),
    textColor: normalizeCaptionHexColor(input.textColor, '#ffffff'),
    opacity: clampCaptionStyleNumber(input.opacity, 100, 0, 100),
    outlineEnabled: input.outlineEnabled !== false,
    outlineColor: normalizeCaptionHexColor(input.outlineColor, '#000000'),
    outlineWidth: clampCaptionStyleNumber(input.outlineWidth, 4.9, 0, 18),
    backgroundEnabled: input.backgroundEnabled === true,
    backgroundColor: normalizeCaptionHexColor(input.backgroundColor, '#000000'),
    backgroundOpacity: clampCaptionStyleNumber(input.backgroundOpacity, 55, 0, 100),
    backgroundPadding: clampCaptionStyleNumber(input.backgroundPadding, 10, 0, 35),
    glowEnabled: input.glowEnabled === true,
    glowColor: normalizeCaptionHexColor(input.glowColor, '#ffffff'),
    glowOpacity: clampCaptionStyleNumber(input.glowOpacity, 55, 0, 100),
    glowSize: clampCaptionStyleNumber(input.glowSize, 7, 0, 30),
    glowBlur: clampCaptionStyleNumber(input.glowBlur, 5, 0, 20),
    shadowEnabled: input.shadowEnabled !== false,
    shadowColor: normalizeCaptionHexColor(input.shadowColor, '#000000'),
    shadowOpacity: clampCaptionStyleNumber(input.shadowOpacity, 70, 0, 100),
    shadowBlur: clampCaptionStyleNumber(input.shadowBlur, 1.5, 0, 12),
    shadowOffsetX: clampCaptionStyleNumber(input.shadowOffsetX, 0, -30, 30),
    shadowOffsetY: clampCaptionStyleNumber(input.shadowOffsetY, 3, -30, 30),
    autoPosition,
    positionX: autoPosition
      ? clampCaptionStyleNumber((Number(anchor.x) / width) * 100, 50, 2, 98)
      : clampCaptionStyleNumber(input.positionX, 50, 2, 98),
    positionY: autoPosition
      ? clampCaptionStyleNumber((Number(anchor.y) / height) * 100, 56, 2, 98)
      : clampCaptionStyleNumber(input.positionY, 56, 2, 98)
  };
}

function captionStyleText(value, caseMode = 'lower') {
  const text = String(value || '').replace(/\s+/g, ' ').trim();
  if (caseMode === 'upper') return text.toUpperCase();
  if (caseMode === 'title') return text.toLowerCase().replace(/(^|\s)([a-z])/g, (_match, space, char) => `${space}${char.toUpperCase()}`);
  if (caseMode === 'preserve') return text;
  return text.toLowerCase();
}

function assStyleColor(hexColor, opacity = 100) {
  const clean = normalizeCaptionHexColor(hexColor, '#ffffff').slice(1);
  const red = clean.slice(0, 2);
  const green = clean.slice(2, 4);
  const blue = clean.slice(4, 6);
  const alpha = Math.round(255 * (1 - clampCaptionStyleNumber(opacity, 100, 0, 100) / 100)).toString(16).padStart(2, '0');
  return `&H${alpha}${blue}${green}${red}`.toUpperCase();
}

function writeAssFile(filePath, chunks, metadata, anchor, requestedStyle = {}) {
  const width = Number(metadata.width) || 1080;
  const height = Number(metadata.height) || 1920;
  const style = normalizeCaptionStyle(requestedStyle, metadata, anchor);
  const fontName = `TikTok Sans W${style.fontWeight}`;
  const fontSize = Math.max(24, Math.min(160, Math.round(width * 0.063 * style.fontScale)));
  const x = Math.round(width * style.positionX / 100);
  const y = Math.round(height * style.positionY / 100);
  const alignment = style.alignment === 'left' ? 4 : style.alignment === 'right' ? 6 : 5;
  const mainOutline = style.outlineEnabled ? style.outlineWidth : 0;
  const primaryColor = assStyleColor(style.textColor, style.opacity);
  const outlineColor = assStyleColor(style.outlineColor, 100);
  const transparent = '&HFF000000';
  const events = [];
  chunks.forEach(chunk => {
    const text = escapeAssText(captionStyleText(chunk.text, style.caseMode));
    const timing = `${assTime(chunk.start, 'start')},${assTime(chunk.end, 'end')}`;
    const common = `{\\an${alignment}\\pos(${x},${y})}`;
    if (style.backgroundEnabled) {
      events.push(`Dialogue: 0,${timing},CaptionBackground,,0,0,0,,${common}${text}`);
    }
    if (style.shadowEnabled && style.shadowOpacity > 0) {
      const shadowX = x + style.shadowOffsetX;
      const shadowY = y + style.shadowOffsetY;
      events.push(`Dialogue: 1,${timing},CaptionShadow,,0,0,0,,{\\an${alignment}\\pos(${shadowX},${shadowY})\\blur${style.shadowBlur}}${text}`);
    }
    if (style.glowEnabled && style.glowOpacity > 0 && style.glowSize > 0) {
      events.push(`Dialogue: 2,${timing},CaptionGlow,,0,0,0,,{\\an${alignment}\\pos(${x},${y})\\bord${style.glowSize}\\blur${style.glowBlur}}${text}`);
    }
    events.push(`Dialogue: 3,${timing},TikTokCustom,,0,0,0,,${common}${text}`);
  });
  const body = [
    '[Script Info]',
    'Title: HoleA.I Custom Captions - TikTok Sans',
    'ScriptType: v4.00+',
    'WrapStyle: 2',
    'ScaledBorderAndShadow: yes',
    `PlayResX: ${width}`,
    `PlayResY: ${height}`,
    'YCbCr Matrix: TV.709',
    '',
    '[V4+ Styles]',
    'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding',
    `Style: TikTokCustom,${fontName},${fontSize},${primaryColor},&H000000FF,${outlineColor},${transparent},0,${style.italic ? -1 : 0},${style.underline ? -1 : 0},0,100,100,${style.letterSpacing},0,1,${mainOutline},0,${alignment},70,70,70,1`,
    `Style: CaptionShadow,${fontName},${fontSize},${assStyleColor(style.shadowColor, style.shadowOpacity)},&H000000FF,${transparent},${transparent},0,${style.italic ? -1 : 0},${style.underline ? -1 : 0},0,100,100,${style.letterSpacing},0,1,0,0,${alignment},70,70,70,1`,
    `Style: CaptionGlow,${fontName},${fontSize},${assStyleColor(style.glowColor, style.glowOpacity)},&H000000FF,${assStyleColor(style.glowColor, style.glowOpacity)},${transparent},0,${style.italic ? -1 : 0},${style.underline ? -1 : 0},0,100,100,${style.letterSpacing},0,1,${style.glowSize},0,${alignment},70,70,70,1`,
    `Style: CaptionBackground,${fontName},${fontSize},${transparent},&H000000FF,${assStyleColor(style.backgroundColor, style.backgroundOpacity)},${transparent},0,${style.italic ? -1 : 0},${style.underline ? -1 : 0},0,100,100,${style.letterSpacing},0,3,${style.backgroundPadding},0,${alignment},70,70,70,1`,
    '',
    '[Events]',
    'Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text',
    ...events
  ].join('\n');
  fs.writeFileSync(filePath, body, 'utf8');
  return { filePath, style };
}

function writeCaptionBitmapTrack(workDir, requestedTrack, chunks, metadata) {
  if (!requestedTrack || requestedTrack.renderer !== 'chromium_canvas_supersampled_v2') return null;
  const width = Math.max(2, Math.round(Number(metadata.width) || 1080));
  const height = Math.max(2, Math.round(Number(metadata.height) || 1920));
  const supersampleScale = Number(requestedTrack.supersampleScale) || 0;
  const downsampler = String(requestedTrack.downsampler || '');
  const alphaMode = String(requestedTrack.alphaMode || '');
  if (supersampleScale !== 2) throw new Error(`Caption preview lock used ${supersampleScale || 0}x supersampling instead of the required 2x quality profile.`);
  if (!['webgl_lanczos3', 'canvas_high_quality_fallback'].includes(downsampler)) throw new Error(`Caption preview lock used an unsupported downsampler: ${downsampler || 'none'}.`);
  if (!['premultiplied_rgba', 'premultiplied_canvas'].includes(alphaMode)) throw new Error(`Caption preview lock used an unsupported alpha pipeline: ${alphaMode || 'none'}.`);
  if (Math.round(Number(requestedTrack.width) || 0) !== width || Math.round(Number(requestedTrack.height) || 0) !== height) {
    throw new Error(`Caption preview lock is ${requestedTrack.width || 0}x${requestedTrack.height || 0}, but the source is ${width}x${height}. Reopen caption review and approve again.`);
  }
  const frames = Array.isArray(requestedTrack.frames) ? requestedTrack.frames : [];
  if (frames.length !== chunks.length) {
    throw new Error(`Caption preview lock has ${frames.length} frame(s), but ${chunks.length} approved caption(s) need rendering.`);
  }
  const decodePng = (dataUrl, label) => {
    const match = /^data:image\/png;base64,([a-z0-9+/=]+)$/i.exec(String(dataUrl || ''));
    if (!match) throw new Error(`${label} is not a valid locked PNG preview.`);
    const buffer = Buffer.from(match[1], 'base64');
    if (buffer.length < 24 || buffer.length > 20 * 1024 * 1024 || buffer.subarray(0, 8).toString('hex') !== '89504e470d0a1a0a') {
      throw new Error(`${label} failed PNG validation.`);
    }
    if (buffer.readUInt32BE(16) !== width || buffer.readUInt32BE(20) !== height) {
      throw new Error(`${label} is ${buffer.readUInt32BE(16)}x${buffer.readUInt32BE(20)} instead of ${width}x${height}.`);
    }
    return buffer;
  };
  const blankName = 'caption-preview-blank.png';
  const blankBuffer = decodePng(requestedTrack.blankPngDataUrl, 'The blank caption preview');
  const blankHash = crypto.createHash('sha256').update(blankBuffer).digest('hex');
  fs.writeFileSync(path.join(workDir, blankName), blankBuffer);
  const frameHashes = [];
  const frameNames = frames.map((frame, index) => {
    const chunk = chunks[index];
    const lockedText = String(frame?.text || '').replace(/\s+/g, ' ').trim();
    const approvedText = String(chunk?.text || '').replace(/\s+/g, ' ').trim();
    if (lockedText !== approvedText) throw new Error(`Caption ${index + 1} changed after its preview was locked. Approve it again.`);
    const frameName = `caption-preview-${String(index + 1).padStart(3, '0')}.png`;
    const frameBuffer = decodePng(frame?.pngDataUrl, `Caption ${index + 1} preview`);
    frameHashes.push(crypto.createHash('sha256').update(frameBuffer).digest('hex'));
    fs.writeFileSync(path.join(workDir, frameName), frameBuffer);
    return frameName;
  });
  const timeline = [];
  let cursor = 0;
  const append = (fileName, duration) => {
    const safeDuration = Math.max(0, Number(duration) || 0);
    if (safeDuration < 0.001) return;
    timeline.push({ fileName, duration: safeDuration });
  };
  chunks.forEach((chunk, index) => {
    const start = Math.max(cursor, Number(chunk.start) || 0);
    const end = Math.max(start, Number(chunk.end) || start);
    append(blankName, start - cursor);
    append(frameNames[index], end - start);
    cursor = end;
  });
  append(blankName, Math.max(0, (Number(metadata.duration) || cursor) - cursor));
  if (!timeline.length) throw new Error('The locked caption preview timeline is empty.');
  const concatLines = ['ffconcat version 1.0'];
  timeline.forEach(entry => {
    concatLines.push(`file '${entry.fileName}'`);
    concatLines.push(`duration ${entry.duration.toFixed(6)}`);
  });
  concatLines.push(`file '${timeline[timeline.length - 1].fileName}'`);
  const concatPath = path.join(workDir, 'caption-preview-track.ffconcat');
  fs.writeFileSync(concatPath, `${concatLines.join('\n')}\n`, 'utf8');
  const manifestHash = crypto.createHash('sha256').update(JSON.stringify({
    renderer: requestedTrack.renderer,
    supersampleScale,
    downsampler,
    alphaMode,
    width,
    height,
    blankHash,
    frameHashes,
    timing: chunks.map(chunk => [Number(chunk.start), Number(chunk.end), String(chunk.text || '')])
  })).digest('hex');
  return { renderer: requestedTrack.renderer, supersampleScale, downsampler, alphaMode, manifestHash, concatPath, frameCount: frameNames.length, width, height };
}

function reelFrameRateNumber(metadata = {}) {
  const raw = String(metadata.frameRate || '').trim();
  const parts = raw.split('/').map(Number);
  const parsed = parts.length === 2 && Number.isFinite(parts[0]) && Number.isFinite(parts[1]) && parts[1] !== 0
    ? parts[0] / parts[1]
    : Number(raw);
  return Math.max(1, Math.min(120, Number.isFinite(parsed) && parsed > 0 ? parsed : 30));
}

function capCutMatchedExportSettings(metadata = {}, bitrateScale = 1) {
  const width = Math.max(2, Number(metadata.width) || 1080);
  const height = Math.max(2, Number(metadata.height) || 1920);
  const frameRate = reelFrameRateNumber(metadata);
  const pixelRateScale = (width * height * frameRate) / (1080 * 1920 * 30);
  const targetBitrate = Math.round(
    Math.max(2_000_000, Math.min(80_000_000, 15_000_000 * pixelRateScale * Math.max(0.7, Math.min(1.25, Number(bitrateScale) || 1)))) / 100_000
  ) * 100_000;
  const gopFrames = Math.max(12, Math.round(frameRate * 2));
  const minimumKeyframeInterval = Math.max(1, Math.round(frameRate));
  const maxBitrate = Math.round(Math.min(100_000_000, targetBitrate * 2) / 100_000) * 100_000;
  const bufferSize = Math.round(Math.min(200_000_000, targetBitrate * 4) / 100_000) * 100_000;
  const pixels = width * height;
  const level = pixels <= 1920 * 1080 && frameRate <= 30
    ? '4.0'
    : pixels <= 1920 * 1080 && frameRate <= 60
      ? '4.2'
      : pixels <= 3840 * 2160 && frameRate <= 30
        ? '5.1'
        : '5.2';
  return { targetBitrate, maxBitrate, bufferSize, gopFrames, minimumKeyframeInterval, bFrames: 3, crf: 14, level, frameRate };
}

function appendCapCutMatchedVideoEncoderArgs(args, metadata, { hardware = true, bitrateScale = 1 } = {}) {
  const settings = capCutMatchedExportSettings(metadata, bitrateScale);
  if (hardware) {
    args.push('-c:v', 'h264_qsv', '-preset', 'medium', '-global_quality', '16', '-b:v', String(settings.targetBitrate));
  } else {
    args.push('-c:v', 'libx264', '-preset', 'slow', '-crf', String(settings.crf));
  }
  args.push(
    '-maxrate', String(settings.maxBitrate),
    '-bufsize', String(settings.bufferSize),
    '-g', String(settings.gopFrames),
    '-keyint_min', String(settings.minimumKeyframeInterval),
    '-bf', String(settings.bFrames),
    '-refs', '4',
    '-profile:v', 'high',
    '-level:v', settings.level,
    '-pix_fmt', hardware ? 'nv12' : 'yuv420p'
  );
  return settings;
}

function repurposeQualityBitrateScale(value = 1) {
  const quality = Math.max(0.7, Math.min(1, Number(value) || 1));
  return 1 + ((quality - 0.7) / 0.3) * 0.25;
}

function buildVideoRepurposeFilter({ mirror = false, strength = 0.35, width = 1080, height = 1920 } = {}) {
  const safeStrength = Math.max(0.05, Math.min(1, Number(strength) || 0.35));
  const lerpAroundOne = (min, max) => 1 + ((min + Math.random() * (max - min)) - 1) * safeStrength;
  const cropPercent = 1 - (Math.random() * 0.007 + 0.001) * safeStrength;
  const zoom = 1 + Math.random() * 0.006 * safeStrength;
  const renderCropPercent = Math.max(0.97, Math.min(0.9999, cropPercent / zoom));
  const outputWidth = Math.max(2, Math.floor((Number(width) || 1080) / 2) * 2);
  const outputHeight = Math.max(2, Math.floor((Number(height) || 1920) / 2) * 2);
  const saturation = lerpAroundOne(0.995, 1.01);
  const contrast = lerpAroundOne(0.995, 1.01);
  const brightness = (Math.random() * 0.006 - 0.003) * safeStrength;
  const sharpenAmount = 0.08 + 0.12 * safeStrength;
  const noiseStrength = (0.04 + Math.random() * 0.1) * safeStrength;
  const filters = [
    `crop=trunc(iw*${renderCropPercent.toFixed(6)}/2)*2:trunc(ih*${renderCropPercent.toFixed(6)}/2)*2`,
    `scale=${outputWidth}:${outputHeight}:flags=lanczos+accurate_rnd+full_chroma_int`,
    `eq=saturation=${saturation.toFixed(5)}:contrast=${contrast.toFixed(5)}:brightness=${brightness.toFixed(5)}`,
    `unsharp=5:5:${sharpenAmount.toFixed(3)}`,
    `noise=alls=${noiseStrength.toFixed(3)}:allf=t`
  ];
  if (mirror && Math.random() < 0.5) filters.push('hflip');
  filters.push('setsar=1');
  return filters.join(',');
}

async function stripMetadataOptional(filePath) {
  const exiftool = findNativeTool('exiftool', 'exiftool.exe', []);
  if (!exiftool) return;
  try {
    await runNativeProcess(exiftool, ['-all=', '-overwrite_original', filePath], { timeoutMs: 45000, label: 'exiftool' });
  } catch (_error) {}
}

function makeReelOutputNames(sourcePath) {
  const sourceBase = safeFileName(path.basename(sourcePath, path.extname(sourcePath))).slice(0, 90) || 'reel';
  const stamp = new Date().toISOString().replace(/[-:TZ.]/g, '').slice(0, 14);
  const unique = `${stamp}_${crypto.randomBytes(3).toString('hex')}`;
  return {
    sourceBase,
    unique,
    original: `${sourceBase}_original_${unique}.mp4`
  };
}

async function finishReelJob(payload = {}, onProgress = () => {}) {
  const sourcePath = String(payload.sourcePath || '').trim();
  const captionSourcePath = String(payload.captionSourcePath || '').trim();
  const outputFolder = String(payload.outputFolder || '').trim();
  const voiceId = String(payload.voiceId || REEL_FINISHER_DEFAULT_VOICE_ID).trim();
  const voiceModel = String(payload.voiceModel || REEL_FINISHER_DEFAULT_VOICE_MODEL).trim();
  const voiceOutputFormat = String(payload.voiceOutputFormat || REEL_FINISHER_DEFAULT_VOICE_OUTPUT_FORMAT).trim();
  const captionsEnabled = payload.captionsEnabled !== false;
  const voiceEnabled = payload.voiceEnabled !== false;
  const captionReviewOnly = captionsEnabled && payload.captionReviewOnly === true;
  const captionReviewApproved = captionsEnabled && payload.captionReviewApproved === true;
  const finishMode = captionsEnabled && voiceEnabled
    ? 'Captions + voice'
    : captionsEnabled
      ? 'Captions only'
      : voiceEnabled
        ? 'Voice only'
        : 'No captions or voice';
  if (!sourcePath || !fs.existsSync(sourcePath)) throw new Error('Choose a source reel that still exists on disk.');
  if (captionsEnabled && captionSourcePath && !fs.existsSync(captionSourcePath)) throw new Error('The linked original caption-source reel no longer exists on disk.');
  if (!outputFolder) throw new Error('Choose an output folder first.');
  if (voiceEnabled && !captionReviewOnly && !readElevenLabsKey()) throw new Error('Add your ElevenLabs API key in Settings first, or turn Voice change off.');
  if (voiceEnabled && !captionReviewOnly && !voiceId) throw new Error('Add an ElevenLabs voice ID first, or turn Voice change off.');
  fs.mkdirSync(outputFolder, { recursive: true });

  const ffmpeg = getFfmpegPath();
  const workDir = fs.mkdtempSync(path.join(os.tmpdir(), 'holeai-reel-finisher-'));
  const names = makeReelOutputNames(sourcePath);
  const extractedAudioPath = path.join(workDir, 'source-audio.wav');
  const convertedAudioPath = path.join(workDir, 'voice-changed.mp3');
  const assPath = path.join(workDir, 'captions.ass');
  const originalPath = uniqueSavePath(outputFolder, names.original);
  const repurposeCopies = payload.repurposeEnabled === false
    ? 0
    : Math.max(0, Math.min(5, Number(payload.repurposeCopies ?? 2) || 0));
  const repurposePaths = Array.from({ length: repurposeCopies }, (_unused, index) => (
    uniqueSavePath(outputFolder, `repurpose${index + 1}_${names.sourceBase}_${names.unique}.mp4`)
  ));

  try {
    onProgress({ step: 'probing', message: 'Reading video metadata' });
    const metadata = await probeVideo(sourcePath);
    const requestedCaptionOffsetSeconds = Math.max(-5, Math.min(5, (Number(payload.captionTimingOffsetMs) || 0) / 1000));
    const captionTimelineOffsetSeconds = (Number(metadata.audioOffsetSeconds) || 0) + requestedCaptionOffsetSeconds;
    let captionWaveform = [];
    let captionFilmstrip = '';
    const approvedCaptionChunks = captionReviewApproved
      ? normalizeApprovedCaptionChunks(payload.approvedCaptionChunks, metadata.duration)
      : [];
    if (captionReviewApproved && !approvedCaptionChunks.length) {
      throw new Error('The approved caption draft is empty. Add at least one timed caption before rendering.');
    }

    if ((captionsEnabled && !captionReviewApproved) || voiceEnabled) {
      onProgress({ step: 'extracting_audio', message: 'Extracting lossless reel audio' });
      await runNativeProcess(ffmpeg, ['-y', '-i', sourcePath, '-vn', '-c:a', 'pcm_s16le', '-ar', '48000', '-ac', '2', extractedAudioPath], { timeoutMs: 8 * 60 * 1000, label: 'ffmpeg lossless audio extract' });
    }

    if (captionReviewOnly) {
      onProgress({ step: 'caption_timeline', message: 'Building the editable waveform and video filmstrip' });
      const [waveformResult, filmstripResult] = await Promise.allSettled([
        buildCaptionWaveform(extractedAudioPath, workDir, metadata.duration, metadata.audioOffsetSeconds, 320),
        buildCaptionTimelineFilmstrip(sourcePath, workDir, metadata.duration, 12)
      ]);
      captionWaveform = waveformResult.status === 'fulfilled' ? waveformResult.value : [];
      captionFilmstrip = filmstripResult.status === 'fulfilled' ? filmstripResult.value : '';
    }

    if (voiceEnabled && !captionReviewOnly) {
      onProgress({ step: 'voice_changing', message: 'Changing voice directly with ElevenLabs' });
      await changeVoiceWithElevenLabs(extractedAudioPath, convertedAudioPath, {
        voiceId,
        modelId: voiceModel,
        outputFormat: voiceOutputFormat,
        removeBackgroundNoise: payload.removeBackgroundNoise !== false
      });
    }

    let transcript = { text: '', words: [], segments: [], timingDiagnostics: null };
    let sourceCaptionFlow = null;
    let ocrCaptionText = '';
    let chunks = [];
    let anchor = null;
    let captionTextSource = '';
    let captionStyle = null;
    let captionBitmapTrack = null;
    if (captionsEnabled) {
      if (captionReviewApproved) {
        chunks = approvedCaptionChunks;
        transcript = {
          text: chunks.map(chunk => chunk.text).join(' '),
          words: [],
          segments: [],
          timingDiagnostics: {
            source: 'Human-approved exact timestamps',
            wordCount: 0,
            segmentCount: 0,
            audioTimelineOffsetMs: Math.round(captionTimelineOffsetSeconds * 1000)
          }
        };
        anchor = normalizeApprovedCaptionAnchor(payload.approvedCaptionAnchor, metadata);
        captionTextSource = 'human_approved';
        onProgress({ step: 'approved_captions', message: `Using ${chunks.length} human-approved timed captions` });
      } else {
        const smokeTranscript = isReelFinisherSmokeTest ? String(process.env.HOLEAI_REEL_FINISHER_SMOKE_TRANSCRIPT || '').trim() : '';
        if (smokeTranscript) {
          const smokeWords = smokeTranscript.split(/\s+/).filter(Boolean);
          const smokeDuration = Math.max(1, Number(metadata.duration) || smokeWords.length * 0.4);
          const normalizedSmokeTiming = reelCaptionTiming.normalizeWhisperTiming(
            smokeWords.map((word, index) => ({
              word,
              start: index * smokeDuration / smokeWords.length,
              end: (index + 1) * smokeDuration / smokeWords.length
            })),
            [],
            metadata.duration,
            { responseDuration: smokeDuration, timelineOffsetSeconds: captionTimelineOffsetSeconds }
          );
          transcript = {
            text: smokeTranscript,
            words: normalizedSmokeTiming.words,
            segments: [],
            timingDiagnostics: { ...normalizedSmokeTiming.diagnostics, source: 'Offline timing smoke fixture' }
          };
          onProgress({ step: 'transcribing', message: 'Using offline smoke-test caption timings' });
        } else {
          onProgress({ step: 'transcribing', message: 'Transcribing speech with word + segment timing alignment' });
          transcript = await transcribeAudioWords(extractedAudioPath, metadata.duration, {
            timelineOffsetSeconds: captionTimelineOffsetSeconds,
            language: payload.captionLanguage || 'auto'
          });
        }
        if (payload.sourceCaptionOcr !== false) {
          const captionOcrPath = captionSourcePath || sourcePath;
          onProgress({ step: 'source_caption_ocr', message: captionSourcePath ? 'Reading captions from linked original source reel' : 'Checking final reel frames for existing captions' });
          try {
            sourceCaptionFlow = await analyzeSourceVideoCaptions(captionOcrPath, { model: payload.openAiTextModel || 'gpt-5.4-mini' });
          } catch (_error) {
            sourceCaptionFlow = null;
          }
        }
        ocrCaptionText = sourceCaptionFlow?.hasCaptions && Number(sourceCaptionFlow.confidence || 0) >= 0.55
          ? String(sourceCaptionFlow.reconstructedCaption || '').trim()
          : '';
        if (ocrCaptionText) {
          const alignedCaptionText = reelCaptionTiming.alignCaptionTextToTimingWords(ocrCaptionText, transcript.words, metadata.duration);
          chunks = buildCaptionChunks(alignedCaptionText.words, metadata.duration);
          transcript.timingDiagnostics = {
            ...(transcript.timingDiagnostics || {}),
            textAlignment: alignedCaptionText.diagnostics
          };
        } else {
          chunks = buildCaptionChunks(transcript.words, metadata.duration);
        }
        captionTextSource = ocrCaptionText ? 'source_ocr' : 'audio_transcript';
        transcript.timingDiagnostics = {
          ...(transcript.timingDiagnostics || {}),
          containerAudioOffsetMs: Math.round((Number(metadata.audioOffsetSeconds) || 0) * 1000),
          requestedSyncOffsetMs: Math.round(requestedCaptionOffsetSeconds * 1000),
          frameRate: Number(metadata.frameRateNumber) || reelCaptionTiming.parseFrameRate(metadata.frameRate, 30),
          assPrecisionMs: 10
        };
        if (!chunks.length) throw new Error('No caption words were detected in this reel. Turn Captions off to finish it without text.');

        onProgress({ step: 'caption_anchor', message: 'Finding chest-level caption position' });
        anchor = smokeTranscript
          ? { x: Math.round((Number(metadata.width) || 1080) / 2), y: Math.round((Number(metadata.height) || 1920) * 0.56), source: 'offline_smoke' }
          : await estimateCaptionAnchor(sourcePath, metadata, workDir);
      }

      captionStyle = normalizeCaptionStyle(payload.captionStyle, metadata, anchor);

      if (captionReviewOnly) {
        const reviewChunks = chunks.map((chunk, index) => ({
          id: `caption-${index + 1}`,
          text: String(chunk.text || ''),
          start: Number(Number(chunk.start || 0).toFixed(3)),
          end: Number(Number(chunk.end || 0).toFixed(3))
        }));
        onProgress({ step: 'awaiting_caption_approval', message: `Caption draft ready: review ${reviewChunks.length} timed caption blocks` });
        return {
          ok: true,
          reviewRequired: true,
          sourcePath,
          captionSourcePath: captionSourcePath || sourcePath,
          outputFolder,
          transcriptText: transcript.text,
          captionChunks: reviewChunks,
          captionCount: reviewChunks.length,
          captionAnchor: anchor,
          captionStyle,
          captionTiming: transcript.timingDiagnostics,
          captionWaveform,
          captionFilmstrip,
          sourceCaptionFlow,
          captionTextSource,
          captionsEnabled: true,
          voiceEnabled,
          finishMode,
          videoMetadata: {
            width: metadata.width,
            height: metadata.height,
            duration: metadata.duration,
            frameRate: metadata.frameRate,
            frameRateNumber: metadata.frameRateNumber,
            audioOffsetSeconds: metadata.audioOffsetSeconds
          },
          outputs: []
        };
      }

      captionBitmapTrack = captionReviewApproved
        ? writeCaptionBitmapTrack(workDir, payload.captionBitmapTrack, chunks, metadata)
        : null;
      if (captionReviewApproved && !isReelFinisherSmokeTest && !captionBitmapTrack) {
        throw new Error('Approved captions are missing their locked live-preview pixels. Reopen the reel review and approve again.');
      }
      if (!captionBitmapTrack) {
        writeAssFile(assPath, chunks, metadata, anchor, captionStyle);
        const fontDir = getCaptionFontDir();
        if (!fontDir) throw new Error('Bundled TikTok Sans caption-weight fonts were not found in assets/fonts.');
        const workFontDir = path.join(workDir, 'fonts');
        fs.mkdirSync(workFontDir, { recursive: true });
        [300, 400, 500, 600, 700, 800, 900].forEach(weight => {
          const fileName = `TikTokSans36pt-W${weight}.ttf`;
          fs.copyFileSync(path.join(fontDir, fileName), path.join(workFontDir, fileName));
        });
      }
    }

    const renderMessage = captionsEnabled && voiceEnabled
      ? 'Rendering captioned reel with converted voice'
      : captionsEnabled
        ? 'Rendering captioned reel with original voice'
        : voiceEnabled
          ? 'Rendering voice-changed reel without captions'
          : 'Rendering reel without captions or voice change';
    const appendColorMetadataArgs = (args) => {
      const safeColorValue = value => /^[a-z0-9_-]+$/i.test(String(value || '')) && !['unknown', 'unspecified', 'reserved'].includes(String(value || '').toLowerCase());
      args.push('-color_range', safeColorValue(metadata.colorRange) ? metadata.colorRange : 'tv');
      args.push('-colorspace', safeColorValue(metadata.colorSpace) ? metadata.colorSpace : 'bt709');
      args.push('-color_trc', safeColorValue(metadata.colorTransfer) ? metadata.colorTransfer : 'bt709');
      args.push('-color_primaries', safeColorValue(metadata.colorPrimaries) ? metadata.colorPrimaries : 'bt709');
    };
    const buildMasterRenderArgs = ({ copyVideo = false, hardware = true } = {}) => {
      const args = ['-y', '-i', sourcePath];
      if (captionBitmapTrack) args.push('-f', 'concat', '-safe', '0', '-i', captionBitmapTrack.concatPath);
      const voiceInputIndex = captionBitmapTrack ? 2 : 1;
      if (voiceEnabled) args.push('-i', convertedAudioPath);
      if (copyVideo) {
        args.push('-map', '0:v:0', '-map', voiceEnabled ? `${voiceInputIndex}:a:0` : '0:a?');
        args.push('-c:v', 'copy');
      } else {
        if (captionBitmapTrack) {
          const filter = hardware
            ? '[1:v]format=rgba,premultiply=inplace=1[captionpm];[0:v][captionpm]overlay=0:0:eof_action=repeat:shortest=0:format=auto:alpha=premultiplied[captioned];[captioned]format=nv12[videoout]'
            : '[1:v]format=rgba,premultiply=inplace=1[captionpm];[0:v][captionpm]overlay=0:0:eof_action=repeat:shortest=0:format=auto:alpha=premultiplied[videoout]';
          args.push('-filter_complex', filter, '-map', '[videoout]', '-map', voiceEnabled ? `${voiceInputIndex}:a:0` : '0:a?');
        } else {
          args.push('-map', '0:v:0', '-map', voiceEnabled ? `${voiceInputIndex}:a:0` : '0:a?');
          const filters = [];
          if (captionsEnabled) filters.push('ass=captions.ass:fontsdir=fonts');
          if (hardware) filters.push('format=nv12');
          if (filters.length) args.push('-vf', filters.join(','));
        }
        appendCapCutMatchedVideoEncoderArgs(args, metadata, { hardware });
        appendColorMetadataArgs(args);
      }
      if (!voiceEnabled && copyVideo) args.push('-c:a', 'copy');
      else args.push('-c:a', 'aac', '-b:a', '192k', '-ar', '48000');
      if (voiceEnabled) args.push('-shortest');
      args.push('-map_metadata', '-1', '-map_chapters', '-1', '-movflags', '+faststart', originalPath);
      return args;
    };

    const capCutSettings = capCutMatchedExportSettings(metadata);
    let capCutQualityEncoderAvailable = true;
    let videoRenderMode = captionsEnabled ? 'Studio-quality one-pass H.264 (CRF 14)' : 'Lossless video stream copy';
    const renderCapCutMatchedMaster = async (label) => {
      try {
        await runNativeProcess(ffmpeg, buildMasterRenderArgs({ copyVideo: false, hardware: false }), { timeoutMs: 25 * 60 * 1000, label: `${label} quality encoder`, cwd: workDir });
      } catch (_qualityError) {
        capCutQualityEncoderAvailable = false;
        videoRenderMode = 'Studio-quality Intel Quick Sync H.264 fallback';
        onProgress({ step: 'render_fallback', message: 'The software quality encoder is unavailable; using the high-quality Intel Quick Sync fallback' });
        await runNativeProcess(ffmpeg, buildMasterRenderArgs({ copyVideo: false, hardware: true }), { timeoutMs: 25 * 60 * 1000, label: `${label} Intel Quick Sync fallback`, cwd: workDir });
      }
    };
    onProgress({ step: 'render_original', message: captionsEnabled ? `${renderMessage} directly from the original with studio-quality CRF 14 H.264` : `${renderMessage} with lossless video copy` });
    if (captionsEnabled) {
      await renderCapCutMatchedMaster('ffmpeg studio-quality one-pass reel render');
    } else {
      try {
        await runNativeProcess(ffmpeg, buildMasterRenderArgs({ copyVideo: true }), { timeoutMs: 25 * 60 * 1000, label: 'ffmpeg lossless reel remux', cwd: workDir });
      } catch (_copyError) {
        videoRenderMode = 'Studio-quality one-pass H.264 compatibility render';
        onProgress({ step: 'render_fallback', message: 'Source codec cannot be copied to MP4; using one studio-quality compatibility render' });
        await renderCapCutMatchedMaster('ffmpeg studio-quality compatibility render');
      }
    }
    await stripMetadataOptional(originalPath);

    const renderRepurpose = async (outputPath, index) => {
      const quality = Math.max(0.7, Math.min(1, Number(payload.repurposeQuality) || 0.96));
      const bitrateScale = repurposeQualityBitrateScale(quality);
      const repurposeSettings = capCutMatchedExportSettings(metadata, bitrateScale);
      onProgress({ step: `repurpose_${index}`, message: `Creating high-quality repurpose ${index} at ${(repurposeSettings.targetBitrate / 1_000_000).toFixed(1)} Mbps` });
      const buildRepurposeArgs = (hardware) => {
        const repurposeBaseFilter = buildVideoRepurposeFilter({
          mirror: !!payload.repurposeMirror,
          strength: payload.repurposeStrength ?? 0.35,
          width: metadata.width,
          height: metadata.height
        });
        const args = ['-y', '-i', sourcePath];
        if (captionBitmapTrack) args.push('-f', 'concat', '-safe', '0', '-i', captionBitmapTrack.concatPath);
        const voiceInputIndex = captionBitmapTrack ? 2 : 1;
        if (voiceEnabled) args.push('-i', convertedAudioPath);
        if (captionBitmapTrack) {
          const filter = hardware
            ? `[0:v]${repurposeBaseFilter}[base];[1:v]format=rgba,premultiply=inplace=1[captionpm];[base][captionpm]overlay=0:0:eof_action=repeat:shortest=0:format=auto:alpha=premultiplied[captioned];[captioned]format=nv12[videoout]`
            : `[0:v]${repurposeBaseFilter}[base];[1:v]format=rgba,premultiply=inplace=1[captionpm];[base][captionpm]overlay=0:0:eof_action=repeat:shortest=0:format=auto:alpha=premultiplied[videoout]`;
          args.push('-filter_complex', filter, '-map', '[videoout]', '-map', voiceEnabled ? `${voiceInputIndex}:a:0` : '0:a?');
        } else {
          const repurposeFilters = [repurposeBaseFilter];
          if (captionsEnabled) repurposeFilters.push('ass=captions.ass:fontsdir=fonts');
          if (hardware) repurposeFilters.push('format=nv12');
          args.push('-map', '0:v:0', '-map', voiceEnabled ? `${voiceInputIndex}:a:0` : '0:a?', '-vf', repurposeFilters.join(','));
        }
        appendCapCutMatchedVideoEncoderArgs(args, metadata, { hardware, bitrateScale });
        appendColorMetadataArgs(args);
        args.push('-c:a', 'aac', '-b:a', '192k', '-ar', '48000');
        if (voiceEnabled) args.push('-shortest');
        args.push('-map_metadata', '-1', '-map_chapters', '-1', '-movflags', '+faststart', outputPath);
        return args;
      };
      if (capCutQualityEncoderAvailable) {
        try {
          await runNativeProcess(ffmpeg, buildRepurposeArgs(false), { timeoutMs: 25 * 60 * 1000, label: `ffmpeg studio-quality repurpose ${index}`, cwd: workDir });
        } catch (_qualityError) {
          capCutQualityEncoderAvailable = false;
          await runNativeProcess(ffmpeg, buildRepurposeArgs(true), { timeoutMs: 25 * 60 * 1000, label: `ffmpeg Intel Quick Sync repurpose fallback ${index}`, cwd: workDir });
        }
      } else {
        await runNativeProcess(ffmpeg, buildRepurposeArgs(true), { timeoutMs: 25 * 60 * 1000, label: `ffmpeg Intel Quick Sync repurpose ${index}`, cwd: workDir });
      }
      await stripMetadataOptional(outputPath);
    };

    for (let index = 0; index < repurposePaths.length; index += 1) {
      await renderRepurpose(repurposePaths[index], index + 1);
    }

    const outputs = [originalPath, ...repurposePaths].map(filePath => ({
      filePath,
      filename: path.basename(filePath),
      size: fs.statSync(filePath).size
    }));
    onProgress({ step: 'done', message: 'Reel finisher complete', outputs });
    return {
      ok: true,
      sourcePath,
      captionSourcePath: captionsEnabled ? captionSourcePath || sourcePath : '',
      outputFolder,
      transcriptText: transcript.text,
      captionCount: chunks.length,
      captionAnchor: anchor,
      captionStyle,
      captionTiming: transcript.timingDiagnostics,
      sourceCaptionFlow,
      captionTextSource: captionsEnabled ? captionTextSource : '',
      captionReviewApproved,
      captionsEnabled,
      voiceEnabled,
      finishMode,
      videoRenderMode,
      capCutMatchedExport: captionsEnabled || videoRenderMode !== 'Lossless video stream copy' ? {
        qualityMode: capCutQualityEncoderAvailable ? `CRF ${capCutSettings.crf}` : 'QSV global quality 16',
        targetBitrate: capCutSettings.targetBitrate,
        maxBitrate: capCutSettings.maxBitrate,
        bufferSize: capCutSettings.bufferSize,
        crf: capCutQualityEncoderAvailable ? capCutSettings.crf : null,
        gopFrames: capCutSettings.gopFrames,
        bFrames: capCutSettings.bFrames,
        referenceFrames: 4,
        profile: 'High',
        level: capCutSettings.level,
        color: 'BT.709',
        audioBitrate: 192000,
        audioSampleRate: 48000,
        encoder: capCutQualityEncoderAvailable ? 'libx264 slow' : 'h264_qsv',
        hardware: !capCutQualityEncoderAvailable,
        sourceToOutputPasses: 1,
        intermediateVideoEncode: false
      } : null,
      captionVisualRenderer: captionBitmapTrack?.renderer || (captionsEnabled ? 'libass_fallback' : ''),
      captionVisualQuality: captionBitmapTrack ? {
        supersampleScale: captionBitmapTrack.supersampleScale,
        downsampler: captionBitmapTrack.downsampler,
        alphaMode: captionBitmapTrack.alphaMode,
        compositor: 'ffmpeg_overlay_premultiplied',
        manifestHash: captionBitmapTrack.manifestHash,
        frameCount: captionBitmapTrack.frameCount
      } : null,
      captionRenderStyle: captionsEnabled
        ? `${captionBitmapTrack ? `Preview-locked 2x ${captionBitmapTrack.downsampler === 'webgl_lanczos3' ? 'Lanczos' : 'high-quality'} bitmap` : 'ASS fallback'} - TikTok Sans ${captionStyle?.fontWeight || 700} weight - ${captionStyle?.caseMode || 'lower'} case - ${captionStyle?.shadowEnabled ? 'shadow' : 'no shadow'}`
        : '',
      outputs
    };
  } catch (error) {
    try { if (fs.existsSync(originalPath) && fs.statSync(originalPath).size < 1000) fs.rmSync(originalPath, { force: true }); } catch (_cleanupError) {}
    throw error;
  } finally {
    try { fs.rmSync(workDir, { recursive: true, force: true }); } catch (_error) {}
  }
}

function configureManagedDownloads(targetSession, label) {
  const root = path.join(app.getPath('downloads'), 'HoleAI-App-Downloads', label);
  fs.mkdirSync(root, { recursive: true });
  targetSession.on('will-download', (_event, item) => {
    const filename = safeFileName(item.getFilename());
    const savePath = uniqueSavePath(root, filename);
    item.setSavePath(savePath);
    item.once('done', (_doneEvent, state) => {
      if (state === 'completed') {
        const payload = {
          label,
          filePath: savePath,
          filename: path.basename(savePath),
          url: item.getURL(),
          mimeType: item.getMimeType ? item.getMimeType() : '',
          receivedBytes: item.getReceivedBytes ? item.getReceivedBytes() : 0,
          totalBytes: item.getTotalBytes ? item.getTotalBytes() : 0,
          completedAt: Date.now()
        };
        console.log(`HoleAI managed download saved: ${savePath}`);
        BrowserWindow.getAllWindows().forEach((window) => {
          window.webContents.send('hole-ai-managed-download-complete', payload);
        });
      }
    });
  });
}

ipcMain.handle('hole-ai-reel-finisher-select-videos', async (_event, defaultPath) => {
  const result = await dialog.showOpenDialog({
    title: 'Choose reels to finish',
    defaultPath: defaultPath || app.getPath('videos'),
    properties: ['openFile', 'multiSelections'],
    filters: [
      { name: 'Videos', extensions: ['mp4', 'mov', 'm4v', 'webm', 'mkv'] },
      { name: 'All files', extensions: ['*'] }
    ]
  });
  if (result.canceled) return [];
  return (result.filePaths || []).filter(filePath => {
    try { return fs.existsSync(filePath); } catch (_error) { return false; }
  }).map(filePath => ({
    filePath,
    filename: path.basename(filePath),
    size: fs.statSync(filePath).size
  }));
});

ipcMain.handle('hole-ai-reel-finisher-select-caption-source-video', async (_event, defaultPath) => {
  const result = await dialog.showOpenDialog({
    title: 'Choose original source reel with real captions',
    defaultPath: defaultPath || app.getPath('videos'),
    properties: ['openFile'],
    filters: [
      { name: 'Videos', extensions: ['mp4', 'mov', 'm4v', 'webm', 'mkv'] },
      { name: 'All files', extensions: ['*'] }
    ]
  });
  if (result.canceled || !result.filePaths?.[0]) return null;
  const filePath = result.filePaths[0];
  if (!fs.existsSync(filePath)) return null;
  return {
    filePath,
    filename: path.basename(filePath),
    size: fs.statSync(filePath).size
  };
});

ipcMain.handle('hole-ai-reel-finisher-select-output-folder', async (_event, defaultPath) => {
  const result = await dialog.showOpenDialog({
    title: 'Choose reel finisher output folder',
    defaultPath: defaultPath || app.getPath('videos'),
    properties: ['openDirectory', 'createDirectory']
  });
  return result.canceled ? '' : (result.filePaths?.[0] || '');
});

ipcMain.handle('hole-ai-reel-finisher-open-results-folder', async (_event, payload = {}) => {
  const requestedFiles = Array.isArray(payload.files) ? payload.files : [];
  const existingFiles = requestedFiles
    .map(filePath => String(filePath || '').trim())
    .filter(filePath => filePath && fs.existsSync(filePath) && fs.statSync(filePath).isFile())
    .sort((left, right) => fs.statSync(right).mtimeMs - fs.statSync(left).mtimeMs);
  if (existingFiles.length) {
    shell.showItemInFolder(existingFiles[0]);
    return { opened: true, folder: path.dirname(existingFiles[0]), selectedFile: existingFiles[0] };
  }
  const outputFolder = String(payload.outputFolder || '').trim();
  if (!outputFolder || !fs.existsSync(outputFolder) || !fs.statSync(outputFolder).isDirectory()) {
    throw new Error('No finished Reel Finisher folder was found. Choose an output folder and run a reel first.');
  }
  const openError = await shell.openPath(outputFolder);
  if (openError) throw new Error(openError);
  return { opened: true, folder: outputFolder, selectedFile: '' };
});

ipcMain.handle('hole-ai-reel-finisher-default-inbox', async () => automationReelFinisherInboxPath());

ipcMain.handle('hole-ai-reel-finisher-review-folder', async () => automationReelFinisherReviewPath());

ipcMain.handle('hole-ai-reel-finisher-select-watch-folder', async (_event, defaultPath) => {
  const result = await dialog.showOpenDialog({
    title: 'Choose reel finisher watch folder',
    defaultPath: defaultPath || app.getPath('videos'),
    properties: ['openDirectory']
  });
  return result.canceled ? '' : (result.filePaths?.[0] || '');
});

ipcMain.handle('hole-ai-reel-finisher-scan-watch-folder', async (_event, payload = {}) => {
  const folder = String(typeof payload === 'string' ? payload : payload.folder || '').trim();
  if (!folder) return [];
  if (!fs.existsSync(folder) || !fs.statSync(folder).isDirectory()) {
    throw new Error('The Reel Finisher watch folder does not exist.');
  }
  const entries = fs.readdirSync(folder, { withFileTypes: true });
  const bundles = entries
    .filter(entry => entry.isDirectory())
    .map(entry => path.join(folder, entry.name, 'manifest.json'))
    .filter(manifestPath => fs.existsSync(manifestPath))
    .map(manifestPath => {
      const manifest = readJsonFile(manifestPath, null);
      if (!manifest || manifest.schema !== 'holeai.reelFinisher.bundle.v1') return null;
      const bundleDir = path.dirname(manifestPath);
      const toEditPath = path.resolve(bundleDir, manifest.toEdit || '');
      const captionSourcePath = path.resolve(bundleDir, manifest.captionSource || '');
      const bundleRoot = `${path.resolve(bundleDir)}${path.sep}`;
      if (!toEditPath.startsWith(bundleRoot) || !captionSourcePath.startsWith(bundleRoot)) return null;
      if (!fs.existsSync(toEditPath) || !fs.existsSync(captionSourcePath)) return null;
      const stat = fs.statSync(toEditPath);
      return {
        filePath: toEditPath,
        filename: path.basename(toEditPath),
        size: stat.size,
        mtimeMs: Math.max(stat.mtimeMs, fs.statSync(manifestPath).mtimeMs),
        captionSourcePath,
        captionSourceFilename: path.basename(captionSourcePath),
        bundleId: manifest.id || path.basename(bundleDir),
        bundleDir,
        manifestPath,
        sourceName: manifest.sourceName || ''
      };
    })
    .filter(Boolean);
  const looseVideoEntries = entries
    .filter(entry => entry.isFile() && REEL_FINISHER_VIDEO_EXTENSIONS.has(path.extname(entry.name).toLowerCase()));
  const looseOriginalByBase = new Map();
  for (const entry of looseVideoEntries) {
    const ext = path.extname(entry.name);
    const base = path.basename(entry.name, ext);
    const match = base.match(/^(.*)_original$/i);
    if (match) looseOriginalByBase.set(match[1].toLowerCase(), entry);
  }
  const looseVideos = looseVideoEntries
    .filter(entry => !/_original$/i.test(path.basename(entry.name, path.extname(entry.name))))
    .map(entry => {
      const filePath = path.join(folder, entry.name);
      const stat = fs.statSync(filePath);
      const ext = path.extname(entry.name);
      const base = path.basename(entry.name, ext).replace(/_toedit$/i, '');
      const captionSourceEntry = looseOriginalByBase.get(base.toLowerCase()) || null;
      const captionSourcePath = captionSourceEntry ? path.join(folder, captionSourceEntry.name) : '';
      return {
        filePath,
        filename: entry.name,
        size: stat.size,
        mtimeMs: stat.mtimeMs,
        captionSourcePath,
        captionSourceFilename: captionSourceEntry?.name || '',
        bundleId: captionSourceEntry ? `${base}_loose_pair` : '',
        sourceName: captionSourceEntry ? `${base}${ext}` : ''
      };
    })
    .filter(item => item.size > 0);
  return [...bundles, ...looseVideos].sort((a, b) => a.mtimeMs - b.mtimeMs);
});

ipcMain.handle('hole-ai-reel-finisher-prepare-captions', async (event, payload = {}) => {
  const jobId = String(payload.jobId || crypto.randomUUID());
  const sendProgress = (patch) => {
    try {
      event.sender.send('hole-ai-reel-finisher-progress', {
        jobId,
        at: Date.now(),
        ...patch
      });
    } catch (_error) {}
  };
  sendProgress({ step: 'starting_caption_review', message: 'Preparing caption draft for human review' });
  const result = await finishReelJob({
    ...payload,
    captionsEnabled: true,
    captionReviewOnly: true,
    captionReviewApproved: false
  }, sendProgress);
  return { jobId, ...result };
});

ipcMain.handle('hole-ai-reel-finisher-run', async (event, payload = {}) => {
  const jobId = String(payload.jobId || crypto.randomUUID());
  const sendProgress = (patch) => {
    try {
      event.sender.send('hole-ai-reel-finisher-progress', {
        jobId,
        at: Date.now(),
        ...patch
      });
    } catch (_error) {}
  };
  sendProgress({ step: 'starting', message: 'Starting reel finisher' });
  const result = await finishReelJob(payload, sendProgress);
  return { jobId, ...result };
});

ipcMain.handle('hole-ai-select-download-folder', async (_event, defaultPath) => {
  const result = await dialog.showOpenDialog({
    title: 'Choose download folder',
    defaultPath: defaultPath || app.getPath('downloads'),
    properties: ['openDirectory', 'createDirectory']
  });
  if (result.canceled || !result.filePaths || result.filePaths.length === 0) return '';
  return result.filePaths[0];
});

ipcMain.handle('hole-ai-social-profile-scrape', async (_event, payload = {}) => scrapeSocialProfile(payload));

ipcMain.handle('hole-ai-audio-isolation-select-input', async (_event, defaultPath) => {
  const result = await dialog.showOpenDialog({
    title: 'Choose audio or video to isolate',
    defaultPath: defaultPath || app.getPath('music'),
    properties: ['openFile'],
    filters: [
      { name: 'Audio / video', extensions: ['mp3', 'wav', 'flac', 'm4a', 'aac', 'ogg', 'opus', 'wma', 'mp4', 'mov', 'mkv', 'webm'] },
      { name: 'All files', extensions: ['*'] }
    ]
  });
  if (result.canceled || !result.filePaths?.[0]) return null;
  const filePath = result.filePaths[0];
  if (!fs.existsSync(filePath)) return null;
  return {
    filePath,
    filename: path.basename(filePath),
    size: fs.statSync(filePath).size
  };
});

ipcMain.handle('hole-ai-audio-isolation-status', async () => {
  const pythonRunner = findPythonRunner();
  let ffmpegPath = '';
  try { ffmpegPath = getFfmpegPath(); } catch (_error) {}
  return {
    python: Boolean(pythonRunner),
    pythonCommand: pythonRunner ? [pythonRunner.command, ...(pythonRunner.args || [])].join(' ') : '',
    audioSeparator: pythonRunner ? pythonImportWorks(pythonRunner, 'audio_separator') : false,
    ffmpeg: Boolean(ffmpegPath),
    ffmpegPath,
    modelDir: path.join(app.getPath('userData'), 'audio-separator-models')
  };
});

ipcMain.handle('hole-ai-audio-isolation-install', async () => {
  const pythonRunner = await ensureAudioSeparatorPython();
  const ffmpegPath = getFfmpegPath();
  return {
    ok: true,
    pythonCommand: [pythonRunner.command, ...(pythonRunner.args || [])].join(' '),
    audioSeparator: pythonImportWorks(pythonRunner, 'audio_separator'),
    ffmpegPath,
    modelDir: path.join(app.getPath('userData'), 'audio-separator-models')
  };
});

ipcMain.handle('hole-ai-audio-isolation-run', async (event, payload = {}) => {
  const jobId = String(payload.jobId || crypto.randomUUID());
  const sendProgress = (patch) => {
    try {
      event.sender.send('hole-ai-audio-isolation-progress', {
        jobId,
        at: Date.now(),
        ...patch
      });
    } catch (_error) {}
  };
  const result = await runAudioIsolationJob({ ...payload, jobId }, sendProgress);
  return { jobId, ...result };
});

ipcMain.handle('hole-ai-persist-model-reference', async (_event, payload = {}) => {
  const sourcePath = String(payload.sourcePath || '').trim();
  if (!sourcePath || !fs.existsSync(sourcePath)) {
    throw new Error('The selected model reference file is no longer available.');
  }
  const root = path.join(app.getPath('userData'), 'model-references');
  fs.mkdirSync(root, { recursive: true });
  const ext = path.extname(sourcePath) || path.extname(String(payload.name || '')) || '.png';
  const base = safeFileName(path.basename(String(payload.name || sourcePath), ext)) || 'model-reference';
  const targetPath = uniqueSavePath(root, `${base}${ext}`);
  fs.copyFileSync(sourcePath, targetPath);
  return targetPath;
});

ipcMain.handle('hole-ai-openai-key-status', async () => {
  try {
    return { configured: Boolean(readOpenAiKey()) };
  } catch (error) {
    return { configured: false, error: error?.message || String(error) };
  }
});

ipcMain.handle('hole-ai-save-openai-key', async (_event, apiKey) => {
  const cleanKey = String(apiKey || '').trim();
  if (!cleanKey) throw new Error('Enter an OpenAI API key first.');
  saveOpenAiKey(cleanKey);
  return { configured: true };
});

ipcMain.handle('hole-ai-clear-openai-key', async () => {
  const keyPath = openAiKeyPath();
  if (fs.existsSync(keyPath)) fs.unlinkSync(keyPath);
  return { configured: false };
});

ipcMain.handle('hole-ai-elevenlabs-key-status', async () => {
  try {
    return {
      configured: Boolean(readElevenLabsKey()),
      source: String(process.env.HOLEAI_ELEVENLABS_API_KEY || '').trim() ? 'environment' : 'secure_storage'
    };
  } catch (error) {
    return { configured: false, error: error?.message || String(error) };
  }
});

ipcMain.handle('hole-ai-save-elevenlabs-key', async (_event, apiKey) => {
  const cleanKey = String(apiKey || '').trim();
  if (!cleanKey) throw new Error('Enter an ElevenLabs API key first.');
  saveElevenLabsKey(cleanKey);
  return { configured: true };
});

ipcMain.handle('hole-ai-clear-elevenlabs-key', async () => {
  const keyPath = elevenLabsKeyPath();
  if (fs.existsSync(keyPath)) fs.unlinkSync(keyPath);
  return { configured: Boolean(String(process.env.HOLEAI_ELEVENLABS_API_KEY || '').trim()) };
});

ipcMain.handle('hole-ai-gemini-key-status', async () => {
  try {
    return { configured: Boolean(readGeminiKey()) };
  } catch (error) {
    return { configured: false, error: error?.message || String(error) };
  }
});

ipcMain.handle('hole-ai-save-gemini-key', async (_event, apiKey) => {
  const cleanKey = String(apiKey || '').trim();
  if (!cleanKey) throw new Error('Enter a Gemini API key first.');
  saveGeminiKey(cleanKey);
  return { configured: true };
});

ipcMain.handle('hole-ai-clear-gemini-key', async () => {
  const keyPath = geminiKeyPath();
  if (fs.existsSync(keyPath)) fs.unlinkSync(keyPath);
  return { configured: false };
});

ipcMain.handle('hole-ai-aio-fm-key-status', async () => {
  try {
    return {
      configured: Boolean(readAioFmApiKey()),
      source: String(process.env.HOLEAI_AIO_FM_API_KEY || process.env.AIO_FM_API_KEY || '').trim() ? 'environment' : 'secure_storage'
    };
  } catch (error) {
    return { configured: false, error: error?.message || String(error) };
  }
});

ipcMain.handle('hole-ai-save-aio-fm-key', async (_event, apiKey) => {
  const cleanKey = String(apiKey || '').trim();
  if (!cleanKey) throw new Error('Enter an aio.fm API key first.');
  saveAioFmApiKey(cleanKey);
  return { configured: true };
});

ipcMain.handle('hole-ai-clear-aio-fm-key', async () => {
  const keyPath = aioFmApiKeyPath();
  if (fs.existsSync(keyPath)) fs.unlinkSync(keyPath);
  return { configured: Boolean(String(process.env.HOLEAI_AIO_FM_API_KEY || process.env.AIO_FM_API_KEY || '').trim()) };
});

ipcMain.handle('hole-ai-aio-fm-catalog', async () => listAioFmCatalog());

ipcMain.handle('hole-ai-openai-responses', async (_event, envelope = {}) => {
  const wrapped = envelope && envelope.__holeAiOpenAiEnvelope === true;
  const payload = wrapped ? envelope.payload : envelope;
  const purpose = wrapped ? String(envelope.purpose || '') : String(payload?.text?.format?.name || 'openai_response');
  return runDeduplicatedOpenAiResponse(payload, { purpose });
});

ipcMain.handle('hole-ai-seedance-ai-transcribe-video', async (_event, payload = {}) => {
  const videoPath = String(payload.videoPath || '').trim();
  const workDir = fs.mkdtempSync(path.join(os.tmpdir(), 'holeai-seedance-ai-transcribe-'));
  const result = await transcribeVideoForSeedanceAi(videoPath, workDir);
  return {
    transcript: result.transcript,
    metadata: result.metadata
  };
});

ipcMain.handle('hole-ai-seedance-ai-extract-story-frames', async (_event, payload = {}) => {
  const result = await extractSeedanceAiFrames(payload.videoPath, { count: payload.count || 8 });
  return {
    metadata: result.metadata,
    frames: result.frames,
    workDir: result.workDir
  };
});

ipcMain.handle('hole-ai-seedance-ai-gemini-analyze', async (_event, payload = {}) => {
  const videoPath = String(payload.videoPath || '').trim();
  const workDir = fs.mkdtempSync(path.join(os.tmpdir(), 'holeai-seedance-ai-analyze-'));
  let transcript = payload.transcript || null;
  let metadata = null;
  if (!transcript) {
    const transcribed = await transcribeVideoForSeedanceAi(videoPath, workDir);
    transcript = transcribed.transcript;
    metadata = transcribed.metadata;
  }
  const extracted = await extractSeedanceAiFrames(videoPath, { count: payload.frameCount || 8, workDir });
  metadata = metadata || extracted.metadata;
  let gemini = null;
  try {
    gemini = await callGeminiForSeedanceAi({
      videoPath,
      transcriptText: transcript?.text || transcript,
      frames: extracted.frames,
      model: payload.model,
      userContext: payload.userContext,
      sendVideo: payload.sendVideo !== false
    });
  } catch (error) {
    if (payload.sendVideo === false) throw error;
    gemini = await callGeminiForSeedanceAi({
      transcriptText: transcript?.text || transcript,
      frames: extracted.frames,
      model: payload.model,
      userContext: `${payload.userContext || ''}\n\nVideo upload failed, analyzing sampled frames instead. Original error: ${error?.message || error}`,
      sendVideo: false
    });
  }
  return {
    metadata,
    transcript,
    frames: extracted.frames,
    gemini
  };
});

ipcMain.handle('hole-ai-seedance-ai-stitch-clips', async (_event, payload = {}) => (
  stitchSeedanceAiClips(payload.videoPaths || [], payload.outputPath || '')
));

ipcMain.handle('hole-ai-automation-select-folder', async (_event, defaultPath) => {
  const result = await dialog.showOpenDialog({
    title: 'Choose automation incoming folder',
    defaultPath: defaultPath || app.getPath('videos'),
    properties: ['openDirectory', 'createDirectory']
  });
  return result.canceled ? '' : (result.filePaths?.[0] || '');
});

ipcMain.handle('hole-ai-kling-open-login', async (_event, payload = {}) => {
  const { page } = await getKlingStagehandPage({ klingUrl: payload.klingUrl, visible: true });
  await page.goto(payload.klingUrl || 'https://kling.ai/app/', { waitUntil: 'domcontentloaded', timeoutMs: 60000 });
  await dismissKlingAuthenticatedSessionPopups(page);
  const authenticated = await verifyKlingAuthenticatedSession(page).then(() => true).catch(() => false);
  if (authenticated) {
    markKlingProfileAuthenticated(path.join(app.getPath('userData'), 'automation', 'kling-stagehand-edge-profile'));
  }
  return { opened: true, authenticated, url: page.url() };
});

ipcMain.handle('hole-ai-aio-studio-open-login', async (_event, payload = {}) => openAioStudioLoginBrowser(payload));

function compactObject(value) {
  if (Array.isArray(value)) return value.map(compactObject).filter(item => item !== undefined);
  if (!value || typeof value !== 'object') return value;
  return Object.fromEntries(Object.entries(value)
    .map(([key, entry]) => [key, compactObject(entry)])
    .filter(([_key, entry]) => entry !== undefined && entry !== ''));
}

function aioFmApiUrl(endpoint = '') {
  const suffix = String(endpoint || '').startsWith('/') ? endpoint : `/${endpoint}`;
  return `${AIO_FM_API_BASE}${suffix}`;
}

async function aioFmRequest(endpoint, options = {}, { label = 'aio.fm API request' } = {}) {
  const apiKey = readAioFmApiKey();
  if (!apiKey) throw new Error('Add your aio.fm Studio API key in Settings first.');
  const headers = {
    Authorization: `Bearer ${apiKey}`,
    ...(options.body ? { 'Content-Type': 'application/json' } : {}),
    ...(options.headers || {})
  };
  const response = await fetchWithRetries(aioFmApiUrl(endpoint), { ...options, headers }, { attempts: 4, label });
  const rawText = await response.text();
  let result = {};
  try { result = rawText ? JSON.parse(rawText) : {}; } catch (_error) { result = { message: rawText }; }
  if (!response.ok) {
    throw new Error(result?.error?.message || result?.message || rawText || `${label} failed with HTTP ${response.status}`);
  }
  return result;
}

function localPathFromMediaReference(value = '') {
  const clean = String(value || '').trim();
  if (!clean || /^https?:\/\//i.test(clean) || clean.startsWith('data:')) return '';
  if (clean.startsWith('holeai-media:')) {
    try { return new URL(clean).searchParams.get('path') || ''; } catch (_error) { return ''; }
  }
  if (/^file:\/\//i.test(clean)) {
    try { return require('url').fileURLToPath(clean); } catch (_error) { return ''; }
  }
  return fs.existsSync(clean) ? clean : '';
}

function mediaReferenceToAioFm(value = '', settings = {}, label = 'media') {
  const clean = String(value || '').trim();
  if (!clean) throw new Error(`${label} is missing.`);
  if (clean.startsWith('data:')) {
    return { value: clean, kind: 'data_url', name: label, sizeBytes: Buffer.byteLength(clean, 'utf8') };
  }
  if (/^https?:\/\//i.test(clean)) {
    return { value: clean.replace(/^http:\/\//i, 'https://'), kind: 'url', name: path.basename(new URL(clean).pathname || label) || label };
  }
  const localPath = localPathFromMediaReference(clean);
  if (!localPath || !fs.existsSync(localPath)) throw new Error(`${label} is unavailable for aio.fm: ${clean}`);
  const stat = fs.statSync(localPath);
  const maxMb = Math.max(1, Number(settings.aioFmMaxDataUrlMb) || 200);
  const maxBytes = maxMb * 1024 * 1024;
  if (stat.size > maxBytes) {
    throw new Error(`${label} is ${Math.round(stat.size / 1024 / 1024)} MB. Direct aio.fm mode can inline local files up to ${maxMb} MB; use a public URL or raise the aio.fm local media cap.`);
  }
  const mimeType = mediaMimeFromPath(localPath);
  return {
    value: `data:${mimeType};base64,${fs.readFileSync(localPath).toString('base64')}`,
    kind: 'data_url',
    name: path.basename(localPath),
    sourcePath: localPath,
    sizeBytes: stat.size,
    mimeType
  };
}

function getAioFmSourceVideoReference(current = {}) {
  return current.aioFmSourceVideoUrl
    || current.sourceVideoMediaUrl
    || current.sourceVideoUrl
    || current.videoUrl
    || current.sourceUrl
    || current.mediaUrl
    || current.sourceAsset?.media_url
    || current.sourceAsset?.mediaUrl
    || current.sourceAsset?.url
    || current.sourcePath;
}

function aioFmGenerationStatus(value = {}) {
  return String(value.status || value.data?.status || '').trim().toLowerCase();
}

function isAioFmGenerationComplete(value = {}) {
  const status = aioFmGenerationStatus(value);
  if (['succeeded', 'success', 'completed', 'complete', 'done'].includes(status)) return true;
  const data = value.data || value;
  return (data.tasks || []).some(task => ['succeeded', 'success', 'completed', 'complete', 'done'].includes(String(task.status || '').toLowerCase()) && (task.produced_asset_id || task.result || task.output));
}

function isAioFmGenerationFailed(value = {}) {
  const status = aioFmGenerationStatus(value);
  if (['failed', 'error', 'errored', 'cancelled', 'canceled'].includes(status)) return true;
  const data = value.data || value;
  return (data.tasks || []).some(task => ['failed', 'error', 'errored', 'cancelled', 'canceled'].includes(String(task.status || '').toLowerCase()));
}

function collectAioFmAssetIds(value = {}, ids = new Set()) {
  if (!value) return ids;
  if (Array.isArray(value)) {
    value.forEach(item => collectAioFmAssetIds(item, ids));
    return ids;
  }
  if (typeof value !== 'object') return ids;
  ['produced_asset_id', 'asset_id', 'assetId'].forEach(key => {
    if (value[key]) ids.add(String(value[key]));
  });
  Object.values(value).forEach(item => collectAioFmAssetIds(item, ids));
  return ids;
}

function collectAioFmMediaUrls(value = {}, urls = []) {
  if (!value) return urls;
  if (typeof value === 'string') {
    if (/^https?:\/\//i.test(value) && /\.(mp4|mov|m4v|webm|png|jpe?g|avif|webp)(?:[?#].*)?$/i.test(value)) urls.push(value);
    return urls;
  }
  if (Array.isArray(value)) {
    value.forEach(item => collectAioFmMediaUrls(item, urls));
    return urls;
  }
  if (typeof value !== 'object') return urls;
  ['media_url', 'mediaUrl', 'download_url', 'downloadUrl', 'url', 'video_url', 'videoUrl', 'output_url', 'outputUrl'].forEach(key => {
    if (typeof value[key] === 'string' && /^https?:\/\//i.test(value[key])) urls.push(value[key]);
  });
  Object.values(value).forEach(item => collectAioFmMediaUrls(item, urls));
  return urls;
}

async function resolveAioFmGenerationMediaUrl(generation = {}) {
  const directUrls = collectAioFmMediaUrls(generation);
  const preferredDirect = directUrls.find(url => /\.(mp4|mov|m4v|webm)(?:[?#].*)?$/i.test(url)) || directUrls[0] || '';
  if (preferredDirect) return preferredDirect;
  const assetIds = Array.from(collectAioFmAssetIds(generation));
  for (const assetId of assetIds) {
    const asset = await aioFmRequest(`/assets/${encodeURIComponent(assetId)}`, { method: 'GET' }, { label: 'aio.fm asset lookup' });
    const assetUrls = collectAioFmMediaUrls(asset);
    const preferredAssetUrl = assetUrls.find(url => /\.(mp4|mov|m4v|webm)(?:[?#].*)?$/i.test(url)) || assetUrls[0] || '';
    if (preferredAssetUrl) return preferredAssetUrl;
  }
  return '';
}

async function listAioFmCatalog() {
  const [modelsResult, workflowsResult] = await Promise.allSettled([
    aioFmRequest('/models?limit=100&include_archived=true', { method: 'GET' }, { label: 'aio.fm models list' }),
    aioFmRequest('/workflows', { method: 'GET' }, { label: 'aio.fm workflows list' })
  ]);
  const normalizeItem = (item = {}, kind = 'model') => ({
    id: String(item.id || '').trim(),
    name: String(item.name || item.id || '').trim(),
    status: item.status || '',
    description: item.description || '',
    model: item.model || item.model_id || item.modelId || item.default_model || item.defaultModel || '',
    kind,
    memberCount: item.member_count ?? item.memberCount ?? null
  });
  const models = modelsResult.status === 'fulfilled'
    ? ((modelsResult.value?.data || []).map(item => normalizeItem(item, 'model')).filter(item => item.id))
    : [];
  const workflowSummaries = workflowsResult.status === 'fulfilled'
    ? ((workflowsResult.value?.data || []).map(item => normalizeItem(item, 'workflow')).filter(item => item.id))
    : [];
  const workflowDetails = await Promise.allSettled(workflowSummaries.map(workflow =>
    aioFmRequest(`/workflows/${encodeURIComponent(workflow.id)}`, { method: 'GET' }, { label: `aio.fm workflow ${workflow.id}` })
  ));
  const workflows = workflowSummaries.map((workflow, index) => {
    const detail = workflowDetails[index];
    const data = detail?.status === 'fulfilled' ? (detail.value?.data || detail.value || {}) : {};
    return {
      ...workflow,
      name: data.name || workflow.name,
      description: data.description || workflow.description,
      members: Array.isArray(data.members) ? data.members.map(member => ({
        role: member.role || '',
        model_id: member.model_id || member.modelId || '',
        model_name: member.model_name || member.modelName || '',
        precision: member.precision || ''
      })) : []
    };
  });
  const catalog = { models, workflows };
  const selected = pickAioFmMotionControlCandidate(catalog);
  return {
    models,
    workflows,
    selected,
    errors: {
      models: modelsResult.status === 'rejected' ? (modelsResult.reason?.message || String(modelsResult.reason)) : '',
      workflows: workflowsResult.status === 'rejected' ? (workflowsResult.reason?.message || String(workflowsResult.reason)) : '',
      workflowDetails: workflowDetails.find(item => item.status === 'rejected')?.reason?.message || ''
    }
  };
}

function normalizeAioFmModelId(value) {
  const id = String(value || '').trim();
  if (id === 'aio-motion-control') return AIO_FM_MOTION_CONTROL_MODEL;
  if (/^wan-animate(?:$|-)/i.test(id) || /^wan22-animate-14b$/i.test(id) || /kling/i.test(id)) return '';
  return id;
}

function officialAioFmMotionControlCandidate(workflow = {}) {
  return {
    id: AIO_FM_MOTION_CONTROL_MODEL,
    name: 'AIO Motion Control 3.0',
    kind: 'logical_model',
    workflowId: workflow.id || 'wan-animate-uni3c',
    workflowName: workflow.name || 'Wan Animate (Uni3C - Motion Control 2.0)',
    workflowDescription: workflow.description || '',
    role: 'generation',
    precision: '',
    score: Number(workflow.score || 0) + 15000
  };
}

function normalizeAioFmWorkflowId(value) {
  const id = String(value || '').trim();
  return id || 'wan-animate-uni3c';
}

function getAioFmWorkflowDisplayName(workflowId = '') {
  const id = normalizeAioFmWorkflowId(workflowId);
  if (id === 'wan-animate-uni3c') return 'Wan Animate (Uni3C - Motion Control 2.0)';
  if (id === 'wan-animate-baked') return 'Wan Animate (Tokyo Baked)';
  if (id === 'wan-animate') return 'Wan Animate';
  return id;
}

function getAioFmWorkflowDispatchSettings(workflowId = '') {
  const id = normalizeAioFmWorkflowId(workflowId);
  if (id === 'wan-animate-uni3c') return { preset: 'uni3c', profile_set: 'motion_control_2_0' };
  if (id === 'wan-animate-baked') return { preset: 'tokyo_baked', profile_set: 'tokyo_baked' };
  return {};
}

function getAioFmCatalogSearchText(item = {}) {
  return [
    item.id,
    item.name,
    item.description,
    item.model,
    item.workflowId,
    item.workflowName,
    item.kind
  ].filter(Boolean).join(' ').replace(/([a-z])([A-Z])/g, '$1 $2').replace(/[-_/]+/g, ' ').toLowerCase();
}

function scoreAioFmMotionControlCandidate(item = {}) {
  const text = getAioFmCatalogSearchText(item);
  let score = 0;
  if (/\baio\b/.test(text) && /\bmotion\s*control\b/.test(text)) score += 5200;
  if (/\bmotion\s*control\b/.test(text)) score += 2200;
  if (/\bmotion\b/.test(text) && /\bcontrol\b/.test(text)) score += 1800;
  if (/\bwan\b/.test(text) && /\banimat(e|ion|ing)\b/.test(text)) score += 1400;
  if (/\banimat(e|ion|ing)\b/.test(text)) score += 1100;
  if (/\bimage\s*to\s*video\b|\bi2v\b|\bvideo\s*from\s*image\b|\breference\s*to\s*video\b/.test(text)) score += 900;
  if (/\bvideo\b|\breel\b/.test(text)) score += 240;
  if (/\bworkflow\b/.test(text) || item.kind === 'workflow') score += 90;
  if (item.kind === 'model') score += 35;
  if (/\b(active|available|enabled)\b/.test(String(item.status || '').toLowerCase())) score += 25;
  if (/\btext\s*to\s*video\b|\bt2v\b/.test(text)) score -= 120;
  if (/\bimage\s*edit\b|\btext\s*to\s*image\b|\bupscale\b|\baudio\b|\bvoice\b|\btts\b|\btranscrib/.test(text)) score -= 700;
  if (/\bkling\b/.test(text)) score -= 5000;
  if (/\barchived\b|\bdeprecated\b|\bdisabled\b|\binactive\b/.test(String(item.status || '').toLowerCase())) score -= 900;
  return score;
}

function scoreAioFmMotionControlWorkflowCandidate(item = {}) {
  const text = getAioFmCatalogSearchText(item);
  let score = 0;
  if (/^wan-animate-uni3c$/i.test(String(item.id || ''))) score += 11000;
  if (/motion\s*control\s*2\.?0|uni3c/.test(text)) score += 8000;
  if (/^wan-animate-baked$/i.test(String(item.id || ''))) score += 6500;
  if (/tokyo\s*baked|production\s*pipeline|aio\s*motion\s*control/.test(text)) score += 5000;
  if (/wan\s*animate/.test(text)) score += 3000;
  if (/kling/i.test(text)) score -= 5000;
  return score;
}

function getAioFmWorkflowMembers(workflow = {}) {
  return Array.isArray(workflow.members) ? workflow.members : [];
}

function pickAioFmWorkflowModelCandidate(catalog = {}) {
  const rankedWorkflows = (catalog.workflows || [])
    .map((workflow, index) => ({ ...workflow, score: scoreAioFmMotionControlWorkflowCandidate(workflow), index }))
    .filter(workflow => workflow.score > 0)
    .sort((a, b) => (b.score - a.score) || (a.index - b.index));
  if (rankedWorkflows.length) {
    return officialAioFmMotionControlCandidate(rankedWorkflows[0]);
  }
  return null;
}

function pickAioFmMotionControlCandidate(catalog = {}) {
  const workflowModel = pickAioFmWorkflowModelCandidate(catalog);
  if (workflowModel) return workflowModel;
  const modelMap = new Map((catalog.models || []).map(item => [normalizeAioFmModelId(item?.id), item]).filter(([id]) => id));
  const modelOptions = (catalog.models || [])
    .map((item, index) => ({ ...item, id: normalizeAioFmModelId(item.id), kind: 'model', index, workflowScoreBoost: 0 }))
    .filter(item => item.id);
  const workflowLinkedModelOptions = (catalog.workflows || [])
    .map((workflow, index) => {
      const linkedModelId = normalizeAioFmModelId(workflow?.model);
      const linkedModel = linkedModelId ? modelMap.get(linkedModelId) : null;
      if (!linkedModel) return null;
      return {
        ...linkedModel,
        id: linkedModelId,
        kind: 'model',
        workflowId: workflow.id || '',
        workflowName: workflow.name || '',
        workflowScoreBoost: Math.max(0, scoreAioFmMotionControlCandidate(workflow)),
        index: modelOptions.length + index
      };
    })
    .filter(Boolean);
  const options = [...modelOptions, ...workflowLinkedModelOptions];
  if (!options.length) return officialAioFmMotionControlCandidate();
  const ranked = options
    .map((item, index) => ({ ...item, score: scoreAioFmMotionControlCandidate(item) + (Number(item.workflowScoreBoost) || 0), index: item.index ?? index }))
    .sort((a, b) => (b.score - a.score) || (a.index - b.index));
  return ranked[0]?.score > 0 ? ranked[0] : officialAioFmMotionControlCandidate();
}

function aioFmCatalogHasModelId(catalog = {}, modelId = '') {
  const normalized = normalizeAioFmModelId(modelId);
  if (normalized === AIO_FM_MOTION_CONTROL_MODEL) return true;
  return Boolean(normalized && (
    normalizeAioFmModelId(catalog.selected?.id) === normalized
    || (catalog.models || []).some(item => normalizeAioFmModelId(item?.id) === normalized)
    || (catalog.workflows || []).some(workflow => getAioFmWorkflowMembers(workflow).some(member => normalizeAioFmModelId(member?.model_id || member?.modelId) === normalized))
  ));
}

async function resolveAioFmMotionControlModelId(currentModel = '') {
  const normalized = normalizeAioFmModelId(currentModel);
  if (normalized === AIO_FM_MOTION_CONTROL_MODEL) return AIO_FM_MOTION_CONTROL_MODEL;
  const catalog = await listAioFmCatalog();
  const selected = catalog.selected || pickAioFmMotionControlCandidate(catalog);
  if (selected?.id) return normalizeAioFmModelId(selected.id);
  if (aioFmCatalogHasModelId(catalog, normalized)) return normalized;
  return AIO_FM_MOTION_CONTROL_MODEL;
}

function aioFmOutputExtension(mediaUrl = '') {
  try {
    const ext = path.extname(new URL(mediaUrl).pathname).toLowerCase();
    if (ext && ext.length <= 8) return ext;
  } catch (_error) {}
  return '.mp4';
}

function buildAioFmGenerationPayload(current = {}, payload = {}, finalImagePath = '') {
  const settings = supervisorDefaults({ ...readJsonFile(automationSettingsPath(), {}), ...(payload.settings || {}), ...payload });
  const workflowId = normalizeAioFmWorkflowId(payload.aioFmWorkflow || payload.workflow_id || payload.workflowId || settings.aioFmWorkflow);
  const workflowDispatchSettings = getAioFmWorkflowDispatchSettings(workflowId);
  const originalAvatar = payload.premadeAvatar || current.premadeAvatarReference || {};
  const savedAvatar = normalizeSavedKlingAvatar(originalAvatar);
  const imageRef = mediaReferenceToAioFm(finalImagePath || current.winner?.url, settings, 'Approved automation image');
  const sourceVideoReference = getAioFmSourceVideoReference(current);
  const videoRef = mediaReferenceToAioFm(sourceVideoReference, settings, 'Source reel video');
  if (!/^https:\/\//i.test(videoRef.value)) {
    throw new Error('aio.fm AIO Motion Control requires an aio.fm-hosted video_url with duration metadata. WaveSpeed cloud URLs were tested and rejected by AIO with missing_duration; upload the driving video in aio.fm Studio or use an aio.fm asset media URL.');
  }
  const avatarModelId = String(
    originalAvatar.aioFmModelId ||
    originalAvatar.aioModelId ||
    originalAvatar.personaModelId ||
    originalAvatar.modelId ||
    current.aioFmPersonaModelId ||
    ''
  ).trim();
  const params = compactObject({
    prompt: settings.aioFmPrompt || settings.klingPrompt || payload.prompt || '',
    negative_prompt: settings.aioFmNegativePrompt || '',
    image_url: imageRef.value,
    video_url: videoRef.value,
    aspect_ratio: settings.aioFmAspectRatio || '9:16',
    resolution: settings.aioFmResolution || '1080p',
    keep_original_sound: settings.aioFmKeepOriginalSound !== false,
    character_orientation: 'video',
    workflow_id: workflowId,
    workflow: workflowId,
    ...workflowDispatchSettings,
    persona_model_id: avatarModelId,
    avatar_reference: savedAvatar.id || originalAvatar.id ? {
      id: savedAvatar.id || originalAvatar.id || '',
      display_name: savedAvatar.displayName || originalAvatar.displayName || originalAvatar.name || '',
      assignment_mode: current.premadeAvatarAssignmentMode || settings.premadeAvatarAssignment || 'balanced_random'
    } : undefined,
    holeai: {
      job_id: current.id || '',
      source_name: current.sourceName || '',
      automation_mode: current.automationMode || '',
      approved_image_kind: imageRef.kind,
      source_video_kind: videoRef.kind,
      approved_image_name: imageRef.name || '',
      source_video_name: videoRef.name || '',
      workflow_id: workflowId,
      workflow_name: getAioFmWorkflowDisplayName(workflowId)
    }
  });
  return compactObject({
    model: normalizeAioFmModelId(settings.aioFmModel) || normalizeAioFmModelId(payload.model) || '',
    provider: 'aio',
    project_id: settings.aioFmProjectId || undefined,
    params
  });
}

function buildAioFmPlaygroundPayload(payload = {}) {
  const settings = supervisorDefaults(readJsonFile(automationSettingsPath(), {}));
  const requestModel = normalizeAioFmModelId(payload.model) || normalizeAioFmModelId(payload.aioFmModel) || normalizeAioFmModelId(settings.aioFmModel);
  const params = { ...(payload.params && typeof payload.params === 'object' ? payload.params : payload) };
  const workflowId = normalizeAioFmWorkflowId(payload.aioFmWorkflow || params.workflow_id || params.workflowId || settings.aioFmWorkflow);
  const workflowDispatchSettings = getAioFmWorkflowDispatchSettings(workflowId);
  const provider = String(payload.provider || params.provider || settings.aioFmProvider || '').trim();
  const projectId = String(payload.project_id || payload.projectId || params.project_id || params.projectId || settings.aioFmProjectId || '').trim();
  [
    'model', 'aioFmModel', 'provider', 'project_id', 'projectId', 'poll_interval_ms',
    'pollIntervalMs', 'max_poll_minutes', 'maxPollMinutes', 'aioFmMaxDataUrlMb', 'workflowId'
  ].forEach(key => delete params[key]);
  params.workflow_id = params.workflow_id || workflowId;
  params.workflow = params.workflow || workflowId;
  Object.assign(params, { ...workflowDispatchSettings, ...params });
  ['image', 'image_url', 'video', 'video_url', 'end_image', 'last_image', 'audio', 'audio_url'].forEach(key => {
    if (params[key]) params[key] = mediaReferenceToAioFm(params[key], { ...settings, ...payload }, `Playground ${key}`).value;
  });
  if (params.image && !params.image_url) {
    params.image_url = params.image;
    delete params.image;
  }
  if (params.video && !params.video_url) {
    params.video_url = params.video;
    delete params.video;
  }
  if (params.video_url && !/^https:\/\//i.test(String(params.video_url))) {
    throw new Error('aio.fm AIO Motion Control requires video_url to be an aio.fm-hosted media URL with duration metadata. WaveSpeed cloud URLs are not accepted for this model.');
  }
  ['images', 'videos', 'reference_images', 'reference_videos', 'reference_audios'].forEach(key => {
    if (Array.isArray(params[key])) {
      params[key] = params[key].filter(Boolean).map((item, index) => mediaReferenceToAioFm(item, { ...settings, ...payload }, `Playground ${key} ${index + 1}`).value);
    }
  });
  return compactObject({
    model: requestModel,
    provider: 'aio',
    project_id: projectId || undefined,
    params: compactObject(params)
  });
}

function aioFmGenerationIntentId(value = {}) {
  const data = value.data || value;
  return String(data.id || data.intent_id || data.intentId || '').trim();
}

async function listRecentAioFmGenerations(limit = 50) {
  const result = await aioFmRequest(`/generations?limit=${Math.max(1, Math.min(100, Number(limit) || 50))}`, { method: 'GET' }, { label: 'aio.fm generations list' });
  return Array.isArray(result?.data) ? result.data : (Array.isArray(result) ? result : []);
}

async function getRecentAioFmGenerationIds(limit = 50) {
  return new Set((await listRecentAioFmGenerations(limit)).map(aioFmGenerationIntentId).filter(Boolean));
}

function aioFmGenerationCreatedAtMs(generation = {}) {
  const value = generation.created_at || generation.createdAt || generation.inserted_at || generation.insertedAt || generation.updated_at || generation.updatedAt || '';
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function runSerializedAioStudioBridge(task) {
  const run = aioStudioBridgeChain.catch(() => {}).then(task);
  aioStudioBridgeChain = run.catch(() => {});
  return run;
}

async function chooseAioStudioFileInput(page, kind = 'image') {
  const selectors = kind === 'video'
    ? [
      'input[type="file"][name="source_videos"]',
      'input[type="file"][name*="source"]',
      'input[type="file"][name*="video"]',
      'input[type="file"][accept*="video"]',
      'input[type="file"][accept*=".mp4"]',
      'input[type="file"][accept*=".mov"]'
    ]
    : [
      'input[type="file"][name="first_frame"]',
      'input[type="file"][name*="first"]',
      'input[type="file"][name*="frame"]',
      'input[type="file"][name*="image"]',
      'input[type="file"][accept*="image"]',
      'input[type="file"][accept*=".jpg"]',
      'input[type="file"][accept*=".jpeg"]',
      'input[type="file"][accept*=".png"]'
    ];
  for (const selector of selectors) {
    const locator = page.locator(selector);
    const count = await locator.count().catch(() => 0);
    if (count > 0) return locator.first();
  }
  const index = await page.evaluate(inputKind => {
    const inputs = Array.from(document.querySelectorAll('input[type="file"]'));
    const scored = inputs.map((input, index) => {
      const haystack = [
        input.getAttribute('name'),
        input.getAttribute('accept'),
        input.getAttribute('id'),
        input.getAttribute('aria-label')
      ].filter(Boolean).join(' ').toLowerCase();
      let score = 0;
      if (inputKind === 'video') {
        if (/source_videos/.test(haystack)) score += 120;
        if (/source|driving/.test(haystack)) score += 60;
        if (/video|mp4|mov/.test(haystack)) score += 50;
        if (/image|jpg|jpeg|png|first|frame/.test(haystack)) score -= 80;
      } else {
        if (/first|frame/.test(haystack)) score += 80;
        if (/image|jpg|jpeg|png|webp/.test(haystack)) score += 60;
        if (/video|mp4|mov|source/.test(haystack)) score -= 80;
      }
      return { index, score };
    }).sort((left, right) => right.score - left.score);
    return scored[0]?.score > 0 ? scored[0].index : -1;
  }, kind).catch(() => -1);
  return index >= 0 ? page.locator('input[type="file"]').nth(index) : null;
}

async function setAioStudioFileInput(page, filePath, kind = 'image') {
  if (!filePath || !fs.existsSync(filePath)) throw new Error(`AIO Studio ${kind} upload file is unavailable: ${filePath}`);
  const input = await chooseAioStudioFileInput(page, kind);
  if (!input) {
    const state = await readAioStudioPageState(page);
    throw new Error(`AIO Studio ${kind} upload input was not found. Inputs seen: ${JSON.stringify(state.fileInputs || [])}`);
  }
  await input.setInputFiles(filePath);
  await wait(kind === 'video' ? 1800 : 900);
}

async function aioStudioVisibleClickPoint(page, matcher, { withinDialog = null } = {}) {
  return page.evaluate(({ matcherSource, withinDialogValue }) => {
    const labelMatches = new RegExp(matcherSource, 'i');
    const visible = element => {
      const rect = element.getBoundingClientRect();
      const style = getComputedStyle(element);
      return rect.width > 2
        && rect.height > 2
        && style.display !== 'none'
        && style.visibility !== 'hidden'
        && style.pointerEvents !== 'none';
    };
    const labelOf = element => String(element.innerText || element.textContent || element.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim();
    const candidates = Array.from(document.querySelectorAll('button, [role="button"], label')).filter(element => {
      if (!visible(element)) return false;
      if (withinDialogValue === true && !element.closest('[role="dialog"]')) return false;
      if (withinDialogValue === false && element.closest('[role="dialog"]')) return false;
      return labelMatches.test(labelOf(element));
    });
    const target = candidates[0];
    if (!target) return null;
    target.scrollIntoView({ block: 'center', inline: 'center' });
    const rect = target.getBoundingClientRect();
    return { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2, label: labelOf(target) };
  }, { matcherSource: matcher.source, withinDialogValue: withinDialog }).catch(() => null);
}

async function clickAioStudioPoint(page, point) {
  if (!point) return false;
  if (page.mouse?.click) {
    await page.mouse.click(point.x, point.y);
  } else {
    await page.evaluate(({ x, y }) => {
      const target = document.elementFromPoint(x, y);
      if (target) target.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, view: window }));
    }, point);
  }
  await wait(700);
  return true;
}

async function clickAioStudioPickerLauncher(page, kind = 'image') {
  const labels = kind === 'video'
    ? [/^select video$/i, /^add video$/i]
    : [/^add first frame$/i, /^select image$/i, /^add image$/i];
  const selectors = ['button, [role="button"]', 'label'];
  for (const label of labels) {
    if (page.getByRole) {
      const roleLocator = page.getByRole('button', { name: label });
      const count = await roleLocator.count().catch(() => 0);
      if (count > 0) {
        const target = roleLocator.first();
        if (target.scrollIntoViewIfNeeded) await target.scrollIntoViewIfNeeded().catch(() => {});
        await target.click({ timeout: 7000 }).catch(async () => target.click({ timeout: 7000, force: true }));
        await wait(700);
        return true;
      }
    }
    for (const selector of selectors) {
      const baseLocator = page.locator(selector);
      if (!baseLocator?.filter) continue;
      const locator = baseLocator.filter({ hasText: label });
      const count = await locator.count().catch(() => 0);
      if (count > 0) {
        const target = locator.first();
        if (target.scrollIntoViewIfNeeded) await target.scrollIntoViewIfNeeded().catch(() => {});
        await target.click({ timeout: 7000 }).catch(async () => target.click({ timeout: 7000, force: true }));
        await wait(700);
        return true;
      }
    }
  }
  return false;
}

async function openAioStudioMediaPicker(page, kind = 'image') {
  const matcher = kind === 'video'
    ? /^(select video|add video|driving video)$/i
    : /^(add first frame|first frame|select image|add image)$/i;
  let lastError = null;
  for (let attempt = 1; attempt <= 3; attempt += 1) {
    const clicked = attempt === 1
      ? await clickAioStudioPickerLauncher(page, kind)
      : await clickAioStudioPoint(page, await aioStudioVisibleClickPoint(page, matcher, { withinDialog: false }));
    if (!clicked) {
      await wait(500);
      continue;
    }
    try {
      return await waitForAioStudioPicker(page, kind, attempt === 1 ? 10000 : 25000);
    } catch (error) {
      lastError = error;
      await wait(700);
    }
  }
  const state = await readAioStudioPageState(page);
  throw new Error(`AIO Studio ${kind} picker control did not open. ${lastError?.message || ''} Page sample: ${String(state.textSample || '').slice(0, 500)}`);
}

async function waitForAioStudioPicker(page, kind = 'image', timeoutMs = 25000) {
  const deadline = Date.now() + timeoutMs;
  let lastState = null;
  while (Date.now() < deadline) {
    lastState = await page.evaluate(inputKind => {
      const root = document.querySelector('[role="dialog"]');
      const text = String(root?.innerText || '');
      const input = root?.querySelector(inputKind === 'video'
        ? 'input[type="file"][name="source_videos"], input[type="file"][accept*=".mp4"], input[type="file"][accept*="video"]'
        : 'input[type="file"][name="source_images"], input[type="file"][accept*=".jpg"], input[type="file"][accept*="image"]');
      return {
        hasDialog: Boolean(root),
        hasInput: Boolean(input),
        textSample: text.replace(/\s+/g, ' ').trim().slice(0, 600)
      };
    }, kind).catch(error => ({ hasDialog: false, hasInput: false, textSample: error?.message || String(error) }));
    if (lastState.hasDialog && lastState.hasInput) return lastState;
    await wait(500);
  }
  throw new Error(`AIO Studio ${kind} picker did not open. Last state: ${JSON.stringify(lastState)}`);
}

async function clickAioStudioPickerUploadsTab(page) {
  await clickAioStudioPoint(page, await aioStudioVisibleClickPoint(page, /^uploads$/i, { withinDialog: true }));
  await wait(500);
}

async function readAioStudioPickerState(page) {
  return page.evaluate(() => {
    const visible = element => {
      const rect = element.getBoundingClientRect();
      const style = getComputedStyle(element);
      return rect.width > 2 && rect.height > 2 && style.display !== 'none' && style.visibility !== 'hidden';
    };
    const textOf = element => String(element?.innerText || element?.textContent || '').replace(/\s+/g, ' ').trim();
    const root = document.querySelector('[role="dialog"]');
    const text = textOf(root);
    const tiles = root
      ? Array.from(root.querySelectorAll('button')).filter(button => visible(button) && button.querySelector('img, video') && /block h-full/.test(String(button.className || ''))).map((button, index) => {
        const media = button.querySelector('img, video');
        const rect = button.getBoundingClientRect();
        return {
          index,
          src: String(media?.currentSrc || media?.src || '').replace(/\?.*$/, ''),
          text: textOf(button).slice(0, 120),
          rect: {
            x: Math.round(rect.x),
            y: Math.round(rect.y),
            width: Math.round(rect.width),
            height: Math.round(rect.height)
          }
        };
      })
      : [];
    return {
      hasDialog: Boolean(root),
      textSample: text.slice(0, 900),
      loading: /uploading|processing|loading|analyzing|preparing/i.test(text),
      tiles
    };
  }).catch(error => ({
    hasDialog: false,
    textSample: error?.message || String(error),
    loading: false,
    tiles: []
  }));
}

async function setAioStudioPickerFileInput(page, filePath, kind = 'image') {
  const selectors = kind === 'video'
    ? [
      '[role="dialog"] input[type="file"][name="source_videos"]',
      '[role="dialog"] input[type="file"][accept*=".mp4"]',
      '[role="dialog"] input[type="file"][accept*="video"]'
    ]
    : [
      '[role="dialog"] input[type="file"][name="source_images"]',
      '[role="dialog"] input[type="file"][accept*=".jpg"]',
      '[role="dialog"] input[type="file"][accept*=".jpeg"]',
      '[role="dialog"] input[type="file"][accept*=".png"]',
      '[role="dialog"] input[type="file"][accept*="image"]'
    ];
  for (const selector of selectors) {
    const locator = page.locator(selector);
    if ((await locator.count().catch(() => 0)) > 0) {
      await locator.first().setInputFiles(filePath);
      return true;
    }
  }
  const pickerState = await readAioStudioPickerState(page);
  throw new Error(`AIO Studio ${kind} picker upload input was not found. Picker state: ${JSON.stringify(pickerState)}`);
}

function findNewAioStudioPickerTiles(pickerState = {}, beforeState = {}) {
  const beforeSrcs = new Set((beforeState.tiles || []).map(tile => tile.src).filter(Boolean));
  const beforeCount = (beforeState.tiles || []).length;
  const tiles = pickerState.tiles || [];
  const newBySrc = tiles.filter(tile => tile.src && !beforeSrcs.has(tile.src));
  if (newBySrc.length > 0) return newBySrc;
  return tiles.length > beforeCount ? tiles.slice(0, 1) : [];
}

async function clickAioStudioPickerTile(page, beforeState = {}, { requireNew = false } = {}) {
  const beforeSrcs = new Set((beforeState.tiles || []).map(tile => tile.src).filter(Boolean));
  const beforeCount = (beforeState.tiles || []).length;
  const point = await page.evaluate(({ before, count, mustBeNew }) => {
    const beforeSet = new Set(before);
    const visible = element => {
      const rect = element.getBoundingClientRect();
      const style = getComputedStyle(element);
      return rect.width > 2
        && rect.height > 2
        && style.display !== 'none'
        && style.visibility !== 'hidden'
        && style.pointerEvents !== 'none';
    };
    const root = document.querySelector('[role="dialog"]');
    if (!root) return null;
    const tiles = Array.from(root.querySelectorAll('button')).filter(button => visible(button) && button.querySelector('img, video') && /block h-full/.test(String(button.className || '')));
    const scored = tiles.map((button, index) => {
      const media = button.querySelector('img, video');
      const src = String(media?.currentSrc || media?.src || '').replace(/\?.*$/, '');
      return { button, index, src, isNew: Boolean(src && !beforeSet.has(src)) };
    });
    const target = scored.find(tile => tile.isNew)?.button || (tiles.length > count ? scored[0]?.button : null) || (mustBeNew ? null : scored[0]?.button);
    if (!target) return null;
    target.scrollIntoView({ block: 'center', inline: 'center' });
    const rect = target.getBoundingClientRect();
    return { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 };
  }, { before: Array.from(beforeSrcs), count: beforeCount, mustBeNew: requireNew }).catch(() => null);
  return clickAioStudioPoint(page, point);
}

async function readAioStudioMediaSelectionState(page, kind = 'image') {
  return page.evaluate(inputKind => {
    const text = String(document.body?.innerText || '').replace(/\s+/g, ' ').trim();
    const hasDialog = Boolean(document.querySelector('[role="dialog"]'));
    const visibleMedia = Array.from(document.querySelectorAll('img, video')).filter(element => {
      const rect = element.getBoundingClientRect();
      const style = getComputedStyle(element);
      return rect.width > 20 && rect.height > 20 && style.display !== 'none' && style.visibility !== 'hidden';
    }).map(element => {
      const rect = element.getBoundingClientRect();
      return {
        tag: element.tagName,
        x: Math.round(rect.x),
        y: Math.round(rect.y),
        width: Math.round(rect.width),
        height: Math.round(rect.height)
      };
    });
    const hasSelectedFirstFrame = !/add first frame/i.test(text) && visibleMedia.some(media => media.tag === 'IMG' && media.x < 220 && media.y < 420 && media.width >= 60 && media.height >= 60);
    const hasSelectedVideo = !/select video/i.test(text)
      && !/select a source video to see cost/i.test(text)
      && (/estimated cost/i.test(text) || visibleMedia.some(media => media.x < 220 && media.y >= 340 && media.y < 760 && media.width >= 60 && media.height >= 80));
    return {
      hasDialog,
      needsLogin: /\/sign-in\b/i.test(location.pathname) || (/sign in|log in|continue with google|enter your email|magic link/i.test(text) && !/generate/i.test(text)),
      selected: inputKind === 'video' ? hasSelectedVideo : hasSelectedFirstFrame,
      textSample: text.slice(0, 900),
      loading: /uploading|processing|loading|analyzing|preparing/i.test(text)
    };
  }, kind).catch(error => ({
    hasDialog: false,
    needsLogin: false,
    selected: false,
    textSample: error?.message || String(error),
    loading: false
  }));
}

async function waitForAioStudioMediaSelected(page, kind = 'image', beforePickerState = {}, timeoutMs = 180000, filePath = '') {
  const startedAt = Date.now();
  const deadline = Date.now() + timeoutMs;
  const uploadFileName = path.basename(String(filePath || ''));
  let lastSelection = null;
  let triedTileClick = false;
  while (Date.now() < deadline) {
    lastSelection = await readAioStudioMediaSelectionState(page, kind);
    if (lastSelection.needsLogin) throw new Error('AIO Studio browser session is logged out. Open AIO Studio Login and sign in once.');
    if (lastSelection.selected) return lastSelection;
    const pickerState = await readAioStudioPickerState(page);
    if (pickerState.hasDialog && !pickerState.loading && !triedTileClick) {
      const newTiles = findNewAioStudioPickerTiles(pickerState, beforePickerState);
      const hasNewTile = newTiles.length > 0;
      const pickerMentionsCurrentUpload = Boolean(uploadFileName && String(pickerState.textSample || '').includes(uploadFileName));
      const uploadLooksStuck = Date.now() - startedAt > 90000 && !pickerMentionsCurrentUpload && /all loaded/i.test(pickerState.textSample || '');
      if (hasNewTile || (kind !== 'video' && uploadLooksStuck)) {
        triedTileClick = await clickAioStudioPickerTile(page, beforePickerState, { requireNew: kind === 'video' });
        await wait(1200);
      }
    }
    await wait(1200);
  }
  throw new Error(`AIO Studio ${kind} upload did not become selected. Last state: ${JSON.stringify(lastSelection)}`);
}

async function uploadAioStudioMediaThroughPicker(page, filePath, kind = 'image') {
  if (!filePath || !fs.existsSync(filePath)) throw new Error(`AIO Studio ${kind} upload file is unavailable: ${filePath}`);
  await openAioStudioMediaPicker(page, kind);
  await clickAioStudioPickerUploadsTab(page);
  const beforePickerState = await readAioStudioPickerState(page);
  await setAioStudioPickerFileInput(page, filePath, kind);
  return waitForAioStudioMediaSelected(page, kind, beforePickerState, kind === 'video' ? 300000 : 180000, filePath);
}

async function fillAioStudioTextFields(page, settings = {}) {
  const prompt = String(settings.aioFmPrompt || settings.klingPrompt || '').trim();
  const negativePrompt = String(settings.aioFmNegativePrompt || '').trim();
  if (!prompt && !negativePrompt) return { filled: 0 };
  return page.evaluate(({ promptValue, negativeValue }) => {
    const setNativeValue = (element, value) => {
      const descriptor = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(element), 'value');
      if (descriptor?.set) descriptor.set.call(element, value);
      else element.value = value;
      element.dispatchEvent(new Event('input', { bubbles: true }));
      element.dispatchEvent(new Event('change', { bubbles: true }));
    };
    const fields = Array.from(document.querySelectorAll('textarea, input[type="text"]')).filter(element => {
      const rect = element.getBoundingClientRect();
      const style = getComputedStyle(element);
      return rect.width > 20 && rect.height > 10 && style.display !== 'none' && style.visibility !== 'hidden';
    });
    let filled = 0;
    if (promptValue && fields[0]) {
      setNativeValue(fields[0], promptValue);
      filled += 1;
    }
    if (negativeValue && fields[1]) {
      setNativeValue(fields[1], negativeValue);
      filled += 1;
    }
    return { filled };
  }, { promptValue: prompt, negativeValue: negativePrompt }).catch(() => ({ filled: 0 }));
}

async function waitForAioStudioGenerateReady(page, timeoutMs = 150000) {
  const deadline = Date.now() + timeoutMs;
  let lastState = null;
  while (Date.now() < deadline) {
    lastState = await readAioStudioPageState(page);
    if (lastState.needsLogin) throw new Error('AIO Studio browser session is logged out. Open AIO Studio Login and sign in once.');
    if (lastState.generateReady) return lastState;
    await wait(1000);
  }
  throw new Error(`AIO Studio Generate button did not become ready. Last state: ${JSON.stringify({
    url: lastState?.url,
    inputs: lastState?.fileInputs,
    selectedMedia: lastState?.selectedMedia,
    missingRequiredMedia: lastState?.missingRequiredMedia,
    generateLabel: lastState?.generateLabel,
    loading: lastState?.loading
  })}`);
}

async function clickAioStudioGenerate(page) {
  for (let attempt = 1; attempt <= 8; attempt += 1) {
    const clicked = await page.evaluate(() => {
      const visible = element => {
        const rect = element.getBoundingClientRect();
        const style = getComputedStyle(element);
        return rect.width > 2 && rect.height > 2 && style.display !== 'none' && style.visibility !== 'hidden' && style.pointerEvents !== 'none';
      };
      const labelOf = element => String(element.innerText || element.textContent || element.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim();
      const buttons = Array.from(document.querySelectorAll('button, [role="button"]')).filter(element => visible(element) && !element.disabled && element.getAttribute('aria-disabled') !== 'true');
      const target = buttons.find(element => /^(generate|run|create)$/i.test(labelOf(element)))
        || buttons.find(element => /generate/i.test(labelOf(element)));
      if (!target) return false;
      target.scrollIntoView({ block: 'center', inline: 'center' });
      target.click();
      return true;
    }).catch(() => false);
    if (clicked) {
      await wait(1500);
      const state = await readAioStudioPageState(page);
      if (state.needsLogin) throw new Error('AIO Studio browser session is logged out after clicking Generate.');
      if (state.missingRequiredMedia) {
        throw new Error(`AIO Studio refused Generate because media is still missing. Selected media: ${JSON.stringify(state.selectedMedia || {})}`);
      }
      return true;
    }
    await wait(1000);
  }
  throw new Error('AIO Studio Generate button could not be clicked.');
}

async function clickAioStudioConfirmationIfPresent(page) {
  const deadline = Date.now() + 8000;
  while (Date.now() < deadline) {
    const clicked = await page.evaluate(() => {
      const visible = element => {
        const rect = element.getBoundingClientRect();
        const style = getComputedStyle(element);
        return rect.width > 2 && rect.height > 2 && style.display !== 'none' && style.visibility !== 'hidden' && style.pointerEvents !== 'none';
      };
      const buttons = Array.from(document.querySelectorAll('button, [role="button"]')).filter(element => visible(element) && !element.disabled && element.getAttribute('aria-disabled') !== 'true');
      const target = buttons.find(element => /^(confirm|continue|submit|generate now|start)$/i.test(String(element.innerText || element.textContent || '').replace(/\s+/g, ' ').trim()));
      if (!target) return false;
      target.scrollIntoView({ block: 'center', inline: 'center' });
      target.click();
      return true;
    }).catch(() => false);
    if (clicked) return true;
    await wait(800);
  }
  return false;
}

async function extractAioStudioIntentIdFromPage(page) {
  const raw = await page.evaluate(() => {
    const hrefs = Array.from(document.querySelectorAll('a[href]')).map(anchor => anchor.href).filter(Boolean);
    return [location.href, ...hrefs].join('\n');
  }).catch(() => '');
  return String(raw || '').match(/(?:from_intent=|generations\/)([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/i)?.[1] || '';
}

async function waitForAioStudioGenerationIntent({ page, beforeIds = new Set(), startedAtMs = Date.now(), timeoutMs = 120000 } = {}) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const domIntentId = await extractAioStudioIntentIdFromPage(page);
    if (domIntentId && !beforeIds.has(domIntentId)) {
      return (await aioFmRequest(`/generations/${encodeURIComponent(domIntentId)}`, { method: 'GET' }, { label: 'aio.fm Studio bridge generation lookup' })).data || { id: domIntentId };
    }
    const generations = await listRecentAioFmGenerations(50).catch(() => []);
    const candidate = generations
      .filter(generation => aioFmGenerationIntentId(generation) && !beforeIds.has(aioFmGenerationIntentId(generation)))
      .filter(generation => !AIO_FM_MOTION_CONTROL_MODEL || normalizeAioFmModelId(generation.model) === AIO_FM_MOTION_CONTROL_MODEL || !generation.model)
      .filter(generation => {
        const createdAtMs = aioFmGenerationCreatedAtMs(generation);
        return !createdAtMs || createdAtMs >= startedAtMs - 30000;
      })
      .sort((left, right) => (aioFmGenerationCreatedAtMs(right) || 0) - (aioFmGenerationCreatedAtMs(left) || 0))[0];
    if (candidate) return candidate;
    await wait(4000);
  }
  throw new Error('AIO Studio submitted no detectable generation intent. The browser may need attention.');
}

async function submitAioFmStudioBridgeJob({ jobId, current, payload, finalImagePath, finalImageReference }) {
  return runSerializedAioStudioBridge(async () => {
    const sourceVideoReference = getAioFmSourceVideoReference(current);
    const sourceVideoPath = localPathFromMediaReference(sourceVideoReference) || current.sourcePath;
    if (!sourceVideoPath || !fs.existsSync(sourceVideoPath)) {
      throw new Error('AIO Studio bridge needs the local source MP4 so it can upload through the logged-in browser.');
    }
    if (!finalImagePath || !fs.existsSync(finalImagePath)) {
      throw new Error('AIO Studio bridge needs the approved final image saved locally.');
    }
    updateKlingJobWorker(jobId, { klingStep: 'aio_studio_opening_logged_in_browser' });
    const beforeIds = await getRecentAioFmGenerationIds(50).catch(() => new Set());
    const startedAtMs = Date.now();
    const { page, profileDir } = await getAioStudioStagehandPage({ studioUrl: AIO_FM_STUDIO_CREATE_URL, visible: true, freshPage: true, workerProfile: false });
    try {
      await page.goto(AIO_FM_STUDIO_CREATE_URL, { waitUntil: 'domcontentloaded', timeoutMs: 60000 });
      await verifyAioStudioAuthenticated(page);
      if (profileDir) markAioStudioProfileAuthenticated(profileDir);
      updateKlingJobWorker(jobId, { klingStep: 'aio_studio_uploading_first_frame' });
      await uploadAioStudioMediaThroughPicker(page, finalImagePath, 'image');
      updateKlingJobWorker(jobId, { klingStep: 'aio_studio_uploading_driving_video' });
      await uploadAioStudioMediaThroughPicker(page, sourceVideoPath, 'video');
      const settings = supervisorDefaults({ ...readJsonFile(automationSettingsPath(), {}), ...(payload.settings || {}), ...payload });
      await fillAioStudioTextFields(page, settings);
      updateKlingJobWorker(jobId, { klingStep: 'aio_studio_waiting_for_generate' });
      await waitForAioStudioGenerateReady(page, 180000);
      updateKlingJobWorker(jobId, { klingStep: 'aio_studio_clicking_generate' });
      await clickAioStudioGenerate(page);
      await clickAioStudioConfirmationIfPresent(page);
      updateKlingJobWorker(jobId, { klingStep: 'aio_studio_tracking_generation' });
      const generation = await waitForAioStudioGenerationIntent({ page, beforeIds, startedAtMs, timeoutMs: 150000 });
      const intentId = aioFmGenerationIntentId(generation);
      if (!intentId) throw new Error('AIO Studio bridge could not resolve the generation intent id.');
      const task = (generation.tasks || generation.data?.tasks || [])[0] || {};
      return {
        state: 'kling_submitted',
        verifiedAt: Date.now(),
        submittedAt: Date.now(),
        submissionKey: intentId,
        finalImagePath,
        browserUrl: `https://aio.fm/studio/create/playground?from_intent=${intentId}`,
        aioFmGeneration: {
          intentId,
          taskId: task.id || task.task_id || task.taskId || '',
          providerTaskId: task.provider_task_id || task.providerTaskId || '',
          provider: task.provider || 'aio',
          model: normalizeAioFmModelId(generation.model || task.model) || AIO_FM_MOTION_CONTROL_MODEL,
          costUsd: task.cost_usd ?? task.costUsd ?? null,
          submittedAt: Date.now(),
          via: 'studio_bridge',
          paramsSummary: {
            image: 'studio_upload',
            video: 'studio_upload',
            avatar: current.premadeAvatarReference?.displayName || current.premadeAvatarReference?.name || ''
          }
        },
        klingElementResult: {
          submitted: true,
          preparedOnly: false,
          provider: 'aio.fm Studio',
          intentId,
          taskId: task.id || task.task_id || task.taskId || '',
          elementId: '',
          elementName: '',
          selectedFromDom: true,
          createdNewElement: false,
          savedAvatarId: current.premadeAvatarReference?.id || ''
        }
      };
    } finally {
      await page.close?.().catch(() => {});
    }
  });
}

async function runAioFmPlaygroundGeneration(payload = {}) {
  let requestBody = buildAioFmPlaygroundPayload(payload);
  const autoModel = await resolveAioFmMotionControlModelId(requestBody.model);
  if (!autoModel) throw new Error('Could not auto-select an aio.fm AIO Motion Control model from this API key.');
  requestBody = { ...requestBody, model: autoModel };
  const submitted = await aioFmRequest('/generations', {
    method: 'POST',
    body: JSON.stringify(requestBody)
  }, { label: 'aio.fm playground generation submit' });
  const submittedData = submitted.data || submitted;
  const intentId = String(submittedData.intent_id || submittedData.id || submittedData.intentId || '').trim();
  if (!intentId) throw new Error('aio.fm did not return a generation intent id.');
  const pollMs = Math.max(2000, Math.min(60000, Number(payload.poll_interval_ms || payload.pollIntervalMs || 10000) || 10000));
  const maxMinutes = Math.max(1, Math.min(240, Number(payload.max_poll_minutes || payload.maxPollMinutes || 90) || 90));
  const maxAttempts = Math.max(1, Math.ceil((maxMinutes * 60 * 1000) / pollMs));
  let latest = submitted;
  for (let attempt = 0; attempt <= maxAttempts; attempt++) {
    if (isAioFmGenerationFailed(latest)) {
      const failedData = latest.data || latest;
      const message = failedData.error?.message || failedData.error || failedData.tasks?.find(task => task.error)?.error || 'aio.fm generation failed.';
      throw new Error(typeof message === 'string' ? message : JSON.stringify(message));
    }
    if (isAioFmGenerationComplete(latest)) {
      const mediaUrl = await resolveAioFmGenerationMediaUrl(latest);
      if (!mediaUrl) throw new Error('aio.fm completed but no media URL was returned.');
      return {
        intentId,
        taskId: submittedData.task_id || submittedData.taskId || '',
        providerTaskId: submittedData.provider_task_id || submittedData.providerTaskId || '',
        model: submittedData.model || requestBody.model,
        provider: submittedData.provider || requestBody.provider || '',
        resultUrls: [mediaUrl],
        generation: latest
      };
    }
    if (attempt === maxAttempts) break;
    await wait(pollMs);
    latest = await aioFmRequest(`/generations/${encodeURIComponent(intentId)}`, { method: 'GET' }, { label: 'aio.fm playground generation check' });
  }
  throw new Error(`aio.fm generation ${intentId} did not finish within ${maxMinutes} minute(s).`);
}

async function submitAioFmAutomationJob(payload = {}) {
  const jobId = String(payload.jobId || '').trim();
  if (!jobId) throw new Error('An automation job id is required for aio.fm submission.');
  if (aioFmSubmissionLocks.has(jobId)) throw new Error('This aio.fm job is already running. Duplicate worker prevented.');
  const current = readJsonFile(automationJobPath(jobId), null);
  if (!current) throw new Error('Automation job was not found.');
  if (current.klingSubmissionKey && !payload.force) throw new Error('Duplicate aio.fm submission prevented for this job.');
  if (!['ready_for_kling', 'submitting_kling'].includes(current.state) && !payload.force) {
    throw new Error(`aio.fm submission is not allowed from job state "${current.state}".`);
  }
  if (!current.winner?.url) throw new Error('The job has no approved final image.');
  if (!current.sourcePath || !fs.existsSync(current.sourcePath)) throw new Error('The source reel is unavailable.');
  aioFmSubmissionLocks.add(jobId);
  try {
    updateKlingJobWorker(jobId, {
      klingWorkerActive: true,
      klingStep: payload.testMode ? 'aio_fm_test_mode_prepared' : 'aio_fm_preparing_request',
      klingLastError: null,
      aioFmWorkerActive: true
    });
    const workspace = path.dirname(current.sourcePath);
    const finalImagePath = path.join(workspace, 'approved-final-image.png');
    await downloadRemoteFile(current.winner.url, finalImagePath);
    if (payload.testMode) {
      const dryRunModel = await resolveAioFmMotionControlModelId(payload.aioFmModel || payload.model || '');
      return {
        state: 'kling_test_ready',
        verifiedAt: Date.now(),
        submittedAt: null,
        submissionKey: null,
        finalImagePath,
        browserUrl: 'aio.fm://test-mode',
        generationBlocked: true,
        aioFmGeneration: {
          dryRun: true,
          model: dryRunModel,
          provider: payload.aioFmProvider || '',
          preparedAt: Date.now()
        }
      };
    }
    const finalImageReference = /^https?:\/\//i.test(String(current.winner?.url || '')) ? current.winner.url : finalImagePath;
    const sourceVideoReference = getAioFmSourceVideoReference(current);
    const localSourceVideoPath = localPathFromMediaReference(sourceVideoReference) || current.sourcePath;
    if (payload.aioFmStudioBridge !== false && localSourceVideoPath && fs.existsSync(localSourceVideoPath) && !/^https:\/\//i.test(String(sourceVideoReference || ''))) {
      return await submitAioFmStudioBridgeJob({ jobId, current, payload, finalImagePath, finalImageReference });
    }
    let requestBody = buildAioFmGenerationPayload(current, payload, finalImageReference);
    const autoModel = await resolveAioFmMotionControlModelId(requestBody.model);
    if (!autoModel) throw new Error('Could not auto-select an aio.fm AIO Motion Control model from this API key.');
    requestBody = { ...requestBody, model: autoModel };
    updateKlingJobWorker(jobId, { klingStep: 'aio_fm_submitting_generation' });
    let result;
    try {
      result = await aioFmRequest('/generations', {
        method: 'POST',
        body: JSON.stringify(requestBody)
      }, { label: 'aio.fm generation submit' });
    } catch (error) {
      const message = String(error?.message || error || '');
      if (/missing_duration|duration/i.test(message) && payload.aioFmStudioBridge !== false && localSourceVideoPath && fs.existsSync(localSourceVideoPath)) {
        return await submitAioFmStudioBridgeJob({ jobId, current, payload, finalImagePath, finalImageReference });
      }
      if (/generation not found|model not found|not_found|404/i.test(message)) {
        const retryModel = await resolveAioFmMotionControlModelId('');
        if (retryModel && retryModel !== requestBody.model) {
          requestBody = { ...requestBody, model: retryModel };
          result = await aioFmRequest('/generations', {
            method: 'POST',
            body: JSON.stringify(requestBody)
          }, { label: 'aio.fm generation submit retry' });
        } else {
          throw new Error(`aio.fm rejected the auto-selected AIO Motion Control model "${requestBody.model}" as not found.`);
        }
      } else {
        throw error;
      }
    }
    const data = result.data || result;
    const intentId = data.intent_id || data.id || data.intentId || '';
    const taskId = data.task_id || data.taskId || '';
    if (!intentId) throw new Error('aio.fm did not return a generation intent id.');
    return {
      state: 'kling_submitted',
      verifiedAt: Date.now(),
      submittedAt: Date.now(),
      submissionKey: intentId,
      finalImagePath,
      browserUrl: `https://aio.fm/studio/generations/${intentId}`,
      aioFmGeneration: {
        intentId,
        taskId,
        providerTaskId: data.provider_task_id || data.providerTaskId || '',
        provider: data.provider || requestBody.provider || '',
        model: data.model || requestBody.model || '',
        costUsd: data.cost_usd ?? data.costUsd ?? null,
        submittedAt: Date.now(),
        paramsSummary: {
          image: requestBody.params?.holeai?.approved_image_kind || '',
          video: requestBody.params?.holeai?.source_video_kind || '',
          avatar: requestBody.params?.avatar_reference?.display_name || ''
        }
      },
      klingElementResult: {
        submitted: true,
        preparedOnly: false,
        provider: 'aio.fm',
        intentId,
        taskId,
        elementId: '',
        elementName: '',
        selectedFromDom: false,
        createdNewElement: false,
        savedAvatarId: current.premadeAvatarReference?.id || ''
      }
    };
  } catch (error) {
    updateKlingJobWorker(jobId, {
      klingStep: 'aio_fm_submission_failed',
      klingLastError: error?.message || String(error),
      aioFmWorkerActive: false
    });
    throw error;
  } finally {
    aioFmSubmissionLocks.delete(jobId);
    const latest = readJsonFile(automationJobPath(jobId), current);
    writeJsonFile(automationJobPath(jobId), {
      ...latest,
      klingWorkerActive: false,
      aioFmWorkerActive: false,
      updatedAt: Date.now()
    });
  }
}

async function checkAioFmAutomationJob(payload = {}) {
  const jobId = String(payload.jobId || '').trim();
  const current = readJsonFile(automationJobPath(jobId), null);
  if (!current) throw new Error('Automation job was not found.');
  if (current.state === 'kling_completed' && current.outputPath && fs.existsSync(current.outputPath)) {
    const existingBundle = current.reelFinisherBundle || null;
    return {
      state: 'kling_completed',
      checkedAt: Date.now(),
      completedAt: current.completedAt || Date.now(),
      outputPath: current.outputPath,
      downloadedPath: current.downloadedPath || current.outputPath,
      workId: current.workId || current.aioFmGeneration?.intentId || '',
      reelFinisherBundle: existingBundle?.manifestPath && fs.existsSync(existingBundle.manifestPath)
        ? existingBundle
        : existingBundle
    };
  }
  const intentId = String(payload.intentId || current.aioFmGeneration?.intentId || current.klingSubmissionKey || '').trim();
  if (!intentId) throw new Error('This job has no aio.fm generation intent id yet.');
  const result = await aioFmRequest(`/generations/${encodeURIComponent(intentId)}`, { method: 'GET' }, { label: 'aio.fm generation check' });
  const data = result.data || result;
  if (isAioFmGenerationFailed(data)) {
    const taskError = (data.tasks || []).find(task => task.error)?.error;
    const message = taskError?.message || taskError || data.error?.message || 'aio.fm generation failed.';
    throw new Error(message);
  }
  if (!isAioFmGenerationComplete(data)) {
    return {
      state: 'kling_processing',
      checkedAt: Date.now(),
      workId: intentId,
      summary: `aio.fm generation is ${data.status || 'processing'}.`,
      aioFmGeneration: {
        ...(current.aioFmGeneration || {}),
        intentId,
        status: data.status || '',
        checkedAt: Date.now(),
        tasks: (data.tasks || []).map(task => ({
          status: task.status || '',
          provider: task.provider || '',
          costUsd: task.cost_usd ?? null,
          producedAssetId: task.produced_asset_id || ''
        }))
      }
    };
  }
  const mediaUrl = await resolveAioFmGenerationMediaUrl(data);
  if (!mediaUrl) throw new Error('aio.fm finished but no generated media URL was available. Ensure the API key has assets:read and media:read scopes.');
  const outputPath = uniqueSavePath(path.join(path.dirname(current.sourcePath), 'aio-fm-results'), `${safeFileName(path.basename(current.sourceName, path.extname(current.sourceName)))}-aio${aioFmOutputExtension(mediaUrl)}`);
  await downloadRemoteFile(mediaUrl, outputPath);
  let reelFinisherBundle = null;
  try {
    reelFinisherBundle = stageAutomationReelFinisherBundle(current, outputPath);
  } catch (error) {
    reelFinisherBundle = { error: error?.message || String(error) };
  }
  return {
    state: 'kling_completed',
    checkedAt: Date.now(),
    completedAt: Date.now(),
    outputPath,
    downloadedPath: outputPath,
    workId: intentId,
    reelFinisherBundle,
    aioFmGeneration: {
      ...(current.aioFmGeneration || {}),
      intentId,
      status: data.status || 'succeeded',
      checkedAt: Date.now(),
      completedAt: Date.now(),
      mediaUrl,
      tasks: (data.tasks || []).map(task => ({
        status: task.status || '',
        provider: task.provider || '',
        costUsd: task.cost_usd ?? null,
        producedAssetId: task.produced_asset_id || ''
      }))
    }
  };
}

ipcMain.handle('hole-ai-aio-fm-submit', async (_event, payload = {}) => submitAioFmAutomationJob(payload));
ipcMain.handle('hole-ai-aio-fm-check', async (_event, payload = {}) => checkAioFmAutomationJob(payload));
ipcMain.handle('hole-ai-aio-fm-playground-run', async (_event, payload = {}) => runAioFmPlaygroundGeneration(payload));

async function submitKlingStagehandJob(payload = {}) {
  const jobId = String(payload.jobId || '').trim();
  if (!jobId) throw new Error('A Kling job id is required.');
  if (klingSubmissionLocks.has(jobId)) throw new Error('This Kling job is already running. Duplicate worker prevented.');
  const current = readJsonFile(automationJobPath(jobId), null);
  if (!current) throw new Error('Automation job was not found.');
  const requestedTeethReference = String(payload.teethReference?.sourcePath || payload.teethReference || '');
  const savedAvatar = normalizeSavedKlingAvatar(payload.premadeAvatar || current.premadeAvatarReference || {});
  const canTrySavedAvatar = payload.forceFreshAvatar !== true && savedAvatar.queries.length > 0;
  if (!canTrySavedAvatar && (!requestedTeethReference || !fs.existsSync(requestedTeethReference))) {
    throw new Error('Upload a Teeth / Smile Reference in AI Automation before starting Kling.');
  }
  if (current.klingSubmissionKey && !payload.force) throw new Error('Duplicate Kling submission prevented for this job.');
  if (current.klingWorkerActive && !payload.force) throw new Error('This Kling job already has an active Stagehand worker.');
  if (!['ready_for_kling', 'submitting_kling'].includes(current.state) && !payload.force) {
    throw new Error(`Kling submission is not allowed from job state "${current.state}".`);
  }
  if (!current.winner?.url) throw new Error('The job has no approved final image.');
  if (!current.sourcePath || !fs.existsSync(current.sourcePath)) throw new Error('The source reel is unavailable.');
  const stressMode = !!payload.backendStressTest && (process.env.HOLEAI_KLING_STRESS_TEST === '1' || isKlingWorkerStressTest);
  klingSubmissionLocks.add(jobId);
  let acquiredBackendSlot = false;
  updateKlingJobWorker(jobId, {
    klingWorkerActive: false,
    klingStep: 'waiting_for_backend_worker_slot',
    klingLastError: null
  });
  const ramSaver = payload.klingRamSaver !== false;
  const requestedKlingConcurrency = payload.klingConcurrency || payload.concurrency || 2;
  const effectiveKlingConcurrency = Math.max(1, Math.min(KLING_MAX_WORKER_LANES, Number(requestedKlingConcurrency) || 2));
  const backendSlot = await acquireKlingBackendWorkerSlot(effectiveKlingConcurrency);
  acquiredBackendSlot = true;
  updateKlingJobWorker(jobId, {
    klingWorkerActive: true,
    klingWorkerStartedAt: Date.now(),
    klingStep: backendSlot.waited ? 'backend_worker_slot_acquired_after_waiting' : 'backend_worker_slot_acquired',
    klingWorkerPoolActive: backendSlot.active,
    klingWorkerPoolLimit: backendSlot.limit,
    klingLastError: null
  });
  let stagehand = null;
  let workerPage = null;
  let keepBrowserOpen = false;
  let watchdogTimedOut = false;
  let isolatedWorker = false;
  let reusableWorker = false;
  let reusableKey = '';
  const assertWorkerAlive = () => {
    if (watchdogTimedOut) throw new Error(`Kling submission exceeded ${Math.round(KLING_SUBMISSION_STALE_MS / 60000)} minutes and was stopped.`);
  };
  const watchdog = setTimeout(() => {
    watchdogTimedOut = true;
    updateKlingJobWorker(jobId, {
      klingStep: 'submission_watchdog_timeout',
      klingLastError: `Kling submission exceeded ${Math.round(KLING_SUBMISSION_STALE_MS / 60000)} minutes.`
    });
    workerPage?.close().catch(() => {});
  }, KLING_SUBMISSION_STALE_MS);
  try {
    if (stressMode) {
      const delayMs = Math.max(100, Math.min(30000, Number(payload.stressDelayMs) || 1500));
      klingStressActiveWorkers.add(jobId);
      updateKlingJobWorker(jobId, {
        klingStep: `stress_worker_running_${klingStressActiveWorkers.size}`,
        klingStressStartedAt: Date.now()
      });
      await wait(delayMs);
      assertWorkerAlive();
      return {
        state: payload.testMode ? 'kling_test_ready' : 'awaiting_kling_confirmation',
        verifiedAt: Date.now(),
        submittedAt: null,
        submissionKey: null,
        finalImagePath: path.join(path.dirname(current.sourcePath), 'approved-final-image.png'),
        browserUrl: payload.klingUrl || 'stress://kling-worker',
        klingElementResult: {
          submitted: false,
          dryRun: true,
          stressMode: true,
          activeWorkersSeen: klingStressActiveWorkers.size
        },
        generationBlocked: true
      };
    }
    const useIsolatedWorker = payload.isolated !== false && !ramSaver;
    const useReusableWorker = ramSaver && canTrySavedAvatar;
    updateKlingJobWorker(jobId, { klingStep: useIsolatedWorker ? 'opening_isolated_browser_worker' : useReusableWorker ? 'opening_avatar_reusable_kling_tab' : 'opening_shared_browser_tab' });
    isolatedWorker = useIsolatedWorker;
    reusableWorker = useReusableWorker;
    const browser = useIsolatedWorker
      ? await createIsolatedKlingStagehandPage({ klingUrl: payload.klingUrl, jobId, visible: true })
      : useReusableWorker
        ? await createReusableKlingStagehandPage({ klingUrl: payload.klingUrl, jobId, slotId: backendSlot.slotId, savedAvatar })
        : await createSharedKlingStagehandPage({ klingUrl: payload.klingUrl, jobId });
    assertWorkerAlive();
    stagehand = browser.stagehand;
    const page = browser.page;
    workerPage = page;
    reusableKey = browser.reusableKey || '';
    const profileDir = browser.profileDir || '';
    const motionControlUrl = payload.klingUrl || 'https://kling.ai/app/video-motion-control/new';
    const onKlingStep = step => {
      assertWorkerAlive();
      updateKlingJobWorker(jobId, { klingStep: step });
    };
    await gotoKlingMotionControlWithRecovery(stagehand, page, motionControlUrl, onKlingStep, { attempts: 4 });
    if (payload.testMode) await installKlingGenerationClickFirewall(page);
    try {
      await verifyKlingAuthenticatedSession(page);
    } catch (error) {
      updateKlingJobWorker(jobId, {
        klingStep: 'Kling login/session required',
        klingLastError: error?.message || 'Kling login/session required'
      });
      throw new Error('Kling login/session required');
    }
    if (profileDir) markKlingProfileAuthenticated(profileDir);
    const workspace = path.dirname(current.sourcePath);
    const finalImagePath = path.join(workspace, 'approved-final-image.png');
    updateKlingJobWorker(jobId, { klingStep: 'downloading_approved_image' });
    await downloadRemoteFile(current.winner.url, finalImagePath);
    const elementReferences = (payload.elementReferences || []).map(reference => String(reference.sourcePath || reference)).filter(reference => reference && fs.existsSync(reference));
    const teethReference = requestedTeethReference;
    let elementResult = null;
    let savedLookupFailed = null;
    if (canTrySavedAvatar) {
      try {
        await onKlingStep('Using saved Kling element');
        const record = reusableKey ? klingReusableWorkers.get(reusableKey) : null;
        const canReuseBoundElement = reusableWorker
          && record?.boundAvatarKey === reusableKey
          && await isKlingSavedElementStillBound(page);
        await uploadKlingMotionInputsWithRecovery(stagehand, page, finalImagePath, current.sourcePath, onKlingStep, {
          attempts: 3,
          preserveCharacterImage: canReuseBoundElement
        });
        if (canReuseBoundElement) {
          await onKlingStep('Reusing saved Kling element tab');
          elementResult = {
            selectedFromDom: false,
            reusedBoundElement: true,
            savedAvatarId: savedAvatar.id || '',
            displayName: savedAvatar.displayName || '',
            elementId: savedAvatar.elementId || '',
            elementName: savedAvatar.elementName || ''
          };
        } else {
          elementResult = await selectSavedKlingFacialElement(page, savedAvatar, onKlingStep);
          if (record) {
            record.boundAvatarKey = reusableKey;
            record.boundElementId = elementResult.elementId || savedAvatar.elementId || '';
            record.boundElementName = elementResult.elementName || savedAvatar.elementName || '';
            record.boundAt = Date.now();
          }
        }
        if (payload.testMode || payload.autoSubmit === false) {
          elementResult = {
            ...elementResult,
            submitted: false,
            dryRun: !!payload.testMode,
            preparedOnly: true,
            submissionKey: null,
            submittedAt: null
          };
        } else {
          const submission = await clickKlingMotionControlGenerateOnce(page);
          elementResult = {
            ...elementResult,
            ...submission,
            submitted: true,
            preparedOnly: false
          };
        }
      } catch (error) {
        savedLookupFailed = error;
        const message = error?.message || String(error);
        if (/session with given id not found|target closed|page closed|browser has been closed|execution context was destroyed|motion upload failed|did not finish processing the motion video|file chooser|motion-video input|character-image input/i.test(message)) {
          throw error;
        }
        const missingId = /missing element id/i.test(message);
        await onKlingStep(missingId ? 'Saved avatar missing element ID' : 'Kling element not found');
        updateKlingJobWorker(jobId, { klingLastError: message });
        await hardRefreshKlingMotionControl(page).catch(() => {});
      }
    }
    if (!elementResult) {
      if (canTrySavedAvatar && payload.forceFreshAvatar !== true && payload.allowSavedAvatarFallbackCreate !== true) {
        const savedMessage = savedLookupFailed?.message || 'Kling element not found';
        throw new Error(`${savedMessage}. Saved-avatar mode blocked fresh Kling element creation; fix the saved element ID/name or switch Premade Avatar mode to Upload new avatar.`);
      }
      if (!teethReference || !fs.existsSync(teethReference)) {
        const savedMessage = savedLookupFailed?.message || 'Kling element not found';
        throw new Error(`${savedMessage}. Upload a Teeth / Smile Reference to create and save a replacement Kling element.`);
      }
      await onKlingStep('Creating new Kling element');
      elementResult = await createFreshKlingFacialElement({
        stagehand,
        page,
        references: elementReferences,
        teethReference: teethReference && fs.existsSync(teethReference) ? teethReference : '',
        elementName: String(payload.elementName || `holeai-${jobId}`).slice(0, 60),
        finalImagePath,
        sourceVideoPath: current.sourcePath,
        dryRun: !!payload.testMode,
        autoSubmit: !payload.testMode && payload.autoSubmit !== false,
        onStep: onKlingStep
      });
      elementResult = {
        ...elementResult,
        savedAvatarId: savedAvatar.id || current.premadeAvatarReference?.id || '',
        displayName: savedAvatar.displayName || current.premadeAvatarReference?.displayName || current.premadeAvatarReference?.name || '',
        elementId: elementResult.elementId || elementResult.elementName || String(payload.elementName || `holeai-${jobId}`).slice(0, 60),
        elementName: elementResult.elementName || String(payload.elementName || `holeai-${jobId}`).slice(0, 60),
        createdNewElement: true,
        selectedFromDom: false,
        fallbackFromSavedAvatar: !!savedLookupFailed
      };
    }
    assertWorkerAlive();
    keepBrowserOpen = !!payload.testMode;
    const submitted = !!elementResult.submitted && !elementResult.confirmationPending;
    const rawCardSnapshot = await captureKlingGenerationCards(page, elementResult.workId || elementResult.submissionKey || '').catch(() => null);
    const cardSnapshot = persistKlingGenerationCardSnapshot(current, rawCardSnapshot, 'submit');
    return {
      state: payload.testMode ? 'kling_test_ready' : submitted ? 'kling_submitted' : 'awaiting_kling_confirmation',
      verifiedAt: Date.now(),
      submittedAt: submitted ? (elementResult.submittedAt || null) : null,
      submissionKey: submitted ? (elementResult.submissionKey || null) : null,
      pendingSubmissionKey: elementResult.pendingSubmissionKey || null,
      finalImagePath,
      browserUrl: page.url(),
      klingElementResult: elementResult,
      klingGenerationCardSnapshot: cardSnapshot,
      generationBlocked: !!payload.testMode
    };
  } catch (error) {
    const message = String(error?.message || error || '');
    if (reusableKey && /session with given id not found|target closed|page closed|browser has been closed|execution context was destroyed/i.test(message)) {
      await discardReusableKlingTab(reusableKey, 'stale_cdp_session').catch(() => {});
    }
    throw error;
  } finally {
    clearTimeout(watchdog);
    klingSubmissionLocks.delete(jobId);
    klingStressActiveWorkers.delete(jobId);
    const latest = readJsonFile(automationJobPath(jobId), current);
    writeJsonFile(automationJobPath(jobId), {
      ...latest,
      klingWorkerActive: false,
      klingStep: watchdogTimedOut ? 'submission_watchdog_timeout' : latest.klingStep,
      updatedAt: Date.now()
    });
    if (watchdogTimedOut && reusableKey) await discardReusableKlingTab(reusableKey, 'watchdog_timeout').catch(() => {});
    if (stagehand && !keepBrowserOpen) await cleanupKlingBlankTabs(stagehand, { keepPage: reusableWorker ? workerPage : null, reason: 'before_worker_close' }).catch(() => {});
    if (workerPage && !keepBrowserOpen && !reusableWorker) await workerPage.close().catch(() => {});
    if (stagehand && !keepBrowserOpen) await cleanupKlingBlankTabs(stagehand, { keepPage: reusableWorker ? workerPage : null, reason: 'after_worker_close' }).catch(() => {});
    if (isolatedWorker && stagehand && !keepBrowserOpen) await stagehand.close({ force: true }).catch(() => {});
    if (acquiredBackendSlot) {
      const released = releaseKlingBackendWorkerSlot(backendSlot?.slotId);
      updateKlingJobWorker(jobId, {
        klingWorkerPoolActive: released.active,
        klingWorkerPoolHandedOff: released.handedOff
      });
    }
  }
}

ipcMain.handle('hole-ai-kling-stagehand-submit', async (_event, payload = {}) => submitKlingStagehandJob(payload));

ipcMain.handle('hole-ai-kling-stagehand-check', async (_event, payload = {}) => {
  const jobId = String(payload.jobId || '').trim();
  const current = readJsonFile(automationJobPath(jobId), null);
  if (!current) throw new Error('Automation job was not found.');
  if (current.state === 'kling_completed' && current.outputPath && fs.existsSync(current.outputPath)) {
    const existingBundle = current.reelFinisherBundle || null;
    if (existingBundle?.manifestPath) {
      return {
        state: 'kling_completed',
        checkedAt: Date.now(),
        completedAt: current.completedAt || Date.now(),
        outputPath: current.outputPath,
        downloadedPath: current.downloadedPath || current.outputPath,
        workId: current.workId || '',
        reelFinisherBundle: fs.existsSync(existingBundle.manifestPath)
          ? existingBundle
          : { ...existingBundle, movedOrMissing: true }
      };
    }
    let reelFinisherBundle = null;
    try {
      reelFinisherBundle = stageAutomationReelFinisherBundle(current, current.outputPath);
    } catch (error) {
      reelFinisherBundle = { error: error?.message || String(error) };
    }
    return {
      state: 'kling_completed',
      checkedAt: Date.now(),
      completedAt: current.completedAt || Date.now(),
      outputPath: current.outputPath,
      downloadedPath: current.downloadedPath || current.outputPath,
      workId: current.workId || '',
      reelFinisherBundle
    };
  }
  return runSerializedKlingDownloaderCheck(async () => {
    const browser = await createKlingDownloaderStagehandPage({ klingUrl: payload.klingUrl, jobId });
    const { stagehand, page, downloadsPath } = browser;
    try {
      const motionControlUrl = payload.klingUrl || 'https://kling.ai/app/video-motion-control/new';
      await gotoKlingMotionControlWithRecovery(stagehand, page, motionControlUrl, async () => {}, { attempts: 3 });
      await installKlingGenerationClickFirewall(page);
      const preferredWorkId = String(current.workId || current.klingElementResult?.workId || current.klingGenerationCardSnapshot?.preferred?.workId || '').trim();
      if (!preferredWorkId) {
        const rawSnapshot = await captureKlingGenerationCards(page, '').catch(() => null);
        const snapshot = persistKlingGenerationCardSnapshot(current, rawSnapshot, 'check-unmatched');
        return {
          state: 'awaiting_kling_confirmation',
          checkedAt: Date.now(),
          workId: '',
          summary: 'No confirmed Kling work ID is attached to this job yet. Check will not use the latest card because it could belong to another submission.',
          klingGenerationCardSnapshot: snapshot
        };
      }
      const result = await inspectLatestKlingGenerationCard(page, preferredWorkId);
      const rawSnapshot = await captureKlingGenerationCards(page, result.workId || preferredWorkId).catch(() => null);
      const snapshot = persistKlingGenerationCardSnapshot(current, rawSnapshot, 'check');
      if (!result.complete) {
        return { state: 'kling_processing', checkedAt: Date.now(), workId: result.workId || preferredWorkId, summary: result.summary || 'No completed Motion Control card found.', klingGenerationCardSnapshot: snapshot };
      }
      if (!downloadsPath) throw new Error('Kling download folder is unavailable for this browser session.');
      const downloadedPath = await downloadLatestKlingGeneration(page, downloadsPath, result.workId || preferredWorkId);
      const outputPath = uniqueSavePath(path.join(path.dirname(current.sourcePath), 'kling-results'), `${safeFileName(path.basename(current.sourceName, path.extname(current.sourceName)))}-kling.mp4`);
      fs.mkdirSync(path.dirname(outputPath), { recursive: true });
      fs.copyFileSync(downloadedPath, outputPath);
      let reelFinisherBundle = null;
      try {
        reelFinisherBundle = stageAutomationReelFinisherBundle(current, outputPath);
      } catch (error) {
        reelFinisherBundle = { error: error?.message || String(error) };
      }
      return { state: 'kling_completed', checkedAt: Date.now(), completedAt: Date.now(), outputPath, downloadedPath, workId: result.workId || preferredWorkId, reelFinisherBundle, klingGenerationCardSnapshot: snapshot };
    } catch (error) {
      const message = String(error?.message || error || '');
      if (/session with given id not found|target closed|page closed|browser has been closed|execution context was destroyed/i.test(message)) {
        await discardKlingDownloaderTab('stale_cdp_session').catch(() => {});
      }
      throw error;
    } finally {
      await cleanupKlingBlankTabs(stagehand, { keepPage: page, reason: 'after_single_downloader_check' }).catch(() => {});
    }
  });
});

ipcMain.handle('hole-ai-automation-add-outfit-references', async () => {
  const result = await dialog.showOpenDialog({
    title: 'Add automation outfit references',
    properties: ['openFile', 'multiSelections'],
    filters: [{ name: 'Images', extensions: ['png', 'jpg', 'jpeg', 'webp', 'avif'] }]
  });
  if (result.canceled) return [];
  const root = path.join(ensureAutomationFolders(), 'outfit-references');
  return (result.filePaths || []).map(sourcePath => {
    const targetPath = uniqueSavePath(root, safeFileName(path.basename(sourcePath)));
    fs.copyFileSync(sourcePath, targetPath);
    return {
      id: `outfit-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      name: path.basename(sourcePath),
      sourcePath: targetPath,
      createdAt: Date.now()
    };
  });
});

ipcMain.handle('hole-ai-automation-add-avatar-references', async () => {
  const result = await dialog.showOpenDialog({
    title: 'Add premade automation avatars',
    properties: ['openFile', 'multiSelections'],
    filters: [{ name: 'Images', extensions: ['png', 'jpg', 'jpeg', 'webp', 'avif'] }]
  });
  if (result.canceled) return [];
  const root = path.join(ensureAutomationFolders(), 'avatar-references');
  return (result.filePaths || []).map(sourcePath => {
    const targetPath = uniqueSavePath(root, safeFileName(path.basename(sourcePath)));
    fs.copyFileSync(sourcePath, targetPath);
    return {
      id: `avatar-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      name: path.basename(sourcePath),
      displayName: path.basename(sourcePath, path.extname(sourcePath)),
      sourcePath: targetPath,
      previewPath: targetPath,
      klingElementId: '',
      klingElementName: '',
      lastUsedAt: null,
      createdAt: Date.now()
    };
  });
});

ipcMain.handle('hole-ai-automation-add-kling-element-references', async (_event, payload = {}) => {
  const result = await dialog.showOpenDialog({
    title: payload.kind === 'teeth' ? 'Choose Kling teeth/smile reference' : 'Add Kling facial-element references',
    properties: ['openFile'],
    filters: [{ name: 'Images', extensions: ['png', 'jpg', 'jpeg', 'webp', 'avif'] }]
  });
  if (result.canceled) return [];
  const root = path.join(ensureAutomationFolders(), 'kling-element-references');
  return (result.filePaths || []).map(sourcePath => {
    const targetPath = uniqueSavePath(root, safeFileName(path.basename(sourcePath)));
    fs.copyFileSync(sourcePath, targetPath);
    return { id: `kling-ref-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`, name: path.basename(sourcePath), sourcePath: targetPath, kind: payload.kind || 'angle', createdAt: Date.now() };
  });
});

ipcMain.handle('hole-ai-automation-select-test-asset', async (_event, payload = {}) => {
  const isVideo = payload.kind === 'video';
  const result = await dialog.showOpenDialog({
    title: isVideo ? 'Choose placeholder reel for Kling test mode' : 'Choose placeholder face-swap for Kling test mode',
    properties: ['openFile'],
    filters: [isVideo
      ? { name: 'Videos', extensions: ['mp4', 'mov', 'm4v', 'webm'] }
      : { name: 'Images', extensions: ['png', 'jpg', 'jpeg', 'webp', 'avif'] }]
  });
  if (result.canceled || !result.filePaths?.[0]) return null;
  const sourcePath = result.filePaths[0];
  const root = path.join(ensureAutomationFolders(), 'test-assets');
  fs.mkdirSync(root, { recursive: true });
  const targetPath = uniqueSavePath(root, safeFileName(path.basename(sourcePath)));
  fs.copyFileSync(sourcePath, targetPath);
  return {
    id: `test-${payload.kind || 'asset'}-${Date.now()}`,
    name: path.basename(sourcePath),
    sourcePath: targetPath,
    kind: payload.kind || 'image',
    createdAt: Date.now()
  };
});

ipcMain.handle('hole-ai-automation-load', async () => {
  const root = ensureAutomationFolders();
  const jobs = recoverStaleKlingSubmissionJobs();
  const settings = readJsonFile(automationSettingsPath(), {});
  return {
    settings,
    supervisor: getSupervisorStatus(),
    pipeline: countAutomationPipeline(settings),
    sessions: listJsonFiles(path.join(root, 'sessions')).sort((a, b) => Number(b.createdAt || 0) - Number(a.createdAt || 0)),
    jobs: jobs.sort((a, b) => Number(b.createdAt || 0) - Number(a.createdAt || 0))
  };
});

ipcMain.handle('hole-ai-automation-count-pipeline', async (_event, payload = {}) => countAutomationPipeline(payload.settings || payload || {}));

ipcMain.handle('hole-ai-automation-save-settings', async (_event, settings = {}) => {
  const next = supervisorDefaults(settings);
  writeJsonFile(automationSettingsPath(), next);
  app.setLoginItemSettings({ openAtLogin: !!next.launchAtLogin, args: next.minimizeToTray !== false ? ['--hidden'] : [] });
  return next;
});

ipcMain.handle('hole-ai-supervisor-status', async () => getSupervisorStatus());

ipcMain.handle('hole-ai-background-enter', async () => {
  const settings = supervisorDefaults(readJsonFile(automationSettingsPath(), {}));
  const next = {
    ...settings,
    supervisorEnabled: true,
    backgroundOpsEnabled: true,
    backgroundHudEnabled: settings.backgroundHudEnabled !== false,
    minimizeToTray: true
  };
  writeJsonFile(automationSettingsPath(), next);
  app.setLoginItemSettings({ openAtLogin: !!next.launchAtLogin, args: ['--hidden'] });
  await createSupervisorTray();
  if (mainWindowRef && !mainWindowRef.isDestroyed()) mainWindowRef.hide();
  showBackgroundHud({ title: 'Background Ops is on', detail: 'Supervisor and watchers will keep running from the tray.' });
  setTimeout(() => void runSupervisorTick(), 250);
  return { settings: next, supervisor: getSupervisorStatus() };
});

ipcMain.handle('hole-ai-background-show-hud', async () => {
  showBackgroundHud();
  return getSupervisorStatus();
});

ipcMain.handle('hole-ai-background-schedule-reels', async (_event, payload = {}) => {
  const settings = supervisorDefaults(readJsonFile(automationSettingsPath(), {}));
  const scheduleTime = sanitizeClockTime(payload.time || settings.backgroundScheduleTime || settings.dailyTime || '08:00');
  const runAt = payload.runAt ? Number(payload.runAt) : nextScheduledRunAt(settings, scheduleTime);
  const nextSettings = { ...settings, backgroundScheduleTime: scheduleTime };
  writeJsonFile(automationSettingsPath(), nextSettings);
  const prompt = scheduleBackgroundReels('scheduled', { runAt, scheduleTime });
  if (!prompt) return { scheduled: false, reason: 'no_reels', supervisor: getSupervisorStatus() };
  showNativeSupervisorNotification('HoleA.I scheduled', `${prompt.counts?.total || 0} reel(s) will run at ${new Date(runAt).toLocaleTimeString()}.`);
  return { scheduled: true, prompt, settings: nextSettings, supervisor: getSupervisorStatus() };
});

ipcMain.on('hole-ai-background-hud-action', (_event, action, payload = {}) => {
  handleBackgroundHudAction(String(action || ''), payload || {});
});

ipcMain.handle('hole-ai-supervisor-clear-provider-cooldown', async () => {
  const state = readJsonFile(supervisorStatePath(), {});
  writeJsonFile(supervisorStatePath(), {
    ...state,
    providerPausedUntil: 0,
    providerPauseReason: '',
    providerPauseNotifiedAt: 0,
    lastTickAt: Date.now()
  });
  const root = ensureAutomationFolders();
  listJsonFiles(path.join(root, 'jobs')).forEach(job => {
    if (job.state !== 'retry_scheduled') return;
    writeJsonFile(automationJobPath(job.id), { ...job, nextRetryAt: Date.now(), updatedAt: Date.now() });
  });
  setTimeout(() => void runSupervisorTick(), 250);
  return getSupervisorStatus();
});

ipcMain.handle('hole-ai-supervisor-heartbeat', async (_event, payload = {}) => {
  const state = readJsonFile(supervisorStatePath(), {});
  writeJsonFile(supervisorStatePath(), {
    ...state,
    rendererAutomationHeartbeatAt: Date.now(),
    rendererAutomationRunning: !!payload.automationRunning,
    rendererKlingQueueRunning: !!payload.klingQueueRunning
  });
  return { ok: true };
});

ipcMain.handle('hole-ai-supervisor-command-ack', async (_event, payload = {}) => ({
  acknowledged: acknowledgeSupervisorCommand(payload)
}));

ipcMain.handle('hole-ai-supervisor-run-now', async () => {
  const sent = sendSupervisorCommand('run_session', { scheduled: false, source: 'supervisor_manual' });
  return { sent, ...getSupervisorStatus() };
});

ipcMain.handle('hole-ai-supervisor-telegram-save', async (_event, payload = {}) => {
  const token = String(payload.token || '').trim();
  if (!token) throw new Error('Enter a Telegram bot token.');
  writeEncryptedSecret(telegramSecretPath(), token);
  const settings = supervisorDefaults(readJsonFile(automationSettingsPath(), {}));
  const next = { ...settings, telegramEnabled: true, telegramChatId: String(payload.chatId || settings.telegramChatId || '').trim() };
  writeJsonFile(automationSettingsPath(), next);
  const me = await telegramApi('getMe');
  return { configured: true, botUsername: me.username || '', chatId: next.telegramChatId || '' };
});

ipcMain.handle('hole-ai-supervisor-telegram-test', async () => {
  const settings = supervisorDefaults(readJsonFile(automationSettingsPath(), {}));
  if (!settings.telegramChatId) {
    await pollTelegramDecisions();
    const refreshed = supervisorDefaults(readJsonFile(automationSettingsPath(), {}));
    if (!refreshed.telegramChatId) throw new Error('Send /start to the Telegram bot, then test again.');
  }
  await sendTelegramSupervisorMessage('HoleA.I VA Supervisor test successful.');
  return { sent: true, chatId: supervisorDefaults(readJsonFile(automationSettingsPath(), {})).telegramChatId };
});

function createAutomationSession(settings = {}) {
  const incomingFolder = String(settings.incomingFolder || '').trim();
  const testMode = !!settings.klingTestMode;
  const testReelPath = String(settings.klingTestReel?.sourcePath || '').trim();
  if (testMode && (!testReelPath || !fs.existsSync(testReelPath))) throw new Error('Choose a placeholder reel for Kling test mode.');
  const allKpiCounts = ['kpiFaceSwapCount', 'kpiOutfitOnlyCount', 'kpiStraightKlingCount'].map(key => Math.max(0, Number(settings[key]) || 0));
  const legacySingleInboxMode = !allKpiCounts.some(Boolean);
  const laneSpecs = testMode ? [] : [
    { mode: 'face_swap', folder: incomingFolder, quota: legacySingleInboxMode ? Number.POSITIVE_INFINITY : allKpiCounts[0] },
    { mode: 'outfit_only', folder: String(settings.outfitOnlyFolder || '').trim(), quota: allKpiCounts[1] },
    { mode: 'straight_kling', folder: String(settings.straightKlingFolder || '').trim(), quota: allKpiCounts[2] }
  ].filter(lane => lane.quota > 0);
  if (!testMode && !laneSpecs.length) throw new Error('Set at least one KPI count or choose an incoming folder.');
  for (const lane of laneSpecs) {
    if (!lane.folder || !fs.existsSync(lane.folder)) throw new Error(`Choose an existing ${lane.mode.replace(/_/g, ' ')} inbox folder first.`);
  }
  const avatarReferences = (settings.automationAvatarReferences || []).filter(reference => reference?.sourcePath && fs.existsSync(reference.sourcePath));
  if (!testMode && laneSpecs.some(lane => ['outfit_only', 'straight_kling'].includes(lane.mode)) && !avatarReferences.length) {
    throw new Error('Upload premade avatars before running Outfit Only or Straight to AIO jobs.');
  }
  const root = ensureAutomationFolders();
  const createdAt = Date.now();
  const sessionId = `session-${new Date(createdAt).toISOString().replace(/[:.]/g, '-')}`;
  const supported = new Set(['.mp4', '.mov', '.m4v', '.webm']);
  const rawSourceItems = testMode
    ? [{ mode: 'face_swap', folder: path.dirname(testReelPath), sourcePath: testReelPath }]
    : laneSpecs.flatMap(lane => fs.readdirSync(lane.folder, { withFileTypes: true })
      .filter(entry => entry.isFile() && supported.has(path.extname(entry.name).toLowerCase()))
      .map(entry => ({ ...lane, sourcePath: path.join(lane.folder, entry.name) }))
      .sort((a, b) => path.basename(a.sourcePath).localeCompare(path.basename(b.sourcePath), undefined, { numeric: true, sensitivity: 'base' })));
  const existingJobs = listJsonFiles(path.join(root, 'jobs'));
  const existingSources = new Set(existingJobs.flatMap(job => {
    const values = [job.intakeSourcePath, job.originalSourcePath].filter(Boolean);
    return values.flatMap(value => [String(value).toLowerCase(), `${job.automationMode || 'face_swap'}:${String(value).toLowerCase()}`]);
  }));
  const sourceItems = rawSourceItems
    .filter(item => testMode || !existingSources.has(`${item.mode}:${item.sourcePath.toLowerCase()}`))
    .reduce((items, item) => {
      const quota = laneSpecs.find(lane => lane.mode === item.mode)?.quota ?? Number.POSITIVE_INFINITY;
      const currentCount = items.filter(candidate => candidate.mode === item.mode).length;
      if (Number.isFinite(quota) && currentCount >= quota) return items;
      return [...items, item];
    }, []);
  const premadeAssignmentMode = String(settings.premadeAvatarAssignment || 'balanced_random');
  let premadeAvatarCursor = 0;
  const avatarRoutedItemCount = sourceItems.filter(item => ['outfit_only', 'straight_kling'].includes(item.mode)).length;
  const shuffledAvatarReferences = [...avatarReferences];
  for (let index = shuffledAvatarReferences.length - 1; index > 0; index -= 1) {
    const swapIndex = crypto.randomInt(0, index + 1);
    [shuffledAvatarReferences[index], shuffledAvatarReferences[swapIndex]] = [shuffledAvatarReferences[swapIndex], shuffledAvatarReferences[index]];
  }
  const balancedAvatarQueue = [];
  if (premadeAssignmentMode === 'balanced_random' && shuffledAvatarReferences.length && avatarRoutedItemCount > 0) {
    const baseCount = Math.floor(avatarRoutedItemCount / shuffledAvatarReferences.length);
    const extraCount = avatarRoutedItemCount % shuffledAvatarReferences.length;
    shuffledAvatarReferences.forEach((reference, index) => {
      const count = baseCount + (index < extraCount ? 1 : 0);
      for (let repeat = 0; repeat < count; repeat += 1) balancedAvatarQueue.push(reference);
    });
    for (let index = balancedAvatarQueue.length - 1; index > 0; index -= 1) {
      const swapIndex = crypto.randomInt(0, index + 1);
      [balancedAvatarQueue[index], balancedAvatarQueue[swapIndex]] = [balancedAvatarQueue[swapIndex], balancedAvatarQueue[index]];
    }
  }
  const choosePremadeAvatarReference = (item) => {
    if (!['outfit_only', 'straight_kling'].includes(item.mode) || !avatarReferences.length) return null;
    if (premadeAssignmentMode === 'first') return avatarReferences[0];
    if (premadeAssignmentMode === 'balanced_random') {
      const reference = balancedAvatarQueue[premadeAvatarCursor] || avatarReferences[premadeAvatarCursor % avatarReferences.length];
      premadeAvatarCursor += 1;
      return reference;
    }
    if (premadeAssignmentMode === 'random') {
      return avatarReferences[crypto.randomInt(0, avatarReferences.length)];
    }
    const reference = avatarReferences[premadeAvatarCursor % avatarReferences.length];
    premadeAvatarCursor += 1;
    return reference;
  };
  const jobs = [];
  sourceItems.forEach((item, index) => {
    const sourcePath = item.sourcePath;
    let archivedOriginalPath = sourcePath;
    const jobId = `${sessionId}-job-${String(index + 1).padStart(3, '0')}`;
    try {
      const workspace = path.join(root, 'workspace', jobId);
      fs.mkdirSync(workspace, { recursive: true });
      const copiedSourcePath = path.join(workspace, safeFileName(path.basename(sourcePath)));
      fs.copyFileSync(sourcePath, copiedSourcePath);
      const avatarReference = choosePremadeAvatarReference(item);
      let premadeAvatarPath = '';
      let premadeWinner = null;
      if (avatarReference?.sourcePath) {
        const avatarExt = path.extname(avatarReference.sourcePath) || '.png';
        premadeAvatarPath = path.join(workspace, `premade-avatar${avatarExt}`);
        fs.copyFileSync(avatarReference.sourcePath, premadeAvatarPath);
        premadeWinner = {
          id: `premade_${jobId}`,
          url: require('url').pathToFileURL(premadeAvatarPath).toString(),
          source: 'premade_avatar',
          status: 'complete',
          selected: true,
          avatarReferenceId: avatarReference.id || ''
        };
      }
      if (!testMode && settings.supervisorEnabled && settings.archiveInboxFiles) {
        archivedOriginalPath = moveFileUnique(sourcePath, ensureInboxArchiveFolders(item.folder).processing);
      }
      const job = {
        id: jobId,
        sessionId,
        state: 'queued',
        automationMode: item.mode || 'face_swap',
        inboxFolder: item.folder || incomingFolder,
        intakeSourcePath: sourcePath,
        originalSourcePath: archivedOriginalPath,
        sourcePath: copiedSourcePath,
        sourceName: path.basename(sourcePath),
        premadeAvatarPath,
        premadeAvatarReference: avatarReference,
        premadeAvatarAssignmentMode: premadeAssignmentMode,
        modelProfileId: settings.modelProfileId || '',
        createdAt: createdAt + index,
        updatedAt: createdAt,
        attempts: [],
        judgeResults: [],
        candidates: premadeWinner ? [premadeWinner] : [],
        winner: item.mode === 'straight_kling' ? premadeWinner : null,
        faceSwapWinner: null,
        recoveryStartedAt: null,
        supervisorRetryCount: 0,
        error: null
      };
      writeJsonFile(automationJobPath(jobId), job);
      jobs.push(job);
    } catch (error) {
      if (archivedOriginalPath !== sourcePath && fs.existsSync(archivedOriginalPath) && !fs.existsSync(sourcePath)) {
        restoreProcessingFileToIntake({ id: jobId, originalSourcePath: archivedOriginalPath, intakeSourcePath: sourcePath }, error?.message || 'session_create_failed');
      }
      throw error;
    }
  });
  const session = {
    id: sessionId,
    state: jobs.length ? 'queued' : 'completed',
    createdAt,
    updatedAt: createdAt,
    settings,
    jobIds: jobs.map(job => job.id),
    summary: { total: jobs.length, selected: 0, skipped: 0, failed: 0 }
  };
  writeJsonFile(automationSessionPath(sessionId), session);
  return { session, jobs };
}

ipcMain.handle('hole-ai-automation-create-session', async (_event, settings = {}) => createAutomationSession(settings));

ipcMain.handle('hole-ai-automation-update-job', async (_event, patch = {}) => {
  const current = readJsonFile(automationJobPath(patch.id), null);
  if (!current) throw new Error('Automation job was not found.');
  let next = { ...current, ...patch, id: current.id, updatedAt: Date.now() };
  const failedBeforeKlingSubmit = next.state === 'failed'
    && !next.klingSubmissionKey
    && !next.klingSubmittedAt
    && !next.outputPath
    && !next.klingOutputPath;
  if (failedBeforeKlingSubmit) {
    next = restoreProcessingFileToIntake(next, next.error || next.klingLastError || 'job_failed_before_submit');
  }
  writeJsonFile(automationJobPath(next.id), next);
  return next;
});

ipcMain.handle('hole-ai-automation-clear-finished', async () => {
  const root = ensureAutomationFolders();
  const finishedStates = new Set(['selected', 'skipped', 'failed', 'stopped', 'quarantined', 'cancelled', 'kling_completed', 'kling_test_ready']);
  const jobs = listJsonFiles(path.join(root, 'jobs'));
  const removedJobIds = [];
  jobs.filter(job => finishedStates.has(job.state)).forEach(job => {
    const jobPath = automationJobPath(job.id);
    if (fs.existsSync(jobPath)) fs.unlinkSync(jobPath);
    removedJobIds.push(job.id);
  });
  const removedSet = new Set(removedJobIds);
  const sessions = listJsonFiles(path.join(root, 'sessions'));
  sessions.forEach(session => {
    const remainingJobIds = (session.jobIds || []).filter(id => !removedSet.has(id));
    if (remainingJobIds.length === 0 && session.state === 'completed') {
      const sessionPath = automationSessionPath(session.id);
      const reportPath = path.join(root, 'reports', `${safeFileName(session.id)}.json`);
      if (fs.existsSync(sessionPath)) fs.unlinkSync(sessionPath);
      if (fs.existsSync(reportPath)) fs.unlinkSync(reportPath);
    } else if (remainingJobIds.length !== (session.jobIds || []).length) {
      writeJsonFile(automationSessionPath(session.id), { ...session, jobIds: remainingJobIds, updatedAt: Date.now() });
    }
  });
  return {
    removedJobIds,
    jobs: listJsonFiles(path.join(root, 'jobs')).sort((a, b) => Number(b.createdAt || 0) - Number(a.createdAt || 0)),
    sessions: listJsonFiles(path.join(root, 'sessions')).sort((a, b) => Number(b.createdAt || 0) - Number(a.createdAt || 0))
  };
});

ipcMain.handle('hole-ai-automation-delete-job', async (_event, jobId) => {
  const current = readJsonFile(automationJobPath(jobId), null);
  if (!current) return { deleted: false, id: jobId };
  const jobPath = automationJobPath(jobId);
  if (fs.existsSync(jobPath)) fs.unlinkSync(jobPath);
  const workspaceRoot = path.resolve(path.join(ensureAutomationFolders(), 'workspace'));
  const workspace = path.resolve(path.dirname(current.sourcePath || ''));
  if (workspace.startsWith(`${workspaceRoot}${path.sep}`) && fs.existsSync(workspace)) {
    fs.rmSync(workspace, { recursive: true, force: true });
  }
  const session = readJsonFile(automationSessionPath(current.sessionId), null);
  if (session) {
    writeJsonFile(automationSessionPath(session.id), {
      ...session,
      jobIds: (session.jobIds || []).filter(id => id !== jobId),
      updatedAt: Date.now()
    });
  }
  return { deleted: true, id: jobId };
});

ipcMain.handle('hole-ai-automation-stop-active', async () => {
  const root = ensureAutomationFolders();
  const runningStates = new Set(['queued', 'extracting_frame', 'generating_faceswap', 'judging', 'changing_outfit', 'enhancing_breast', 'submitting_kling', 'kling_processing']);
  const stoppedAt = Date.now();
  const jobs = listJsonFiles(path.join(root, 'jobs')).map(job => {
    if (!runningStates.has(job.state)) return job;
    const next = { ...job, state: 'stopped', error: 'Stopped by user.', stoppedAt, updatedAt: stoppedAt };
    writeJsonFile(automationJobPath(job.id), next);
    return next;
  });
  return { jobs: jobs.sort((a, b) => Number(b.createdAt || 0) - Number(a.createdAt || 0)) };
});

ipcMain.handle('hole-ai-automation-finish-session', async (_event, sessionId) => {
  const sessionPath = automationSessionPath(sessionId);
  const current = readJsonFile(sessionPath, null);
  if (!current) throw new Error('Automation session was not found.');
  const jobs = current.jobIds.map(id => readJsonFile(automationJobPath(id), null)).filter(Boolean);
  const summary = {
    total: jobs.length,
    selected: jobs.filter(job => ['selected', 'ready_for_kling', 'submitting_kling', 'awaiting_kling_confirmation', 'kling_submitted', 'kling_processing', 'kling_completed', 'kling_test_ready'].includes(job.state)).length,
    readyForKling: jobs.filter(job => ['ready_for_kling', 'awaiting_kling_confirmation'].includes(job.state)).length,
    klingSubmitted: jobs.filter(job => ['kling_submitted', 'kling_processing'].includes(job.state)).length,
    klingCompleted: jobs.filter(job => job.state === 'kling_completed').length,
    skipped: jobs.filter(job => job.state === 'skipped').length,
    failed: jobs.filter(job => job.state === 'failed').length,
    quarantined: jobs.filter(job => job.state === 'quarantined').length,
    awaitingDecision: jobs.filter(job => job.state === 'awaiting_kling_decision').length
  };
  const next = { ...current, state: 'completed', updatedAt: Date.now(), completedAt: Date.now(), summary };
  writeJsonFile(sessionPath, next);
  writeJsonFile(path.join(ensureAutomationFolders(), 'reports', `${safeFileName(sessionId)}.json`), { session: next, jobs });
  return { session: next, jobs };
});

async function runKlingUploadDiagnostic() {
  const submitMotionControl = process.env.HOLEAI_KLING_DIAGNOSTIC_SUBMIT === '1';
  const monitorOnly = process.env.HOLEAI_KLING_DIAGNOSTIC_MONITOR === '1';
  const existingElementName = String(process.env.HOLEAI_KLING_DIAGNOSTIC_ELEMENT_NAME || '').trim();
  const settings = readJsonFile(automationSettingsPath(), {});
  const videoPath = String(settings.klingTestReel?.sourcePath || '').trim();
  const imagePath = String(settings.klingTestFaceSwap?.sourcePath || '').trim();
  const diagnosticTeethPath = String(settings.klingTeethReference?.sourcePath || '').trim();
  if (!videoPath || !fs.existsSync(videoPath)) throw new Error('Kling diagnostic placeholder video is unavailable.');
  if (!imagePath || !fs.existsSync(imagePath)) throw new Error('Kling diagnostic placeholder image is unavailable.');
  if (!diagnosticTeethPath || !fs.existsSync(diagnosticTeethPath)) {
    throw new Error('The safe Kling diagnostic requires the actual configured Teeth / Smile Reference. No placeholder fallback is allowed.');
  }
  const outputDir = String(process.env.HOLEAI_KLING_DIAGNOSTIC_DIR || path.join(ensureAutomationFolders(), 'diagnostics', `upload-${Date.now()}`));
  fs.mkdirSync(outputDir, { recursive: true });
  const { stagehand, page, profileDir } = await createIsolatedKlingStagehandPage({
    klingUrl: settings.klingUrl || 'https://kling.ai/app/video-motion-control/new',
    jobId: `diagnostic-${Date.now()}`,
    visible: true
  });
  const capture = async (name, extra = {}) => {
    const html = await page.evaluate(() => document.documentElement.outerHTML);
    fs.writeFileSync(path.join(outputDir, `${name}.html`), html, 'utf8');
    const screenshot = await page.screenshot({ type: 'png', fullPage: true });
    fs.writeFileSync(path.join(outputDir, `${name}.png`), screenshot);
    writeJsonFile(path.join(outputDir, `${name}.json`), {
      url: page.url(),
      bodyText: await page.evaluate(() => String(document.body?.innerText || '').slice(0, 10000)),
      fileInputs: await page.evaluate(() => Array.from(document.querySelectorAll('input[type="file"]')).map(input => ({
        accept: input.getAttribute('accept'),
        className: input.className,
        files: Array.from(input.files || []).map(file => file.name)
      }))),
      ...extra
    });
  };
  try {
    await page.goto(settings.klingUrl || 'https://kling.ai/app/video-motion-control/new', { waitUntil: 'domcontentloaded', timeoutMs: 60000 });
    if (!submitMotionControl) await installKlingGenerationClickFirewall(page);
    await verifyKlingAuthenticatedSession(page);
    markKlingProfileAuthenticated(profileDir);
    await capture('01-before-upload');
    if (monitorOnly) {
      const snapshot = await getKlingMotionGenerationSnapshot(page);
      await capture('monitor-generation-feed', { snapshot });
      writeJsonFile(path.join(outputDir, 'report.json'), { snapshot, capturedAt: Date.now() });
      return outputDir;
    }
    const selectorsBefore = await page.evaluate(() => ({
      url: location.href,
      videoInputs: Array.from(document.querySelectorAll('input[type="file"]')).map(input => ({ accept: input.getAttribute('accept'), className: input.className })),
      placeholders: Array.from(document.querySelectorAll('.upload__placeholder .main')).map(element => String(element.textContent || '').trim())
    }));
    await uploadKlingMotionInputs(stagehand, page, imagePath, videoPath);
    await capture('02-after-motion-upload');
    const selectorsAfter = await page.evaluate(() => ({
      url: location.href,
      resultCount: document.querySelectorAll('.upload__placeholder__result').length,
      videoCount: document.querySelectorAll('video').length,
      images: Array.from(document.querySelectorAll('.upload img')).map(image => image.getAttribute('src')).filter(Boolean),
      bodyText: String(document.body?.innerText || '').slice(0, 3000)
    }));
    if (existingElementName) {
      const savedAvatarSteps = [];
      const facialElementBinding = await selectSavedKlingFacialElement(page, {
        id: `diagnostic-saved-${Date.now()}`,
        displayName: existingElementName,
        klingElementName: existingElementName
      }, async step => savedAvatarSteps.push({ at: Date.now(), step }));
      const motionGenerationSettings = await configureKlingMotionGenerationSettings(page);
      const motionGenerateReadiness = await waitForKlingMotionGenerateReadiness(page);
      await capture('09-existing-facial-element-bound', {
        facialElementBinding,
        savedAvatarSteps,
        motionGenerationSettings,
        motionGenerateReadiness
      });
      if (!motionGenerateReadiness.structurallyReady || !motionGenerateReadiness.boundElement) {
        throw new Error(`Expected one structurally valid Motion Control Generate button and a bound element (${JSON.stringify(motionGenerateReadiness)}).`);
      }
      const submission = submitMotionControl
        ? await clickKlingMotionControlGenerateOnce(page)
        : null;
      if (submission) await capture('10-motion-control-submitted', { submission });
      writeJsonFile(path.join(outputDir, 'report.json'), {
        videoPath,
        imagePath,
        selectorsBefore,
        selectorsAfter,
        reusedElementName: existingElementName,
        facialElementBinding,
        savedAvatarSteps,
        motionGenerationSettings,
        motionGenerateReadiness,
        submission,
        stoppedBeforeMotionControlGenerate: !submitMotionControl,
        capturedAt: Date.now()
      });
      return outputDir;
    }
    await openKlingCreateElementDialog(page);
    await capture('03-create-element-dialog');
    await uploadKlingPrimaryReferenceImage(stagehand, page, imagePath);
    await wait(2500);
    await capture('04-primary-reference-uploaded');
    await clickKlingAiMultiShot(page);
    const multiShotRows = await waitForKlingMultiShotRows(page, 90000);
    await capture('05-ai-multishot-rows', { multiShotRows });
    const bestRow = await chooseBestKlingMultiShotRow(page);
    await selectKlingMultiShotRowAndConfirm(page, bestRow.rowNumber);
    await wait(1800);
    await capture('06-multishot-confirmed', { bestRow });
    await deleteKlingRearReference(page);
    const teethUploadReceipt = await uploadKlingAdditionalAngle(page, diagnosticTeethPath);
    await capture('07-teeth-reference-uploaded', { bestRow, diagnosticTeethPath, teethUploadReceipt });
    const diagnosticElementName = createUniqueKlingElementName('diag');
    await configureKlingElementFields(page, diagnosticElementName, teethUploadReceipt);
    await capture('08-auto-description-ready', { bestRow, diagnosticTeethPath });
    await clickKlingCreateFacialElement(page);
    await wait(2500);
    const facialElementBinding = await ensureKlingFacialElementBound(page, diagnosticElementName);
    const facialElementCreated = true;
    const motionGenerationSettings = await configureKlingMotionGenerationSettings(page);
    const motionGenerateReadiness = await waitForKlingMotionGenerateReadiness(page);
    await capture('09-facial-element-created', { bestRow, facialElementCreated, facialElementBinding, motionGenerationSettings, motionGenerateReadiness });
    if (!motionGenerateReadiness.structurallyReady || !motionGenerateReadiness.boundElement) {
      throw new Error(`Expected one structurally valid Motion Control Generate button and a bound element (${JSON.stringify(motionGenerateReadiness)}).`);
    }
    const submission = submitMotionControl
      ? await clickKlingMotionControlGenerateOnce(page)
      : null;
    if (submission) await capture('10-motion-control-submitted', { submission });
    writeJsonFile(path.join(outputDir, 'report.json'), {
      videoPath,
      imagePath,
      selectorsBefore,
      selectorsAfter,
      multiShotRows,
      bestRow,
      facialElementCreated,
      facialElementBinding,
      elementName: diagnosticElementName,
      motionGenerationSettings,
      motionGenerateReadiness,
      submission,
      stoppedBeforeMotionControlGenerate: !submitMotionControl,
      capturedAt: Date.now()
    });
    return outputDir;
  } finally {
    await stagehand.close({ force: true }).catch(() => {});
  }
}

async function runKlingWorkerBackendStress() {
  const root = ensureAutomationFolders();
  const workspaceRoot = path.join(root, 'workspace', 'kling-worker-stress');
  fs.rmSync(workspaceRoot, { recursive: true, force: true });
  fs.mkdirSync(workspaceRoot, { recursive: true });
  const teethReference = path.join(workspaceRoot, 'teeth-reference.png');
  fs.writeFileSync(teethReference, 'placeholder teeth reference', 'utf8');
  const jobsDir = path.join(root, 'jobs');
  fs.mkdirSync(jobsDir, { recursive: true });
  for (const file of fs.readdirSync(jobsDir)) {
    if (file.startsWith('kling-stress-job-')) fs.rmSync(path.join(jobsDir, file), { force: true });
  }
  const jobCount = Math.max(3, Math.min(20, Number(process.env.HOLEAI_KLING_STRESS_JOBS) || 8));
  const concurrency = Math.max(1, Math.min(KLING_MAX_WORKER_LANES, Number(process.env.HOLEAI_KLING_STRESS_CONCURRENCY) || 2));
  const jobs = Array.from({ length: jobCount }, (_unused, index) => {
    const id = `kling-stress-job-${String(index + 1).padStart(2, '0')}`;
    const jobWorkspace = path.join(workspaceRoot, id);
    fs.mkdirSync(jobWorkspace, { recursive: true });
    const sourcePath = path.join(jobWorkspace, `${id}.mp4`);
    fs.writeFileSync(sourcePath, `placeholder video ${id}`, 'utf8');
    const job = {
      id,
      sessionId: 'kling-worker-stress',
      state: 'ready_for_kling',
      sourcePath,
      sourceName: path.basename(sourcePath),
      winner: { id: `winner-${id}`, url: `stress://winner/${id}`, selected: true },
      createdAt: Date.now() + index,
      updatedAt: Date.now()
    };
    writeJsonFile(automationJobPath(id), job);
    return job;
  });
  const startedAt = Date.now();
  const withStressTimeout = (promise, jobId) => Promise.race([
    promise,
    new Promise((_resolve, reject) => setTimeout(() => reject(new Error(`Stress worker timed out for ${jobId}`)), 30000))
  ]);
  const results = await Promise.allSettled(jobs.map(job => withStressTimeout(submitKlingStagehandJob({
      jobId: job.id,
      teethReference,
      backendStressTest: true,
      testMode: true,
      stressDelayMs: 900,
      klingConcurrency: concurrency,
      klingUrl: 'stress://kling-worker'
    }), job.id).then(result => {
    writeJsonFile(automationJobPath(job.id), {
      ...readJsonFile(automationJobPath(job.id), job),
      ...result,
      updatedAt: Date.now()
    });
    return result;
  })));
  const fulfilled = results.filter(result => result.status === 'fulfilled').map(result => result.value);
  const rejected = results.filter(result => result.status === 'rejected').map(result => result.reason?.message || String(result.reason));
  const maxActiveWorkersSeen = Math.max(0, ...fulfilled.map(result => Number(result.klingElementResult?.activeWorkersSeen || 0)));
  const finalJobs = jobs.map(job => readJsonFile(automationJobPath(job.id), null)).filter(Boolean);
  const staleSubmitting = finalJobs.filter(job => job.state === 'submitting_kling' || job.klingWorkerActive);
  const report = {
    ok: rejected.length === 0 && maxActiveWorkersSeen <= concurrency && staleSubmitting.length === 0 && klingBackendWorkerActiveCount === 0,
    jobCount,
    concurrency,
    durationMs: Date.now() - startedAt,
    fulfilled: fulfilled.length,
    rejected,
    maxActiveWorkersSeen,
    backendActiveAfterRun: klingBackendWorkerActiveCount,
    staleSubmitting: staleSubmitting.map(job => job.id),
    jobStates: finalJobs.map(job => ({ id: job.id, state: job.state, step: job.klingStep, poolActive: job.klingWorkerPoolActive }))
  };
  const reportPath = path.join(root, 'logs', 'kling-worker-stress-report.json');
  writeJsonFile(reportPath, report);
  return { ...report, reportPath };
}

function runAutomationKpiStressTest() {
  const root = ensureAutomationFolders();
  const stressRoot = path.join(root, 'stress', `automation-kpi-${Date.now()}`);
  fs.rmSync(stressRoot, { recursive: true, force: true });
  const faceDir = path.join(stressRoot, '01-face-swap-inbox');
  const outfitDir = path.join(stressRoot, '02-outfit-only-inbox');
  const straightDir = path.join(stressRoot, '03-straight-kling-inbox');
  const rotationDir = path.join(stressRoot, '04-avatar-rotation-inbox');
  const avatarDir = path.join(stressRoot, 'avatars');
  [faceDir, outfitDir, straightDir, rotationDir, avatarDir].forEach(folder => fs.mkdirSync(folder, { recursive: true }));
  const makeFiles = (folder, prefix, count, ext = '.mp4') => Array.from({ length: count }, (_unused, index) => {
    const filePath = path.join(folder, `${prefix}-${String(index + 1).padStart(2, '0')}${ext}`);
    fs.writeFileSync(filePath, `${prefix} stress ${index + 1}`, 'utf8');
    return filePath;
  });
  makeFiles(faceDir, 'face', 5);
  makeFiles(outfitDir, 'outfit', 4);
  makeFiles(straightDir, 'straight', 4);
  makeFiles(rotationDir, 'rotation', 16);
  const avatars = makeFiles(avatarDir, 'avatar', 6, '.png').map((sourcePath, index) => ({
    id: `stress-avatar-${index + 1}`,
    name: path.basename(sourcePath),
    sourcePath
  }));
  const settings = supervisorDefaults({
    supervisorEnabled: true,
    archiveInboxFiles: true,
    incomingFolder: faceDir,
    outfitOnlyFolder: outfitDir,
    straightKlingFolder: straightDir,
    kpiFaceSwapCount: 2,
    kpiOutfitOnlyCount: 3,
    kpiStraightKlingCount: 1,
    automationAvatarReferences: avatars,
    modelProfileId: 'stress-profile',
    outfitReferences: avatars,
    klingStagehandEnabled: false
  });
  const failures = [];
  const expect = (condition, message) => { if (!condition) failures.push(message); };
  const countModes = jobs => jobs.reduce((totals, job) => {
    totals[job.automationMode] = (totals[job.automationMode] || 0) + 1;
    return totals;
  }, {});
  const initialPipeline = countAutomationPipeline(settings);
  expect(initialPipeline.source.total === 13, `expected initial pipeline source count 13, got ${initialPipeline.source.total}`);
  expect(initialPipeline.source.faceSwap === 5, `expected initial face-swap folder count 5, got ${initialPipeline.source.faceSwap}`);
  expect(initialPipeline.source.outfitOnly === 4, `expected initial outfit-only folder count 4, got ${initialPipeline.source.outfitOnly}`);
  expect(initialPipeline.source.straightKling === 4, `expected initial straight-Kling folder count 4, got ${initialPipeline.source.straightKling}`);
  const first = createAutomationSession(settings);
  const firstCounts = countModes(first.jobs);
  expect(first.jobs.length === 6, `expected 6 jobs, got ${first.jobs.length}`);
  expect(firstCounts.face_swap === 2, `expected 2 face_swap jobs, got ${firstCounts.face_swap || 0}`);
  expect(firstCounts.outfit_only === 3, `expected 3 outfit_only jobs, got ${firstCounts.outfit_only || 0}`);
  expect(firstCounts.straight_kling === 1, `expected 1 straight_kling job, got ${firstCounts.straight_kling || 0}`);
  expect(first.jobs.every(job => fs.existsSync(job.sourcePath)), 'every job should have a copied workspace source reel');
  expect(first.jobs.filter(job => job.automationMode !== 'face_swap').every(job => job.premadeAvatarPath && fs.existsSync(job.premadeAvatarPath)), 'non-face-swap jobs should have copied premade avatars');
  expect(first.jobs.filter(job => job.automationMode === 'straight_kling').every(job => job.winner?.url && job.winner.selected), 'straight-to-Kling jobs should start with selected premade winners');
  expect(fs.readdirSync(path.join(faceDir, '_HoleAI', 'Processing')).filter(name => name.endsWith('.mp4')).length === 2, 'face-swap processing archive should contain 2 reels');
  expect(fs.readdirSync(path.join(outfitDir, '_HoleAI', 'Processing')).filter(name => name.endsWith('.mp4')).length === 3, 'outfit-only processing archive should contain 3 reels');
  expect(fs.readdirSync(path.join(straightDir, '_HoleAI', 'Processing')).filter(name => name.endsWith('.mp4')).length === 1, 'straight-Kling processing archive should contain 1 reel');
  const afterFirstPipeline = countAutomationPipeline(settings);
  expect(afterFirstPipeline.source.total === 7, `expected source count 7 after first archived run, got ${afterFirstPipeline.source.total}`);
  const second = createAutomationSession(settings);
  const secondCounts = countModes(second.jobs);
  expect(second.jobs.length === 4, `expected second run to pick remaining 4 non-duplicate jobs, got ${second.jobs.length}`);
  expect(secondCounts.face_swap === 2, `expected second run to pick 2 remaining face_swap jobs, got ${secondCounts.face_swap || 0}`);
  expect(secondCounts.outfit_only === 1, `expected second run to pick 1 remaining outfit_only job, got ${secondCounts.outfit_only || 0}`);
  expect(secondCounts.straight_kling === 1, `expected second run to pick 1 remaining straight_kling job, got ${secondCounts.straight_kling || 0}`);
  const straightOnly = createAutomationSession({
    ...settings,
    incomingFolder: '',
    outfitOnlyFolder: '',
    kpiFaceSwapCount: 0,
    kpiOutfitOnlyCount: 0,
    kpiStraightKlingCount: 2,
    modelProfileId: ''
  });
  expect(straightOnly.jobs.every(job => job.automationMode === 'straight_kling'), 'straight-only KPI session should create only straight_kling jobs');
  const rotation = createAutomationSession({
    ...settings,
    incomingFolder: '',
    outfitOnlyFolder: '',
    straightKlingFolder: rotationDir,
    kpiFaceSwapCount: 0,
    kpiOutfitOnlyCount: 0,
    kpiStraightKlingCount: 16,
    modelProfileId: '',
    premadeAvatarAssignment: 'round_robin'
  });
  const rotationAvatarIds = rotation.jobs.map(job => job.premadeAvatarReference?.id || '');
  const expectedRotationAvatarIds = Array.from({ length: 16 }, (_unused, index) => `stress-avatar-${(index % 6) + 1}`);
  expect(JSON.stringify(rotationAvatarIds) === JSON.stringify(expectedRotationAvatarIds), `expected 6-avatar round-robin ${expectedRotationAvatarIds.join(',')}, got ${rotationAvatarIds.join(',')}`);
  const report = {
    ok: failures.length === 0,
    stressRoot,
    failures,
    first: { total: first.jobs.length, counts: firstCounts },
    second: { total: second.jobs.length, counts: secondCounts },
    straightOnly: { total: straightOnly.jobs.length },
    rotation: { total: rotation.jobs.length, avatarIds: rotationAvatarIds }
  };
  const reportPath = path.join(root, 'logs', 'automation-kpi-stress-report.json');
  writeJsonFile(reportPath, report);
  return { ...report, reportPath };
}

async function runAioStudioPickerStressTest() {
  const root = ensureAutomationFolders();
  const stressRoot = path.join(root, 'stress', `aio-studio-picker-${Date.now()}`);
  fs.rmSync(stressRoot, { recursive: true, force: true });
  fs.mkdirSync(stressRoot, { recursive: true });
  const imagePath = path.resolve(process.env.HOLEAI_AIO_STRESS_IMAGE || path.join(os.homedir(), 'Downloads', 'z7997893027897_597687a7b6ffd4b77e250658cb129c24.jpg'));
  const videoPath = path.resolve(process.env.HOLEAI_AIO_STRESS_VIDEO || path.join(os.homedir(), 'Downloads', 'nyomi.b3be_1778383325_3893682936277362370_44794115008.mp4'));
  if (!fs.existsSync(imagePath)) throw new Error(`AIO picker stress image is missing: ${imagePath}`);
  if (!fs.existsSync(videoPath)) throw new Error(`AIO picker stress video is missing: ${videoPath}`);

  const loginProfileSource = String(process.env.HOLEAI_AIO_STRESS_LOGIN_PROFILE || '').trim();
  if (loginProfileSource && fs.existsSync(loginProfileSource) && !aioStudioProfileIsMarked(aioStudioProfileDir())) {
    copyKlingProfileTemplate(loginProfileSource, aioStudioProfileDir());
  }

  const lockProbeId = `aio-lock-probe-${Date.now()}`;
  writeJsonFile(automationJobPath(lockProbeId), {
    id: lockProbeId,
    sessionId: 'aio-studio-picker-stress',
    state: 'submitting_kling',
    sourcePath: videoPath,
    sourceName: path.basename(videoPath),
    winner: { id: 'lock-probe-winner', url: pathToFileURL(imagePath).href, selected: true },
    klingWorkerActive: true,
    aioFmWorkerActive: true,
    klingStep: 'lock_probe_active',
    createdAt: Date.now(),
    updatedAt: Date.now()
  });
  aioFmSubmissionLocks.add(lockProbeId);
  recoverStaleKlingSubmissionJobs();
  const lockProbeAfter = readJsonFile(automationJobPath(lockProbeId), {});
  aioFmSubmissionLocks.delete(lockProbeId);
  fs.rmSync(automationJobPath(lockProbeId), { force: true });
  const staleRecoveryProtected = lockProbeAfter.state === 'submitting_kling' && lockProbeAfter.klingStep === 'lock_probe_active';

  const iterations = Math.max(1, Math.min(8, Number(process.env.HOLEAI_AIO_STRESS_ITERATIONS) || 3));
  const visible = process.env.HOLEAI_AIO_STRESS_VISIBLE !== '0';
  const startedAt = Date.now();
  const uploadRuns = [];
  const { page, profileDir } = await getAioStudioStagehandPage({ studioUrl: AIO_FM_STUDIO_CREATE_URL, visible, freshPage: true, workerProfile: false });
  try {
    for (let index = 0; index < iterations; index += 1) {
      const runStartedAt = Date.now();
      await page.goto(AIO_FM_STUDIO_CREATE_URL, { waitUntil: 'domcontentloaded', timeoutMs: 60000 });
      await verifyAioStudioAuthenticated(page);
      if (profileDir) markAioStudioProfileAuthenticated(profileDir);
      await uploadAioStudioMediaThroughPicker(page, imagePath, 'image');
      await uploadAioStudioMediaThroughPicker(page, videoPath, 'video');
      const readyState = await waitForAioStudioGenerateReady(page, 90000);
      uploadRuns.push({
        index: index + 1,
        ok: true,
        durationMs: Date.now() - runStartedAt,
        generateLabel: readyState.generateLabel,
        loading: readyState.loading
      });
    }
  } finally {
    await page.close?.().catch(() => {});
  }

  let submission = null;
  if (process.env.HOLEAI_AIO_STRESS_SUBMIT === '1') {
    const jobId = `aio-studio-submit-stress-${Date.now()}`;
    const workspace = path.join(stressRoot, jobId);
    fs.mkdirSync(workspace, { recursive: true });
    const localImagePath = path.join(workspace, path.basename(imagePath));
    const localVideoPath = path.join(workspace, path.basename(videoPath));
    fs.copyFileSync(imagePath, localImagePath);
    fs.copyFileSync(videoPath, localVideoPath);
    writeJsonFile(automationJobPath(jobId), {
      id: jobId,
      sessionId: 'aio-studio-picker-stress',
      state: 'ready_for_kling',
      automationMode: 'straight_kling',
      sourcePath: localVideoPath,
      sourceName: path.basename(localVideoPath),
      winner: { id: `winner-${jobId}`, url: pathToFileURL(localImagePath).href, selected: true },
      candidates: [{ id: `winner-${jobId}`, url: pathToFileURL(localImagePath).href, selected: true, status: 'complete' }],
      createdAt: Date.now(),
      updatedAt: Date.now(),
      videoProvider: 'aio'
    });
    const submitStartedAt = Date.now();
    const result = await submitAioFmAutomationJob({
      jobId,
      aioFmStudioBridge: true,
      settings: {
        aioFmPrompt: process.env.HOLEAI_AIO_STRESS_PROMPT || '',
        aioFmNegativePrompt: process.env.HOLEAI_AIO_STRESS_NEGATIVE_PROMPT || ''
      }
    });
    writeJsonFile(automationJobPath(jobId), {
      ...readJsonFile(automationJobPath(jobId), {}),
      ...result,
      updatedAt: Date.now()
    });
    submission = {
      jobId,
      ok: Boolean(result?.submissionKey),
      durationMs: Date.now() - submitStartedAt,
      state: result?.state || '',
      submissionKey: result?.submissionKey || '',
      browserUrl: result?.browserUrl || '',
      model: result?.aioFmGeneration?.model || '',
      via: result?.aioFmGeneration?.via || ''
    };
  }

  const report = {
    ok: staleRecoveryProtected && uploadRuns.length === iterations && uploadRuns.every(run => run.ok) && (!submission || submission.ok),
    iterations,
    durationMs: Date.now() - startedAt,
    staleRecoveryProtected,
    uploadRuns,
    submission,
    stressRoot,
    userData: app.getPath('userData')
  };
  const reportPath = path.join(root, 'logs', 'aio-studio-picker-stress-report.json');
  writeJsonFile(reportPath, { ...report, reportPath });
  return { ...report, reportPath };
}

function readCliOption(name) {
  const index = process.argv.indexOf(name);
  if (index >= 0 && process.argv[index + 1]) return process.argv[index + 1];
  const prefix = `${name}=`;
  const match = process.argv.find(arg => String(arg || '').startsWith(prefix));
  return match ? match.slice(prefix.length) : '';
}

async function runReelFinisherSmokeTest() {
  const sourcePath = readCliOption('--source') || process.env.HOLEAI_REEL_FINISHER_SOURCE || '';
  const captionSourcePath = readCliOption('--caption-source') || process.env.HOLEAI_REEL_FINISHER_CAPTION_SOURCE || '';
  const outputFolder = readCliOption('--output') || process.env.HOLEAI_REEL_FINISHER_OUTPUT || path.join(os.tmpdir(), 'holeai-reel-finisher-smoke-output');
  const elevenLabsApiKey = process.env.HOLEAI_REEL_FINISHER_ELEVENLABS_KEY || readElevenLabsKey();
  const openAiApiKey = process.env.HOLEAI_REEL_FINISHER_OPENAI_KEY || readOpenAiKey();
  const captionsEnabled = !process.argv.includes('--no-captions') && process.env.HOLEAI_REEL_FINISHER_CAPTIONS_ENABLED !== '0';
  const voiceEnabled = !process.argv.includes('--no-voice') && process.env.HOLEAI_REEL_FINISHER_VOICE_ENABLED !== '0';
  const offlineSmokeTranscript = String(process.env.HOLEAI_REEL_FINISHER_SMOKE_TRANSCRIPT || '').trim();
  if (!sourcePath) throw new Error('Smoke test needs --source <video path>.');
  if (voiceEnabled && !elevenLabsApiKey) throw new Error('Voice-enabled smoke test needs HOLEAI_REEL_FINISHER_ELEVENLABS_KEY or a saved ElevenLabs key.');
  if (captionsEnabled && !offlineSmokeTranscript && !openAiApiKey) throw new Error('Caption-enabled smoke test needs HOLEAI_REEL_FINISHER_OPENAI_KEY, a saved OpenAI key, or HOLEAI_REEL_FINISHER_SMOKE_TRANSCRIPT.');
  if (elevenLabsApiKey && !process.env.HOLEAI_ELEVENLABS_API_KEY) process.env.HOLEAI_ELEVENLABS_API_KEY = elevenLabsApiKey;
  if (openAiApiKey) saveOpenAiKey(openAiApiKey);
  const startedAt = Date.now();
  const progress = [];
  const reviewFlow = captionsEnabled && process.env.HOLEAI_REEL_FINISHER_REVIEW_FLOW === '1';
  const basePayload = {
    sourcePath,
    captionSourcePath,
    outputFolder,
    voiceId: process.env.HOLEAI_REEL_FINISHER_VOICE_ID || REEL_FINISHER_DEFAULT_VOICE_ID,
    voiceModel: process.env.HOLEAI_REEL_FINISHER_VOICE_MODEL || REEL_FINISHER_DEFAULT_VOICE_MODEL,
    voiceOutputFormat: process.env.HOLEAI_REEL_FINISHER_VOICE_OUTPUT_FORMAT || REEL_FINISHER_DEFAULT_VOICE_OUTPUT_FORMAT,
    captionsEnabled,
    voiceEnabled,
    removeBackgroundNoise: process.env.HOLEAI_REEL_FINISHER_REMOVE_NOISE !== '0',
    repurposeEnabled: process.env.HOLEAI_REEL_FINISHER_REPURPOSE_ENABLED !== '0',
    repurposeCopies: Number(process.env.HOLEAI_REEL_FINISHER_REPURPOSE_COPIES || '2'),
    repurposeQuality: Number(process.env.HOLEAI_REEL_FINISHER_REPURPOSE_QUALITY || '1'),
    repurposeStrength: Number(process.env.HOLEAI_REEL_FINISHER_REPURPOSE_STRENGTH || '0.35'),
    repurposeMirror: process.env.HOLEAI_REEL_FINISHER_REPURPOSE_MIRROR === '1',
    sourceCaptionOcr: process.env.HOLEAI_REEL_FINISHER_SOURCE_CAPTION_OCR !== '0',
    openAiTextModel: process.env.HOLEAI_REEL_FINISHER_OPENAI_TEXT_MODEL || 'gpt-5.4-mini',
    captionStyle: {
      ...normalizeCaptionStyle({}, { width: 1080, height: 1920 }, { x: 540, y: 1075 }),
      fontWeight: Number(process.env.HOLEAI_REEL_FINISHER_FONT_WEIGHT || (process.env.HOLEAI_REEL_FINISHER_BOLD === '0' ? '400' : '700')),
      bold: Number(process.env.HOLEAI_REEL_FINISHER_FONT_WEIGHT || (process.env.HOLEAI_REEL_FINISHER_BOLD === '0' ? '400' : '700')) >= 700,
      shadowOpacity: Number(process.env.HOLEAI_REEL_FINISHER_SHADOW_OPACITY || '70')
    }
  };
  const captureProgress = event => {
    progress.push({ step: event.step, message: event.message, at: Date.now() });
    console.log(JSON.stringify({ type: 'progress', step: event.step, message: event.message }));
  };
  let reviewProof = null;
  let cutFlowApplied = false;
  let cutOperations = [];
  let result;
  if (reviewFlow) {
    const review = await finishReelJob({
      ...basePayload,
      captionReviewOnly: true,
      captionReviewApproved: false
    }, captureProgress);
    if (!review?.reviewRequired || !Array.isArray(review.captionChunks) || !review.captionChunks.length) {
      throw new Error('Caption review smoke test did not produce an editable timed draft.');
    }
    let approvedChunks = review.captionChunks.map((chunk, index) => index === 0 ? {
      ...chunk,
      text: 'human approved caption style',
      start: Number(Math.min(Number(chunk.start || 0) + 0.1, Math.max(0, Number(chunk.end || 0) - 0.1)).toFixed(2))
    } : ({ ...chunk }));
    if (process.env.HOLEAI_REEL_FINISHER_SMOKE_CUT_FLOW === '1' && approvedChunks[0]) {
      const first = approvedChunks[0];
      const splitTime = Number(((Number(first.start) + Number(first.end)) / 2).toFixed(2));
      if (splitTime >= Number(first.start) + 0.05 && splitTime <= Number(first.end) - 0.05) {
        approvedChunks = [
          { ...first, text: 'cut tool left', end: Number((splitTime - 0.02).toFixed(2)) },
          { ...first, id: `${first.id || 'caption'}-cut`, text: 'cut tool right', start: Number((splitTime + 0.02).toFixed(2)) },
          ...approvedChunks.slice(1)
        ];
        cutFlowApplied = true;
        cutOperations = ['split', 'trim-right', 'trim-left'];
      }
    }
    const approvedCaptionStyle = {
      ...review.captionStyle,
      autoPosition: false,
      positionX: 50,
      positionY: 62,
      textColor: '#fff3a3',
      outlineEnabled: true,
      outlineColor: '#111111',
      outlineWidth: 5.5,
      shadowEnabled: true,
      shadowOpacity: Number(process.env.HOLEAI_REEL_FINISHER_SHADOW_OPACITY || '24'),
      shadowBlur: Number(process.env.HOLEAI_REEL_FINISHER_SHADOW_BLUR || '0.5'),
      shadowOffsetX: Number(process.env.HOLEAI_REEL_FINISHER_SHADOW_X || '1'),
      shadowOffsetY: Number(process.env.HOLEAI_REEL_FINISHER_SHADOW_Y || '1'),
      backgroundEnabled: false,
      glowEnabled: false
    };
    const bitmapTrackDir = String(process.env.HOLEAI_REEL_FINISHER_SMOKE_BITMAP_TRACK_DIR || '').trim();
    const smokeBitmapTrack = bitmapTrackDir ? {
      renderer: 'chromium_canvas_supersampled_v2',
      supersampleScale: 2,
      downsampler: 'webgl_lanczos3',
      alphaMode: 'premultiplied_rgba',
      width: Number(review.videoMetadata?.width) || 1080,
      height: Number(review.videoMetadata?.height) || 1920,
      blankPngDataUrl: `data:image/png;base64,${fs.readFileSync(path.join(bitmapTrackDir, 'blank.png')).toString('base64')}`,
      frames: approvedChunks.map((chunk, index) => ({
        index,
        text: chunk.text,
        start: chunk.start,
        end: chunk.end,
        pngDataUrl: `data:image/png;base64,${fs.readFileSync(path.join(bitmapTrackDir, `caption-${String(index + 1).padStart(3, '0')}.png`)).toString('base64')}`
      }))
    } : undefined;
    result = await finishReelJob({
      ...basePayload,
      captionReviewOnly: false,
      captionReviewApproved: true,
      approvedCaptionChunks: approvedChunks,
      approvedCaptionAnchor: review.captionAnchor,
      captionStyle: approvedCaptionStyle,
      captionBitmapTrack: smokeBitmapTrack
    }, captureProgress);
    reviewProof = {
      reviewRequired: review.reviewRequired,
      draftCount: review.captionChunks.length,
      approvedCount: approvedChunks.length,
      firstApprovedCaption: approvedChunks[0],
      captionTextSource: result.captionTextSource,
      preparedTiming: review.captionTiming,
      renderedTiming: result.captionTiming,
      waveformBins: Array.isArray(review.captionWaveform) ? review.captionWaveform.length : 0,
      filmstripBytes: String(review.captionFilmstrip || '').length,
      cutFlowApplied,
      cutOperations,
      requestedStyle: approvedCaptionStyle,
      renderedStyle: result.captionStyle
    };
  } else {
    result = await finishReelJob(basePayload, captureProgress);
  }
  const report = {
    ok: true,
    durationMs: Date.now() - startedAt,
    finishMode: result.finishMode,
    videoRenderMode: result.videoRenderMode,
    capCutMatchedExport: result.capCutMatchedExport,
    captionVisualRenderer: result.captionVisualRenderer,
    captionVisualQuality: result.captionVisualQuality,
    captionRenderStyle: result.captionRenderStyle,
    captionCount: result.captionCount,
    captionAnchor: result.captionAnchor,
    captionStyle: result.captionStyle,
    captionTiming: result.captionTiming,
    captionReview: reviewProof,
    outputs: result.outputs,
    progress: progress.map(item => item.step)
  };
  const reportPath = String(process.env.HOLEAI_REEL_FINISHER_SMOKE_REPORT || '').trim();
  if (reportPath) {
    fs.mkdirSync(path.dirname(reportPath), { recursive: true });
    fs.writeFileSync(reportPath, JSON.stringify(report, null, 2), 'utf8');
  }
  return report;
}

function createWindow() {
  const mainWindow = new BrowserWindow({
    width: 1400,
    height: 900,
    minWidth: 900,
    minHeight: 600,
    backgroundColor: '#02030a',
    title: 'HoleA.I',
    icon: path.join(__dirname, 'build', 'icon.ico'),
    autoHideMenuBar: true,
    webPreferences: {
      nodeIntegration: true,
      contextIsolation: false,
      webviewTag: true,
    },
  });
  mainWindowRef = mainWindow;
  mainWindow.on('close', event => {
    const settings = supervisorDefaults(readJsonFile(automationSettingsPath(), {}));
    if (!appIsQuitting && settings.supervisorEnabled && settings.minimizeToTray !== false) {
      event.preventDefault();
      mainWindow.hide();
    }
  });
  mainWindow.on('closed', () => {
    if (mainWindowRef === mainWindow) mainWindowRef = null;
  });

  const loadMainApp = async () => {
    try {
      if (isDev) {
        await mainWindow.loadURL('http://localhost:5173');
        return;
      }

      const indexPath = path.join(__dirname, 'dist', 'index.html');
      if (!fs.existsSync(indexPath)) {
        throw new Error(`Missing app entry file: ${indexPath}`);
      }

      await mainWindow.loadFile(indexPath);
    } catch (error) {
      writeStartupLog('Main window failed to load.', error);
      showStartupFallback(mainWindow, 'HoleA.I failed while loading', error && (error.stack || error.message) ? (error.stack || error.message) : String(error));
    }
  };

  loadMainApp();

  mainWindow.webContents.on('before-input-event', (event, input) => {
    const isCtrl = input.control || input.meta;
    if (!isCtrl) return;

    const key = String(input.key || '').toLowerCase();
    const code = String(input.code || '').toLowerCase();
    let direction = null;

    if (key === '+' || key === '=' || code === 'equal' || code === 'numpadadd') direction = 'in';
    if (key === '-' || key === '_' || code === 'minus' || code === 'numpadsubtract') direction = 'out';
    if (key === '0' || code === 'digit0' || code === 'numpad0') direction = 'reset';

    if (direction) {
      event.preventDefault();
      mainWindow.webContents.executeJavaScript(
        `window.dispatchEvent(new CustomEvent('hole-ai-zoom-shortcut', { detail: ${JSON.stringify(direction)} }))`
      ).catch(() => {});
    }
  });

  mainWindow.webContents.on('did-fail-load', (_event, errorCode, errorDescription, validatedURL) => {
    const details = `Failed to load: ${errorCode} ${errorDescription}\nURL: ${validatedURL}`;
    console.error(details);
    writeStartupLog(details);
    if (!String(validatedURL || '').startsWith('data:text/html')) {
      showStartupFallback(mainWindow, 'HoleA.I load failure', details);
    }
  });

  mainWindow.webContents.on('render-process-gone', (_event, details) => {
    const message = `Renderer process stopped: ${details.reason || 'unknown'}\nExit code: ${details.exitCode ?? 'unknown'}`;
    console.error(message);
    writeStartupLog(message);
    if (!mainWindow.isDestroyed()) {
      const settings = supervisorDefaults(readJsonFile(automationSettingsPath(), {}));
      if (settings.supervisorEnabled) {
        setTimeout(() => {
          if (!mainWindow.isDestroyed()) loadMainApp();
        }, 2000);
      } else {
        showStartupFallback(mainWindow, 'HoleA.I renderer crashed', message);
      }
    }
  });

  mainWindow.webContents.on('console-message', (_event, level, message, line, sourceId) => {
    if (level >= 2) {
      writeStartupLog(`Renderer console (${level}) ${sourceId || ''}:${line || 0}\n${message}`);
    }
  });
}

function loadSupervisorTrayIcon() {
  const iconCandidates = [
    path.join(__dirname, 'build', 'icon.ico'),
    path.join(__dirname, 'build', 'icon.png'),
    path.join(app.getAppPath(), 'build', 'icon.ico'),
    path.join(app.getAppPath(), 'build', 'icon.png')
  ];
  for (const candidate of iconCandidates) {
    try {
      if (!candidate || !fs.existsSync(candidate)) continue;
      const image = nativeImage.createFromPath(candidate);
      if (!image.isEmpty()) {
        const resized = image.resize({ width: 16, height: 16, quality: 'best' });
        return resized.isEmpty() ? image : resized;
      }
    } catch (error) {
      writeStartupLog(`Supervisor tray icon candidate failed: ${candidate} (${error?.message || error})`);
    }
  }
  return createTrayBadgeImage('H', '#38bdf8');
}

async function createSupervisorTray() {
  if (supervisorTray) return supervisorTray;
  let trayIcon;
  try {
    trayIcon = loadSupervisorTrayIcon();
    supervisorTrayBaseIcon = trayIcon;
    supervisorTray = new Tray(trayIcon);
  } catch (error) {
    writeStartupLog('Supervisor tray icon could not be loaded; tray mode is unavailable.', error);
    return null;
  }
  supervisorTray.setToolTip('HoleA.I VA Supervisor');
  const showWindow = () => {
    if (!mainWindowRef || mainWindowRef.isDestroyed()) createWindow();
    else {
      mainWindowRef.show();
      mainWindowRef.focus();
    }
  };
  supervisorTray.setContextMenu(Menu.buildFromTemplate([
    { label: 'Open HoleA.I', click: showWindow },
    { label: 'Show Background HUD', click: () => showBackgroundHud() },
    { label: 'Hide Background HUD', click: () => hideBackgroundHud() },
    { label: 'Run supervisor now', click: () => sendSupervisorCommand('run_session', { scheduled: false, source: 'tray' }) },
    { type: 'separator' },
    { label: 'Quit HoleA.I', click: () => { appIsQuitting = true; app.quit(); } }
  ]));
  supervisorTray.on('double-click', showWindow);
  updateSupervisorTrayStatus();
  return supervisorTray;
}

app.whenReady().then(async () => {
  if (isScrapeOne) {
    try {
      const result = await scrapeSocialProfile({
        sourceUrl: process.env.SCRAPE_URL,
        rawDir: process.env.SCRAPE_OUT,
        cookiesFile: process.env.SCRAPE_COOKIES || '',
        maxPosts: Number(process.env.SCRAPE_MAX) || 30,
        allowTextOnly: false,
        ephemeralSession: true,
        debug: true
      });
      console.log(JSON.stringify({ type: 'scrape-one', ok: true, ...result }, null, 2));
      app.quit();
      return;
    } catch (error) {
      console.error(JSON.stringify({ type: 'scrape-one', ok: false, error: error?.message || String(error) }, null, 2));
      app.exit(1);
      return;
    }
  }

  if (isSocialScraperSmokeTest) {
    try {
      const report = await runSocialScraperSmokeTest();
      console.log(JSON.stringify({ type: 'social-scraper-smoke-test', ...report }, null, 2));
      app.quit();
      return;
    } catch (error) {
      console.error(JSON.stringify({
        type: 'social-scraper-smoke-test',
        ok: false,
        error: error?.message || String(error)
      }, null, 2));
      app.exit(1);
      return;
    }
  }

  if (isReelFinisherSmokeTest) {
    try {
      const report = await runReelFinisherSmokeTest();
      console.log(JSON.stringify({ type: 'reel-finisher-smoke-test', ...report }, null, 2));
      app.quit();
      return;
    } catch (error) {
      console.error(JSON.stringify({
        type: 'reel-finisher-smoke-test',
        ok: false,
        error: error?.message || String(error)
      }, null, 2));
      app.exit(1);
      return;
    }
  }

  protocol.handle('holeai-media', (request) => {
    try {
      const requestUrl = new URL(request.url);
      const filePath = requestUrl.searchParams.get('path') || '';
      if (!filePath || !fs.existsSync(filePath)) {
        return new Response('Local media file was not found.', { status: 404 });
      }
      return net.fetch(pathToFileURL(filePath).href, {
        headers: request.headers,
        bypassCustomProtocolHandlers: true
      });
    } catch (error) {
      return new Response(error?.message || 'Could not load local media.', { status: 500 });
    }
  });

  const igDownloaderExtensionPath = app.isPackaged
    ? path.join(process.resourcesPath, 'vendor', 'ig-downloader-extension')
    : path.join(__dirname, 'vendor', 'ig-downloader-extension');
  const loadIgDownloaderExtension = (targetSession, label) => {
    if (!fs.existsSync(path.join(igDownloaderExtensionPath, 'manifest.json'))) {
      writeStartupLog(`Instagram downloader extension skipped for ${label}; manifest missing at ${igDownloaderExtensionPath}`);
      return;
    }
    targetSession.loadExtension(igDownloaderExtensionPath, { allowFileAccess: true }).catch((err) => {
      const message = `Instagram downloader extension could not be loaded for ${label}: ${err && err.message ? err.message : err}`;
      console.warn(message);
      writeStartupLog(message);
    });
  };

  loadIgDownloaderExtension(session.defaultSession, 'default session');
  const instagramSession = session.fromPartition('persist:holeai-instagram');
  loadIgDownloaderExtension(instagramSession, 'Marketing God Mode Instagram embed');
  configureManagedDownloads(session.defaultSession, 'Browser Downloads');
  configureManagedDownloads(instagramSession, 'Instagram Extension');
  if (process.argv.includes('--kling-worker-stress-test')) {
    runKlingWorkerBackendStress()
      .then(report => {
        console.log(`KLING_WORKER_STRESS_REPORT=${JSON.stringify(report)}`);
        app.exitCode = report.ok ? 0 : 1;
        app.quit();
      })
      .catch(error => {
        console.error(`KLING_WORKER_STRESS_FAILED=${error?.stack || error}`);
        app.exitCode = 1;
        app.quit();
      });
    return;
  }
  if (process.argv.includes('--automation-kpi-stress-test')) {
    try {
      const report = runAutomationKpiStressTest();
      console.log(`AUTOMATION_KPI_STRESS_REPORT=${JSON.stringify(report)}`);
      app.exitCode = report.ok ? 0 : 1;
      app.quit();
    } catch (error) {
      console.error(`AUTOMATION_KPI_STRESS_FAILED=${error?.stack || error}`);
      app.exitCode = 1;
      app.quit();
    }
    return;
  }
  if (process.argv.includes('--aio-studio-picker-stress-test')) {
    runAioStudioPickerStressTest()
      .then(report => {
        console.log(`AIO_STUDIO_PICKER_STRESS_REPORT=${JSON.stringify(report)}`);
        app.exitCode = report.ok ? 0 : 1;
        app.quit();
      })
      .catch(error => {
        console.error(`AIO_STUDIO_PICKER_STRESS_FAILED=${error?.stack || error}`);
        app.exitCode = 1;
        app.quit();
      });
    return;
  }
  if (process.env.HOLEAI_KLING_INSPECT_UPLOAD === '1') {
    runKlingUploadDiagnostic()
      .then(outputDir => {
        console.log(`KLING_DIAGNOSTIC_COMPLETE=${outputDir}`);
        app.quit();
      })
      .catch(error => {
        console.error(`KLING_DIAGNOSTIC_FAILED=${error?.stack || error}`);
        app.exitCode = 1;
        app.quit();
      });
    return;
  }
  createWindow();
  await createSupervisorTray();
  startSupervisor();
  if (process.argv.includes('--hidden') && mainWindowRef) mainWindowRef.hide();
  app.on('second-instance', () => {
    if (!mainWindowRef || mainWindowRef.isDestroyed()) createWindow();
    else {
      mainWindowRef.show();
      mainWindowRef.focus();
    }
  });
  app.on('activate', () => {
    if (!mainWindowRef || mainWindowRef.isDestroyed()) createWindow();
    else mainWindowRef.show();
  });
}).catch((error) => {
  writeStartupLog('Electron app failed during whenReady startup.', error);
  const mainWindow = new BrowserWindow({
    width: 1000,
    height: 700,
    backgroundColor: '#02030a',
    autoHideMenuBar: true
  });
  showStartupFallback(mainWindow, 'HoleA.I startup failed', error && (error.stack || error.message) ? (error.stack || error.message) : String(error));
});

app.on('window-all-closed', () => {
  const settings = supervisorDefaults(readJsonFile(automationSettingsPath(), {}));
  if (process.platform !== 'darwin' && (!settings.supervisorEnabled || settings.minimizeToTray === false)) app.quit();
});

app.on('before-quit', () => {
  appIsQuitting = true;
  if (supervisorTimer) clearInterval(supervisorTimer);
  if (telegramPollingTimer) clearInterval(telegramPollingTimer);
  for (const key of Object.keys(klingStagehandByProfile)) {
    klingStagehandByProfile[key]?.close({ force: true }).catch(() => {});
    klingStagehandByProfile[key] = null;
  }
  for (const key of Object.keys(aioStudioStagehandByProfile)) {
    aioStudioStagehandByProfile[key]?.close({ force: true }).catch(() => {});
    aioStudioStagehandByProfile[key] = null;
  }
});

// ==== reels-expert bridge (ADDITIVE, env-gated; inert unless HOLEAI_BRIDGE_PORT is set) ====
// Local HTTP relay so the reels-expert agent can trigger the existing Kling/AIO/scrape automation.
// Does NOT alter any existing behavior. Only named, hoisted functions are called. Localhost only.
if (process.env.HOLEAI_BRIDGE_PORT) {
  try {
    const bridgeHttp = require('http');
    const bridgeHandlers = {
      'hole-ai-kling-stagehand-submit': (p) => submitKlingStagehandJob(p),
      'hole-ai-kling-stagehand-check': (p) => {
        const jobId = String((p && p.jobId) || '').trim();
        const cur = readJsonFile(automationJobPath(jobId), null);
        if (!cur) throw new Error('Automation job was not found.');
        return {
          state: cur.state || null,
          outputPath: cur.outputPath || null,
          completedAt: cur.completedAt || null,
          elementName: cur.elementName || null,
          error: cur.error || null,
        };
      },
      'hole-ai-aio-fm-submit': (p) => submitAioFmAutomationJob(p),
      'hole-ai-aio-fm-check': (p) => checkAioFmAutomationJob(p),
      'hole-ai-social-profile-scrape': (p) => scrapeSocialProfile(p),
    };
    const bridgeServer = bridgeHttp.createServer((req, res) => {
      if (req.method !== 'POST' || req.url !== '/ipc') { res.writeHead(404); return res.end('not found'); }
      let body = '';
      req.on('data', (chunk) => { body += chunk; if (body.length > 5e7) req.destroy(); });
      req.on('end', async () => {
        try {
          const parsed = JSON.parse(body || '{}');
          const fn = bridgeHandlers[parsed.channel];
          if (!fn) { res.writeHead(400); return res.end('unknown channel'); }
          const out = await fn(parsed.payload || {});
          res.writeHead(200, { 'content-type': 'application/json' });
          res.end(JSON.stringify(out === undefined ? null : out));
        } catch (bridgeReqErr) {
          res.writeHead(500, { 'content-type': 'application/json' });
          res.end(JSON.stringify({ error: String((bridgeReqErr && bridgeReqErr.message) || bridgeReqErr) }));
        }
      });
    });
    bridgeServer.on('error', (e) => console.error('[reels-expert-bridge] server error:', (e && e.message) || e));
    bridgeServer.listen(Number(process.env.HOLEAI_BRIDGE_PORT), '127.0.0.1', () => {
      console.log('[reels-expert-bridge] listening on 127.0.0.1:' + process.env.HOLEAI_BRIDGE_PORT);
    });
  } catch (bridgeErr) {
    console.error('[reels-expert-bridge] failed to start:', (bridgeErr && bridgeErr.message) || bridgeErr);
  }
}

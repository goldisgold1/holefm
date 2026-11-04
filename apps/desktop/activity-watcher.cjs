var __defProp = Object.defineProperty;
var __getOwnPropDesc = Object.getOwnPropertyDescriptor;
var __getOwnPropNames = Object.getOwnPropertyNames;
var __hasOwnProp = Object.prototype.hasOwnProperty;
var __export = (target, all) => {
  for (var name in all)
    __defProp(target, name, { get: all[name], enumerable: true });
};
var __copyProps = (to, from, except, desc) => {
  if (from && typeof from === "object" || typeof from === "function") {
    for (let key of __getOwnPropNames(from))
      if (!__hasOwnProp.call(to, key) && key !== except)
        __defProp(to, key, { get: () => from[key], enumerable: !(desc = __getOwnPropDesc(from, key)) || desc.enumerable });
  }
  return to;
};
var __toCommonJS = (mod) => __copyProps(__defProp({}, "__esModule", { value: true }), mod);

// activity-watcher.ts
var activity_watcher_exports = {};
__export(activity_watcher_exports, {
  WindowsActivityWatcher: () => WindowsActivityWatcher,
  normalizeActivityBrowserUrl: () => normalizeActivityBrowserUrl,
  normalizeActivitySiteHost: () => normalizeActivitySiteHost,
  parseActivityWatcherSample: () => parseActivityWatcherSample
});
module.exports = __toCommonJS(activity_watcher_exports);
var import_node_child_process = require("node:child_process");
var import_node_fs = require("node:fs");
var import_node_path = require("node:path");
var import_node_url = require("node:url");
var DEFAULT_SAMPLE_INTERVAL_MS = 5e3;
var MIN_SAMPLE_INTERVAL_MS = 250;
var MAX_SAMPLE_INTERVAL_MS = 6e4;
var DEFAULT_RESTART_DELAY_MS = 1e3;
var DEFAULT_MAX_RESTART_DELAY_MS = 3e4;
var MAX_PENDING_LINE_LENGTH = 512 * 1024;
var MAX_APP_LENGTH = 260;
var MAX_BROWSER_URL_LENGTH = 32768;
var MAX_WINDOW_TITLE_LENGTH = 32767;
var BROWSER_EXECUTABLES = /* @__PURE__ */ new Set([
  "brave.exe",
  "chrome.exe",
  "chromium.exe",
  "firefox.exe",
  "msedge.exe",
  "opera.exe",
  "vivaldi.exe"
]);
var systemClock = {
  setTimeout: (callback, delayMs) => setTimeout(callback, delayMs),
  clearTimeout: (handle) => clearTimeout(handle)
};
function defaultScriptPath() {
  const resourcesPath = process.resourcesPath;
  if (resourcesPath) {
    const packagedPath = (0, import_node_path.join)(resourcesPath, "activity-watcher.ps1");
    if ((0, import_node_fs.existsSync)(packagedPath)) return packagedPath;
  }
  return (0, import_node_path.resolve)(process.cwd(), "resources", "activity-watcher.ps1");
}
function boundedInteger(value, fallback, minimum, maximum) {
  if (!Number.isFinite(value)) return fallback;
  return Math.min(maximum, Math.max(minimum, Math.round(value)));
}
function cleanSingleLine(value, maxLength) {
  if (typeof value !== "string") return void 0;
  const withoutControls = [...value].map((character) => {
    const codePoint = character.codePointAt(0) ?? 0;
    return codePoint <= 31 || codePoint === 127 ? " " : character;
  }).join("");
  const cleaned = withoutControls.replace(/\s+/g, " ").trim();
  if (!cleaned) return void 0;
  return cleaned.slice(0, maxLength);
}
function normalizeApp(value) {
  const cleaned = cleanSingleLine(value, MAX_APP_LENGTH);
  if (!cleaned) return void 0;
  const basename = import_node_path.win32.basename(cleaned);
  return basename ? basename.slice(0, MAX_APP_LENGTH) : void 0;
}
function normalizeActivitySiteHost(value) {
  const cleaned = cleanSingleLine(value, 2048);
  if (!cleaned || /\s/.test(cleaned)) return void 0;
  let parsed;
  try {
    parsed = new URL(cleaned.includes("://") ? cleaned : `https://${cleaned}`);
  } catch {
    return void 0;
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return void 0;
  const asciiHost = (0, import_node_url.domainToASCII)(parsed.hostname).toLowerCase().replace(/\.$/, "");
  if (!asciiHost || asciiHost.length > 253 || asciiHost.includes("..")) return void 0;
  return asciiHost;
}
function normalizeActivityBrowserUrl(value) {
  const cleaned = cleanSingleLine(value, MAX_BROWSER_URL_LENGTH);
  if (!cleaned || /\s/.test(cleaned)) return void 0;
  let parsed;
  try {
    parsed = new URL(cleaned.includes("://") ? cleaned : `https://${cleaned}`);
  } catch {
    return void 0;
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return void 0;
  const siteHost = normalizeActivitySiteHost(parsed.toString());
  if (!siteHost) return void 0;
  return { siteHost, url: parsed.toString().slice(0, MAX_BROWSER_URL_LENGTH) };
}
function parseActivityWatcherSample(line) {
  let parsed;
  try {
    parsed = JSON.parse(line);
  } catch {
    return void 0;
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return void 0;
  const record = parsed;
  const app = normalizeApp(record.app);
  const rawCapturedAt = cleanSingleLine(record.capturedAt, 128);
  if (!app || !rawCapturedAt) return void 0;
  const capturedAtMs = Date.parse(rawCapturedAt);
  if (!Number.isFinite(capturedAtMs)) return void 0;
  const sample = {
    capturedAt: new Date(capturedAtMs).toISOString(),
    app
  };
  const processId = typeof record.processId === "number" ? record.processId : Number.NaN;
  if (Number.isSafeInteger(processId) && processId > 0 && processId <= 4294967295) {
    sample.processId = processId;
  }
  const windowTitle = cleanSingleLine(record.windowTitle, MAX_WINDOW_TITLE_LENGTH);
  if (windowTitle) sample.windowTitle = windowTitle;
  const normalizedApp = app.toLowerCase();
  if (BROWSER_EXECUTABLES.has(normalizedApp)) {
    const browserLocation = normalizeActivityBrowserUrl(record.url);
    if (browserLocation) {
      sample.siteHost = browserLocation.siteHost;
      sample.url = browserLocation.url;
    } else {
      const siteHost = normalizeActivitySiteHost(record.siteHost);
      if (siteHost) sample.siteHost = siteHost;
    }
  }
  return sample;
}
var WindowsActivityWatcher = class {
  intervalMs;
  maxRestartDelayMs;
  platform;
  powershellExecutable;
  restartDelayMs;
  scriptPath;
  spawnProcess;
  clock;
  scriptExists;
  sampleListeners = /* @__PURE__ */ new Set();
  diagnosticListeners = /* @__PURE__ */ new Set();
  child = null;
  restartTimer;
  restartAttempt = 0;
  requested = false;
  lineBuffer = "";
  constructor(options = {}) {
    this.intervalMs = boundedInteger(
      options.intervalMs,
      DEFAULT_SAMPLE_INTERVAL_MS,
      MIN_SAMPLE_INTERVAL_MS,
      MAX_SAMPLE_INTERVAL_MS
    );
    this.restartDelayMs = boundedInteger(
      options.restartDelayMs,
      DEFAULT_RESTART_DELAY_MS,
      1,
      DEFAULT_MAX_RESTART_DELAY_MS
    );
    this.maxRestartDelayMs = boundedInteger(
      options.maxRestartDelayMs,
      DEFAULT_MAX_RESTART_DELAY_MS,
      this.restartDelayMs,
      5 * 6e4
    );
    this.platform = options.platform ?? process.platform;
    this.powershellExecutable = options.powershellExecutable ?? "powershell.exe";
    this.scriptPath = options.scriptPath ?? defaultScriptPath();
    this.spawnProcess = options.spawnProcess ?? ((executable, args, spawnOptions) => (0, import_node_child_process.spawn)(executable, [...args], spawnOptions));
    this.clock = options.clock ?? systemClock;
    this.scriptExists = options.scriptExists ?? import_node_fs.existsSync;
  }
  get isStarted() {
    return this.requested;
  }
  onSample(listener) {
    this.sampleListeners.add(listener);
    return () => this.sampleListeners.delete(listener);
  }
  onDiagnostic(listener) {
    this.diagnosticListeners.add(listener);
    return () => this.diagnosticListeners.delete(listener);
  }
  start() {
    if (this.requested) return;
    if (this.platform !== "win32") throw new Error("Foreground activity tracking is supported only on Windows.");
    if (!this.scriptExists(this.scriptPath)) throw new Error(`Activity watcher helper not found: ${this.scriptPath}`);
    this.requested = true;
    this.restartAttempt = 0;
    this.launch();
  }
  stop() {
    this.requested = false;
    this.restartAttempt = 0;
    this.lineBuffer = "";
    if (this.restartTimer !== void 0) {
      this.clock.clearTimeout(this.restartTimer);
      this.restartTimer = void 0;
    }
    const child = this.child;
    this.child = null;
    if (child) {
      try {
        child.kill();
      } catch {
      }
    }
  }
  launch() {
    if (!this.requested || this.child) return;
    let child;
    try {
      child = this.spawnProcess(
        this.powershellExecutable,
        [
          "-NoLogo",
          "-NoProfile",
          "-NonInteractive",
          "-ExecutionPolicy",
          "Bypass",
          "-File",
          this.scriptPath,
          "-IntervalMilliseconds",
          String(this.intervalMs)
        ],
        {
          windowsHide: true,
          shell: false,
          stdio: ["ignore", "pipe", "pipe"]
        }
      );
    } catch (error) {
      this.emitDiagnostic("process-error", error instanceof Error ? error.message : String(error));
      this.scheduleRestart();
      return;
    }
    this.child = child;
    this.lineBuffer = "";
    child.stdout?.setEncoding("utf8");
    child.stdout?.on("data", (chunk) => {
      if (this.child !== child) return;
      this.consumeOutput(typeof chunk === "string" ? chunk : chunk.toString("utf8"));
    });
    child.stdout?.on("error", (error) => {
      if (this.child !== child) return;
      this.emitDiagnostic("process-error", error.message);
    });
    child.stderr?.setEncoding("utf8");
    child.stderr?.on("data", (chunk) => {
      if (this.child !== child) return;
      const message = cleanSingleLine(typeof chunk === "string" ? chunk : chunk.toString("utf8"), 1024);
      if (message) this.emitDiagnostic("stderr", message);
    });
    child.once("error", (error) => {
      this.handleChildEnd(child, "process-error", error.message);
    });
    child.once("exit", (code, signal) => {
      const detail = signal ? `Activity watcher exited with signal ${signal}.` : `Activity watcher exited with code ${code ?? "unknown"}.`;
      this.handleChildEnd(child, "process-exit", detail);
    });
  }
  consumeOutput(chunk) {
    this.lineBuffer += chunk;
    if (this.lineBuffer.length > MAX_PENDING_LINE_LENGTH && !this.lineBuffer.includes("\n")) {
      this.lineBuffer = "";
      this.emitDiagnostic("malformed-sample", "Discarded an oversized activity watcher output line.");
      return;
    }
    let newlineIndex = this.lineBuffer.indexOf("\n");
    while (newlineIndex >= 0) {
      const line = this.lineBuffer.slice(0, newlineIndex).replace(/\r$/, "").trim();
      this.lineBuffer = this.lineBuffer.slice(newlineIndex + 1);
      if (line) {
        if (line.length > MAX_PENDING_LINE_LENGTH) {
          this.emitDiagnostic("malformed-sample", "Discarded an oversized activity watcher output line.");
        } else {
          const sample = parseActivityWatcherSample(line);
          if (sample) {
            this.restartAttempt = 0;
            for (const listener of this.sampleListeners) listener(sample);
          } else {
            this.emitDiagnostic("malformed-sample", "Ignored malformed activity watcher output.");
          }
        }
      }
      newlineIndex = this.lineBuffer.indexOf("\n");
    }
  }
  handleChildEnd(child, type, message) {
    if (this.child !== child) return;
    this.child = null;
    this.lineBuffer = "";
    this.emitDiagnostic(type, message);
    this.scheduleRestart();
  }
  scheduleRestart() {
    if (!this.requested || this.restartTimer !== void 0) return;
    const delay = Math.min(this.maxRestartDelayMs, this.restartDelayMs * 2 ** this.restartAttempt);
    this.restartAttempt += 1;
    this.restartTimer = this.clock.setTimeout(() => {
      this.restartTimer = void 0;
      this.launch();
    }, delay);
  }
  emitDiagnostic(type, message) {
    const diagnostic = { type, message };
    for (const listener of this.diagnosticListeners) listener(diagnostic);
  }
};
// Annotate the CommonJS export names for ESM import in node:
0 && (module.exports = {
  WindowsActivityWatcher,
  normalizeActivityBrowserUrl,
  normalizeActivitySiteHost,
  parseActivityWatcherSample
});

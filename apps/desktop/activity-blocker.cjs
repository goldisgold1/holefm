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

// activity-blocker.ts
var activity_blocker_exports = {};
__export(activity_blocker_exports, {
  WindowsActivityBlocker: () => WindowsActivityBlocker,
  isBrowserExecutable: () => isBrowserExecutable
});
module.exports = __toCommonJS(activity_blocker_exports);
var import_node_child_process = require("node:child_process");
var import_node_fs = require("node:fs");
var import_node_path = require("node:path");

// ../shared/protected-activity.ts
var PROTECTED_ACTIVITY_EXECUTABLES = /* @__PURE__ */ new Set([
  "transcendenceos.exe",
  "hole.fm.exe",
  "electron.exe",
  "activitywatch.exe",
  "activitywatch-ui.exe",
  "aw-qt.exe",
  "aw-server.exe",
  "aw-watcher-afk.exe",
  "aw-watcher-window.exe"
]);
function isProtectedActivityApp(app) {
  const executable = [...app].filter((character) => {
    const code = character.charCodeAt(0);
    return code >= 32 && code !== 127;
  }).join("").trim().toLocaleLowerCase();
  return PROTECTED_ACTIVITY_EXECUTABLES.has(executable);
}

// activity-blocker.ts
var BROWSER_EXECUTABLES = /* @__PURE__ */ new Set([
  "brave.exe",
  "chrome.exe",
  "chromium.exe",
  "firefox.exe",
  "msedge.exe",
  "opera.exe",
  "vivaldi.exe"
]);
function defaultScriptPath() {
  const resourcesPath = process.resourcesPath;
  if (resourcesPath) {
    const packagedPath = (0, import_node_path.join)(resourcesPath, "close-blocked-activity.ps1");
    if ((0, import_node_fs.existsSync)(packagedPath)) return packagedPath;
  }
  return (0, import_node_path.resolve)(process.cwd(), "resources", "close-blocked-activity.ps1");
}
function normalizeExecutableName(value) {
  const cleaned = [...value].filter((character) => {
    const code = character.charCodeAt(0);
    return code >= 32 && code !== 127;
  }).join("").trim();
  if (!cleaned || cleaned.length > 260 || import_node_path.win32.basename(cleaned) !== cleaned || !cleaned.toLowerCase().endsWith(".exe")) {
    return void 0;
  }
  return cleaned;
}
function isBrowserExecutable(app) {
  return BROWSER_EXECUTABLES.has(app.toLowerCase());
}
var WindowsActivityBlocker = class {
  platform;
  powershellExecutable;
  scriptPath;
  scriptExists;
  runProcess;
  ownProcessId;
  constructor(options = {}) {
    this.platform = options.platform ?? process.platform;
    this.powershellExecutable = options.powershellExecutable ?? "powershell.exe";
    this.scriptPath = options.scriptPath ?? defaultScriptPath();
    this.scriptExists = options.scriptExists ?? import_node_fs.existsSync;
    this.runProcess = options.runProcess ?? ((executable, args, spawnOptions) => new Promise((resolveResult) => {
      let settled = false;
      const finish = (result) => {
        if (settled) return;
        settled = true;
        clearTimeout(timeout);
        resolveResult(result);
      };
      let child;
      try {
        child = (0, import_node_child_process.spawn)(executable, [...args], {
          windowsHide: spawnOptions.windowsHide,
          shell: spawnOptions.shell,
          stdio: spawnOptions.stdio
        });
      } catch (error) {
        resolveResult({ status: null, error: error instanceof Error ? error : new Error("Could not start the activity blocker.") });
        return;
      }
      const timeout = setTimeout(() => {
        try {
          child.kill();
        } catch {
        }
        finish({ status: null, error: new Error("Activity blocker timed out.") });
      }, spawnOptions.timeout);
      child.once("error", (error) => finish({ status: null, error }));
      child.once("exit", (status) => finish({ status }));
    }));
    this.ownProcessId = options.ownProcessId ?? process.pid;
  }
  async close(target) {
    if (this.platform !== "win32" || !this.scriptExists(this.scriptPath)) return void 0;
    const processId = target.processId;
    const app = normalizeExecutableName(target.app);
    if (!Number.isSafeInteger(processId) || !processId || processId <= 0 || processId > 4294967295 || processId === this.ownProcessId || !app) {
      return void 0;
    }
    if (isProtectedActivityApp(app)) return void 0;
    const kind = isBrowserExecutable(app) ? "browser-tab" : "app-window";
    const args = [
      "-NoLogo",
      "-NoProfile",
      "-NonInteractive",
      "-ExecutionPolicy",
      "Bypass",
      "-File",
      this.scriptPath,
      "-TargetProcessId",
      String(processId),
      "-ExpectedApp",
      app
    ];
    if (kind === "browser-tab") args.push("-CloseBrowserTab");
    try {
      const result = await this.runProcess(this.powershellExecutable, args, {
        windowsHide: true,
        shell: false,
        stdio: "ignore",
        timeout: 2e3
      });
      return !result.error && result.status === 0 ? kind : void 0;
    } catch {
      return void 0;
    }
  }
};
// Annotate the CommonJS export names for ESM import in node:
0 && (module.exports = {
  WindowsActivityBlocker,
  isBrowserExecutable
});

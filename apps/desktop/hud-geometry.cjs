// GENERATED from Transcendence OS src/main/hud-window-geometry.ts (npm run geometry in apps/desktop). Do not edit by hand.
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

// src/main/hud-window-geometry.ts
var hud_window_geometry_exports = {};
__export(hud_window_geometry_exports, {
  HUD_WINDOW_GEOMETRY: () => HUD_WINDOW_GEOMETRY,
  HUD_WINDOW_SCALE_MAX: () => HUD_WINDOW_SCALE_MAX,
  HUD_WINDOW_SCALE_MIN: () => HUD_WINDOW_SCALE_MIN,
  clampHudBoundsToWorkArea: () => clampHudBoundsToWorkArea,
  fitHudBoundsFromTopRight: () => fitHudBoundsFromTopRight,
  fittedHudContentSize: () => fittedHudContentSize,
  hudBoundsFromTopRight: () => hudBoundsFromTopRight,
  isHudContentMeasurement: () => isHudContentMeasurement,
  isHudMode: () => isHudMode,
  normalizeHudWindowScale: () => normalizeHudWindowScale,
  scaledHudLimits: () => scaledHudLimits,
  scaledHudSize: () => scaledHudSize
});
module.exports = __toCommonJS(hud_window_geometry_exports);
var HUD_WINDOW_SCALE_MIN = 0.85;
var HUD_WINDOW_SCALE_MAX = 1.35;
var HUD_WINDOW_GEOMETRY = {
  // Timer mirrors a desktop menubar widget: one thin always-on-top strip.
  // Transient menus and completion prompts may grow its height, never width.
  timer: { width: 480, height: 40, minWidth: 480, minHeight: 40, maxWidth: 480, maxHeight: 620, resizable: false },
  // Compact stays fixed-width, but its programmatic height may grow to fit
  // enlarged HUD text and transient notices without exposing resize handles.
  compact: { width: 850, height: 66, minWidth: 850, minHeight: 54, maxWidth: 850, maxHeight: 900, resizable: false },
  goals: { width: 680, height: 290, minWidth: 560, minHeight: 110, maxWidth: 1100, maxHeight: 760, resizable: true },
  kpis: { width: 1e3, height: 330, minWidth: 560, minHeight: 110, maxWidth: 1400, maxHeight: 840, resizable: true },
  expanded: { width: 480, height: 760, minWidth: 420, minHeight: 260, maxWidth: 900, maxHeight: 1050, resizable: true }
};
function isHudMode(value) {
  return value === "timer" || value === "compact" || value === "goals" || value === "kpis" || value === "expanded";
}
function normalizeHudWindowScale(value, fallback = 1) {
  if (typeof value !== "number" || !Number.isFinite(value)) return fallback;
  return Math.max(HUD_WINDOW_SCALE_MIN, Math.min(HUD_WINDOW_SCALE_MAX, value));
}
function scaledHudSize(mode, windowScale) {
  const geometry = HUD_WINDOW_GEOMETRY[mode];
  const scale = normalizeHudWindowScale(windowScale);
  const scaledWidth = Math.round(geometry.width * scale);
  const scaledHeight = Math.round(geometry.height * scale);
  return {
    width: geometry.resizable ? Math.max(geometry.minWidth, scaledWidth) : scaledWidth,
    height: geometry.resizable ? Math.max(geometry.minHeight, scaledHeight) : scaledHeight
  };
}
function scaledHudLimits(mode, windowScale) {
  const geometry = HUD_WINDOW_GEOMETRY[mode];
  const scale = normalizeHudWindowScale(windowScale);
  if (mode === "compact" || mode === "timer") {
    const size = scaledHudSize(mode, scale);
    return {
      minWidth: size.width,
      minHeight: size.height,
      maxWidth: size.width,
      maxHeight: Math.max(size.height, Math.round(geometry.maxHeight * scale))
    };
  }
  if (!geometry.resizable) {
    const size = scaledHudSize(mode, scale);
    return { minWidth: size.width, minHeight: size.height, maxWidth: size.width, maxHeight: size.height };
  }
  return {
    minWidth: geometry.minWidth,
    minHeight: geometry.minHeight,
    maxWidth: Math.max(geometry.minWidth, Math.round(geometry.maxWidth * scale)),
    maxHeight: Math.max(geometry.minHeight, Math.round(geometry.maxHeight * scale))
  };
}
function isHudContentMeasurement(value) {
  if (!value || typeof value !== "object") return false;
  const candidate = value;
  return typeof candidate.width === "number" && Number.isFinite(candidate.width) && candidate.width > 0 && typeof candidate.height === "number" && Number.isFinite(candidate.height) && candidate.height > 0;
}
function fittedHudContentSize(mode, windowScale, content) {
  if (!isHudContentMeasurement(content)) return scaledHudSize(mode, windowScale);
  const scale = normalizeHudWindowScale(windowScale);
  const limits = scaledHudLimits(mode, scale);
  if (mode === "compact" || mode === "timer") {
    return {
      width: limits.minWidth,
      height: Math.max(limits.minHeight, Math.min(limits.maxHeight, Math.round(content.height * scale)))
    };
  }
  return {
    width: Math.max(limits.minWidth, Math.min(limits.maxWidth, Math.round(content.width * scale))),
    height: Math.max(limits.minHeight, Math.min(limits.maxHeight, Math.round(content.height * scale)))
  };
}
function fitHudBoundsFromTopRight(mode, windowScale, content, anchor, workArea) {
  const size = fittedHudContentSize(mode, windowScale, content);
  return clampHudBoundsToWorkArea({
    x: Math.round(anchor.right - size.width),
    y: Math.round(anchor.top),
    ...size
  }, mode, windowScale, workArea);
}
function hudBoundsFromTopRight(mode, windowScale, anchor) {
  const size = scaledHudSize(mode, windowScale);
  return {
    x: Math.round(anchor.right - size.width),
    y: Math.round(anchor.top),
    ...size
  };
}
function clampHudBoundsToWorkArea(bounds, mode, windowScale, workArea) {
  const geometry = HUD_WINDOW_GEOMETRY[mode];
  const scaled = scaledHudSize(mode, windowScale);
  const limits = scaledHudLimits(mode, windowScale);
  const requestedWidth = geometry.resizable ? Math.max(limits.minWidth, Math.min(limits.maxWidth, Math.round(bounds.width))) : scaled.width;
  const requestedHeight = geometry.resizable || mode === "compact" || mode === "timer" ? Math.max(limits.minHeight, Math.min(limits.maxHeight, Math.round(bounds.height))) : scaled.height;
  const width = Math.min(requestedWidth, workArea.width);
  const height = Math.min(requestedHeight, workArea.height);
  const maximumX = workArea.x + workArea.width - width;
  const maximumY = workArea.y + workArea.height - height;
  return {
    x: Math.min(Math.max(Math.round(bounds.x), workArea.x), maximumX),
    y: Math.min(Math.max(Math.round(bounds.y), workArea.y), maximumY),
    width,
    height
  };
}
// Annotate the CommonJS export names for ESM import in node:
0 && (module.exports = {
  HUD_WINDOW_GEOMETRY,
  HUD_WINDOW_SCALE_MAX,
  HUD_WINDOW_SCALE_MIN,
  clampHudBoundsToWorkArea,
  fitHudBoundsFromTopRight,
  fittedHudContentSize,
  hudBoundsFromTopRight,
  isHudContentMeasurement,
  isHudMode,
  normalizeHudWindowScale,
  scaledHudLimits,
  scaledHudSize
});

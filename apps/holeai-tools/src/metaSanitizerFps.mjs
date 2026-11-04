export const META_SANITIZER_FRAME_RATE_MODES = Object.freeze({
  source: Object.freeze({
    label: 'Source FPS — preserve input cadence',
    targetFps: 0,
    motionInterpolated: false,
  }),
  '30': Object.freeze({
    label: '30 FPS — normalize cadence',
    targetFps: 30,
    motionInterpolated: false,
  }),
  '60-smooth': Object.freeze({
    label: '60 FPS Smooth — compatible interpolation (recommended)',
    targetFps: 60,
    motionInterpolated: true,
    interpolationStrategy: 'frame-blend',
  }),
  '60-optical': Object.freeze({
    label: '60 FPS Motion-Compensated — advanced (very slow)',
    targetFps: 60,
    motionInterpolated: true,
    interpolationStrategy: 'motion-compensated',
  }),
});

export const normalizeMetaSanitizerFrameRateMode = (value = 'source') => {
  const aliases = {
    fps30: '30',
    '30fps': '30',
    fps60: '60-smooth',
    '60': '60-smooth',
    '60fps': '60-smooth',
    smooth60: '60-smooth',
    optical60: '60-optical',
    '60optical': '60-optical',
    '60fps-optical': '60-optical',
    motion60: '60-optical',
    '60motion': '60-optical',
    '60fps-motion': '60-optical',
  };
  const normalized = aliases[String(value || '').toLowerCase()] || String(value || 'source').toLowerCase();
  return META_SANITIZER_FRAME_RATE_MODES[normalized] ? normalized : 'source';
};

export const buildMetaSanitizerFrameRateFilter = (value = 'source') => {
  const mode = normalizeMetaSanitizerFrameRateMode(value);
  if (mode === '30') return 'fps=fps=30:round=near';
  if (mode === '60-smooth') {
    // Temporal frame blending is dramatically faster and more memory efficient
    // than block-based motion compensation while still generating real intermediate frames.
    return 'framerate=fps=60';
  }
  if (mode === '60-optical') {
    return 'minterpolate=fps=60:mi_mode=mci:mc_mode=aobmc:me_mode=bilat:me=epzs:mb_size=16:search_param=32:vsbmc=1:scd=fdiff:scd_threshold=10';
  }
  return '';
};

export const composeMetaSanitizerInterpolatedFilterChain = ({
  geometryFilters = [],
  frameRateFilter = '',
  resizeFilters = [],
  postInterpolationFilters = [],
} = {}) => [
  ...geometryFilters,
  frameRateFilter,
  ...resizeFilters,
  ...postInterpolationFilters,
].filter(Boolean);

export const getMetaSanitizerH264Level = (frameRateMode = 'source', qualityPreset = 'original') => {
  const mode = normalizeMetaSanitizerFrameRateMode(frameRateMode);
  if (mode === 'source' || qualityPreset === 'original') return '';
  if (mode === '30') return '4.0';
  // All fixed social presets are 1080x1920, where 60 FPS needs Level 4.2.
  return '4.2';
};

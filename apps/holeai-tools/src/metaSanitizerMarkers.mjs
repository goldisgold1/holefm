export const classifyMetaSanitizerMarkers = ({
  markers = [],
  requestedInjection = false,
  injectionApplied = false,
  injectionFields = [],
  afterTags = {},
} = {}) => {
  const wroteConventionalXmp = injectionFields.some(field => (
    /^XMP(?:-|:)/i.test(String(field || '')) && !/XMPToolkit/i.test(String(field || ''))
  ));
  const readBackConventionalXmp = Object.keys(afterTags || {}).some(key => (
    /^XMP(?:-|:)/i.test(key) && !/XMPToolkit/i.test(key)
  ));
  const expectedCaptureXmp = Boolean(
    requestedInjection && injectionApplied && wroteConventionalXmp && readBackConventionalXmp
  );
  const allowedMarkers = [];
  const blockingMarkers = [];

  for (const marker of Array.isArray(markers) ? markers : []) {
    if (marker?.id === 'xmp' && expectedCaptureXmp) allowedMarkers.push(marker);
    else blockingMarkers.push(marker);
  }

  return { expectedCaptureXmp, allowedMarkers, blockingMarkers };
};

const lerp = (left, right, amount) => left + (right - left) * amount;

export const getMetaSanitizerMaximumSourceQuad = (width, height) => {
  const safeWidth = Math.max(1, Number(width) || 1);
  const safeHeight = Math.max(1, Number(height) || 1);
  return {
    topLeft: { x: safeWidth * 0.006, y: safeHeight * 0.004 },
    topRight: { x: safeWidth * 0.996, y: safeHeight * 0.001 },
    bottomLeft: { x: safeWidth * 0.002, y: safeHeight * 0.996 },
    bottomRight: { x: safeWidth * 0.994, y: safeHeight * 0.989 }
  };
};

export const interpolateMetaSanitizerQuad = (quad, u, v) => {
  const top = {
    x: lerp(quad.topLeft.x, quad.topRight.x, u),
    y: lerp(quad.topLeft.y, quad.topRight.y, u)
  };
  const bottom = {
    x: lerp(quad.bottomLeft.x, quad.bottomRight.x, u),
    y: lerp(quad.bottomLeft.y, quad.bottomRight.y, u)
  };
  return { x: lerp(top.x, bottom.x, v), y: lerp(top.y, bottom.y, v) };
};

export const computeMetaSanitizerAffineTransform = (source, destination) => {
  if (!Array.isArray(source) || !Array.isArray(destination) || source.length !== 3 || destination.length !== 3) {
    throw new Error('Perspective triangle transforms require three source and three destination points.');
  }
  const [s0, s1, s2] = source;
  const [d0, d1, d2] = destination;
  const denominator = s0.x * (s1.y - s2.y) + s1.x * (s2.y - s0.y) + s2.x * (s0.y - s1.y);
  if (Math.abs(denominator) < 1e-9) throw new Error('Perspective triangle is degenerate.');
  const solve = (v0, v1, v2) => ({
    scaleX: (v0 * (s1.y - s2.y) + v1 * (s2.y - s0.y) + v2 * (s0.y - s1.y)) / denominator,
    skewX: (v0 * (s2.x - s1.x) + v1 * (s0.x - s2.x) + v2 * (s1.x - s0.x)) / denominator,
    translate: (v0 * (s1.x * s2.y - s2.x * s1.y) + v1 * (s2.x * s0.y - s0.x * s2.y) + v2 * (s0.x * s1.y - s1.x * s0.y)) / denominator
  });
  const x = solve(d0.x, d1.x, d2.x);
  const y = solve(d0.y, d1.y, d2.y);
  return { a: x.scaleX, b: y.scaleX, c: x.skewX, d: y.skewX, e: x.translate, f: y.translate };
};

export const applyMetaSanitizerAffineTransform = (transform, point) => ({
  x: transform.a * point.x + transform.c * point.y + transform.e,
  y: transform.b * point.x + transform.d * point.y + transform.f
});

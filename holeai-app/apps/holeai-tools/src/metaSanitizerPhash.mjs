export const META_SANITIZER_PHASH_ALGORITHM = 'phash-dct32-low8-acmedian-v1';
export const META_SANITIZER_PHASH_BITS = 64;

const INPUT_SIZE = 32;
const LOW_SIZE = 8;
const COSINE = Array.from({ length: LOW_SIZE }, (_unused, frequency) => (
  Array.from({ length: INPUT_SIZE }, (_unusedPixel, pixel) => Math.cos(((2 * pixel + 1) * frequency * Math.PI) / (2 * INPUT_SIZE)))
));

const median = (values = []) => {
  if (!values.length) return 0;
  const sorted = [...values].sort((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
};

export const computeMetaSanitizerPHash = (grayBytes) => {
  if (!grayBytes || grayBytes.length !== INPUT_SIZE * INPUT_SIZE) {
    throw new Error(`pHash expects exactly ${INPUT_SIZE * INPUT_SIZE} grayscale bytes.`);
  }
  const coefficients = [];
  for (let v = 0; v < LOW_SIZE; v++) {
    for (let u = 0; u < LOW_SIZE; u++) {
      let sum = 0;
      for (let y = 0; y < INPUT_SIZE; y++) {
        const cosY = COSINE[v][y];
        const rowOffset = y * INPUT_SIZE;
        for (let x = 0; x < INPUT_SIZE; x++) sum += grayBytes[rowOffset + x] * COSINE[u][x] * cosY;
      }
      const scaleU = u === 0 ? Math.SQRT1_2 : 1;
      const scaleV = v === 0 ? Math.SQRT1_2 : 1;
      coefficients.push(sum * scaleU * scaleV);
    }
  }
  const threshold = median(coefficients.slice(1));
  let bits = 0n;
  coefficients.forEach(coefficient => {
    bits = (bits << 1n) | (coefficient >= threshold ? 1n : 0n);
  });
  return bits.toString(16).padStart(16, '0');
};

export const metaSanitizerPHashDistance = (left = '', right = '') => {
  if (!/^[0-9a-f]{16}$/i.test(left) || !/^[0-9a-f]{16}$/i.test(right)) return null;
  let xor = BigInt(`0x${left}`) ^ BigInt(`0x${right}`);
  let distance = 0;
  while (xor) {
    distance += Number(xor & 1n);
    xor >>= 1n;
  }
  return distance;
};

export const getMetaSanitizerPHashPolicy = (strength = 'standard', mediaType = 'image') => {
  if (strength === 'standard') return { required: false, minimumDistance: 0, minimumValidPairs: 1, minimumDistinctPairRatio: 0 };
  return {
    required: true,
    minimumDistance: 23,
    minimumValidPairs: mediaType === 'video' ? 4 : 1,
    minimumDistinctPairRatio: mediaType === 'video' ? 0.7 : 1
  };
};

export const summarizeMetaSanitizerPHash = ({ beforeSamples = [], afterSamples = [], strength = 'standard', mediaType = 'image' } = {}) => {
  const policy = getMetaSanitizerPHashPolicy(strength, mediaType);
  const afterByFraction = new Map(afterSamples.map(sample => [String(sample.fraction ?? 'image'), sample]));
  const samples = beforeSamples.map(before => {
    const key = String(before.fraction ?? 'image');
    const after = afterByFraction.get(key);
    const distance = after ? metaSanitizerPHashDistance(before.hash, after.hash) : null;
    return {
      fraction: before.fraction ?? null,
      timeSeconds: before.timeSeconds ?? null,
      before: before.hash || '',
      after: after?.hash || '',
      distance,
      normalizedDistance: Number.isInteger(distance) ? Number((distance / META_SANITIZER_PHASH_BITS).toFixed(6)) : null,
      distinct: Number.isInteger(distance) ? distance >= policy.minimumDistance : false
    };
  }).filter(sample => Number.isInteger(sample.distance));
  const distances = samples.map(sample => sample.distance).sort((a, b) => a - b);
  const distinctCount = samples.filter(sample => sample.distinct).length;
  const distinctPairRatio = samples.length ? distinctCount / samples.length : 0;
  const targetMet = samples.length >= policy.minimumValidPairs
    && (!policy.required || (distinctPairRatio >= policy.minimumDistinctPairRatio && median(distances) >= policy.minimumDistance));
  return {
    algorithm: META_SANITIZER_PHASH_ALGORITHM,
    bits: META_SANITIZER_PHASH_BITS,
    status: samples.length ? 'ok' : 'unavailable',
    policy,
    validPairs: samples.length,
    samples,
    summary: distances.length ? {
      minimum: distances[0],
      median: median(distances),
      maximum: distances[distances.length - 1],
      distinctPairRatio: Number(distinctPairRatio.toFixed(4))
    } : null,
    targetMet
  };
};

const PROCESS_PROGRESS_LINE = /^(?:frame\s*=|fps\s*=|q\s*=|size\s*=|Lsize\s*=|time\s*=|bitrate\s*=|dup\s*=|drop\s*=|speed\s*=|out_time(?:_ms|_us)?\s*=|progress\s*=|total_size\s*=|stream_\d+_\d+_q\s*=)/i;
const PROCESS_METADATA_LINE = /^(?:Metadata:|handler_name\s*:|vendor_id\s*:|encoder\s*:)/i;
const PROCESS_ERROR_LINE = /(?:error|failed|failure|invalid|unable|denied|not found|no such|unsupported|cannot|could not|killed|terminated|out of memory|conversion failed)/i;

export const compactNativeProcessFailure = ({
  stderr = '',
  stdout = '',
  toolLabel = 'process',
  code = null,
  signal = '',
} = {}) => {
  const raw = `${stderr || ''}\n${stdout || ''}`.replace(/\r/g, '\n');
  const lines = raw.split('\n').map(line => line.trim()).filter(Boolean);
  const progressSeen = lines.some(line => PROCESS_PROGRESS_LINE.test(line));
  const diagnostics = lines.filter(line => !PROCESS_PROGRESS_LINE.test(line) && !PROCESS_METADATA_LINE.test(line));
  const errorLines = diagnostics.filter(line => PROCESS_ERROR_LINE.test(line));
  const exitDetail = signal
    ? `signal ${signal}`
    : code !== null && code !== undefined && Number.isFinite(Number(code)) ? `exit code ${code}` : 'an unknown exit status';

  if (errorLines.length > 0) {
    return `${errorLines.slice(-4).join('\n')}\n${toolLabel} ended with ${exitDetail}.`;
  }
  if (!progressSeen && diagnostics.length > 0) {
    return `${diagnostics.slice(-3).join('\n')}\n${toolLabel} ended with ${exitDetail}.`;
  }
  if (progressSeen) {
    return `${toolLabel} stopped before completion (${exitDetail}). The render may have been interrupted or the PC may have run out of available resources.`;
  }
  return `${toolLabel} failed with ${exitDetail}.`;
};

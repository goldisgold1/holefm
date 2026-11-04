// JSON encoding for the HTTP RPC bridge that keeps the values Electron's IPC
// (structured clone) preserves but plain JSON loses: undefined, Date, binary
// data and non-finite numbers. Handlers rely on `undefined` arguments so their
// default parameters still apply when the renderer omits an optional value.

const UNDEFINED = '__tos_undefined'
const DATE = '__tos_date'
const BYTES = '__tos_bytes'
const NUMBER = '__tos_number'

// Node's Buffer when present (server), otherwise the browser's btoa/atob.
type NodeBuffer = { from(input: Uint8Array | string, encoding?: string): Uint8Array & { toString(encoding: string): string } }
const NodeBufferClass = (globalThis as { Buffer?: NodeBuffer }).Buffer

function toBase64(bytes: Uint8Array): string {
  if (NodeBufferClass) return NodeBufferClass.from(bytes).toString('base64')
  let binary = ''
  for (const byte of bytes) binary += String.fromCharCode(byte)
  return btoa(binary)
}

function fromBase64(value: string): Uint8Array {
  if (NodeBufferClass) return new Uint8Array(NodeBufferClass.from(value, 'base64'))
  const binary = atob(value)
  return Uint8Array.from(binary, (character) => character.charCodeAt(0))
}

export function encodeWire(value: unknown): string {
  return JSON.stringify(value, function replacer(this: Record<string, unknown>, key: string, item: unknown) {
    const original = this[key]
    if (original === undefined && key !== '') return { [UNDEFINED]: 1 }
    if (original instanceof Date) return { [DATE]: Number.isNaN(original.getTime()) ? null : original.toISOString() }
    if (original instanceof Uint8Array) return { [BYTES]: toBase64(original) }
    if (typeof original === 'number' && !Number.isFinite(original)) return { [NUMBER]: String(original) }
    return item
  })
}

export function decodeWire<T = unknown>(text: string): T {
  if (!text) return undefined as T
  return JSON.parse(text, (_key, item: unknown) => {
    if (!item || typeof item !== 'object' || Array.isArray(item)) return item
    const record = item as Record<string, unknown>
    const keys = Object.keys(record)
    if (keys.length !== 1) return item
    if (UNDEFINED in record) return undefined
    if (DATE in record) return record[DATE] === null ? new Date(Number.NaN) : new Date(String(record[DATE]))
    if (BYTES in record) return fromBase64(String(record[BYTES]))
    if (NUMBER in record) return Number(record[NUMBER])
    return item
  }) as T
}

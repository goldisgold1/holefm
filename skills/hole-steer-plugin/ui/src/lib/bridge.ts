import { useEffect, useMemo, useRef, useState } from 'react';
import {
  App,
  applyDocumentTheme,
  applyHostStyleVariables,
} from '@modelcontextprotocol/ext-apps';

export type WorkspaceKey =
  | 'birdseye'
  | 'persona_visits'
  | 'profile_grid'
  | 'bridge_page'
  | 'model_birth'
  | 'stage_a';

export interface MediaReq {
  key: string;
  url: string;
  kind?: 'dash' | 'bridge';
  w?: number;
}

export interface SelectionItem {
  id: string;
  kind: string;
  title: string;
  subtitle?: string;
  thumbUrl?: string;
  workspace: WorkspaceKey;
  payload?: Record<string, unknown>;
}

export interface ViewProps {
  initialData?: any;
  initialArgs?: any;
  activeModel?: string;
  onModelChange?: (model: string) => void;
  addSelection: (item: SelectionItem) => void;
  selectedIds: Set<string>;
  toast: (msg: string) => void;
}

export interface ToolEnvelope {
  workspace?: WorkspaceKey;
  initial_args?: Record<string, unknown>;
  data?: any;
}

export interface HostCapabilitiesState {
  connected: boolean;
  canMessage: boolean;
  canUpdateContext: boolean;
  canCallTools: boolean;
  canOpenLinks: boolean;
  theme: 'light' | 'dark';
}

export interface BridgeSnapshot {
  capabilities: HostCapabilitiesState;
  lastToolInput: Record<string, unknown> | null;
  lastEnvelope: ToolEnvelope | null;
  loadingToolInput: boolean;
}

const VALID_WORKSPACES = new Set<WorkspaceKey>([
  'birdseye',
  'persona_visits',
  'profile_grid',
  'bridge_page',
  'model_birth',
  'stage_a',
]);

export function isWorkspaceKey(val: unknown): val is WorkspaceKey {
  return typeof val === 'string' && VALID_WORKSPACES.has(val as WorkspaceKey);
}

let appInstance: App | null = null;
let connectPromise: Promise<void> | null = null;

const mediaCache = new Map<string, string>();
const inflightMedia = new Map<string, Promise<string | undefined>>();

let snapshot: BridgeSnapshot = {
  capabilities: {
    connected: false,
    canMessage: false,
    canUpdateContext: false,
    canCallTools: false,
    canOpenLinks: false,
    theme:
      typeof window !== 'undefined' &&
      window.matchMedia?.('(prefers-color-scheme: dark)').matches
        ? 'dark'
        : 'light',
  },
  lastToolInput: null,
  lastEnvelope: null,
  loadingToolInput: false,
};

const listeners = new Set<() => void>();

function emitSnapshot() {
  for (const fn of listeners) {
    try {
      fn();
    } catch {
      // ignore subscriber errors
    }
  }
}

function applyThemeAndStyles(ctx: any) {
  if (!ctx) return;
  const theme = ctx.theme === 'dark' ? 'dark' : ctx.theme === 'light' ? 'light' : undefined;
  if (theme) {
    try {
      applyDocumentTheme(theme);
    } catch {
      // ignore
    }
    if (typeof document !== 'undefined') {
      document.documentElement.dataset.theme = theme;
    }
    snapshot = {
      ...snapshot,
      capabilities: { ...snapshot.capabilities, theme },
    };
  }
  if (ctx.styles?.variables) {
    try {
      applyHostStyleVariables(ctx.styles.variables);
    } catch {
      // ignore
    }
  }
}

function parseEnvelope(result: any): ToolEnvelope | null {
  if (!result || typeof result !== 'object') return null;
  let structured = result.structuredContent;
  if (!structured && Array.isArray(result.content)) {
    const textBlock = result.content.find(
      (c: any) => c && c.type === 'text' && typeof c.text === 'string'
    );
    if (textBlock) {
      try {
        structured = JSON.parse(textBlock.text);
      } catch {
        // plain text content, not JSON
      }
    }
  }
  if (!structured || typeof structured !== 'object') return null;
  const env: ToolEnvelope = {
    workspace: isWorkspaceKey(structured.workspace) ? structured.workspace : undefined,
    initial_args:
      structured.initial_args && typeof structured.initial_args === 'object'
        ? structured.initial_args
        : undefined,
    data: structured.data !== undefined ? structured.data : structured,
  };
  return env;
}

function refreshCapabilities(app: App, connected: boolean) {
  let caps: any = {};
  try {
    caps = app.getHostCapabilities?.() ?? {};
  } catch {
    caps = {};
  }
  snapshot = {
    ...snapshot,
    capabilities: {
      ...snapshot.capabilities,
      connected,
      canMessage: Boolean(caps?.message),
      canUpdateContext: Boolean(caps?.updateModelContext),
      canCallTools: Boolean(caps?.serverTools ?? connected),
      canOpenLinks: Boolean(caps?.openLinks),
    },
  };
}

export function ensureBridgeConnected(): Promise<void> {
  if (connectPromise) return connectPromise;

  if (typeof document !== 'undefined' && !document.documentElement.dataset.theme) {
    document.documentElement.dataset.theme = snapshot.capabilities.theme;
  }

  const app = new App({ name: 'hole-steer', version: '1.0.0' }, {});
  appInstance = app;

  // Register handlers BEFORE connect() per SEP-1865 lifecycle
  app.ontoolinput = (params: any) => {
    const args =
      params && typeof params === 'object' && params.arguments
        ? params.arguments
        : params ?? {};
    snapshot = {
      ...snapshot,
      lastToolInput: args,
      loadingToolInput: true,
    };
    emitSnapshot();
  };

  app.ontoolresult = (result: any) => {
    const env = parseEnvelope(result);
    snapshot = {
      ...snapshot,
      lastEnvelope: env ?? snapshot.lastEnvelope,
      loadingToolInput: false,
    };
    emitSnapshot();
  };

  app.onhostcontextchanged = (ctx: any) => {
    applyThemeAndStyles(ctx);
    emitSnapshot();
  };

  connectPromise = (async () => {
    try {
      await app.connect();
      const ctx = app.getHostContext?.();
      applyThemeAndStyles(ctx);
      refreshCapabilities(app, true);
      emitSnapshot();
    } catch (err) {
      // Allow standalone browser / Playwright preview even if host connect times out
      refreshCapabilities(app, false);
      emitSnapshot();
      console.warn('[hole-steer] MCP App connect warning:', err);
    }
  })();

  return connectPromise;
}

export function getBridgeSnapshot(): BridgeSnapshot {
  return snapshot;
}

export function useBridgeSnapshot(): BridgeSnapshot {
  const [state, setState] = useState<BridgeSnapshot>(() => snapshot);

  useEffect(() => {
    const onChange = () => setState(snapshot);
    listeners.add(onChange);
    void ensureBridgeConnected();
    return () => {
      listeners.delete(onChange);
    };
  }, []);

  return state;
}

export function getCapabilities(): HostCapabilitiesState {
  return snapshot.capabilities;
}

export function useBridgeCapabilities(): HostCapabilitiesState {
  return useBridgeSnapshot().capabilities;
}

export async function callAppTool<T = any>(
  name: string,
  args: Record<string, unknown> = {}
): Promise<T> {
  await ensureBridgeConnected();
  if (!appInstance) {
    throw new Error('MCP App bridge is not initialized');
  }
  const res: any = await appInstance.callServerTool({
    name,
    arguments: args,
  });

  if (res?.isError) {
    const msg =
      Array.isArray(res.content) && res.content[0]?.text
        ? String(res.content[0].text)
        : `Tool ${name} returned an error`;
    throw new Error(msg);
  }

  if (res?.structuredContent !== undefined) {
    return res.structuredContent as T;
  }

  if (Array.isArray(res?.content)) {
    const textBlock = res.content.find(
      (c: any) => c && c.type === 'text' && typeof c.text === 'string'
    );
    if (textBlock) {
      try {
        return JSON.parse(textBlock.text) as T;
      } catch {
        return { text: textBlock.text } as unknown as T;
      }
    }
  }

  return res as T;
}

function mediaCacheKey(item: MediaReq): string {
  return `${item.kind ?? 'dash'}|${item.w ?? 360}|${item.url}`;
}

export async function fetchMediaBatch(
  items: MediaReq[]
): Promise<Record<string, string>> {
  const out: Record<string, string> = {};
  if (!items || items.length === 0) return out;

  const missingByCacheKey = new Map<string, MediaReq[]>();
  const waitPromises: Array<Promise<void>> = [];

  for (const item of items) {
    if (!item?.key || !item?.url) continue;
    if (item.url.startsWith('data:') || item.url.startsWith('blob:')) {
      out[item.key] = item.url;
      continue;
    }
    const ck = mediaCacheKey(item);
    const cached = mediaCache.get(ck);
    if (cached) {
      out[item.key] = cached;
      continue;
    }
    const pending = inflightMedia.get(ck);
    if (pending) {
      waitPromises.push(
        pending.then((val) => {
          if (val) out[item.key] = val;
        })
      );
      continue;
    }
    const list = missingByCacheKey.get(ck);
    if (list) {
      list.push(item);
    } else {
      missingByCacheKey.set(ck, [item]);
    }
  }

  const uniqueMissing = Array.from(missingByCacheKey.entries()).map(([ck, group]) => ({
    ck,
    rep: group[0],
    group,
  }));

  const CHUNK_SIZE = 16;
  const chunks: typeof uniqueMissing[] = [];
  for (let i = 0; i < uniqueMissing.length; i += CHUNK_SIZE) {
    chunks.push(uniqueMissing.slice(i, i + CHUNK_SIZE));
  }

  // Register inflight promises for deduplication across concurrent renders
  const resolvers = new Map<string, (val: string | undefined) => void>();
  for (const entry of uniqueMissing) {
    const p = new Promise<string | undefined>((resolve) => {
      resolvers.set(entry.ck, resolve);
    });
    inflightMedia.set(entry.ck, p);
  }

  await Promise.all([
    ...waitPromises,
    ...chunks.map(async (chunk) => {
      try {
        const reqItems = chunk.map((entry, idx) => ({
          key: `k${idx}`,
          url: entry.rep.url,
          kind: entry.rep.kind ?? 'dash',
          w: entry.rep.w ?? 360,
        }));
        const res = await callAppTool<{ items?: Record<string, string> }>(
          'app_fetch_media_batch',
          { items: reqItems }
        );
        const returned = res?.items ?? {};
        chunk.forEach((entry, idx) => {
          const dataUrl = returned[`k${idx}`];
          if (dataUrl && typeof dataUrl === 'string') {
            mediaCache.set(entry.ck, dataUrl);
            for (const g of entry.group) {
              out[g.key] = dataUrl;
            }
            resolvers.get(entry.ck)?.(dataUrl);
          } else {
            resolvers.get(entry.ck)?.(undefined);
          }
          inflightMedia.delete(entry.ck);
        });
      } catch {
        chunk.forEach((entry) => {
          resolvers.get(entry.ck)?.(undefined);
          inflightMedia.delete(entry.ck);
        });
      }
    }),
  ]);

  return out;
}

export function useMediaUrls(items: MediaReq[]): Record<string, string> {
  const sig = useMemo(
    () =>
      items
        .filter((i) => i && i.key && i.url)
        .map((i) => `${i.key}=${i.kind ?? 'dash'}:${i.w ?? 360}:${i.url}`)
        .join('|'),
    [items]
  );

  const itemsRef = useRef<MediaReq[]>(items);
  itemsRef.current = items;

  const [urls, setUrls] = useState<Record<string, string>>(() => {
    const init: Record<string, string> = {};
    for (const item of items) {
      if (!item?.key || !item?.url) continue;
      if (item.url.startsWith('data:') || item.url.startsWith('blob:')) {
        init[item.key] = item.url;
      } else {
        const cached = mediaCache.get(mediaCacheKey(item));
        if (cached) init[item.key] = cached;
      }
    }
    return init;
  });

  useEffect(() => {
    let cancelled = false;
    const current = itemsRef.current.filter((i) => i && i.key && i.url);
    if (current.length === 0) {
      setUrls({});
      return;
    }

    const immediate: Record<string, string> = {};
    let hasMissing = false;
    for (const item of current) {
      if (item.url.startsWith('data:') || item.url.startsWith('blob:')) {
        immediate[item.key] = item.url;
      } else {
        const cached = mediaCache.get(mediaCacheKey(item));
        if (cached) {
          immediate[item.key] = cached;
        } else {
          hasMissing = true;
        }
      }
    }
    setUrls((prev) => ({ ...prev, ...immediate }));

    if (!hasMissing) return;

    void fetchMediaBatch(current).then((fetched) => {
      if (cancelled) return;
      setUrls((prev) => ({ ...prev, ...fetched }));
    });

    return () => {
      cancelled = true;
    };
  }, [sig]);

  return urls;
}

export async function sendToAgent(
  summaryText: string,
  payload?: unknown
): Promise<{ ok: boolean; mode: 'message' | 'context' | 'none'; error?: string }> {
  await ensureBridgeConnected();
  if (!appInstance) {
    return { ok: false, mode: 'none', error: 'Bridge not connected' };
  }

  let caps: any = {};
  try {
    caps = appInstance.getHostCapabilities?.() ?? {};
  } catch {
    caps = {};
  }

  const canContext = Boolean(caps?.updateModelContext);
  const canMessage = Boolean(caps?.message);

  if (!canContext && !canMessage) {
    return {
      ok: false,
      mode: 'none',
      error: 'Host surface has no conversation context (open in Side Pane to co-steer)',
    };
  }

  const contextBody =
    payload !== undefined
      ? `${summaryText}\n\n\`\`\`json\n${JSON.stringify(payload, null, 2)}\n\`\`\``
      : summaryText;

  try {
    if (canContext) {
      await appInstance.updateModelContext({
        content: [{ type: 'text', text: contextBody }],
      });
    }
    if (canMessage) {
      await appInstance.sendMessage({
        role: 'user',
        content: [{ type: 'text', text: summaryText }],
      });
      return { ok: true, mode: 'message' };
    }
    return { ok: true, mode: 'context' };
  } catch (err: any) {
    return {
      ok: false,
      mode: 'none',
      error: err?.message ? String(err.message) : 'Failed to send to agent',
    };
  }
}

export async function openExternalLink(url: string): Promise<void> {
  await ensureBridgeConnected();
  if (!appInstance) return;
  try {
    const caps: any = appInstance.getHostCapabilities?.() ?? {};
    if (caps?.openLinks) {
      await appInstance.openLink({ url });
    }
  } catch {
    // ignore
  }
}

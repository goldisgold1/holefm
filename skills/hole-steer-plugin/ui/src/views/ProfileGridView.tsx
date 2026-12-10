import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  callAppTool,
  MediaReq,
  SelectionItem,
  useMediaUrls,
  ViewProps,
} from '../lib/bridge';
import { PersonaComparatorPanel } from '../components/PersonaComparatorPanel';

interface AccountSummary {
  id: string;
  handle: string;
  followers?: number | string;
  posts_count?: number | string;
}

interface HighlightItem {
  id: string;
  title: string;
  cover_url: string;
  slides_count?: number;
}

interface ProfileInfo {
  handle: string;
  name: string;
  avatar_url: string;
  bio: string;
  link_cta: string;
  followers?: number | string;
  following?: number | string;
  posts_count?: number | string;
  highlights: HighlightItem[];
}

interface SiblingMatch {
  account: string;
  handle: string;
  shortcode: string;
  match_by: string;
  in_test?: boolean;
}

interface GridTile {
  id: string;
  kind: 'reel' | 'carousel';
  shortcode?: string;
  thumb_url: string;
  caption?: string;
  posted_at?: string;
  views?: number;
  us_pct?: number;
  pvr_pct?: number;
  url?: string;
  archive_flagged?: boolean;
  archived_done?: boolean;
  in_test?: boolean;
  sibling_matches?: SiblingMatch[];
  isPreview?: boolean;
  previewSlot?: number;
  previewIndex?: number;
  carouselRef?: CarouselItem;
}

interface CarouselItem {
  job_id: string;
  slot_id?: string;
  source_code?: string;
  account?: string;
  custom?: boolean;
  intent?: string;
  title: string;
  slide_count: number;
  dup_count?: number;
  cover_url: string;
  slides: string[];
  state: string;
  caption: string;
  source: 'draft' | 'market';
  creator?: string;
  views?: number;
  likes?: number;
  comments?: number;
  outlier_x?: number;
  similarity?: number;
  similar?: boolean;
  recommended?: boolean;
  auto_queued?: boolean;
  premade?: boolean;
  post_status?: string;
  scheduled_for?: string;
  real_persona?: string;
  real_persona_short?: string;
  polish_label?: string;
  creator_bio?: string;
}

const DEFAULT_ACCOUNTS: AccountSummary[] = [
  { id: 'scarlett.isz.rose', handle: '@scarlett.isz.rose' },
  { id: 'scarlett.rose.i', handle: '@scarlett.rose.i' },
  { id: 'scarlett_2_rosie', handle: '@scarlett_2_rosie' },
];

function normHandle(h: string): string {
  const clean = (h || '').trim();
  if (!clean) return '';
  return clean.startsWith('@') ? clean : `@${clean}`;
}

function stripAt(h: string): string {
  return (h || '').trim().replace(/^@/, '');
}

function fmtCompact(n?: number | string): string {
  if (n === undefined || n === null || n === '') return '—';
  if (typeof n === 'string') return n;
  if (!Number.isFinite(n)) return '—';
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return String(Math.round(n));
}

function fmtPct(v?: number): string | null {
  if (v === undefined || v === null || !Number.isFinite(v)) return null;
  const pct = v <= 1 && v > 0 ? v * 100 : v;
  return `${pct.toFixed(pct >= 10 ? 0 : 1)}%`;
}

function fmtScheduled(raw?: string): string {
  const s = (raw || '').trim();
  if (!s) return '';
  const d = new Date(s);
  if (!Number.isNaN(d.getTime()) && /\d{4}-\d{2}-\d{2}/.test(s)) {
    const mon = d.toLocaleString('en-US', { month: 'short' });
    const day = d.getDate();
    const hh = String(d.getHours()).padStart(2, '0');
    const mm = String(d.getMinutes()).padStart(2, '0');
    return `${mon} ${day} ${hh}:${mm}`;
  }
  return s.length > 20 ? `${s.slice(0, 19)}…` : s;
}

function extractHighlights(raw: any): HighlightItem[] {
  const arr = Array.isArray(raw) ? raw : [];
  return arr.map((h: any, idx: number) => ({
    id: String(h?.id ?? h?.slug ?? `hl_${idx}`),
    title: String(h?.title ?? h?.label ?? h?.name ?? `Highlight ${idx + 1}`),
    cover_url: String(h?.cover_url ?? h?.cover ?? h?.thumb_url ?? h?.image ?? ''),
    slides_count: typeof h?.slides_count === 'number' ? h.slides_count : undefined,
  }));
}

function extractProfile(raw: any, fallbackAccount: string, activeModel = 'M1'): ProfileInfo {
  const p = raw?.profile ?? raw ?? {};
  const rawHandle = String(p?.handle ?? raw?.active_account ?? fallbackAccount ?? '').trim();
  const handle = rawHandle ? normHandle(rawHandle) : '';
  const isM1 = activeModel.toUpperCase() === 'M1';
  const defaultName = isM1 ? 'Scarlett Rose' : activeModel.toUpperCase() === 'M2' ? 'Vivian' : activeModel;
  return {
    handle,
    name: String(p?.name ?? p?.display_name ?? defaultName),
    avatar_url: String(p?.avatar_url ?? p?.avatar ?? p?.profile_pic ?? ''),
    bio: String(p?.bio ?? p?.biography ?? ''),
    link_cta: String(p?.link_cta ?? p?.external_url ?? p?.link ?? (isM1 ? 'scarlettroses.com' : '')),
    followers: p?.followers ?? p?.followers_count,
    following: p?.following ?? p?.following_count ?? (isM1 ? 142 : undefined),
    posts_count: p?.posts_count ?? p?.media_count,
    highlights: extractHighlights(p?.highlights ?? raw?.highlights),
  };
}

function extractGridItems(raw: any): GridTile[] {
  const arr = Array.isArray(raw?.grid_items)
    ? raw.grid_items
    : Array.isArray(raw?.posts)
      ? raw.posts
      : Array.isArray(raw?.items)
        ? raw.items
        : [];
  return arr.map((it: any, idx: number) => ({
    id: String(it?.id ?? it?.shortcode ?? `tile_${idx}`),
    kind: it?.kind === 'carousel' || it?.type === 'carousel' ? 'carousel' : 'reel',
    shortcode: it?.shortcode ? String(it.shortcode) : undefined,
    thumb_url: String(it?.thumb_url ?? it?.cover_url ?? it?.thumbnail ?? it?.image_url ?? ''),
    caption: it?.caption ? String(it.caption) : undefined,
    posted_at: it?.posted_at ? String(it.posted_at) : undefined,
    views: typeof it?.views === 'number' ? it.views : typeof it?.plays === 'number' ? it.plays : undefined,
    us_pct: typeof it?.us_pct === 'number' ? it.us_pct : undefined,
    pvr_pct: typeof it?.pvr_pct === 'number' ? it.pvr_pct : undefined,
    url: it?.url ? String(it.url) : undefined,
    archive_flagged: Boolean(it?.archive_flagged),
    archived_done: Boolean(it?.archived_done),
    in_test: Boolean(it?.in_test),
    sibling_matches: Array.isArray(it?.sibling_matches) ? it.sibling_matches : [],
  }));
}

function extractCarousels(raw: any, source: 'draft' | 'market'): CarouselItem[] {
  const arr = Array.isArray(raw) ? raw : [];
  const out: CarouselItem[] = [];
  for (let idx = 0; idx < arr.length; idx++) {
    const c = arr[idx];
    if (!c || typeof c !== 'object') continue;
    const rawSlides = Array.isArray(c?.our_slides) && c.our_slides.length > 0
      ? c.our_slides
      : Array.isArray(c?.slide_thumbs) && c.slide_thumbs.length > 0
        ? c.slide_thumbs
        : Array.isArray(c?.slides)
          ? c.slides
          : [];
    const slides = rawSlides
      .map((s: any) => (typeof s === 'string' ? s : String(s?.url ?? s?.thumb_url ?? '')))
      .filter((s: string) => s.length > 0);
    const cover_url = String(
      slides[0] ??
        c?.thumb_url ??
        c?.source_thumb_url ??
        c?.cover_url ??
        c?.first_slide_url ??
        ''
    );
    const slideCountRaw = Number(
      c?.slides_n ?? c?.slide_count ?? c?.slides_count ?? slides.length
    );
    const slide_count =
      Number.isFinite(slideCountRaw) && slideCountRaw > 0
        ? slideCountRaw
        : slides.length > 0
          ? slides.length
          : 1;
    if (source === 'market') {
      if (String(c?.thumb_source ?? '') === 'front_frame_fallback') continue;
      if (slide_count < 2) continue;
    }
    const creator = c?.creator
      ? String(c.creator)
      : c?.source_creator
        ? String(c.source_creator)
        : c?.handle
          ? String(c.handle)
          : undefined;
    const code = c?.code
      ? String(c.code)
      : c?.source_code
        ? String(c.source_code)
        : undefined;
    const rawTitle = String(
      c?.title ?? c?.preset_caption ?? c?.hook ?? c?.name ?? c?.caption ?? ''
    ).trim();
    const title =
      rawTitle ||
      (creator
        ? `${normHandle(creator)}${code ? ` · ${code}` : ''}`
        : String(c?.slot_id ?? c?.job_id ?? `Carousel #${idx + 1}`));
    out.push({
      job_id: String(c?.slot_id ?? c?.job_id ?? c?.code ?? c?.id ?? `${source}_${idx}`),
      slot_id: c?.slot_id ? String(c.slot_id) : undefined,
      source_code: code,
      account: c?.account ? String(c.account) : undefined,
      custom: Boolean(c?.custom),
      intent: c?.intent ? String(c.intent) : undefined,
      title,
      slide_count,
      dup_count: Math.max(1, Number(c?.dup_count ?? 1) || 1),
      cover_url,
      slides: slides.length > 0 ? slides : cover_url ? [cover_url] : [],
      state: String(c?.stage ?? c?.state ?? c?.status ?? (source === 'market' ? 'market' : 'draft')),
      caption: String(c?.caption ?? c?.preset_caption ?? c?.desc ?? ''),
      source,
      creator,
      views: typeof c?.views === 'number' && c.views > 0 ? c.views : undefined,
      likes: typeof c?.likes === 'number' ? c.likes : undefined,
      comments: typeof c?.comments === 'number' ? c.comments : undefined,
      outlier_x: typeof c?.outlier_x === 'number' ? c.outlier_x : typeof c?.x === 'number' ? c.x : undefined,
      similarity: typeof c?.similarity === 'number' ? c.similarity : undefined,
      similar: Boolean(c?.similar),
      recommended: Boolean(c?.recommended),
      auto_queued: Boolean(c?.auto_queued),
      premade: Boolean(c?.premade),
      post_status: c?.post_status ? String(c.post_status).toLowerCase() : undefined,
      scheduled_for: c?.scheduled_for ? String(c.scheduled_for) : undefined,
      real_persona: c?.real_persona ? String(c.real_persona) : undefined,
      real_persona_short: c?.real_persona_short ? String(c.real_persona_short) : undefined,
      polish_label: c?.polish_label ? String(c.polish_label) : undefined,
      creator_bio: c?.creator_bio ? String(c.creator_bio) : undefined,
    });
  }
  return out;
}

export function ProfileGridView({
  initialData,
  initialArgs,
  activeModel: activeModelProp,
  addSelection,
  selectedIds,
  toast,
}: ViewProps) {
  const activeModel = String(
    activeModelProp ?? initialArgs?.model ?? initialData?.model_id ?? 'M1'
  ).toUpperCase();
  const model = activeModel;
  const isM1 = activeModel === 'M1';
  const initialGridRaw = initialData?.profile_grid ?? initialData;
  const initialAcc = stripAt(
    String(initialArgs?.account ?? initialGridRaw?.active_account ?? (isM1 ? 'scarlett.isz.rose' : ''))
  );
  const initialRightTab =
    initialArgs?.tab === 'highlights' || initialArgs?.tab === 'bio'
      ? (initialArgs.tab as 'highlights' | 'bio')
      : 'carousels';

  const [account, setAccount] = useState<string>(initialAcc);
  const [accounts, setAccounts] = useState<AccountSummary[]>(() => {
    if (Array.isArray(initialGridRaw?.accounts)) {
      const list: AccountSummary[] = [];
      for (const a of initialGridRaw.accounts) {
        const id = stripAt(String(a?.id ?? a?.handle ?? ''));
        if (!id) continue;
        list.push({
          id,
          handle: normHandle(String(a?.handle ?? id)),
          followers: a?.followers,
          posts_count: a?.posts_count,
        });
      }
      if (list.length > 0 || !isM1) return list;
    }
    return isM1 ? DEFAULT_ACCOUNTS : [];
  });
  const [rightTab, setRightTab] = useState<'carousels' | 'highlights' | 'bio'>(initialRightTab);
  const [carouselFilter, setCarouselFilter] = useState<'draft' | 'market'>('draft');

  const [profile, setProfile] = useState<ProfileInfo>(() =>
    extractProfile(initialGridRaw, initialAcc, activeModel)
  );
  const [gridItems, setGridItems] = useState<GridTile[]>(() => extractGridItems(initialGridRaw));
  const mergeDraftAndQueue = useCallback((qObj: any): CarouselItem[] => {
    if (!qObj) return [];
    if (Array.isArray(qObj)) return extractCarousels(qObj, 'draft');
    const qArr = Array.isArray(qObj.queue) ? qObj.queue : [];
    const sArr = Array.isArray(qObj.slots) ? qObj.slots : [];
    const combinedRaw =
      qArr.length > 0 || sArr.length > 0
        ? [...qArr, ...sArr]
        : qObj.draft_carousels ??
          qObj.queued ??
          qObj.ready ??
          qObj.carousels ??
          qObj.items ??
          [];
    const parsed = extractCarousels(combinedRaw, 'draft');
    const seen = new Set<string>();
    return parsed.filter((it) => {
      const k = it.slot_id || it.job_id;
      if (seen.has(k)) return false;
      seen.add(k);
      return true;
    });
  }, []);

  const [draftCarousels, setDraftCarousels] = useState<CarouselItem[]>(() => {
    const rawC = initialData?.carousels ?? initialGridRaw?.draft_carousels;
    if (!rawC) return [];
    if (Array.isArray(rawC)) return extractCarousels(rawC, 'draft');
    const qArr = Array.isArray(rawC.queue) ? rawC.queue : [];
    const sArr = Array.isArray(rawC.slots) ? rawC.slots : [];
    const combined =
      qArr.length > 0 || sArr.length > 0
        ? [...qArr, ...sArr]
        : rawC.draft_carousels ?? rawC.queued ?? rawC.items ?? [];
    return extractCarousels(combined, 'draft');
  });
  const [marketCarousels, setMarketCarousels] = useState<CarouselItem[]>(() =>
    extractCarousels(initialData?.market_carousels ?? initialData?.carousels?.market, 'market')
  );
  const [activeSlideByJob, setActiveSlideByJob] = useState<Record<string, number>>({});
  const [marketDedup, setMarketDedup] = useState<boolean>(true);
  const [marketScope, setMarketScope] = useState<'all' | 'similar' | 'outliers'>('all');
  const [marketSort, setMarketSort] = useState<'best' | 'outlier' | 'likes' | 'sim'>('best');
  const [carouselIntent, setCarouselIntent] = useState<'link_taps' | 'reach'>('link_taps');
  const [marketQuery, setMarketQuery] = useState<string>('');
  const [marketPersona, setMarketPersona] = useState<string>('');
  const [marketOffset, setMarketOffset] = useState<number>(0);
  const [marketTotal, setMarketTotal] = useState<number>(0);
  const [marketDedupRemoved, setMarketDedupRemoved] = useState<number>(0);
  const MARKET_PAGE_SIZE = 48;

  // Live-synced editor states
  const [editName, setEditName] = useState<string>(profile.name);
  const [editBio, setEditBio] = useState<string>(profile.bio);
  const [editLinkCta, setEditLinkCta] = useState<string>(profile.link_cta);
  const [editHighlights, setEditHighlights] = useState<HighlightItem[]>(profile.highlights);

  // Real-Instagram 3x3 Simulator: multi-carousel top-stack + live Reel archive queue
  const [addedCarousels, setAddedCarousels] = useState<CarouselItem[]>([]);
  const [archivedCodes, setArchivedCodes] = useState<Set<string>>(() => {
    const s = new Set<string>();
    for (const g of extractGridItems(initialGridRaw)) {
      if (g.archive_flagged || g.archived_done) s.add(g.shortcode || g.id);
    }
    return s;
  });
  const [savedArchiveCodes, setSavedArchiveCodes] = useState<Set<string>>(() => {
    const s = new Set<string>();
    for (const g of extractGridItems(initialGridRaw)) {
      if (g.archive_flagged || g.archived_done) s.add(g.shortcode || g.id);
    }
    return s;
  });

  const [loading, setLoading] = useState<boolean>(false);
  const [savingBio, setSavingBio] = useState<boolean>(false);
  const [savingHighlights, setSavingHighlights] = useState<boolean>(false);
  const [savingArchive, setSavingArchive] = useState<boolean>(false);
  const [busyJobId, setBusyJobId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const applyGridPayload = useCallback((res: any, targetAcc: string) => {
    if (!res || typeof res !== 'object') return;
    let resolvedAcc = targetAcc;
    if (Array.isArray(res.accounts)) {
      const merged = new Map<string, AccountSummary>();
      if (activeModel === 'M1') {
        for (const a of DEFAULT_ACCOUNTS) merged.set(stripAt(a.id), a);
      }
      for (const a of res.accounts) {
        const id = stripAt(String(a?.id ?? a?.handle ?? ''));
        if (!id) continue;
        merged.set(id, {
          id,
          handle: normHandle(String(a?.handle ?? id)),
          followers: a?.followers,
          posts_count: a?.posts_count,
        });
      }
      const nextAccounts = Array.from(merged.values());
      setAccounts(nextAccounts);
      if (nextAccounts.length === 0) {
        resolvedAcc = '';
        setAccount('');
      } else if (!targetAcc || !nextAccounts.some((a) => stripAt(a.id) === stripAt(targetAcc))) {
        const serverActive = stripAt(String(res.active_account ?? ''));
        const pick =
          (serverActive && nextAccounts.some((a) => stripAt(a.id) === serverActive)
            ? serverActive
            : stripAt(nextAccounts[0].id)) || '';
        resolvedAcc = pick;
        if (pick !== stripAt(targetAcc)) {
          setAccount(pick);
        }
      }
    } else if (activeModel !== 'M1') {
      resolvedAcc = '';
      setAccounts([]);
      setAccount('');
    }
    const nextProf = extractProfile(res, resolvedAcc, activeModel);
    setProfile(nextProf);
    setEditName(nextProf.name);
    setEditBio(nextProf.bio);
    setEditLinkCta(nextProf.link_cta);
    setEditHighlights(nextProf.highlights);
    const parsedGrid = extractGridItems(res);
    setGridItems(parsedGrid);
    const serverArchived = new Set<string>();
    for (const g of parsedGrid) {
      if (g.archive_flagged || g.archived_done) {
        serverArchived.add(g.shortcode || g.id);
      }
    }
    if (Array.isArray(res.manual_archive_codes)) {
      for (const c of res.manual_archive_codes) serverArchived.add(String(c));
    }
    if (Array.isArray(res.archived_done_codes)) {
      for (const c of res.archived_done_codes) serverArchived.add(String(c));
    }
    setSavedArchiveCodes(serverArchived);
    setArchivedCodes((prev) => {
      const merged = new Set<string>(prev);
      serverArchived.forEach((c) => merged.add(c));
      return merged;
    });
    if (Array.isArray(res.draft_carousels)) {
      setDraftCarousels(extractCarousels(res.draft_carousels, 'draft'));
    }
    if (Array.isArray(res.try_stack)) {
      const hydrated: CarouselItem[] = res.try_stack
        .filter((it: any) => it && (it.job_id || it.source_code))
        .slice(0, 9)
        .map((it: any) => ({
          job_id: String(it.job_id || it.source_code),
          source: (it.source === 'draft' ? 'draft' : 'market') as 'draft' | 'market',
          source_code: String(it.source_code || it.job_id),
          creator: String(it.creator || ''),
          title: String(it.title || it.caption || it.source_code || it.job_id),
          caption: String(it.caption || it.title || ''),
          slide_count: Number(it.slide_count || 0),
          cover_url: String(it.cover_url || ''),
          slides: [],
        }));
      tryStackHydratedRef.current = false;
      setAddedCarousels(hydrated);
      setTimeout(() => {
        tryStackHydratedRef.current = true;
      }, 0);
    } else {
      tryStackHydratedRef.current = true;
    }
  }, [activeModel]);

  const loadAccountData = useCallback(
    async (
      targetAcc: string,
      opts?: { dedup?: boolean; q?: string; offset?: number }
    ) => {
      const useDedup = opts?.dedup ?? marketDedup;
      const useQ = opts?.q ?? marketQuery;
      const useOffset = opts?.offset ?? marketOffset;
      setLoading(true);
      setError(null);
      try {
        const [gridRes, carRes] = await Promise.allSettled([
          callAppTool<any>('app_get_profile_grid', { model, account: targetAcc }),
          callAppTool<any>('app_get_carousels', {
            model,
            market: 'both',
            dedup: useDedup ? '1' : '0',
            persona: marketPersona,
            q: useQ,
            limit: MARKET_PAGE_SIZE,
            offset: useOffset,
          }),
        ]);

        if (gridRes.status === 'fulfilled' && gridRes.value) {
          applyGridPayload(gridRes.value, targetAcc);
        } else if (gridRes.status === 'rejected') {
          setError(String(gridRes.reason?.message ?? gridRes.reason ?? 'Failed to load profile grid'));
        }

        if (carRes.status === 'fulfilled' && carRes.value) {
          const val = carRes.value;
          const qObj = val?.queued ?? val;
          const mObj = val?.market ?? val;
          const mergedQueued = mergeDraftAndQueue(qObj);
          setDraftCarousels(mergedQueued);
          const market = Array.isArray(mObj)
            ? mObj
            : mObj?.market_carousels ??
              mObj?.market ??
              mObj?.carousels ??
              mObj?.inspirations ??
              mObj?.items ??
              [];
          if (Array.isArray(market)) {
            const parsed = extractCarousels(market, 'market');
            setMarketCarousels(parsed);
            setMarketTotal(
              typeof mObj?.total === 'number' ? mObj.total : parsed.length
            );
            setMarketDedupRemoved(
              typeof mObj?.dedup_removed === 'number' ? mObj.dedup_removed : 0
            );
          }
        }
      } finally {
        setLoading(false);
      }
    },
    [applyGridPayload, mergeDraftAndQueue, model, marketDedup, marketPersona, marketQuery, marketOffset]
  );

  const prevModelRef = useRef<string>(activeModel);
  const tryStackHydratedRef = useRef<boolean>(false);
  useEffect(() => {
    if (prevModelRef.current !== activeModel) {
      prevModelRef.current = activeModel;
      tryStackHydratedRef.current = false;
      const nextIsM1 = activeModel === 'M1';
      const nextAcc = nextIsM1 ? 'scarlett.isz.rose' : '';
      setAccounts(nextIsM1 ? DEFAULT_ACCOUNTS : []);
      setAccount(nextAcc);
      setAddedCarousels([]);
      setArchivedCodes(new Set());
      setSavedArchiveCodes(new Set());
      setDraftCarousels([]);
      setGridItems([]);
      setProfile(extractProfile({}, nextAcc, activeModel));
    }
  }, [activeModel]);

  useEffect(() => {
    if (!tryStackHydratedRef.current) return;
    const t = setTimeout(() => {
      void callAppTool('app_carousel_action', {
        model: activeModel,
        account,
        action: 'save_try_stack',
        items: addedCarousels.map((c) => ({
          job_id: c.job_id,
          source: c.source,
          source_code: c.source_code || c.job_id,
          creator: c.creator || '',
          title: c.title,
          caption: c.caption,
          slide_count: c.slide_count || 0,
          cover_url: c.cover_url || '',
        })),
      }).catch(() => {});
    }, 500);
    return () => clearTimeout(t);
  }, [addedCarousels, activeModel, account]);

  useEffect(() => {
    if (initialArgs?.tab === 'highlights' || initialArgs?.tab === 'bio' || initialArgs?.tab === 'carousels') {
      setRightTab(initialArgs.tab as 'carousels' | 'highlights' | 'bio');
    }
  }, [initialArgs?.tab]);

  useEffect(() => {
    const raw = initialData?.profile_grid ?? initialData;
    if (raw && (raw.profile || raw.grid_items || Array.isArray(raw.accounts))) {
      applyGridPayload(raw, account);
    }
  }, [initialData, applyGridPayload]);

  useEffect(() => {
    void loadAccountData(account);
  }, [account, loadAccountData]);

  // Real IG 3x3 grid: new Carousels stack at top-left (#1..#9), archived Reels removed & rest shift up
  const tileKeyOf = (t: GridTile) => t.shortcode || t.id;

  const archivedTiles = useMemo<GridTile[]>(
    () => gridItems.filter((t) => archivedCodes.has(tileKeyOf(t))),
    [gridItems, archivedCodes]
  );

  const unsavedArchiveTiles = useMemo<GridTile[]>(
    () => archivedTiles.filter((t) => !savedArchiveCodes.has(tileKeyOf(t))),
    [archivedTiles, savedArchiveCodes]
  );

  const survivingLiveTiles = useMemo<GridTile[]>(
    () => gridItems.filter((t) => !archivedCodes.has(tileKeyOf(t))),
    [gridItems, archivedCodes]
  );

  const displayedGrid = useMemo<GridTile[]>(() => {
    const newTiles: GridTile[] = addedCarousels.map((c, idx) => ({
      id: `preview_${c.source}_${c.job_id}`,
      kind: 'carousel',
      thumb_url: c.cover_url,
      caption: c.title,
      isPreview: true,
      previewSlot: idx + 1,
      previewIndex: idx,
      carouselRef: c,
    }));
    return [...newTiles, ...survivingLiveTiles].slice(0, 9);
  }, [survivingLiveTiles, addedCarousels]);

  // Batch all media URLs via useMediaUrls
  const mediaReqs = useMemo<MediaReq[]>(() => {
    const list: MediaReq[] = [];
    if (profile.avatar_url) {
      list.push({ key: 'avatar', url: profile.avatar_url, kind: 'dash', w: 180 });
    }
    editHighlights.forEach((h, i) => {
      if (h.cover_url) {
        list.push({ key: `hl_${h.id}_${i}`, url: h.cover_url, kind: 'dash', w: 160 });
      }
    });
    const seenGridIds = new Set<string>();
    for (const t of [...displayedGrid, ...archivedTiles]) {
      if (t.thumb_url && !seenGridIds.has(t.id)) {
        seenGridIds.add(t.id);
        list.push({ key: `grid_${t.id}`, url: t.thumb_url, kind: 'dash', w: 360 });
      }
    }
    draftCarousels.forEach((c) => {
      if (c.cover_url) {
        list.push({ key: `car_d_${c.job_id}`, url: c.cover_url, kind: 'dash', w: 360 });
      }
      c.slides.slice(0, 3).forEach((sUrl, si) => {
        list.push({ key: `car_d_${c.job_id}_s${si}`, url: sUrl, kind: 'dash', w: 180 });
      });
    });
    marketCarousels.forEach((c) => {
      if (c.cover_url) {
        list.push({ key: `car_m_${c.job_id}`, url: c.cover_url, kind: 'dash', w: 360 });
      }
      c.slides.slice(0, 3).forEach((sUrl, si) => {
        list.push({ key: `car_m_${c.job_id}_s${si}`, url: sUrl, kind: 'dash', w: 180 });
      });
    });
    return list;
  }, [profile.avatar_url, editHighlights, displayedGrid, archivedTiles, draftCarousels, marketCarousels]);

  const mediaUrls = useMediaUrls(mediaReqs);

  const activeAccountMeta = accounts.find((a) => stripAt(a.id) === stripAt(account));

  const toggleAddCarousel = (c: CarouselItem) => {
    setAddedCarousels((prev) => {
      const idx = prev.findIndex((x) => x.source === c.source && x.job_id === c.job_id);
      if (idx >= 0) {
        return prev.filter((_, i) => i !== idx);
      }
      if (prev.length >= 9) {
        toast('Grid simulator holds up to 9 new Carousels — remove one first');
        return prev;
      }
      return [c, ...prev];
    });
  };

  const moveAddedCarousel = (idx: number, dir: -1 | 1) => {
    const target = idx + dir;
    setAddedCarousels((prev) => {
      if (target < 0 || target >= prev.length) return prev;
      const next = [...prev];
      const [moved] = next.splice(idx, 1);
      next.splice(target, 0, moved);
      return next;
    });
  };

  const removeAddedCarousel = (idx: number) => {
    setAddedCarousels((prev) => prev.filter((_, i) => i !== idx));
  };

  const archiveLiveTile = (t: GridTile) => {
    if (t.in_test) {
      toast('Locked: this Reel is inside an active Test read — do not archive yet');
      return;
    }
    const key = tileKeyOf(t);
    setArchivedCodes((prev) => {
      const next = new Set(prev);
      next.add(key);
      return next;
    });
  };

  const undoArchiveTile = async (t: GridTile) => {
    const key = tileKeyOf(t);
    setArchivedCodes((prev) => {
      const next = new Set(prev);
      next.delete(key);
      return next;
    });
    if (savedArchiveCodes.has(key)) {
      try {
        await callAppTool('app_carousel_action', {
          model,
          action: 'unarchive_flag',
          shortcode: t.shortcode || t.id,
        });
        setSavedArchiveCodes((prev) => {
          const next = new Set(prev);
          next.delete(key);
          return next;
        });
        toast(`Removed ${key} from Elle's Archive Queue`);
      } catch (err: any) {
        toast(`Unarchive sync failed: ${err?.message ?? err}`);
      }
    }
  };

  const handleSyncArchiveAllAccounts = async (tiles: GridTile[]) => {
    if (tiles.length === 0) return;
    setSavingArchive(true);
    try {
      const res: any = await callAppTool('app_carousel_action', {
        model,
        action: 'archive_flag_sync_all',
        account,
        handle: profile.handle,
        items: tiles.map((t) => ({
          shortcode: t.shortcode || t.id,
          url: t.url || '',
          kind: t.kind,
          account,
        })),
      });
      if (res && res.ok === false) {
        toast(`Sync-archive failed: ${res.error || 'Unknown error'}`);
        return;
      }
      const queuedList: any[] = Array.isArray(res?.queued) ? res.queued : [];
      const skippedList: any[] = Array.isArray(res?.skipped_in_test) ? res.skipped_in_test : [];
      const acctsHit: string[] = Array.isArray(res?.accounts_hit) ? res.accounts_hit : [];
      setSavedArchiveCodes((prev) => {
        const next = new Set(prev);
        for (const t of tiles) next.add(tileKeyOf(t));
        for (const q of queuedList) if (q?.shortcode) next.add(String(q.shortcode));
        return next;
      });
      const skipNote = skippedList.length > 0 ? ` (${skippedList.length} skipped: 🔒 Test)` : '';
      toast(
        `Sync-archived ${queuedList.length} match(es) across ${acctsHit.length || 1} account(s)${skipNote} ✓`
      );
    } catch (err: any) {
      toast(`Sync-archive failed: ${err?.message ?? err}`);
    } finally {
      setSavingArchive(false);
    }
  };

  const handleSaveArchiveFlags = async () => {
    if (unsavedArchiveTiles.length === 0) return;
    setSavingArchive(true);
    try {
      await callAppTool('app_carousel_action', {
        model,
        action: 'archive_flag',
        account,
        handle: profile.handle,
        items: unsavedArchiveTiles.map((t) => ({
          shortcode: t.shortcode || t.id,
          url: t.url || '',
          kind: t.kind,
          reason: `CEO grid archive (${normHandle(account)})`,
        })),
      });
      setSavedArchiveCodes((prev) => {
        const next = new Set(prev);
        for (const t of unsavedArchiveTiles) next.add(tileKeyOf(t));
        return next;
      });
      toast(`Queued ${unsavedArchiveTiles.length} post(s) for Elle to archive ✓`);
    } catch (err: any) {
      toast(`Archive queue failed: ${err?.message ?? err}`);
    } finally {
      setSavingArchive(false);
    }
  };

  const isPremadeMode = activeModel !== 'M1' && accounts.length === 0;
  const effectiveAccountHandle = isPremadeMode ? '' : normHandle(account);

  const allActiveAccountHandles = useMemo<string[]>(() => {
    if (accounts.length === 0) return [];
    const seen = new Set<string>();
    const out: string[] = [];
    for (const a of accounts) {
      const h = normHandle(a.handle || a.id);
      if (h && !seen.has(h.toLowerCase())) {
        seen.add(h.toLowerCase());
        out.push(h);
      }
    }
    return out;
  }, [accounts]);

  const handleCarouselAction = async (c: CarouselItem, action: 'approve' | 'queue') => {
    setBusyJobId(c.job_id);
    try {
      const targetAcct = isPremadeMode ? '' : normHandle(account);
      const payload =
        action === 'queue'
          ? {
              model: activeModel,
              account: targetAcct,
              action: 'queue',
              source_code: c.source_code || c.job_id,
              source_creator: c.creator || '',
              title: c.title,
              caption: c.caption,
              intent: carouselIntent,
            }
          : {
              model: activeModel,
              account:
                c.premade || !c.account
                  ? targetAcct
                  : normHandle(c.account),
              action: 'approve',
              slot_id: c.slot_id || c.job_id,
              job_id: c.job_id,
            };
      const res: any = await callAppTool('app_carousel_action', payload);
      if (res && res.ok === false) {
        toast(`Carousel action failed: ${res.error || 'Unknown error'}`);
        return;
      }
      if (res && (Array.isArray(res.queue) || Array.isArray(res.slots))) {
        setDraftCarousels(mergeDraftAndQueue(res));
      }
      toast(
        action === 'approve'
          ? `Approved "${c.title}" ✓`
          : targetAcct
            ? `Queued "${c.title}" for ${targetAcct} ✓`
            : `Queued "${c.title}" as Pre-made (${activeModel}) ✓`
      );
      if (action === 'queue') {
        void loadAccountData(account);
      }
    } catch (err: any) {
      toast(`Carousel action failed: ${err?.message ?? err}`);
    } finally {
      setBusyJobId(null);
    }
  };

  const handleQueueTryStack = async (allAccounts: boolean) => {
    if (addedCarousels.length === 0) return;
    setBusyJobId('__stack__');
    try {
      const targetAccts =
        allAccounts && allActiveAccountHandles.length > 0
          ? allActiveAccountHandles
          : [effectiveAccountHandle];
      const items: Array<Record<string, unknown>> = [];
      for (const acct of targetAccts) {
        for (const c of addedCarousels) {
          items.push({
            source_code: c.source_code || c.job_id,
            source_creator: c.creator || '',
            title: c.title,
            caption: c.caption,
            account: acct,
            intent: carouselIntent,
          });
        }
      }
      const res: any = await callAppTool('app_carousel_action', {
        model: activeModel,
        account: effectiveAccountHandle,
        action: 'queue_batch',
        intent: carouselIntent,
        items,
      });
      if (res && res.ok === false) {
        toast(`Queue stack failed: ${res.error || 'Unknown error'}`);
        return;
      }
      if (res && (Array.isArray(res.queue) || Array.isArray(res.slots))) {
        setDraftCarousels(mergeDraftAndQueue(res));
      }
      setRightTab('carousels');
      setCarouselFilter('draft');
      toast(
        allAccounts && allActiveAccountHandles.length > 0
          ? `Queued ${addedCarousels.length} carousel(s) across all ${targetAccts.length} accounts ✓`
          : effectiveAccountHandle
            ? `Queued ${addedCarousels.length} carousel(s) for ${effectiveAccountHandle} ✓`
            : `Queued ${addedCarousels.length} carousel(s) as Pre-made (${activeModel}) ✓`
      );
    } catch (err: any) {
      toast(`Queue stack failed: ${err?.message ?? err}`);
    } finally {
      setBusyJobId(null);
    }
  };

  const handleCopyCarouselAllAccounts = async (c: CarouselItem) => {
    setBusyJobId(c.job_id);
    try {
      const items = allActiveAccountHandles.map((acct) => ({
        source_code: c.source_code || c.job_id,
        source_creator: c.creator || '',
        title: c.title,
        caption: c.caption,
        account: acct,
        intent: c.intent || carouselIntent,
      }));
      const res: any = await callAppTool('app_carousel_action', {
        model,
        account: normHandle(account),
        action: 'queue_batch',
        intent: c.intent || carouselIntent,
        items,
      });
      if (res && res.ok === false) {
        toast(`Copy to all accounts failed: ${res.error || 'Unknown error'}`);
        return;
      }
      if (res && (Array.isArray(res.queue) || Array.isArray(res.slots))) {
        setDraftCarousels(mergeDraftAndQueue(res));
      }
      toast(`Copied "${c.title}" across all ${allActiveAccountHandles.length} accounts ✓`);
    } catch (err: any) {
      toast(`Copy to all accounts failed: ${err?.message ?? err}`);
    } finally {
      setBusyJobId(null);
    }
  };

  const handleCopyAllQueuedToAllAccounts = async () => {
    const candidates = draftCarousels.filter((c) => c.source_code || c.custom);
    if (candidates.length === 0) {
      toast('No queued carousels with source codes to copy');
      return;
    }
    setBusyJobId('__copy_all__');
    try {
      const items: Array<Record<string, unknown>> = [];
      for (const acct of allActiveAccountHandles) {
        for (const c of candidates) {
          items.push({
            source_code: c.source_code || c.job_id,
            source_creator: c.creator || '',
            title: c.title,
            caption: c.caption,
            account: acct,
            intent: c.intent || carouselIntent,
          });
        }
      }
      const res: any = await callAppTool('app_carousel_action', {
        model,
        account: normHandle(account),
        action: 'queue_batch',
        intent: carouselIntent,
        items,
      });
      if (res && res.ok === false) {
        toast(`Copy queue failed: ${res.error || 'Unknown error'}`);
        return;
      }
      if (res && (Array.isArray(res.queue) || Array.isArray(res.slots))) {
        setDraftCarousels(mergeDraftAndQueue(res));
      }
      toast(`Copied queue across all ${allActiveAccountHandles.length} accounts ✓`);
    } catch (err: any) {
      toast(`Copy queue failed: ${err?.message ?? err}`);
    } finally {
      setBusyJobId(null);
    }
  };

  const handleRemoveQueued = async (c: CarouselItem) => {
    setBusyJobId(c.job_id);
    try {
      const res: any = await callAppTool('app_carousel_action', {
        model,
        action: 'remove_queue',
        slot_id: c.slot_id || c.job_id,
        source_code: c.source_code || '',
      });
      if (res && res.ok === false) {
        toast(`Remove failed: ${res.error || 'Unknown error'}`);
        return;
      }
      if (res && (Array.isArray(res.queue) || Array.isArray(res.slots))) {
        setDraftCarousels(mergeDraftAndQueue(res));
      }
      toast(`Removed "${c.title}" from Queue`);
    } catch (err: any) {
      toast(`Remove failed: ${err?.message ?? err}`);
    } finally {
      setBusyJobId(null);
    }
  };

  const handleSaveBio = async () => {
    setSavingBio(true);
    try {
      await callAppTool('app_save_profile_bio', {
        model,
        account,
        handle: normHandle(account),
        name: editName,
        bio: editBio,
        link_cta: editLinkCta,
      });
      setProfile((prev) => ({
        ...prev,
        name: editName,
        bio: editBio,
        link_cta: editLinkCta,
      }));
      toast(`Bio & CTA saved live for ${effectiveAccountHandle || activeModel} ✓`);
    } catch (err: any) {
      toast(`Save Bio failed: ${err?.message ?? err}`);
    } finally {
      setSavingBio(false);
    }
  };

  const handleSaveHighlights = async () => {
    setSavingHighlights(true);
    try {
      await callAppTool('app_save_highlights', {
        model,
        account,
        highlights: editHighlights.map((h, idx) => ({
          id: h.id,
          title: h.title,
          cover_url: h.cover_url,
          order: idx,
        })),
      });
      setProfile((prev) => ({ ...prev, highlights: editHighlights }));
      toast(`Highlights saved live (${editHighlights.length} circles) ✓`);
    } catch (err: any) {
      toast(`Save Highlights failed: ${err?.message ?? err}`);
    } finally {
      setSavingHighlights(false);
    }
  };

  const moveHighlight = (idx: number, dir: -1 | 1) => {
    const target = idx + dir;
    if (target < 0 || target >= editHighlights.length) return;
    setEditHighlights((prev) => {
      const next = [...prev];
      const [moved] = next.splice(idx, 1);
      next.splice(target, 0, moved);
      return next;
    });
  };

  const addHighlight = () => {
    setEditHighlights((prev) => [
      ...prev,
      {
        id: `hl_new_${Date.now()}`,
        title: 'New',
        cover_url: '',
      },
    ]);
  };

  const removeHighlight = (idx: number) => {
    setEditHighlights((prev) => prev.filter((_, i) => i !== idx));
  };

  const handlePinGridPlan = () => {
    const addSig = addedCarousels.map((c) => c.job_id).join(',') || 'none';
    const archSig = Array.from(archivedCodes).sort().join(',') || 'none';
    const id = `grid_plan:${account}:${addSig}:${archSig}`;
    const item: SelectionItem = {
      id,
      kind: 'grid_plan',
      title: `IG Grid Plan · ${effectiveAccountHandle || `Pre-made (${activeModel})`} (+${addedCarousels.length} new, ${archivedTiles.length} archive)`,
      subtitle: `${carouselIntent === 'reach' ? 'Reach Test' : 'Link-Taps Grid'} · ${editHighlights.length} highlights · CTA: ${editLinkCta || 'none'}`,
      thumbUrl: addedCarousels[0]
        ? mediaUrls[`car_${addedCarousels[0].source === 'market' ? 'm' : 'd'}_${addedCarousels[0].job_id}`]
        : mediaUrls['avatar'],
      workspace: 'profile_grid',
      payload: {
        model,
        account,
        intent: carouselIntent,
        added_carousels: addedCarousels.map((c, idx) => ({
          order: idx + 1,
          job_id: c.job_id,
          source: c.source,
          title: c.title,
          creator: c.creator,
          outlier_x: c.outlier_x,
          similarity: c.similarity,
        })),
        archived_reels: archivedTiles.map((t) => ({
          shortcode: t.shortcode || t.id,
          url: t.url,
          views: t.views,
          us_pct: t.us_pct,
        })),
        bio: editBio,
        link_cta: editLinkCta,
        highlights: editHighlights.map((h) => h.title),
      },
    };
    addSelection(item);
    toast('Pinned IG Grid Plan to Co-Steer Tray');
  };

  const pinCarousel = (c: CarouselItem) => {
    const id = `carousel:${c.source}:${c.job_id}`;
    addSelection({
      id,
      kind: 'carousel',
      title: c.title,
      subtitle: `${carouselIntent === 'reach' ? 'Reach' : 'Link-Taps'} · ${c.slide_count} slides${c.outlier_x ? ` · ${c.outlier_x.toFixed(1)}x` : ''}${c.similarity ? ` · ${Math.round(c.similarity * 100)}% sim` : ''}`,
      thumbUrl: mediaUrls[`car_${c.source === 'market' ? 'm' : 'd'}_${c.job_id}`],
      workspace: 'profile_grid',
      payload: {
        model,
        account,
        intent: carouselIntent,
        job_id: c.job_id,
        source: c.source,
        slide_count: c.slide_count,
        outlier_x: c.outlier_x,
        similarity: c.similarity,
        likes: c.likes,
        state: c.state,
      },
    });
    toast(`Pinned "${c.title}" to Co-Steer Tray`);
  };

  const filteredMarketCarousels = useMemo<CarouselItem[]>(() => {
    const q = marketQuery.trim().toLowerCase();
    let list = marketCarousels.filter((c) => {
      if (marketScope === 'similar' && !(c.similar || (c.similarity ?? 0) >= 0.55)) {
        return false;
      }
      if (marketScope === 'outliers' && (c.outlier_x ?? 0) < 2.0) {
        return false;
      }
      if (q) {
        const hay = `${c.creator ?? ''} ${c.title} ${c.caption} ${c.job_id}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (marketSort === 'outlier') {
      list = [...list].sort((a, b) => (b.outlier_x ?? 0) - (a.outlier_x ?? 0));
    } else if (marketSort === 'likes') {
      list = [...list].sort((a, b) => (b.likes ?? b.views ?? 0) - (a.likes ?? a.views ?? 0));
    } else if (marketSort === 'sim') {
      list = [...list].sort((a, b) => (b.similarity ?? 0) - (a.similarity ?? 0));
    }
    return list;
  }, [marketCarousels, marketScope, marketSort, marketQuery]);

  const visibleCarousels = carouselFilter === 'draft' ? draftCarousels : filteredMarketCarousels;
  const planPinId = `grid_plan:${account}:${addedCarousels.map((c) => c.job_id).join(',') || 'none'}:${Array.from(archivedCodes).sort().join(',') || 'none'}`;

  return (
    <div className="hs-col" style={{ gap: 12 }}>
      {/* Top Toolbar */}
      <div className="hs-toolbar" style={{ justifyContent: 'space-between' }}>
        <div className="hs-row" style={{ gap: 8 }}>
          {accounts.length > 0 ? (
            <select
              aria-label="Instagram Account"
              className="select"
              style={{ width: 'auto', minWidth: 190, fontWeight: 600 }}
              value={account}
              onChange={(e) => {
                setAddedCarousels([]);
                setArchivedCodes(new Set());
                setSavedArchiveCodes(new Set());
                setAccount(e.target.value);
              }}
            >
              {accounts.map((a) => (
                <option key={a.id} value={stripAt(a.id)}>
                  {normHandle(a.handle)}
                  {a.followers ? ` (${fmtCompact(a.followers)})` : ''}
                </option>
              ))}
            </select>
          ) : (
            <span
              className="badge badge-warn"
              style={{ fontSize: 12, padding: '5px 10px', fontWeight: 600 }}
              title={`${activeModel} has no linked Instagram account yet — carousels queue as pre-made`}
            >
              Pre-made · Waiting for account
            </span>
          )}
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => void loadAccountData(account)}
            disabled={loading}
          >
            {loading ? 'Refreshing…' : '↻ Refresh'}
          </button>
          {addedCarousels.length > 0 && (
            <button
              type="button"
              className="btn btn-sm"
              style={{
                borderColor: 'var(--hs-warn)',
                color: 'var(--hs-warn)',
              }}
              onClick={() => setAddedCarousels([])}
            >
              ✕ Clear Added ({addedCarousels.length})
            </button>
          )}
          {archivedTiles.length > 0 && (
            <span className="badge badge-warn" style={{ fontSize: 11 }}>
              🗑 {archivedTiles.length} Archived
            </span>
          )}
        </div>

        <button
          type="button"
          className={`btn btn-sm ${selectedIds.has(planPinId) ? 'btn-success' : 'btn-primary'}`}
          onClick={handlePinGridPlan}
        >
          {selectedIds.has(planPinId) ? '✓ Pinned Grid Plan' : '+ Pin Grid Plan to Co-Steer Tray'}
        </button>
      </div>

      {error && <div className="banner-warn">⚠ {error}</div>}

      {/* Market Persona Comparator (Profile Half: Carousels · Highlights · Bio · Grid Cohesion) */}
      <PersonaComparatorPanel
        model={model}
        mode="profile"
        activePersonaFilter={marketPersona}
        onPersonaFilterChange={(pid) => {
          setMarketPersona(pid);
          setMarketOffset(0);
          if (pid) {
            setRightTab('carousels');
            setCarouselFilter('market');
          }
        }}
        onInspectCreator={(handle) => {
          setRightTab('carousels');
          setCarouselFilter('market');
          setMarketPersona('');
          setMarketQuery(handle);
          setMarketOffset(0);
        }}
        toast={toast}
        modelContextNote={`${editHighlights.length} highlights · ${draftCarousels.length} draft/pre-made carousels`}
      />

      {/* Main Split: iPhone IG Mockup (Left) + Tabbed Controls (Right) */}
      <div className="hs-studio-split">
        {/* Left: Realistic iPhone IG Profile Preview */}
        <div
          className="card"
          style={{
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            gap: 10,
            padding: 12,
          }}
        >
          <div
            className="hs-row"
            style={{ width: '100%', justifyContent: 'space-between', alignItems: 'center' }}
          >
            <span style={{ fontWeight: 700, fontSize: 12 }}>
              Live IG 3×3 Preview
            </span>
            <span className="hs-muted" style={{ fontSize: 10.5 }}>
              New → #1 · Archive Reels → shift up
            </span>
          </div>

          {/* iPhone Frame */}
          <div
            style={{
              width: '100%',
              maxWidth: 344,
              borderRadius: 28,
              border: '3px solid var(--hs-border-2)',
              background: 'var(--hs-bg)',
              overflow: 'hidden',
              boxShadow: '0 10px 28px rgba(0,0,0,0.12)',
            }}
          >
            {/* Status Bar */}
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                padding: '7px 16px 4px',
                fontSize: 11,
                fontWeight: 700,
                color: 'var(--hs-text)',
              }}
            >
              <span>9:41</span>
              <span
                style={{
                  width: 68,
                  height: 14,
                  borderRadius: 999,
                  background: 'var(--hs-text)',
                  opacity: 0.16,
                  display: 'inline-block',
                }}
              />
              <span style={{ fontSize: 10, opacity: 0.8 }}>5G ▮▮▮</span>
            </div>

            {/* IG Header */}
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                padding: '4px 14px 8px',
                borderBottom: '1px solid var(--hs-border)',
              }}
            >
              <span style={{ fontWeight: 700, fontSize: 13 }}>
                {profile.handle ? stripAt(profile.handle) : `${activeModel} · Pre-made`}
              </span>
              <span className="badge badge-accent" style={{ fontSize: 10 }}>
                {addedCarousels.length > 0 || archivedTiles.length > 0
                  ? `+${addedCarousels.length} New · -${archivedTiles.length} Arch`
                  : 'Live'}
              </span>
            </div>

            {/* Profile Info */}
            <div style={{ padding: '10px 12px 8px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
                {/* Avatar */}
                <div
                  style={{
                    width: 64,
                    height: 64,
                    borderRadius: '50%',
                    padding: 2,
                    background:
                      'linear-gradient(135deg, #f59e0b 0%, #ec4899 50%, #8b5cf6 100%)',
                    flexShrink: 0,
                  }}
                >
                  <div
                    style={{
                      width: '100%',
                      height: '100%',
                      borderRadius: '50%',
                      overflow: 'hidden',
                      background: 'var(--hs-bg-3)',
                      border: '2px solid var(--hs-bg)',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      fontWeight: 700,
                      fontSize: 18,
                      color: 'var(--hs-text-2)',
                    }}
                  >
                    {mediaUrls['avatar'] ? (
                      <img
                        src={mediaUrls['avatar']}
                        alt={editName}
                        style={{ width: '100%', height: '100%', objectFit: 'cover' }}
                      />
                    ) : (
                      (editName || 'S').slice(0, 1).toUpperCase()
                    )}
                  </div>
                </div>

                {/* Stats */}
                <div
                  style={{
                    display: 'grid',
                    gridTemplateColumns: 'repeat(3, 1fr)',
                    gap: 6,
                    flex: 1,
                    textAlign: 'center',
                  }}
                >
                  <div>
                    <div style={{ fontWeight: 700, fontSize: 13 }}>
                      {fmtCompact(profile.posts_count ?? activeAccountMeta?.posts_count ?? gridItems.length)}
                    </div>
                    <div style={{ fontSize: 10, color: 'var(--hs-text-2)' }}>Posts</div>
                  </div>
                  <div>
                    <div style={{ fontWeight: 700, fontSize: 13 }}>
                      {fmtCompact(profile.followers ?? activeAccountMeta?.followers)}
                    </div>
                    <div style={{ fontSize: 10, color: 'var(--hs-text-2)' }}>Followers</div>
                  </div>
                  <div>
                    <div style={{ fontWeight: 700, fontSize: 13 }}>
                      {fmtCompact(profile.following)}
                    </div>
                    <div style={{ fontSize: 10, color: 'var(--hs-text-2)' }}>Following</div>
                  </div>
                </div>
              </div>

              {/* Name & Bio */}
              <div style={{ marginTop: 8 }}>
                <div style={{ fontWeight: 700, fontSize: 12 }}>
                  {editName || (activeModel === 'M1' ? 'Scarlett Rose' : activeModel === 'M2' ? 'Vivian' : activeModel)}
                </div>
                <div
                  style={{
                    fontSize: 11.5,
                    color: 'var(--hs-text)',
                    whiteSpace: 'pre-wrap',
                    marginTop: 2,
                    lineHeight: 1.35,
                  }}
                >
                  {editBio || 'No bio set yet — edit in Bio & CTA tab.'}
                </div>
                {editLinkCta && (
                  <div style={{ marginTop: 5 }}>
                    <span
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: 4,
                        fontSize: 11,
                        fontWeight: 600,
                        color: 'var(--hs-accent)',
                        background: 'var(--hs-accent-bg)',
                        padding: '2px 8px',
                        borderRadius: 999,
                        maxWidth: '100%',
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                      }}
                    >
                      🔗 {editLinkCta}
                    </span>
                  </div>
                )}
              </div>

              {/* Highlight Circle Strip */}
              <div
                style={{
                  display: 'flex',
                  gap: 10,
                  overflowX: 'auto',
                  paddingTop: 10,
                  paddingBottom: 4,
                  scrollbarWidth: 'none',
                }}
              >
                {editHighlights.length === 0 ? (
                  <span className="hs-muted" style={{ fontSize: 11 }}>
                    No highlights configured
                  </span>
                ) : (
                  editHighlights.map((hl, idx) => {
                    const src = mediaUrls[`hl_${hl.id}_${idx}`];
                    return (
                      <div
                        key={`${hl.id}_${idx}`}
                        style={{
                          display: 'flex',
                          flexDirection: 'column',
                          alignItems: 'center',
                          gap: 3,
                          width: 52,
                          flexShrink: 0,
                        }}
                      >
                        <div
                          style={{
                            width: 46,
                            height: 46,
                            borderRadius: '50%',
                            border: '1.5px solid var(--hs-border-2)',
                            padding: 2,
                            background: 'var(--hs-bg)',
                          }}
                        >
                          <div
                            style={{
                              width: '100%',
                              height: '100%',
                              borderRadius: '50%',
                              overflow: 'hidden',
                              background: 'var(--hs-bg-3)',
                              display: 'flex',
                              alignItems: 'center',
                              justifyContent: 'center',
                              fontSize: 12,
                              color: 'var(--hs-text-2)',
                            }}
                          >
                            {src ? (
                              <img
                                src={src}
                                alt={hl.title}
                                style={{ width: '100%', height: '100%', objectFit: 'cover' }}
                              />
                            ) : (
                              '✦'
                            )}
                          </div>
                        </div>
                        <span
                          style={{
                            fontSize: 10,
                            color: 'var(--hs-text)',
                            maxWidth: 52,
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            whiteSpace: 'nowrap',
                            textAlign: 'center',
                          }}
                        >
                          {hl.title || 'Untitled'}
                        </span>
                      </div>
                    );
                  })
                )}
              </div>
            </div>

            {/* Grid Tab Divider */}
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: '1fr 1fr',
                borderTop: '1px solid var(--hs-border)',
                borderBottom: '1px solid var(--hs-border)',
                fontSize: 11,
                fontWeight: 600,
                textAlign: 'center',
              }}
            >
              <div
                style={{
                  padding: '6px 0',
                  borderBottom: '2px solid var(--hs-text)',
                  color: 'var(--hs-text)',
                }}
              >
                ▦ Grid (3×3)
              </div>
              <div style={{ padding: '6px 0', color: 'var(--hs-text-3)' }}>▶ Reels</div>
            </div>

            {/* Live 3x3 Profile Grid */}
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(3, minmax(0, 1fr))',
                gap: 2,
                background: 'var(--hs-border)',
              }}
            >
              {Array.from({ length: 9 }).map((_, idx) => {
                const tile = displayedGrid[idx];
                if (!tile) {
                  return (
                    <div
                      key={`empty_${idx}`}
                      style={{
                        aspectRatio: '4 / 5',
                        background: 'var(--hs-bg-2)',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        color: 'var(--hs-text-3)',
                        fontSize: 10,
                      }}
                    >
                      #{idx + 1}
                    </div>
                  );
                }
                const imgSrc = mediaUrls[`grid_${tile.id}`];
                const usTxt = fmtPct(tile.us_pct);
                return (
                  <div
                    key={tile.id}
                    style={{
                      position: 'relative',
                      aspectRatio: '4 / 5',
                      background: 'var(--hs-bg-3)',
                      overflow: 'hidden',
                      outline: tile.isPreview ? '2px solid var(--hs-accent)' : 'none',
                      outlineOffset: -2,
                    }}
                    title={tile.caption || `${tile.kind} #${idx + 1}`}
                  >
                    {imgSrc ? (
                      <img
                        src={imgSrc}
                        alt={tile.caption || `Grid tile ${idx + 1}`}
                        className="hs-thumb-img"
                      />
                    ) : (
                      <div className="hs-thumb-placeholder">
                        {tile.isPreview ? 'Preview' : `#${idx + 1}`}
                      </div>
                    )}

                    {/* Top corner badges & real-IG controls */}
                    <div
                      style={{
                        position: 'absolute',
                        top: 3,
                        left: 3,
                        right: 3,
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        gap: 2,
                      }}
                    >
                      {tile.isPreview ? (
                        <span className="hs-overlay-pill accent" style={{ fontSize: 9, padding: '1px 4px' }}>
                          NEW #{tile.previewSlot}
                        </span>
                      ) : (
                        <span
                          className="hs-overlay-pill"
                          style={{ padding: '1px 4px', fontSize: 9, pointerEvents: 'none' }}
                        >
                          {tile.kind === 'carousel' ? '❐' : '▶'}
                        </span>
                      )}

                      {tile.isPreview && typeof tile.previewIndex === 'number' ? (
                        <div style={{ display: 'flex', gap: 2 }}>
                          {tile.previewIndex > 0 && (
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                moveAddedCarousel(tile.previewIndex!, -1);
                              }}
                              title="Post later (move left)"
                              style={{
                                border: 'none',
                                borderRadius: 4,
                                background: 'rgba(15,23,42,0.82)',
                                color: '#fff',
                                fontSize: 9,
                                padding: '1px 4px',
                                cursor: 'pointer',
                              }}
                            >
                              ←
                            </button>
                          )}
                          {tile.previewIndex < addedCarousels.length - 1 && (
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                moveAddedCarousel(tile.previewIndex!, 1);
                              }}
                              title="Post earlier (move right)"
                              style={{
                                border: 'none',
                                borderRadius: 4,
                                background: 'rgba(15,23,42,0.82)',
                                color: '#fff',
                                fontSize: 9,
                                padding: '1px 4px',
                                cursor: 'pointer',
                              }}
                            >
                              →
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              removeAddedCarousel(tile.previewIndex!);
                            }}
                            title="Remove from grid preview"
                            style={{
                              border: 'none',
                              borderRadius: 4,
                              background: 'rgba(220,38,38,0.88)',
                              color: '#fff',
                              fontSize: 9,
                              fontWeight: 700,
                              padding: '1px 4px',
                              cursor: 'pointer',
                            }}
                          >
                            ✕
                          </button>
                        </div>
                      ) : tile.in_test ? (
                        <span
                          className="hs-overlay-pill"
                          title="Locked: inside an active Test read"
                          style={{ fontSize: 8.5, padding: '1px 4px', background: 'rgba(217,119,6,0.9)' }}
                        >
                          🔒 Test
                        </span>
                      ) : (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            archiveLiveTile(tile);
                          }}
                          title="Archive this post from the 3×3 grid (shifts rest up)"
                          style={{
                            border: 'none',
                            borderRadius: 4,
                            background: 'rgba(220, 38, 38, 0.92)',
                            color: '#fff',
                            fontSize: 9.5,
                            fontWeight: 700,
                            padding: '2px 6px',
                            cursor: 'pointer',
                            boxShadow: '0 1px 3px rgba(0,0,0,0.45)',
                          }}
                        >
                          Archive
                        </button>
                      )}
                    </div>

                    {/* Bottom views / US% */}
                    {(tile.views !== undefined || usTxt) && !tile.isPreview && (
                      <div
                        style={{
                          position: 'absolute',
                          left: 0,
                          right: 0,
                          bottom: 0,
                          padding: '10px 4px 3px',
                          background:
                            'linear-gradient(transparent, rgba(0,0,0,0.78))',
                          color: '#fff',
                          fontSize: 9.5,
                          fontWeight: 600,
                          display: 'flex',
                          justifyContent: 'space-between',
                          gap: 3,
                          pointerEvents: 'none',
                        }}
                      >
                        <span>{tile.views !== undefined ? `▶ ${fmtCompact(tile.views)}` : ''}</span>
                        {usTxt && (
                          <span
                            style={{
                              color:
                                typeof tile.us_pct === 'number' && tile.us_pct < 30
                                  ? '#fca5a5'
                                  : '#86efac',
                              fontWeight: 700,
                            }}
                          >
                            US {usTxt}
                          </span>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>

          {/* Always-visible Multi-Carousel Try Stack (0..9) */}
          <div
            style={{
              width: '100%',
              border: '1px solid var(--hs-border)',
              borderRadius: 'var(--hs-radius-sm)',
              padding: 8,
              background: 'var(--hs-bg)',
              display: 'flex',
              flexDirection: 'column',
              gap: 6,
            }}
          >
            <div
              className="hs-row"
              style={{ justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 4 }}
            >
              <span style={{ fontSize: 11.5, fontWeight: 700 }}>
                Multi-Try Stack ({addedCarousels.length}/9)
              </span>
              {addedCarousels.length > 0 ? (
                <div className="hs-row" style={{ gap: 4, flexWrap: 'wrap' }}>
                  <button
                    type="button"
                    className="btn btn-sm btn-primary"
                    disabled={busyJobId === '__stack__'}
                    onClick={() => void handleQueueTryStack(false)}
                    title={
                      effectiveAccountHandle
                        ? `Send all ${addedCarousels.length} Carousels to ${effectiveAccountHandle} Queue`
                        : `Send all ${addedCarousels.length} Carousels to ${activeModel} Pre-made Queue`
                    }
                  >
                    {busyJobId === '__stack__' ? 'Queuing…' : `Queue All (${addedCarousels.length})`}
                  </button>
                  {allActiveAccountHandles.length > 0 && (
                    <button
                      type="button"
                      className="btn btn-sm"
                      style={{ borderColor: 'var(--hs-accent)', color: 'var(--hs-accent)', fontWeight: 700 }}
                      disabled={busyJobId === '__stack__'}
                      onClick={() => void handleQueueTryStack(true)}
                      title={`Copy all ${addedCarousels.length} Carousels across all ${allActiveAccountHandles.length} accounts`}
                    >
                      Queue → All {allActiveAccountHandles.length} Accts
                    </button>
                  )}
                  <button
                    type="button"
                    className="btn btn-sm btn-ghost"
                    onClick={() => setAddedCarousels([])}
                  >
                    Clear
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  className="btn btn-sm btn-primary"
                  onClick={() => {
                    setRightTab('carousels');
                    document
                      .getElementById('carousels-panel')
                      ?.scrollIntoView({ behavior: 'smooth', block: 'start' });
                  }}
                >
                  ↓ Pick Carousels
                </button>
              )}
            </div>
            {addedCarousels.length === 0 ? (
              <div className="hs-muted" style={{ fontSize: 11 }}>
                Click <strong>+ Try on Grid</strong> on any 1–9 Carousels below to stack them at
                #1, #2, #3…
              </div>
            ) : (
              <div style={{ display: 'flex', gap: 6, overflowX: 'auto', paddingBottom: 2 }}>
                {addedCarousels.map((c, idx) => {
                  const thumb =
                    mediaUrls[`car_${c.source === 'market' ? 'm' : 'd'}_${c.job_id}`];
                  return (
                    <div
                      key={`${c.source}_${c.job_id}`}
                      style={{
                        width: 68,
                        flexShrink: 0,
                        border: '1px solid var(--hs-accent)',
                        borderRadius: 6,
                        overflow: 'hidden',
                        background: 'var(--hs-bg-2)',
                      }}
                    >
                      <div style={{ position: 'relative', aspectRatio: '4 / 5', background: 'var(--hs-bg-3)' }}>
                        {thumb && (
                          <img
                            src={thumb}
                            alt={c.title}
                            style={{ width: '100%', height: '100%', objectFit: 'cover' }}
                          />
                        )}
                        <span
                          className="hs-overlay-pill accent"
                          style={{ position: 'absolute', top: 2, left: 2, fontSize: 8.5, padding: '1px 4px' }}
                        >
                          #{idx + 1}
                        </span>
                      </div>
                      <div style={{ display: 'flex', justifyContent: 'space-between', padding: 2, gap: 2 }}>
                        <button
                          type="button"
                          className="btn btn-sm"
                          style={{ padding: '1px 4px', fontSize: 9 }}
                          disabled={idx === 0}
                          onClick={() => moveAddedCarousel(idx, -1)}
                        >
                          ←
                        </button>
                        <button
                          type="button"
                          className="btn btn-sm"
                          style={{ padding: '1px 4px', fontSize: 9 }}
                          disabled={idx === addedCarousels.length - 1}
                          onClick={() => moveAddedCarousel(idx, 1)}
                        >
                          →
                        </button>
                        <button
                          type="button"
                          className="btn btn-sm btn-ghost"
                          style={{ padding: '1px 4px', fontSize: 9, color: 'var(--hs-danger)' }}
                          onClick={() => removeAddedCarousel(idx)}
                        >
                          ✕
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Live Grid Posts — Quick Archive List */}
          {survivingLiveTiles.length > 0 && (
            <div
              style={{
                width: '100%',
                border: '1px solid var(--hs-border)',
                borderRadius: 'var(--hs-radius-sm)',
                padding: 8,
                background: 'var(--hs-bg)',
                display: 'flex',
                flexDirection: 'column',
                gap: 6,
              }}
            >
              <span style={{ fontSize: 11.5, fontWeight: 700 }}>
                Live Grid Posts ({survivingLiveTiles.length}) — Quick Archive
              </span>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 4, maxHeight: 165, overflowY: 'auto' }}>
                {survivingLiveTiles.slice(0, 12).map((t, idx) => {
                  const thumb = mediaUrls[`grid_${t.id}`];
                  const usTxt = fmtPct(t.us_pct);
                  return (
                    <div
                      key={t.id}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: 6,
                        padding: '4px 6px',
                        borderRadius: 6,
                        background: 'var(--hs-bg-2)',
                        fontSize: 11,
                      }}
                    >
                      <div
                        style={{
                          width: 24,
                          height: 30,
                          borderRadius: 4,
                          overflow: 'hidden',
                          background: 'var(--hs-bg-3)',
                          flexShrink: 0,
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'center',
                          fontSize: 9,
                          color: 'var(--hs-text-3)',
                        }}
                      >
                        {thumb ? (
                          <img
                            src={thumb}
                            alt={t.shortcode || `#${idx + 1}`}
                            style={{ width: '100%', height: '100%', objectFit: 'cover' }}
                          />
                        ) : (
                          `#${idx + 1}`
                        )}
                      </div>
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <div style={{ fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {t.shortcode || `${t.kind} #${idx + 1}`}
                          {(t.sibling_matches?.length ?? 0) > 0 && (
                            <span
                              style={{
                                marginLeft: 5,
                                fontSize: 9.5,
                                fontWeight: 700,
                                color: 'var(--hs-accent)',
                              }}
                              title={`Also live on: ${(t.sibling_matches || []).map((s) => `${s.handle} (${s.match_by})`).join(', ')}`}
                            >
                              ×{1 + (t.sibling_matches?.length ?? 0)} accts
                            </span>
                          )}
                        </div>
                        <div className="hs-muted" style={{ fontSize: 10 }}>
                          {t.views !== undefined ? `▶ ${fmtCompact(t.views)}` : t.kind}
                          {usTxt && (
                            <span
                              style={{
                                marginLeft: 5,
                                fontWeight: 700,
                                color:
                                  typeof t.us_pct === 'number' && t.us_pct < 30
                                    ? 'var(--hs-danger)'
                                    : 'var(--hs-success)',
                              }}
                            >
                              US {usTxt}
                            </span>
                          )}
                        </div>
                      </div>
                      {t.in_test ? (
                        <span className="badge badge-warn" style={{ fontSize: 10 }}>
                          🔒 Test
                        </span>
                      ) : (
                        <button
                          type="button"
                          className="btn btn-sm"
                          style={{
                            borderColor: 'rgba(220,38,38,0.6)',
                            color: '#dc2626',
                            fontWeight: 700,
                          }}
                          onClick={() => archiveLiveTile(t)}
                        >
                          Archive
                        </button>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {archivedTiles.length > 0 && (
            <div
              style={{
                width: '100%',
                border: '1px solid var(--hs-border)',
                borderRadius: 'var(--hs-radius-sm)',
                padding: 8,
                background: 'var(--hs-bg)',
                display: 'flex',
                flexDirection: 'column',
                gap: 6,
              }}
            >
              <div
                className="hs-row"
                style={{ justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 4 }}
              >
                <span style={{ fontSize: 11.5, fontWeight: 700 }}>
                  🗑 Archive Queue ({archivedTiles.length})
                </span>
                <div className="hs-row" style={{ gap: 4, flexWrap: 'wrap' }}>
                  {unsavedArchiveTiles.length > 0 && (
                    <button
                      type="button"
                      className="btn btn-sm btn-primary"
                      disabled={savingArchive}
                      onClick={() => void handleSaveArchiveFlags()}
                    >
                      {savingArchive
                        ? 'Saving…'
                        : `Queue ${unsavedArchiveTiles.length} (This Acct)`}
                    </button>
                  )}
                  <button
                    type="button"
                    className="btn btn-sm"
                    style={{ borderColor: 'var(--hs-accent)', color: 'var(--hs-accent)', fontWeight: 700 }}
                    disabled={savingArchive}
                    onClick={() => void handleSyncArchiveAllAccounts(archivedTiles)}
                    title="Fingerprint-match (visual dHash + creative digest) and queue archive across ALL Scarlett accounts (skips active Tests)"
                  >
                    {savingArchive ? 'Syncing…' : 'Sync All Accts (Fingerprint)'}
                  </button>
                </div>
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 4, maxHeight: 150, overflowY: 'auto' }}>
                {archivedTiles.map((t) => {
                  const key = tileKeyOf(t);
                  const isSaved = savedArchiveCodes.has(key);
                  const thumb = mediaUrls[`grid_${t.id}`];
                  const usTxt = fmtPct(t.us_pct);
                  return (
                    <div
                      key={t.id}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: 6,
                        padding: '4px 6px',
                        borderRadius: 6,
                        background: 'var(--hs-bg-2)',
                        fontSize: 11,
                      }}
                    >
                      <div
                        style={{
                          width: 26,
                          height: 32,
                          borderRadius: 4,
                          overflow: 'hidden',
                          background: 'var(--hs-bg-3)',
                          flexShrink: 0,
                        }}
                      >
                        {thumb && (
                          <img
                            src={thumb}
                            alt={key}
                            style={{ width: '100%', height: '100%', objectFit: 'cover' }}
                          />
                        )}
                      </div>
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <div style={{ fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {t.shortcode || t.id}
                        </div>
                        <div className="hs-muted" style={{ fontSize: 10 }}>
                          {t.views !== undefined ? `▶ ${fmtCompact(t.views)}` : t.kind}
                          {usTxt ? ` · US ${usTxt}` : ''}
                          {' · '}
                          {isSaved ? 'Queued for Elle ✓' : 'Local preview'}
                        </div>
                      </div>
                      <button
                        type="button"
                        className="btn btn-sm"
                        style={{ borderColor: 'var(--hs-accent)', color: 'var(--hs-accent)', fontSize: 10, padding: '2px 5px' }}
                        disabled={savingArchive}
                        onClick={() => void handleSyncArchiveAllAccounts([t])}
                        title="Fingerprint-match and archive this post across all accounts"
                      >
                        Sync All
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm btn-ghost"
                        onClick={() => void undoArchiveTile(t)}
                      >
                        Undo
                      </button>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>

        {/* Right: Tabbed Controls (Carousels / Highlights / Bio & CTA) */}
        <div className="card hs-col" style={{ gap: 10 }}>
          <div className="subtabs" style={{ marginBottom: 4 }}>
            <button
              type="button"
              className={`subtab ${rightTab === 'carousels' ? 'active' : ''}`}
              onClick={() => setRightTab('carousels')}
            >
              Carousels ({draftCarousels.length + marketCarousels.length})
            </button>
            <button
              type="button"
              className={`subtab ${rightTab === 'highlights' ? 'active' : ''}`}
              onClick={() => setRightTab('highlights')}
            >
              Highlights ({editHighlights.length})
            </button>
            <button
              type="button"
              className={`subtab ${rightTab === 'bio' ? 'active' : ''}`}
              onClick={() => setRightTab('bio')}
            >
              Bio &amp; CTA
            </button>
          </div>

          {/* TAB 1: CAROUSELS */}
          {rightTab === 'carousels' && (
            <div id="carousels-panel" className="hs-col" style={{ gap: 10 }}>
              <div className="hs-row" style={{ justifyContent: 'space-between' }}>
                <div className="hs-row" style={{ gap: 6, flexWrap: 'wrap' }}>
                  <button
                    type="button"
                    className={`hs-toggle ${carouselFilter === 'draft' ? 'on' : ''}`}
                    onClick={() => setCarouselFilter('draft')}
                  >
                    Queued / Draft ({draftCarousels.length})
                  </button>
                  <button
                    type="button"
                    className={`hs-toggle ${carouselFilter === 'market' ? 'on' : ''}`}
                    onClick={() => setCarouselFilter('market')}
                  >
                    Market Carousels ({marketTotal || marketCarousels.length})
                  </button>
                </div>
                <div className="hs-row" style={{ gap: 4 }}>
                  <button
                    type="button"
                    className={`hs-toggle ${carouselIntent === 'link_taps' ? 'on' : ''}`}
                    onClick={() => setCarouselIntent('link_taps')}
                    title="Carousels picked to shape the top 3×3 IG Grid for Link Taps"
                  >
                    Link-Taps Grid
                  </button>
                  <button
                    type="button"
                    className={`hs-toggle ${carouselIntent === 'reach' ? 'on' : ''}`}
                    onClick={() => setCarouselIntent('reach')}
                    title="Carousels picked for 7-day Reach / US% / PVR testing"
                  >
                    Reach Test
                  </button>
                </div>
              </div>

              {carouselFilter === 'draft' && draftCarousels.length > 0 && (
                <div className="hs-row" style={{ justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                  <span className="hs-muted" style={{ fontSize: 11 }}>
                    Showing {draftCarousels.length} queued &amp; ready carousels
                    {accounts.length > 0 ? ' across accounts' : ` (${activeModel} pre-made)`}
                  </span>
                  {allActiveAccountHandles.length > 0 && (
                    <button
                      type="button"
                      className="btn btn-sm"
                      style={{ borderColor: 'var(--hs-accent)', color: 'var(--hs-accent)', fontWeight: 600 }}
                      disabled={busyJobId === '__copy_all__'}
                      onClick={() => void handleCopyAllQueuedToAllAccounts()}
                    >
                      {busyJobId === '__copy_all__'
                        ? 'Copying…'
                        : `Copy Queue → All ${allActiveAccountHandles.length} Accts`}
                    </button>
                  )}
                </div>
              )}

              {carouselFilter === 'market' && (
                <div
                  className="hs-row"
                  style={{
                    gap: 6,
                    flexWrap: 'wrap',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                  }}
                >
                  <div className="hs-row" style={{ gap: 5, flexWrap: 'wrap', flex: 1 }}>
                    <button
                      type="button"
                      className={`hs-toggle ${marketDedup ? 'on' : ''}`}
                      onClick={() => {
                        const next = !marketDedup;
                        setMarketDedup(next);
                        setMarketOffset(0);
                      }}
                      title="Collapse duplicate shoots and reused-slide carousels"
                    >
                      {marketDedup
                        ? `✓ Deduped${marketDedupRemoved > 0 ? ` (-${marketDedupRemoved})` : ''}`
                        : 'Dedup: Off'}
                    </button>
                    <button
                      type="button"
                      className={`hs-toggle ${marketScope === 'all' ? 'on' : ''}`}
                      onClick={() => setMarketScope('all')}
                    >
                      All
                    </button>
                    <button
                      type="button"
                      className={`hs-toggle ${marketScope === 'similar' ? 'on' : ''}`}
                      onClick={() => setMarketScope('similar')}
                    >
                      Similar
                    </button>
                    <button
                      type="button"
                      className={`hs-toggle ${marketScope === 'outliers' ? 'on' : ''}`}
                      onClick={() => setMarketScope('outliers')}
                    >
                      Outliers ≥2x
                    </button>
                    <select
                      aria-label="Sort Market Carousels"
                      className="select"
                      style={{ width: 'auto', padding: '3px 8px', fontSize: 11.5 }}
                      value={marketSort}
                      onChange={(e) =>
                        setMarketSort(e.target.value as 'best' | 'outlier' | 'likes' | 'sim')
                      }
                    >
                      <option value="best">Sort: Best Match</option>
                      <option value="outlier">Sort: Outlier ×</option>
                      <option value="likes">Sort: Most Likes</option>
                      <option value="sim">Sort: Similarity %</option>
                    </select>
                    <input
                      type="search"
                      className="input"
                      style={{ maxWidth: 170, padding: '4px 8px', fontSize: 12 }}
                      placeholder="Filter creator or caption…"
                      value={marketQuery}
                      onChange={(e) => {
                        setMarketQuery(e.target.value);
                        setMarketOffset(0);
                      }}
                    />
                  </div>
                  {marketTotal > MARKET_PAGE_SIZE && (
                    <div className="hs-row" style={{ gap: 4, alignItems: 'center' }}>
                      <span className="hs-muted" style={{ fontSize: 11 }}>
                        {marketOffset + 1}–
                        {Math.min(marketOffset + marketCarousels.length, marketTotal)} of{' '}
                        {marketTotal}
                      </span>
                      <button
                        type="button"
                        className="btn btn-sm"
                        disabled={marketOffset <= 0 || loading}
                        onClick={() =>
                          setMarketOffset((prev) => Math.max(0, prev - MARKET_PAGE_SIZE))
                        }
                      >
                        ← Prev
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm"
                        disabled={marketOffset + MARKET_PAGE_SIZE >= marketTotal || loading}
                        onClick={() => setMarketOffset((prev) => prev + MARKET_PAGE_SIZE)}
                      >
                        Next →
                      </button>
                    </div>
                  )}
                </div>
              )}

              {visibleCarousels.length === 0 ? (
                <div className="empty-state">
                  No {carouselFilter === 'draft' ? 'queued/draft' : 'market'} carousels found for{' '}
                  {model}.
                </div>
              ) : (
                <div className="grid-cards">
                  {visibleCarousels.map((c) => {
                    const prefix = c.source === 'market' ? 'm' : 'd';
                    const cardKey = `${c.source}_${c.job_id}`;
                    const activeIdx = activeSlideByJob[cardKey] ?? 0;
                    const imgKey =
                      activeIdx > 0 && activeIdx < c.slides.length
                        ? `car_${prefix}_${c.job_id}_s${activeIdx}`
                        : `car_${prefix}_${c.job_id}`;
                    const imgSrc = mediaUrls[imgKey] || mediaUrls[`car_${prefix}_${c.job_id}`];
                    const addedPos = addedCarousels.findIndex(
                      (x) => x.source === c.source && x.job_id === c.job_id
                    );
                    const isAdded = addedPos >= 0;
                    const pinId = `carousel:${c.source}:${c.job_id}`;
                    const isPinned = selectedIds.has(pinId);
                    const stripSlides = c.slides.slice(0, 3);
                    const simPct =
                      typeof c.similarity === 'number' && c.similarity > 0
                        ? Math.round(c.similarity * 100)
                        : null;
                    const outlierVal =
                      typeof c.outlier_x === 'number' && c.outlier_x > 0
                        ? c.outlier_x
                        : null;
                    return (
                      <div
                        key={cardKey}
                        className={`hs-frame-card ${isAdded || isPinned ? 'selected' : ''}`}
                      >
                        <div
                          className="hs-thumb-wrap"
                          style={{ aspectRatio: '4 / 5' }}
                          onClick={() => toggleAddCarousel(c)}
                          title={isAdded ? 'Click to remove from 3×3 IG Grid' : 'Click to add to top of 3×3 IG Grid'}
                        >
                          {imgSrc ? (
                            <img src={imgSrc} alt={c.title} className="hs-thumb-img" />
                          ) : (
                            <div className="hs-thumb-placeholder">Carousel</div>
                          )}
                          <div className="hs-thumb-badges">
                            <span className="hs-overlay-pill">
                              {c.slide_count} slides
                              {(c.dup_count ?? 1) > 1 ? ` · ×${c.dup_count}` : ''}
                            </span>
                            {isAdded ? (
                              <span className="hs-overlay-pill accent">
                                NEW #{addedPos + 1}
                              </span>
                            ) : outlierVal !== null ? (
                              <span
                                className={`hs-overlay-pill ${outlierVal >= 2 ? 'accent' : ''}`}
                              >
                                {outlierVal.toFixed(1)}x
                              </span>
                            ) : (
                              <span className="hs-overlay-pill">{c.state}</span>
                            )}
                          </div>
                        </div>

                        {stripSlides.length > 1 && (
                          <div
                            style={{
                              display: 'grid',
                              gridTemplateColumns: `repeat(${stripSlides.length}, minmax(0, 1fr))`,
                              gap: 3,
                              padding: '4px 6px 0',
                            }}
                          >
                            {stripSlides.map((_, si) => {
                              const sSrc = mediaUrls[`car_${prefix}_${c.job_id}_s${si}`];
                              const isActiveSlide = activeIdx === si;
                              return (
                                <button
                                  key={si}
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    setActiveSlideByJob((prev) => ({ ...prev, [cardKey]: si }));
                                  }}
                                  title={`Preview Slide ${si + 1} of ${c.slide_count}`}
                                  style={{
                                    position: 'relative',
                                    aspectRatio: '4 / 5',
                                    padding: 0,
                                    borderRadius: 4,
                                    overflow: 'hidden',
                                    cursor: 'pointer',
                                    border: isActiveSlide
                                      ? '2px solid var(--hs-accent)'
                                      : '1px solid var(--hs-border)',
                                    background: 'var(--hs-bg-3)',
                                  }}
                                >
                                  {sSrc ? (
                                    <img
                                      src={sSrc}
                                      alt={`S${si + 1}`}
                                      style={{
                                        width: '100%',
                                        height: '100%',
                                        objectFit: 'cover',
                                        display: 'block',
                                      }}
                                    />
                                  ) : (
                                    <span style={{ fontSize: 9, color: 'var(--hs-text-3)' }}>
                                      S{si + 1}
                                    </span>
                                  )}
                                  <span
                                    style={{
                                      position: 'absolute',
                                      bottom: 1,
                                      right: 2,
                                      fontSize: 8.5,
                                      fontWeight: 700,
                                      color: '#fff',
                                      textShadow: '0 1px 2px rgba(0,0,0,0.9)',
                                    }}
                                  >
                                    S{si + 1}
                                  </span>
                                </button>
                              );
                            })}
                          </div>
                        )}

                        <div className="hs-card-body">
                          <div className="hs-card-title" title={c.title}>
                            {c.title}
                          </div>
                          <div className="hs-card-meta" style={{ flexWrap: 'wrap', gap: 4 }}>
                            {c.source === 'draft' && (
                              c.premade || !c.account ? (
                                <span className="badge badge-warn" style={{ fontSize: 10 }}>
                                  Pre-made ({activeModel})
                                </span>
                              ) : (
                                <span style={{ fontWeight: 700, color: 'var(--hs-accent)' }}>
                                  {normHandle(c.account)}
                                </span>
                              )
                            )}
                            {c.source === 'draft' && c.intent && (
                              <span>{c.intent === 'reach' ? 'Reach' : 'Link-Taps'}</span>
                            )}
                            <span>{c.creator ? normHandle(c.creator) : c.state}</span>
                            {c.views !== undefined ? (
                              <span>▶ {fmtCompact(c.views)}</span>
                            ) : c.likes !== undefined ? (
                              <span>♥ {fmtCompact(c.likes)}</span>
                            ) : null}
                            {simPct !== null && (
                              <span
                                style={{
                                  fontWeight: c.similar ? 700 : 500,
                                  color: c.similar ? 'var(--hs-accent)' : undefined,
                                }}
                              >
                                {simPct}% sim
                              </span>
                            )}
                            {c.source === 'market' && c.real_persona_short && (
                              <span
                                className="badge badge-accent"
                                style={{ fontSize: 9.5 }}
                                title={c.creator_bio || ''}
                              >
                                {c.real_persona_short}
                              </span>
                            )}
                            {c.source === 'market' && c.polish_label && (
                              <span className="badge" style={{ fontSize: 9.5 }}>
                                {c.polish_label}
                              </span>
                            )}
                          </div>
                          <div className="hs-card-actions">
                            <button
                              type="button"
                              className={`btn btn-sm ${isAdded ? 'btn-primary' : ''}`}
                              onClick={() => toggleAddCarousel(c)}
                            >
                              {isAdded ? `✓ Trying (#${addedPos + 1})` : '+ Try on Grid'}
                            </button>
                            {c.source === 'draft' && c.post_status === 'posted' ? (
                              <span
                                className="badge badge-success"
                                style={{ fontSize: 11, fontWeight: 700, padding: '3px 8px' }}
                                title={c.scheduled_for ? `Posted (${c.scheduled_for})` : 'Posted'}
                              >
                                ✓ Posted
                              </span>
                            ) : c.source === 'draft' && (c.auto_queued || c.post_status === 'queued') ? (
                              <span
                                className="badge badge-success"
                                style={{ fontSize: 11, fontWeight: 700, padding: '3px 8px' }}
                                title={
                                  c.scheduled_for
                                    ? `Auto-queued for ${c.scheduled_for}`
                                    : 'Auto-queued for posting'
                                }
                              >
                                ✓ Auto-Queued
                                {c.scheduled_for ? ` · ${fmtScheduled(c.scheduled_for)}` : ''}
                              </span>
                            ) : c.source === 'draft' && c.custom ? (
                              <button
                                type="button"
                                className="btn btn-sm"
                                style={{ borderColor: 'rgba(220,38,38,0.5)', color: '#dc2626' }}
                                disabled={busyJobId === c.job_id}
                                onClick={() => void handleRemoveQueued(c)}
                              >
                                {busyJobId === c.job_id ? '…' : 'Remove'}
                              </button>
                            ) : (
                              <button
                                type="button"
                                className="btn btn-sm btn-primary"
                                disabled={busyJobId === c.job_id}
                                onClick={() =>
                                  void handleCarouselAction(
                                    c,
                                    c.source === 'market' ? 'queue' : 'approve'
                                  )
                                }
                              >
                                {busyJobId === c.job_id
                                  ? '…'
                                  : c.source === 'market'
                                    ? 'Queue'
                                    : 'Approve'}
                              </button>
                            )}
                          </div>
                          <div className="hs-card-actions" style={{ marginTop: 2 }}>
                            {allActiveAccountHandles.length > 0 && (
                              <button
                                type="button"
                                className="btn btn-sm"
                                style={{ borderColor: 'var(--hs-accent)', color: 'var(--hs-accent)' }}
                                disabled={busyJobId === c.job_id}
                                onClick={() => void handleCopyCarouselAllAccounts(c)}
                                title={`Copy this carousel to all ${allActiveAccountHandles.length} accounts`}
                              >
                                → All {allActiveAccountHandles.length} Accts
                              </button>
                            )}
                            <button
                              type="button"
                              className={`btn btn-sm ${isPinned ? 'btn-success' : 'btn-ghost'}`}
                              onClick={() => pinCarousel(c)}
                            >
                              {isPinned ? '✓ Pinned' : '+ Pin'}
                            </button>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {/* TAB 2: HIGHLIGHTS */}
          {rightTab === 'highlights' && (
            <div className="hs-col" style={{ gap: 10 }}>
              <div className="hs-row" style={{ justifyContent: 'space-between' }}>
                <span className="hs-muted">
                  Edits sync live to the iPhone Highlight strip.
                </span>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={addHighlight}
                >
                  + Add Highlight
                </button>
              </div>

              {editHighlights.length === 0 ? (
                <div className="empty-state">
                  No highlights yet. Click "+ Add Highlight" to create one.
                </div>
              ) : (
                <div className="hs-col" style={{ gap: 8 }}>
                  {editHighlights.map((hl, idx) => {
                    const src = mediaUrls[`hl_${hl.id}_${idx}`];
                    return (
                      <div
                        key={`${hl.id}_${idx}`}
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: 8,
                          padding: 8,
                          borderRadius: 'var(--hs-radius-sm)',
                          background: 'var(--hs-bg)',
                          border: '1px solid var(--hs-border)',
                        }}
                      >
                        <div
                          style={{
                            width: 38,
                            height: 38,
                            borderRadius: '50%',
                            overflow: 'hidden',
                            background: 'var(--hs-bg-3)',
                            flexShrink: 0,
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            fontSize: 12,
                          }}
                        >
                          {src ? (
                            <img
                              src={src}
                              alt={hl.title}
                              style={{ width: '100%', height: '100%', objectFit: 'cover' }}
                            />
                          ) : (
                            '✦'
                          )}
                        </div>
                        <div className="hs-col" style={{ flex: 1, gap: 4 }}>
                          <input
                            type="text"
                            className="input"
                            placeholder="Highlight title"
                            value={hl.title}
                            onChange={(e) => {
                              const val = e.target.value;
                              setEditHighlights((prev) =>
                                prev.map((it, i) => (i === idx ? { ...it, title: val } : it))
                              );
                            }}
                          />
                          <input
                            type="text"
                            className="input"
                            placeholder="Cover media path (/api/birdseye/v2/media?...)"
                            value={hl.cover_url}
                            onChange={(e) => {
                              const val = e.target.value;
                              setEditHighlights((prev) =>
                                prev.map((it, i) =>
                                  i === idx ? { ...it, cover_url: val } : it
                                )
                              );
                            }}
                          />
                        </div>
                        <div className="hs-col" style={{ gap: 3 }}>
                          <button
                            type="button"
                            className="btn btn-sm"
                            disabled={idx === 0}
                            onClick={() => moveHighlight(idx, -1)}
                            title="Move up"
                          >
                            ↑
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm"
                            disabled={idx === editHighlights.length - 1}
                            onClick={() => moveHighlight(idx, 1)}
                            title="Move down"
                          >
                            ↓
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm btn-ghost"
                            onClick={() => removeHighlight(idx)}
                            title="Remove highlight"
                          >
                            ✕
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}

              <div className="hs-row" style={{ justifyContent: 'flex-end', marginTop: 4 }}>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={savingHighlights}
                  onClick={() => void handleSaveHighlights()}
                >
                  {savingHighlights ? 'Saving…' : 'Save Live Highlights'}
                </button>
              </div>
            </div>
          )}

          {/* TAB 3: BIO & CTA */}
          {rightTab === 'bio' && (
            <div className="hs-col" style={{ gap: 10 }}>
              <div>
                <label className="hs-label" htmlFor="pg-name">
                  Display Name
                </label>
                <input
                  id="pg-name"
                  type="text"
                  className="input"
                  value={editName}
                  onChange={(e) => setEditName(e.target.value)}
                  placeholder={activeModel === 'M1' ? 'Scarlett Rose' : activeModel === 'M2' ? 'Vivian' : activeModel}
                />
              </div>

              <div>
                <div
                  className="hs-row"
                  style={{ justifyContent: 'space-between', marginBottom: 4 }}
                >
                  <label className="hs-label" htmlFor="pg-bio" style={{ marginBottom: 0 }}>
                    Instagram Bio
                  </label>
                  <span
                    className="hs-muted"
                    style={{
                      fontSize: 11,
                      color: editBio.length > 150 ? 'var(--hs-danger)' : undefined,
                    }}
                  >
                    {editBio.length}/150
                  </span>
                </div>
                <textarea
                  id="pg-bio"
                  className="textarea"
                  rows={4}
                  value={editBio}
                  onChange={(e) => setEditBio(e.target.value)}
                  placeholder="Bio lines..."
                />
              </div>

              <div>
                <label className="hs-label" htmlFor="pg-cta">
                  Bio Link CTA Pill
                </label>
                <input
                  id="pg-cta"
                  type="text"
                  className="input"
                  value={editLinkCta}
                  onChange={(e) => setEditLinkCta(e.target.value)}
                  placeholder={activeModel === 'M1' ? 'scarlettroses.com/scarlett-isz-rose' : 'Bridge link URL…'}
                />
              </div>

              <div className="hs-row" style={{ justifyContent: 'space-between', marginTop: 4 }}>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => {
                    setEditName(profile.name);
                    setEditBio(profile.bio);
                    setEditLinkCta(profile.link_cta);
                  }}
                >
                  Reset to Live
                </button>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={savingBio}
                  onClick={() => void handleSaveBio()}
                >
                  {savingBio ? 'Saving…' : 'Save Live Bio & CTA'}
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  callAppTool,
  sendToAgent,
  useBridgeCapabilities,
  useMediaUrls,
  type MediaReq,
  type ViewProps,
} from '../lib/bridge';

type BirthSlot = 'face' | 'body' | 'hair';

interface ModelOption {
  id: string;
  name: string;
  status: 'live' | 'draft';
}

interface MarketInspo {
  id?: string;
  code?: string;
  rel?: string;
  frame_rel?: string;
  handle?: string;
  display_handle?: string;
  thumb_url?: string;
  media_url?: string;
  url?: string;
  views?: number;
}

interface BirthTake {
  gen_id?: string;
  id?: string;
  url?: string;
  media_url?: string;
  thumb_url?: string;
  prompt?: string;
  ai_model?: string;
  created_at?: string;
}

interface DesireOption {
  key: string;
  name: string;
  sells?: string;
  truth_tier?: string;
  has_verified_buyers?: boolean;
  count?: number;
  creators?: number;
  outlier_rate?: number;
  contrarian_pick?: boolean;
  contrarian_score?: number;
}

interface CompatEdge {
  shared_creators: number;
  overlap_pct: number;
  tier: string;
}

type CompatibilityMap = Record<string, Record<string, CompatEdge>>;

interface MarketDesireStack {
  id: string;
  label: string;
  desire_keys: string[];
  desire_names?: string[];
  shared_creators_2plus?: number;
  shared_creators_3plus?: number;
  has_verified_buyers?: boolean;
  top_creators?: string[];
}

interface TopCreatorStack {
  handle: string;
  desires: Array<{ key: string; name?: string; count?: number }>;
}

interface StackCoherencePair {
  a?: string;
  b?: string;
  desire_a?: string;
  desire_b?: string;
  shared_creators?: number;
  overlap_pct?: number;
  tier?: string;
  reason?: string;
}

interface StackCoherence {
  status: string;
  clashes?: StackCoherencePair[];
  thin?: StackCoherencePair[];
  proven_pairs?: StackCoherencePair[];
}

const FALLBACK_DESIRE_OPTIONS: DesireOption[] = [
  {
    key: 'chosen_by_a_woman_who_makes_the_first_move',
    name: 'A hot girl chases him first',
    sells: 'Being pursued first without risking rejection',
    truth_tier: 'verified_real_buyer_desire',
    has_verified_buyers: true,
    count: 47,
    creators: 20,
    outlier_rate: 0.13,
  },
  {
    key: 'singled_out_a_personal_invitation_to_him',
    name: 'Feeling personally wanted by her',
    sells: 'Being singled out for a private 1-on-1 invitation',
    truth_tier: 'validated_attention_or_pvr',
    count: 692,
    creators: 52,
    outlier_rate: 0.26,
  },
  {
    key: 'uninhibited_sexual_candour',
    name: 'Dirty talk with zero judgment',
    sells: 'Unfiltered sexual honesty with zero shame',
    truth_tier: 'market_proven',
    count: 551,
    creators: 47,
    outlier_rate: 0.28,
  },
  {
    key: 'adored_and_praised_girlfriend_warmth',
    name: "Girlfriend warmth when he's lonely",
    sells: 'Warm affection, praise, and girlfriend comfort',
    truth_tier: 'market_proven',
    count: 107,
    creators: 34,
    outlier_rate: 0.30,
    contrarian_pick: true,
  },
  {
    key: 'asks_viewer_to_choose_her',
    name: 'Being the prize she tries to impress',
    sells: 'Feeling like the prize she works to win over',
    truth_tier: 'market_signal',
    count: 9,
    creators: 6,
    outlier_rate: 0.75,
  },
  {
    key: 'makes_viewer_jealous',
    name: 'Winning her over other guys',
    sells: 'Beating other guys for her attention and loyalty',
    truth_tier: 'market_signal',
    count: 8,
    creators: 6,
    outlier_rate: 0.62,
  },
];

// Built-in fallback from the live 54-creator co-occurrence matrix so compatibility
// and 1-click Market Stacks work immediately even before backend reload.
const FALLBACK_MARKET_STACKS: MarketDesireStack[] = [
  {
    id: 'STK-1',
    label: 'Warm Approachable Lover/GF',
    desire_keys: [
      'chosen_by_a_woman_who_makes_the_first_move',
      'singled_out_a_personal_invitation_to_him',
      'uninhibited_sexual_candour',
      'adored_and_praised_girlfriend_warmth',
    ],
    desire_names: [
      'A hot girl chases him first',
      'Feeling personally wanted by her',
      'Dirty talk with zero judgment',
      "Girlfriend warmth when he's lonely",
    ],
    shared_creators_2plus: 42,
    shared_creators_3plus: 31,
    has_verified_buyers: true,
    top_creators: ['@ferrari_kerr', '@k8.tierain', '@lisaphan.13'],
  },
];

const FALLBACK_COMPATIBILITY: CompatibilityMap = {
  chosen_by_a_woman_who_makes_the_first_move: {
    singled_out_a_personal_invitation_to_him: { shared_creators: 19, overlap_pct: 95, tier: 'proven_stack' },
    uninhibited_sexual_candour: { shared_creators: 18, overlap_pct: 90, tier: 'proven_stack' },
    adored_and_praised_girlfriend_warmth: { shared_creators: 15, overlap_pct: 75, tier: 'proven_stack' },
    asks_viewer_to_choose_her: { shared_creators: 3, overlap_pct: 50, tier: 'thin_proof' },
    makes_viewer_jealous: { shared_creators: 2, overlap_pct: 33, tier: 'clash_or_unproven' },
  },
  singled_out_a_personal_invitation_to_him: {
    chosen_by_a_woman_who_makes_the_first_move: { shared_creators: 19, overlap_pct: 95, tier: 'proven_stack' },
    uninhibited_sexual_candour: { shared_creators: 42, overlap_pct: 89, tier: 'proven_stack' },
    adored_and_praised_girlfriend_warmth: { shared_creators: 31, overlap_pct: 91, tier: 'proven_stack' },
    asks_viewer_to_choose_her: { shared_creators: 5, overlap_pct: 83, tier: 'proven_stack' },
    makes_viewer_jealous: { shared_creators: 5, overlap_pct: 83, tier: 'proven_stack' },
  },
  uninhibited_sexual_candour: {
    chosen_by_a_woman_who_makes_the_first_move: { shared_creators: 18, overlap_pct: 90, tier: 'proven_stack' },
    singled_out_a_personal_invitation_to_him: { shared_creators: 42, overlap_pct: 89, tier: 'proven_stack' },
    adored_and_praised_girlfriend_warmth: { shared_creators: 29, overlap_pct: 85, tier: 'proven_stack' },
    asks_viewer_to_choose_her: { shared_creators: 4, overlap_pct: 67, tier: 'thin_proof' },
    makes_viewer_jealous: { shared_creators: 4, overlap_pct: 67, tier: 'thin_proof' },
  },
  adored_and_praised_girlfriend_warmth: {
    chosen_by_a_woman_who_makes_the_first_move: { shared_creators: 15, overlap_pct: 75, tier: 'proven_stack' },
    singled_out_a_personal_invitation_to_him: { shared_creators: 31, overlap_pct: 91, tier: 'proven_stack' },
    uninhibited_sexual_candour: { shared_creators: 29, overlap_pct: 85, tier: 'proven_stack' },
    asks_viewer_to_choose_her: { shared_creators: 3, overlap_pct: 50, tier: 'thin_proof' },
    makes_viewer_jealous: { shared_creators: 2, overlap_pct: 33, tier: 'clash_or_unproven' },
  },
  asks_viewer_to_choose_her: {
    chosen_by_a_woman_who_makes_the_first_move: { shared_creators: 3, overlap_pct: 50, tier: 'thin_proof' },
    singled_out_a_personal_invitation_to_him: { shared_creators: 5, overlap_pct: 83, tier: 'proven_stack' },
    uninhibited_sexual_candour: { shared_creators: 4, overlap_pct: 67, tier: 'thin_proof' },
    adored_and_praised_girlfriend_warmth: { shared_creators: 3, overlap_pct: 50, tier: 'thin_proof' },
    makes_viewer_jealous: { shared_creators: 2, overlap_pct: 33, tier: 'clash_or_unproven' },
  },
  makes_viewer_jealous: {
    chosen_by_a_woman_who_makes_the_first_move: { shared_creators: 2, overlap_pct: 33, tier: 'clash_or_unproven' },
    singled_out_a_personal_invitation_to_him: { shared_creators: 5, overlap_pct: 83, tier: 'proven_stack' },
    uninhibited_sexual_candour: { shared_creators: 4, overlap_pct: 67, tier: 'thin_proof' },
    adored_and_praised_girlfriend_warmth: { shared_creators: 2, overlap_pct: 33, tier: 'clash_or_unproven' },
    asks_viewer_to_choose_her: { shared_creators: 2, overlap_pct: 33, tier: 'clash_or_unproven' },
  },
};

function lookupCompatEdge(map: CompatibilityMap, a: string, b: string): CompatEdge | null {
  if (!a || !b || a === b) return null;
  const direct = map[a]?.[b] || map[b]?.[a];
  if (direct && typeof direct === 'object') {
    return {
      shared_creators: Number(direct.shared_creators ?? 0) || 0,
      overlap_pct: Number(direct.overlap_pct ?? 0) || 0,
      tier: String(direct.tier || 'clash_or_unproven'),
    };
  }
  return null;
}

function normalizeMarketStacks(raw: any): MarketDesireStack[] {
  if (!Array.isArray(raw) || raw.length === 0) return FALLBACK_MARKET_STACKS;
  const parsed = raw
    .filter((s: any) => s && typeof s === 'object' && Array.isArray(s.desire_keys) && s.desire_keys.length > 0)
    .map((s: any, idx: number) => ({
      id: String(s.id || `STK-${idx + 1}`),
      label: String(s.label || s.name || `Market Stack ${idx + 1}`),
      desire_keys: s.desire_keys.map((k: any) => String(k)),
      desire_names: Array.isArray(s.desire_names) ? s.desire_names.map((n: any) => String(n)) : undefined,
      shared_creators_2plus: typeof s.shared_creators_2plus === 'number' ? s.shared_creators_2plus : undefined,
      shared_creators_3plus: typeof s.shared_creators_3plus === 'number' ? s.shared_creators_3plus : undefined,
      has_verified_buyers: Boolean(s.has_verified_buyers),
      top_creators: Array.isArray(s.top_creators)
        ? s.top_creators.map((c: any) => {
            const h = String(c || '').trim();
            return h.startsWith('@') ? h : `@${h}`;
          })
        : undefined,
    }));
  return parsed.length > 0 ? parsed : FALLBACK_MARKET_STACKS;
}

function getCompatPillForDesire(
  desireKey: string,
  selectedDesires: string[],
  compatMap: CompatibilityMap
): { label: string; cls: string; tier: string } | null {
  const others = selectedDesires.filter((k) => k !== desireKey);
  if (others.length === 0) return null;

  let worstTierRank = 0; // 0 = proven_stack, 1 = thin_proof, 2 = clash_or_unproven
  let chosenEdge: CompatEdge | null = null;

  for (const other of others) {
    const edge = lookupCompatEdge(compatMap, desireKey, other) ?? {
      shared_creators: 0,
      overlap_pct: 0,
      tier: 'clash_or_unproven',
    };
    const rank =
      edge.tier === 'proven_stack' ? 0 : edge.tier === 'thin_proof' ? 1 : 2;
    if (
      chosenEdge === null ||
      rank > worstTierRank ||
      (rank === worstTierRank && edge.shared_creators < chosenEdge.shared_creators)
    ) {
      worstTierRank = rank;
      chosenEdge = edge;
    }
  }

  if (!chosenEdge) return null;
  if (worstTierRank === 2) {
    return {
      label: `✕ Clash/Unproven · ${chosenEdge.shared_creators}c`,
      cls: 'badge badge-danger',
      tier: 'clash_or_unproven',
    };
  }
  if (worstTierRank === 1) {
    return {
      label: `⚠ Thin · ${chosenEdge.shared_creators}c`,
      cls: 'badge badge-warn',
      tier: 'thin_proof',
    };
  }
  return {
    label: `✓ Stacks well · ${chosenEdge.shared_creators}c (${Math.round(chosenEdge.overlap_pct)}%)`,
    cls: 'badge badge-success',
    tier: 'proven_stack',
  };
}

function formatTruthTier(tier?: string, hasBuyers?: boolean): { label: string; cls: string } {
  const t = String(tier || '').toLowerCase();
  if (hasBuyers || t === 'verified_real_buyer_desire') {
    return { label: 'Verified Buyer Desire', cls: 'badge badge-success' };
  }
  if (t === 'validated_attention_or_pvr') {
    return { label: 'Validated PVR', cls: 'badge badge-accent' };
  }
  if (t === 'market_proven') {
    return { label: 'Market Proven', cls: 'badge badge-warn' };
  }
  if (t === 'market_signal') {
    return { label: 'Market Signal', cls: 'badge' };
  }
  if (t === 'empty_reach_or_weak') {
    return { label: 'Weak Reach', cls: 'badge badge-danger' };
  }
  return { label: 'Emerging', cls: 'badge' };
}

function fmtOutlierPct(v?: number): string {
  if (typeof v !== 'number' || !Number.isFinite(v)) return '—';
  const pct = v > 0 && v <= 1 ? v * 100 : v;
  return `${Math.round(pct)}%`;
}

function normalizeDesireOptions(raw: any): DesireOption[] {
  if (!Array.isArray(raw) || raw.length === 0) return FALLBACK_DESIRE_OPTIONS;
  return raw
    .filter((d: any) => d && typeof d === 'object' && (d.key || d.id))
    .map((d: any) => ({
      key: String(d.key || d.id),
      name: String(d.name || d.viewer_feeling || d.label || d.key),
      sells: d.sells ? String(d.sells) : undefined,
      truth_tier: d.truth_tier ? String(d.truth_tier) : undefined,
      has_verified_buyers: Boolean(d.has_verified_buyers || d.verification?.has_verified_buyers),
      count: typeof d.count === 'number' ? d.count : undefined,
      creators: typeof d.creators === 'number' ? d.creators : undefined,
      outlier_rate: typeof d.outlier_rate === 'number' ? d.outlier_rate : undefined,
      contrarian_pick: Boolean(d.contrarian_pick),
      contrarian_score: typeof d.contrarian_score === 'number' ? d.contrarian_score : undefined,
    }));
}

const DEFAULT_MODELS: ModelOption[] = [
  { id: 'M1', name: 'Scarlett Rose', status: 'live' },
  { id: 'M2', name: 'Vivian', status: 'draft' },
];

const DEFAULT_PROMPTS: Record<BirthSlot, string> = {
  face: 'Natural 20yo American college girl portrait, warm golden-hour window light, iPhone 16 Pro candid selfie, subtle freckles, authentic skin texture',
  body: 'Full-body mirror candid in fitted neutral athleisure, balanced natural proportions, realistic bedroom daylight, unedited iPhone framing',
  hair: 'Effortless lived-in waves with soft curtain bangs, natural shine, sunlit outdoor candid',
};

function inspoKey(item: MarketInspo, idx: number): string {
  return String(item.frame_rel || item.rel || item.code || item.id || `birth-${idx}`);
}

export function ModelBirthView({
  initialData,
  initialArgs,
  activeModel: activeModelProp,
  onModelChange,
  addSelection,
  selectedIds,
  toast,
}: ViewProps) {
  const capabilities = useBridgeCapabilities();
  const [models, setModels] = useState<ModelOption[]>(DEFAULT_MODELS);
  const [modelId, setModelId] = useState<string>(activeModelProp || initialArgs?.model || 'M2');
  useEffect(() => {
    if (activeModelProp && activeModelProp !== modelId) {
      setModelId(activeModelProp);
    }
  }, [activeModelProp]);
  const [slot, setSlot] = useState<BirthSlot>(
    initialArgs?.slot === 'body' || initialArgs?.slot === 'hair'
      ? initialArgs.slot
      : 'face'
  );

  const [currentRefUrl, setCurrentRefUrl] = useState<string>('');
  const [takes, setTakes] = useState<BirthTake[]>([]);
  const [activeTakeId, setActiveTakeId] = useState<string | null>(null);
  const [inspos, setInspos] = useState<MarketInspo[]>([]);
  const [selectedInspo, setSelectedInspo] = useState<MarketInspo | null>(null);

  const [prompt, setPrompt] = useState<string>(DEFAULT_PROMPTS[slot]);
  const [aiModel, setAiModel] = useState<string>('nano-banana-2.1');
  const [loadingState, setLoadingState] = useState<boolean>(false);
  const [generating, setGenerating] = useState<boolean>(false);
  const [locking, setLocking] = useState<boolean>(false);
  const [sending, setSending] = useState<boolean>(false);

  // Wire #1: Starting Test Desires (2-3 hypotheses for Stage A) + Live Compatibility Stacks
  const [desireOptions, setDesireOptions] = useState<DesireOption[]>(FALLBACK_DESIRE_OPTIONS);
  const [selectedDesires, setSelectedDesires] = useState<string[]>([]);
  const [savedDesires, setSavedDesires] = useState<string[]>([]);
  const [savingDesires, setSavingDesires] = useState<boolean>(false);
  const [compatibilityMap, setCompatibilityMap] = useState<CompatibilityMap>(FALLBACK_COMPATIBILITY);
  const [marketStacks, setMarketStacks] = useState<MarketDesireStack[]>(FALLBACK_MARKET_STACKS);
  const [topCreatorStacks, setTopCreatorStacks] = useState<TopCreatorStack[]>([]);
  const [backendCoherence, setBackendCoherence] = useState<StackCoherence | null>(null);

  // Sync incoming initialArgs / initialData
  useEffect(() => {
    if (initialArgs?.model) setModelId(String(initialArgs.model));
    if (
      initialArgs?.slot === 'face' ||
      initialArgs?.slot === 'body' ||
      initialArgs?.slot === 'hair'
    ) {
      setSlot(initialArgs.slot);
      setPrompt(DEFAULT_PROMPTS[initialArgs.slot as BirthSlot]);
    }
  }, [initialArgs]);

  useEffect(() => {
    if (!initialData || typeof initialData !== 'object') return;
    const studioObj = initialData.studio && typeof initialData.studio === 'object' ? initialData.studio : initialData;
    const inspoObj = initialData.inspirations && typeof initialData.inspirations === 'object'
      ? initialData.inspirations
      : initialData;
    const rawModels = Array.isArray(studioObj.models)
      ? studioObj.models
      : Array.isArray(initialData.models)
        ? initialData.models
        : [];
    if (rawModels.length > 0) {
      const normalized: ModelOption[] = rawModels.map((m: any) => ({
        id: String(m.id || m.model_id || 'M2'),
        name: String(m.name || m.display_name || m.id || 'Model'),
        status:
          m.status === 'live' || String(m.id || m.model_id).toUpperCase() === 'M1'
            ? 'live'
            : 'draft',
      }));
      setModels(normalized);
    }
    const curUrl =
      studioObj.current_url ||
      studioObj.current?.url ||
      studioObj.slot_ref?.url ||
      studioObj.ref_url ||
      studioObj.face_ref_url ||
      (studioObj.current_refs && (studioObj.current_refs[slot] || studioObj.current_refs.face)) ||
      studioObj.current_hair?.img ||
      '';
    if (studioObj.model_name && modelId) {
      setModels((prev) =>
        prev.map((m) => (m.id === modelId ? { ...m, name: String(studioObj.model_name) } : m))
      );
    }
    if (curUrl) setCurrentRefUrl(curUrl);
    const initTakes = Array.isArray(studioObj.takes)
      ? studioObj.takes
      : Array.isArray(studioObj.generations)
        ? studioObj.generations
        : [];
    if (initTakes.length > 0) {
      setTakes(initTakes);
      setActiveTakeId(String(initTakes[0].gen_id || initTakes[0].id || 'take-0'));
    }
    if (Array.isArray(inspoObj.items)) {
      setInspos(inspoObj.items);
    }
    if (Array.isArray(studioObj.desire_options) && studioObj.desire_options.length > 0) {
      setDesireOptions(normalizeDesireOptions(studioObj.desire_options));
    }
    if (Array.isArray(studioObj.starting_desires)) {
      const cleaned = studioObj.starting_desires.map((k: any) => String(k)).slice(0, 3);
      setSelectedDesires(cleaned);
      setSavedDesires(cleaned);
    }
    if (studioObj.compatibility && typeof studioObj.compatibility === 'object' && Object.keys(studioObj.compatibility).length > 0) {
      setCompatibilityMap(studioObj.compatibility);
    }
    if (Array.isArray(studioObj.stacks) && studioObj.stacks.length > 0) {
      setMarketStacks(normalizeMarketStacks(studioObj.stacks));
    }
    if (Array.isArray(studioObj.top_creator_stacks)) {
      setTopCreatorStacks(studioObj.top_creator_stacks);
    }
    if (studioObj.stack_coherence && typeof studioObj.stack_coherence === 'object') {
      setBackendCoherence(studioObj.stack_coherence);
    }
  }, [initialData]);

  const activeModel = useMemo(
    () =>
      models.find((m) => m.id === modelId) || {
        id: modelId,
        name: modelId === 'M1' ? 'Scarlett Rose' : `${modelId} Draft`,
        status: modelId.toUpperCase() === 'M1' ? ('live' as const) : ('draft' as const),
      },
    [models, modelId]
  );

  // Strict safety lock: live M1 face & body are NEVER mutable
  const isSlotLocked =
    (activeModel.status === 'live' || activeModel.id.toUpperCase() === 'M1') &&
    (slot === 'face' || slot === 'body');

  const loadStudioAndInspos = useCallback(async () => {
    setLoadingState(true);
    try {
      const [studioRes, framesRes] = await Promise.all([
        callAppTool<any>('app_studio_state', { model: modelId, slot }),
        callAppTool<any>('app_query_frames', {
          model: modelId,
          mode: 'birth',
          scope: 'all',
          dedup: true,
          diverse: true,
          limit: 24,
          offset: 0,
        }),
      ]);

      if (Array.isArray(studioRes?.models) && studioRes.models.length > 0) {
        setModels(
          studioRes.models.map((m: any) => ({
            id: String(m.id || m.model_id),
            name: String(m.name || m.display_name || m.id),
            status:
              m.status === 'live' || String(m.id || m.model_id).toUpperCase() === 'M1'
                ? 'live'
                : 'draft',
          }))
        );
      }

      const curUrl =
        studioRes?.current_url ||
        studioRes?.current?.url ||
        studioRes?.slot_ref?.url ||
        studioRes?.ref_url ||
        studioRes?.face_ref_url ||
        (studioRes?.current_refs && (studioRes.current_refs[slot] || studioRes.current_refs.face)) ||
        studioRes?.current_hair?.img ||
        '';
      if (studioRes?.model_name && modelId) {
        setModels((prev) =>
          prev.map((m) => (m.id === modelId ? { ...m, name: String(studioRes.model_name) } : m))
        );
      }
      setCurrentRefUrl(curUrl);

      const nextTakes: BirthTake[] = Array.isArray(studioRes?.takes)
        ? studioRes.takes
        : Array.isArray(studioRes?.generations)
          ? studioRes.generations
          : [];
      setTakes(nextTakes);
      setActiveTakeId(
        nextTakes.length > 0
          ? String(nextTakes[0].gen_id || nextTakes[0].id || 'take-0')
          : null
      );

      setInspos(Array.isArray(framesRes?.items) ? framesRes.items : []);

      if (Array.isArray(studioRes?.desire_options) && studioRes.desire_options.length > 0) {
        setDesireOptions(normalizeDesireOptions(studioRes.desire_options));
      }
      if (Array.isArray(studioRes?.starting_desires)) {
        const cleaned = studioRes.starting_desires.map((k: any) => String(k)).slice(0, 3);
        setSelectedDesires(cleaned);
        setSavedDesires(cleaned);
      }
      if (
        studioRes?.compatibility &&
        typeof studioRes.compatibility === 'object' &&
        Object.keys(studioRes.compatibility).length > 0
      ) {
        setCompatibilityMap(studioRes.compatibility);
      }
      if (Array.isArray(studioRes?.stacks) && studioRes.stacks.length > 0) {
        setMarketStacks(normalizeMarketStacks(studioRes.stacks));
      }
      if (Array.isArray(studioRes?.top_creator_stacks)) {
        setTopCreatorStacks(studioRes.top_creator_stacks);
      }
      if (studioRes?.stack_coherence && typeof studioRes.stack_coherence === 'object') {
        setBackendCoherence(studioRes.stack_coherence);
      }
    } catch (err: any) {
      toast(`Failed to load Model Birth studio: ${err?.message || 'error'}`);
    } finally {
      setLoadingState(false);
    }
  }, [modelId, slot, toast]);

  useEffect(() => {
    void loadStudioAndInspos();
  }, [loadStudioAndInspos]);

  const mediaReqs = useMemo<MediaReq[]>(() => {
    const reqs: MediaReq[] = [];
    if (currentRefUrl) {
      reqs.push({ key: 'birth:current', url: currentRefUrl, kind: 'dash', w: 480 });
    }
    takes.forEach((t, idx) => {
      const u = t.url || t.media_url || t.thumb_url || '';
      const id = String(t.gen_id || t.id || `take-${idx}`);
      if (u) reqs.push({ key: `take:${id}`, url: u, kind: 'dash', w: 480 });
    });
    inspos.forEach((item, idx) => {
      const u = item.thumb_url || item.media_url || item.url || '';
      if (u) reqs.push({ key: `inspo:${inspoKey(item, idx)}`, url: u, kind: 'dash', w: 360 });
    });
    return reqs;
  }, [currentRefUrl, takes, inspos]);

  const mediaUrls = useMediaUrls(mediaReqs);

  const activeTake = useMemo(() => {
    if (!activeTakeId) return takes[0] || null;
    return (
      takes.find((t, idx) => String(t.gen_id || t.id || `take-${idx}`) === activeTakeId) ||
      takes[0] ||
      null
    );
  }, [takes, activeTakeId]);

  const handleGenerate = async () => {
    if (isSlotLocked) {
      toast('Live model face/body is locked — switch to Hair or Draft model');
      return;
    }
    if (!prompt.trim()) {
      toast('Enter a prompt to generate');
      return;
    }
    setGenerating(true);
    try {
      const res = await callAppTool<any>('app_studio_generate', {
        model: modelId,
        slot,
        ai_model: aiModel,
        prompt: prompt.trim(),
        frame_rel: selectedInspo?.frame_rel || selectedInspo?.rel || '',
        params: {},
      });
      const newTake: BirthTake = res?.take || res?.generation || {
        gen_id: res?.gen_id || res?.id || `gen-${Date.now()}`,
        url: res?.url || res?.media_url || res?.thumb_url || '',
        prompt: prompt.trim(),
        ai_model: aiModel,
      };
      setTakes((prev) => [newTake, ...prev]);
      setActiveTakeId(String(newTake.gen_id || newTake.id));
      toast(`Generated ${slot} take for ${modelId} ✓`);
    } catch (err: any) {
      toast(`Generation failed: ${err?.message || 'error'}`);
    } finally {
      setGenerating(false);
    }
  };

  const handleLockSlot = async () => {
    if (isSlotLocked || !activeTake) return;
    setLocking(true);
    try {
      const genId = String(activeTake.gen_id || activeTake.id || '');
      await callAppTool('app_studio_save', {
        model: modelId,
        slot,
        gen_id: genId,
        tag: `${slot}_lock`,
        desc: activeTake.prompt || prompt,
      });
      if (activeTake.url || activeTake.media_url) {
        setCurrentRefUrl(activeTake.url || activeTake.media_url || '');
      }
      toast(`Locked ${slot.toUpperCase()} slot for ${modelId} ✓`);
    } catch (err: any) {
      toast(`Lock failed: ${err?.message || 'error'}`);
    } finally {
      setLocking(false);
    }
  };

  const handleSendToAgent = async () => {
    setSending(true);
    try {
      const summary = `Model Birth Studio (${modelId} · ${slot.toUpperCase()} slot): ${
        activeTake
          ? `Review take ${activeTake.gen_id || activeTake.id}`
          : 'Review prompt & market reference'
      }`;
      const res = await sendToAgent(summary, {
        model: modelId,
        slot,
        ai_model: aiModel,
        prompt,
        reference_frame: selectedInspo?.frame_rel || selectedInspo?.rel || null,
        active_take: activeTake || null,
      });
      toast(
        res.ok
          ? res.mode === 'message'
            ? 'Sent Model Birth state to agent ✓'
            : 'Attached Model Birth state to next message ✓'
          : res.error || 'Open in Side Pane to send to agent'
      );
    } finally {
      setSending(false);
    }
  };

  const handleToggleDesire = (key: string) => {
    setSelectedDesires((prev) => {
      if (prev.includes(key)) {
        return prev.filter((k) => k !== key);
      }
      if (prev.length >= 3) {
        toast('Max 3 starting desires — deselect one first');
        return prev;
      }
      return [...prev, key];
    });
  };

  const handleSaveStartingDesires = async () => {
    if (selectedDesires.length === 0) {
      toast('Select at least 1 starting desire (2–3 recommended)');
      return;
    }
    setSavingDesires(true);
    try {
      const res = await callAppTool<any>('app_studio_save', {
        model: modelId,
        slot: 'desires',
        starting_desires: selectedDesires,
      });
      if (res?.ok === false && res?.error) {
        toast(`Save failed: ${String(res.error)}`);
        return;
      }
      const persisted = Array.isArray(res?.starting_desires)
        ? res.starting_desires.map((k: any) => String(k))
        : selectedDesires;
      setSelectedDesires(persisted);
      setSavedDesires(persisted);
      toast(`Saved ${persisted.length} starting desires for ${modelId}`);
    } catch (err: any) {
      toast(`Save failed: ${err?.message || 'error'}`);
    } finally {
      setSavingDesires(false);
    }
  };

  const desiresDirty = useMemo(() => {
    if (selectedDesires.length !== savedDesires.length) return true;
    return selectedDesires.some((k, i) => savedDesires[i] !== k);
  }, [selectedDesires, savedDesires]);

  const desireNameByKey = useMemo(() => {
    const map: Record<string, string> = {};
    for (const d of desireOptions) {
      map[d.key] = d.name;
    }
    return map;
  }, [desireOptions]);

  const handleLoadMarketStack = (stack: MarketDesireStack) => {
    const validKeys = new Set(desireOptions.map((d) => d.key));
    const filtered = stack.desire_keys.filter((k) => validKeys.has(k));
    const toLoad = (filtered.length > 0 ? filtered : stack.desire_keys).slice(0, 3);
    setSelectedDesires(toLoad);
    toast(`Loaded ${stack.id} · ${stack.label} (${toLoad.length} compatible desires)`);
  };

  // Compute live pairwise clashes across currently selected desires (plus backend stack_coherence when saved)
  const activeClashPairs = useMemo(() => {
    const clashes: Array<{ a: string; b: string; shared_creators: number; overlap_pct: number; reason?: string }> = [];
    for (let i = 0; i < selectedDesires.length; i++) {
      for (let j = i + 1; j < selectedDesires.length; j++) {
        const a = selectedDesires[i];
        const b = selectedDesires[j];
        const edge = lookupCompatEdge(compatibilityMap, a, b);
        if (!edge || edge.tier === 'clash_or_unproven') {
          clashes.push({
            a,
            b,
            shared_creators: edge?.shared_creators ?? 0,
            overlap_pct: edge?.overlap_pct ?? 0,
          });
        }
      }
    }
    if (clashes.length === 0 && !desiresDirty && Array.isArray(backendCoherence?.clashes) && backendCoherence.clashes.length > 0) {
      for (const c of backendCoherence.clashes) {
        const a = String(c.a || c.desire_a || '');
        const b = String(c.b || c.desire_b || '');
        if (a && b) {
          clashes.push({
            a,
            b,
            shared_creators: Number(c.shared_creators ?? 0) || 0,
            overlap_pct: Number(c.overlap_pct ?? 0) || 0,
            reason: c.reason,
          });
        }
      }
    }
    return clashes;
  }, [selectedDesires, compatibilityMap, desiresDirty, backendCoherence]);

  const canSend = capabilities.canMessage || capabilities.canUpdateContext;

  return (
    <div className="hs-col">
      {/* Top Controls: Model Selector + Slot Tabs */}
      <div className="subtabs" style={{ justifyContent: 'space-between' }}>
        <div className="hs-row" style={{ gap: 6 }}>
          {(['face', 'body', 'hair'] as const).map((s) => {
            const locked =
              (activeModel.status === 'live' || activeModel.id.toUpperCase() === 'M1') &&
              (s === 'face' || s === 'body');
            return (
              <button
                key={s}
                type="button"
                className={`subtab${slot === s ? ' active' : ''}`}
                onClick={() => {
                  setSlot(s);
                  setPrompt(DEFAULT_PROMPTS[s]);
                }}
              >
                {s === 'face' ? 'Face' : s === 'body' ? 'Body' : 'Hair'}
                {locked ? ' 🔒' : ''}
              </button>
            );
          })}
        </div>

        <div className="hs-row" style={{ gap: 6 }}>
          <select
            className="select"
            style={{ width: 'auto', padding: '4px 9px' }}
            aria-label="Select model"
            value={modelId}
            onChange={(e) => {
              setModelId(e.target.value);
              onModelChange?.(e.target.value);
            }}
          >
            {models.map((m) => (
              <option key={m.id} value={m.id}>
                {m.id} · {m.name} ({m.status === 'live' ? 'LIVE' : 'Draft'})
              </option>
            ))}
          </select>
          <span
            className={`badge ${
              activeModel.status === 'live' ? 'badge-warn' : 'badge-success'
            }`}
          >
            {activeModel.status === 'live' ? 'LIVE MODEL' : 'DRAFT · ALL SLOTS OPEN'}
          </span>
        </div>
      </div>

      {/* Live M1 Face/Body Safety Lock Banner */}
      {isSlotLocked && (
        <div className="banner-warn" role="alert">
          <div style={{ flex: 1 }}>
            <strong>Live model face/body locked — switch to Hair or Draft model.</strong>{' '}
            <span>
              {activeModel.id} ({activeModel.name}) identity is protected in production.
            </span>
          </div>
          <div className="hs-row" style={{ gap: 6 }}>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => {
                setSlot('hair');
                setPrompt(DEFAULT_PROMPTS.hair);
              }}
            >
              Switch to Hair
            </button>
            <button
              type="button"
              className="btn btn-sm btn-primary"
              onClick={() => {
                setModelId('M2');
                onModelChange?.('M2');
              }}
            >
              Switch to M2 Vivian
            </button>
          </div>
        </div>
      )}

      {/* Wire #1: Starting Test Desires Picker Card (2-3 Hypotheses for Stage A) */}
      <div className="card hs-col" style={{ gap: 10 }}>
        <div className="hs-row" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
          <div className="hs-col" style={{ gap: 2 }}>
            <div className="hs-row" style={{ gap: 6 }}>
              <strong style={{ fontSize: 13 }}>
                Starting Test Desires (Pick 2–3 Hypotheses for Stage A)
              </strong>
              <span
                className={`badge ${
                  selectedDesires.length >= 2 && selectedDesires.length <= 3
                    ? 'badge-success'
                    : selectedDesires.length === 1
                      ? 'badge-warn'
                      : ''
                }`}
              >
                {selectedDesires.length}/3 selected
              </span>
              {activeModel.status === 'draft' && (
                <span className="hs-muted" style={{ fontSize: 11 }}>
                  Recommended: 2–3 desires for Draft models ({activeModel.id})
                </span>
              )}
            </div>
            <span className="hs-muted" style={{ fontSize: 11 }}>
              Stage A Round 1 tests Format #1 for each selected desire. Round 2 expands ONLY to another market-proven format already doing that desire (&gt;=14 Reels, &gt;=5 creators) — never invent unproven formats.
            </span>
          </div>
          <div className="hs-row" style={{ gap: 6 }}>
            {desiresDirty && (
              <span className="badge badge-warn">Unsaved changes</span>
            )}
            <button
              type="button"
              className="btn btn-sm btn-primary"
              disabled={savingDesires || selectedDesires.length === 0}
              onClick={() => void handleSaveStartingDesires()}
            >
              {savingDesires ? 'Saving…' : 'Save Starting Desires'}
            </button>
          </div>
        </div>

        {/* 1-Click Load Proven Market Stack Strip */}
        {marketStacks.length > 0 && (
          <div
            className="hs-col"
            style={{
              gap: 6,
              padding: '8px 10px',
              background: 'var(--hs-bg)',
              border: '1px solid var(--hs-border)',
              borderRadius: 'var(--hs-radius-sm)',
            }}
          >
            <div className="hs-row" style={{ justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
              <strong style={{ fontSize: 11.5 }}>Load Proven Market Stack (1-Click)</strong>
              <span className="hs-muted" style={{ fontSize: 10.5 }}>
                Auto-discovered from 54-creator co-occurrence matrix · 1 Desire/Reel, 2–3 compatible Desires/account
              </span>
            </div>
            <div className="hs-row" style={{ gap: 6, flexWrap: 'wrap' }}>
              {marketStacks.map((stk) => {
                const topCreatorsStr = (stk.top_creators || []).slice(0, 3).join(', ');
                const creatorCount = stk.shared_creators_2plus ?? stk.shared_creators_3plus ?? 0;
                return (
                  <button
                    key={stk.id}
                    type="button"
                    className="btn btn-sm"
                    onClick={() => handleLoadMarketStack(stk)}
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 6,
                      textAlign: 'left',
                      flexWrap: 'wrap',
                    }}
                    title={`Load up to 3 compatible desires from ${stk.id} (${stk.label})`}
                  >
                    <strong>
                      {stk.id} · {stk.label}
                    </strong>
                    {creatorCount > 0 && (
                      <span className="hs-muted" style={{ fontSize: 11 }}>
                        · {creatorCount} creators{topCreatorsStr ? `: ${topCreatorsStr}` : ''}
                      </span>
                    )}
                    {stk.has_verified_buyers && (
                      <span className="badge badge-success">✓ Verified Buyers</span>
                    )}
                  </button>
                );
              })}
            </div>
            {topCreatorStacks.length > 0 && (
              <div className="hs-muted" style={{ fontSize: 10.5 }}>
                Top multi-desire creators:{' '}
                {topCreatorStacks
                  .slice(0, 4)
                  .map((c) => `${c.handle.startsWith('@') ? c.handle : `@${c.handle}`} (${c.desires.length}d)`)
                  .join(' · ')}
              </div>
            )}
          </div>
        )}

        {/* Stack Coherence Warning Banner */}
        {activeClashPairs.length > 0 && (
          <div className="banner-warn" role="alert" style={{ padding: '8px 10px', fontSize: 11.5 }}>
            <div style={{ flex: 1 }}>
              <strong>Stack Coherence Warning — Clash / Unproven Desire Pair Detected:</strong>{' '}
              <span>
                {activeClashPairs
                  .map(
                    (p) =>
                      `"${desireNameByKey[p.a] || p.a}" × "${desireNameByKey[p.b] || p.b}" (${p.shared_creators}c${
                        p.reason ? ` · ${p.reason}` : ''
                      })`
                  )
                  .join('; ')}
                . Swap to a Proven Market Stack so your model's persona stays coherent across Reels &amp; funnel.
              </span>
            </div>
          </div>
        )}

        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fill, minmax(230px, 1fr))',
            gap: 8,
          }}
        >
          {desireOptions.map((opt) => {
            const pickedIdx = selectedDesires.indexOf(opt.key);
            const isSelected = pickedIdx >= 0;
            const tier = formatTruthTier(opt.truth_tier, opt.has_verified_buyers);
            const atLimit = !isSelected && selectedDesires.length >= 3;
            const compatPill = getCompatPillForDesire(opt.key, selectedDesires, compatibilityMap);

            return (
              <button
                key={opt.key}
                type="button"
                onClick={() => handleToggleDesire(opt.key)}
                style={{
                  textAlign: 'left',
                  cursor: atLimit ? 'not-allowed' : 'pointer',
                  opacity: atLimit ? 0.6 : 1,
                  background: isSelected ? 'var(--hs-accent-bg)' : 'var(--hs-bg)',
                  border: `1px solid ${isSelected ? 'var(--hs-accent)' : 'var(--hs-border)'}`,
                  borderRadius: 'var(--hs-radius-sm)',
                  padding: '8px 10px',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 5,
                  color: 'var(--hs-text)',
                  font: 'inherit',
                }}
              >
                <div className="hs-row" style={{ justifyContent: 'space-between', alignItems: 'flex-start', gap: 6 }}>
                  <strong style={{ fontSize: 12, lineHeight: 1.3 }}>
                    {isSelected ? `#${pickedIdx + 1} · ` : ''}
                    {opt.name}
                  </strong>
                  <span
                    className={`badge ${isSelected ? 'badge-accent' : ''}`}
                    style={{ flexShrink: 0 }}
                  >
                    {isSelected ? '✓ Picked' : '+ Pick'}
                  </span>
                </div>

                {opt.sells && (
                  <div className="hs-muted" style={{ fontSize: 11, lineHeight: 1.3 }}>
                    {opt.sells}
                  </div>
                )}

                {compatPill && (
                  <div className="hs-row" style={{ gap: 4 }}>
                    <span className={compatPill.cls}>{compatPill.label}</span>
                  </div>
                )}

                <div className="hs-row" style={{ gap: 4, marginTop: 'auto', paddingTop: 2 }}>
                  <span className={tier.cls}>{tier.label}</span>
                  {opt.contrarian_pick && (
                    <span className="badge badge-accent">Contrarian</span>
                  )}
                  {opt.outlier_rate !== undefined && (
                    <span className="badge">{fmtOutlierPct(opt.outlier_rate)} outlier</span>
                  )}
                  {(opt.count !== undefined || opt.creators !== undefined) && (
                    <span className="hs-muted" style={{ fontSize: 10.5 }}>
                      {opt.count ?? 0}r · {opt.creators ?? 0}c
                    </span>
                  )}
                </div>
              </button>
            );
          })}
        </div>
      </div>

      <div className="hs-studio-split">
        {/* Left: Compare + Prompt + Actions */}
        <div className="card hs-col">
          <div className="hs-row" style={{ justifyContent: 'space-between' }}>
            <strong>
              {activeModel.id} · {slot.toUpperCase()} Studio
            </strong>
            <button
              type="button"
              className="btn btn-sm"
              disabled={loadingState}
              onClick={() => void loadStudioAndInspos()}
            >
              ↻ Sync
            </button>
          </div>

          <div className="hs-compare-row">
            <div className="hs-compare-box">
              <div className="hs-compare-label">
                <span>Locked {slot} Ref</span>
                <span>{activeModel.id}</span>
              </div>
              <div className="hs-thumb-wrap square">
                {mediaUrls['birth:current'] ? (
                  <img
                    className="hs-thumb-img"
                    src={mediaUrls['birth:current']}
                    alt={`Current ${slot} reference`}
                  />
                ) : (
                  <div className="hs-thumb-placeholder">Unset</div>
                )}
              </div>
            </div>

            <div className="hs-compare-box">
              <div className="hs-compare-label">
                <span>Active Take</span>
                <span>{takes.length} total</span>
              </div>
              <div className="hs-thumb-wrap square">
                {activeTake &&
                mediaUrls[
                  `take:${String(activeTake.gen_id || activeTake.id || 'take-0')}`
                ] ? (
                  <img
                    className="hs-thumb-img"
                    src={
                      mediaUrls[
                        `take:${String(activeTake.gen_id || activeTake.id || 'take-0')}`
                      ]
                    }
                    alt="Active generated take"
                  />
                ) : (
                  <div className="hs-thumb-placeholder">
                    {isSlotLocked ? 'Locked on live model' : 'No take selected'}
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* Take Strip */}
          {takes.length > 0 && (
            <div className="hs-row" style={{ gap: 6, overflowX: 'auto' }}>
              {takes.map((t, idx) => {
                const tid = String(t.gen_id || t.id || `take-${idx}`);
                const isActive =
                  String(activeTake?.gen_id || activeTake?.id || '') === tid;
                return (
                  <button
                    key={tid}
                    type="button"
                    className={`btn btn-sm${isActive ? ' btn-primary' : ''}`}
                    onClick={() => setActiveTakeId(tid)}
                  >
                    Take #{takes.length - idx}
                  </button>
                );
              })}
            </div>
          )}

          {selectedInspo && (
            <div className="badge badge-accent" style={{ alignSelf: 'flex-start' }}>
              Inspo: @{selectedInspo.display_handle || selectedInspo.handle || 'frame'}
              <button
                type="button"
                className="btn-ghost"
                style={{ border: 'none', cursor: 'pointer', padding: '0 4px' }}
                onClick={() => setSelectedInspo(null)}
              >
                ×
              </button>
            </div>
          )}

          <div>
            <label className="hs-label" htmlFor="hs-birth-prompt">
              {slot.toUpperCase()} Prompt
            </label>
            <textarea
              id="hs-birth-prompt"
              className="textarea"
              disabled={isSlotLocked}
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
            />
          </div>

          <div className="hs-row">
            <select
              className="select"
              style={{ width: 'auto' }}
              disabled={isSlotLocked}
              value={aiModel}
              onChange={(e) => setAiModel(e.target.value)}
            >
              <option value="nano-banana-2.1">Nano Banana 2.1</option>
              <option value="gpt-image-2.6">GPT Image 2.6</option>
              <option value="seedream-5.5">SeeDream 5.5</option>
            </select>

            <button
              type="button"
              className="btn btn-primary"
              disabled={isSlotLocked || generating}
              onClick={() => void handleGenerate()}
            >
              {generating ? 'Generating…' : 'Generate'}
            </button>

            <button
              type="button"
              className="btn btn-success"
              disabled={isSlotLocked || !activeTake || locking}
              onClick={() => void handleLockSlot()}
            >
              {locking ? 'Locking…' : `Lock ${slot.charAt(0).toUpperCase() + slot.slice(1)}`}
            </button>

            {activeTake && (
              <button
                type="button"
                className={`btn${
                  selectedIds.has(`birth:${modelId}:${slot}:${activeTake.gen_id || activeTake.id}`)
                    ? ' btn-primary'
                    : ''
                }`}
                onClick={() =>
                  addSelection({
                    id: `birth:${modelId}:${slot}:${activeTake.gen_id || activeTake.id}`,
                    kind: `birth_${slot}`,
                    title: `${modelId} ${slot} take`,
                    subtitle: String(activeTake.gen_id || activeTake.id || ''),
                    workspace: 'model_birth',
                    payload: { model: modelId, slot, take: activeTake },
                  })
                }
              >
                + Tray
              </button>
            )}

            {canSend && (
              <button
                type="button"
                className="btn"
                disabled={sending}
                onClick={() => void handleSendToAgent()}
              >
                {sending ? 'Sending…' : 'Send to Agent'}
              </button>
            )}
          </div>
        </div>

        {/* Right: Market Inspirations (mode="birth") */}
        <div className="card hs-col">
          <div className="hs-row" style={{ justifyContent: 'space-between' }}>
            <strong>Market Inspirations (Birth)</strong>
            <span className="hs-muted">{inspos.length} frames</span>
          </div>

          {loadingState && inspos.length === 0 ? (
            <div className="empty-state">Loading market inspirations…</div>
          ) : inspos.length === 0 ? (
            <div className="empty-state">No market inspirations loaded yet.</div>
          ) : (
            <div className="grid-cards">
              {inspos.map((item, idx) => {
                const key = inspoKey(item, idx);
                const thumb = mediaUrls[`inspo:${key}`];
                const handle = item.display_handle || item.handle || 'creator';
                const isChosen =
                  selectedInspo && inspoKey(selectedInspo, -1) === key;
                const selId = `inspo:${key}`;
                const inTray = selectedIds.has(selId);

                return (
                  <div
                    key={key}
                    className={`hs-frame-card${isChosen || inTray ? ' selected' : ''}`}
                  >
                    <div
                      className="hs-thumb-wrap"
                      onClick={() => {
                        setSelectedInspo(item);
                        toast(`Attached @${handle} as ${slot} inspiration`);
                      }}
                    >
                      {thumb ? (
                        <img
                          className="hs-thumb-img"
                          src={thumb}
                          alt={`@${handle} inspiration`}
                        />
                      ) : (
                        <div className="hs-thumb-placeholder">Loading…</div>
                      )}
                      {isChosen && (
                        <div className="hs-thumb-badges">
                          <span className="hs-overlay-pill accent">✓ Ref</span>
                        </div>
                      )}
                    </div>
                    <div className="hs-card-body">
                      <div className="hs-card-title">@{handle}</div>
                      <div className="hs-card-actions">
                        <button
                          type="button"
                          className={`btn${isChosen ? ' btn-primary' : ''}`}
                          onClick={() => setSelectedInspo(item)}
                        >
                          {isChosen ? '✓ Ref' : 'Use Ref'}
                        </button>
                        <button
                          type="button"
                          className={`btn${inTray ? ' btn-primary' : ''}`}
                          onClick={() =>
                            addSelection({
                              id: selId,
                              kind: 'birth_inspo',
                              title: `@${handle}`,
                              subtitle: `Birth ${slot} inspo`,
                              thumbUrl: thumb,
                              workspace: 'model_birth',
                              payload: {
                                model: modelId,
                                slot,
                                frame_rel: item.frame_rel || item.rel,
                                handle,
                              },
                            })
                          }
                        >
                          {inTray ? '✓' : '+'}
                        </button>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

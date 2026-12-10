import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  callAppTool,
  MediaReq,
  useMediaUrls,
  ViewProps,
} from '../lib/bridge';

interface StageACandidate {
  id: string;
  reel_id?: string;
  lane: string;
  creator: string;
  thumb_url: string;
  desire: number | null;
  us_pct: number | null;
  views: number | null;
  hook?: string;
  picked?: boolean;
  source?: string;
  desire_key?: string;
  desire_name?: string;
  truth_tier?: string;
  round_tier?: number | null;
  round_label?: string;
  format_rank_in_desire?: number | null;
  is_starting_desire?: boolean;
}

interface DesireRoundEntry {
  status?: string;
  round1_passed?: boolean;
  round1_running?: boolean;
  round1_failed?: boolean;
  formats_total?: number;
  formats_tested?: number;
  formats_passed?: number;
  top_formats?: string[];
}

interface CompatibleNextDesire {
  key: string;
  name?: string;
  shared_creators?: number;
  overlap_pct?: number;
  tier?: string;
  from_desire?: string;
}

interface DesireBoardPayload {
  model_id?: string;
  starting_desires?: string[];
  usable_floor?: number;
  winning_desires?: string[];
  compatible_next_desires?: Array<string | CompatibleNextDesire>;
  round_state?: {
    has_starting_desires?: boolean;
    current_round?: number;
    starting_desires?: string[];
    winning_desires?: string[];
    compatible_next_desires?: Array<string | CompatibleNextDesire>;
    per_desire?: Record<string, DesireRoundEntry>;
  };
  desires?: Array<{
    key: string;
    name?: string;
    sells?: string;
    truth_tier?: string;
    has_verified_buyers?: boolean;
  }>;
}

function formatTruthTierBadge(tier?: string): { label: string; cls: string } {
  const t = String(tier || '').toLowerCase();
  if (t === 'verified_real_buyer_desire') return { label: 'Verified Buyer', cls: 'badge badge-success' };
  if (t === 'validated_attention_or_pvr') return { label: 'Validated PVR', cls: 'badge badge-accent' };
  if (t === 'market_proven') return { label: 'Market Proven', cls: 'badge badge-warn' };
  if (t === 'market_signal') return { label: 'Market Signal', cls: 'badge' };
  if (t === 'empty_reach_or_weak') return { label: 'Weak Reach', cls: 'badge badge-danger' };
  return { label: tier || 'Emerging', cls: 'badge' };
}

function formatRoundStatus(entry?: DesireRoundEntry): { label: string; cls: string } {
  if (!entry) return { label: 'Round 1 Pending', cls: 'badge' };
  const st = String(entry.status || '').toLowerCase();
  if (entry.round1_passed || st === 'round1_passed') {
    return { label: 'Passed → Round 2 (Distinct Market-Proven Format)', cls: 'badge badge-success' };
  }
  if (entry.round1_running || st === 'round1_running') {
    return { label: 'Round 1 Running', cls: 'badge badge-accent' };
  }
  if (entry.round1_failed || st === 'round1_failed') {
    return { label: 'Failed / Weak Reach', cls: 'badge badge-danger' };
  }
  return { label: 'Round 1 Pending', cls: 'badge badge-warn' };
}

function roundTierBadgeClass(tier?: number | null): string {
  if (tier === 1) return 'badge badge-accent';
  if (tier === 2) return 'badge badge-success';
  if (tier === 4) return 'badge badge-danger';
  return 'badge';
}

interface SupplyBucket {
  key: string;
  label: string;
  count: number;
  color: string;
}

interface AbArmStats {
  label: string;
  description?: string;
  reels_count: number;
  median_views: number | null;
  avg_views: number | null;
  skip_pct: number | null;
  watch_sec: number | null;
  us_pct: number | null;
  pvr_pct: number | null;
  mature_48h: number | null;
}

interface AbCampaign {
  id: string;
  title: string;
  status: string;
  hypothesis?: string;
  winner?: string | null;
  created_at?: string;
  arm_a: AbArmStats;
  arm_b: AbArmStats;
}

const SUPPLY_COLORS = ['#2563eb', '#16a34a', '#d97706', '#9333ea', '#e11d48', '#0891b2'];

function numOrNull(v: any): number | null {
  if (typeof v === 'number' && Number.isFinite(v)) return v;
  if (typeof v === 'string' && v.trim() !== '' && Number.isFinite(Number(v))) {
    return Number(v);
  }
  return null;
}

function fmtCompact(n: number | null | undefined): string {
  if (n === null || n === undefined || !Number.isFinite(n)) return '—';
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return String(Math.round(n));
}

function fmtPct(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '—';
  const pct = v > 0 && v <= 1 ? v * 100 : v;
  return `${pct.toFixed(pct >= 10 ? 0 : 1)}%`;
}

function fmtScore(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '—';
  return v >= 10 ? v.toFixed(0) : v.toFixed(1);
}

function fmtWatch(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '—';
  return `${v.toFixed(1)}s`;
}

function extractCandidates(raw: any): StageACandidate[] {
  const arr = Array.isArray(raw?.candidates)
    ? raw.candidates
    : Array.isArray(raw?.verticals)
      ? raw.verticals
      : Array.isArray(raw?.outliers)
        ? raw.outliers
        : Array.isArray(raw?.items)
          ? raw.items
          : Array.isArray(raw?.reels)
            ? raw.reels
            : Array.isArray(raw)
              ? raw
              : [];

  return arr.map((c: any, idx: number) => ({
    id: String(c?.id ?? c?.cluster_id ?? c?.reel_id ?? c?.shortcode ?? `cand_${idx}`),
    reel_id: c?.reel_id ? String(c.reel_id) : c?.shortcode ? String(c.shortcode) : undefined,
    lane: String(c?.lane ?? c?.name ?? c?.category ?? c?.bucket ?? c?.source ?? 'general'),
    creator: String(c?.creator ?? c?.handle ?? c?.username ?? c?.cluster_id ?? 'unknown').replace(/^@/, ''),
    thumb_url: String(
      c?.thumb_url ?? c?.front_thumb_url ?? c?.frame_url ?? c?.cover_url ?? c?.image_url ?? ''
    ),
    desire: numOrNull(c?.desire ?? c?.desire_score),
    us_pct: numOrNull(c?.us_pct ?? c?.us_score ?? c?.us_share),
    views: numOrNull(c?.views ?? c?.plays),
    hook: c?.hook ? String(c.hook) : c?.caption ? String(c.caption) : c?.order_why ? String(c.order_why) : undefined,
    picked: Boolean(c?.picked ?? c?.is_picked ?? c?.selected ?? false),
    source: c?.source ? String(c.source) : undefined,
    desire_key: c?.desire_key ? String(c.desire_key) : undefined,
    desire_name: c?.desire_name ? String(c.desire_name) : undefined,
    truth_tier: c?.truth_tier ? String(c.truth_tier) : undefined,
    round_tier: numOrNull(c?.round_tier),
    round_label: c?.round_label ? String(c.round_label) : undefined,
    format_rank_in_desire: numOrNull(c?.format_rank_in_desire),
    is_starting_desire: Boolean(c?.is_starting_desire),
  }));
}

function extractSupply(raw: any, candidates: StageACandidate[]): SupplyBucket[] {
  const sup = raw?.supply ?? raw?.source_supply ?? raw?.supply_bar ?? raw?.lanes;
  if (Array.isArray(sup) && sup.length > 0) {
    return sup.map((s: any, idx: number) => ({
      key: String(s?.key ?? s?.lane ?? s?.name ?? `s_${idx}`),
      label: String(s?.label ?? s?.name ?? s?.lane ?? `Source ${idx + 1}`),
      count: Number(s?.count ?? s?.available ?? s?.total ?? 0) || 0,
      color: SUPPLY_COLORS[idx % SUPPLY_COLORS.length],
    }));
  }
  if (sup && typeof sup === 'object') {
    return Object.entries(sup)
      .filter(([, v]) => typeof v === 'number' || (v && typeof (v as any).count === 'number'))
      .map(([k, v], idx) => ({
        key: k,
        label: k,
        count: typeof v === 'number' ? v : Number((v as any).count) || 0,
        color: SUPPLY_COLORS[idx % SUPPLY_COLORS.length],
      }));
  }
  // Fallback: count by lane from candidates
  const byLane = new Map<string, number>();
  for (const c of candidates) {
    byLane.set(c.lane, (byLane.get(c.lane) ?? 0) + 1);
  }
  return Array.from(byLane.entries()).map(([lane, count], idx) => ({
    key: lane,
    label: lane,
    count,
    color: SUPPLY_COLORS[idx % SUPPLY_COLORS.length],
  }));
}

function extractArm(raw: any, fallbackLabel: string): AbArmStats {
  const a = raw && typeof raw === 'object' ? raw : {};
  const stats = a.stats && typeof a.stats === 'object' ? a.stats : a;
  return {
    label: String(a.label ?? a.name ?? fallbackLabel),
    description: a.description ? String(a.description) : undefined,
    reels_count:
      Number(
        a.reels_count ??
          stats.reels_count ??
          stats.n ??
          (Array.isArray(a.reels) ? a.reels.length : 0)
      ) || 0,
    median_views: numOrNull(stats.median_views ?? stats.med_views),
    avg_views: numOrNull(stats.avg_views ?? stats.mean_views),
    skip_pct: numOrNull(stats.skip_pct ?? stats.skip_rate),
    watch_sec: numOrNull(stats.watch_sec ?? stats.avg_watch ?? stats.watch_time),
    us_pct: numOrNull(stats.us_pct ?? stats.us_share),
    pvr_pct: numOrNull(stats.pvr_pct ?? stats.pvr),
    mature_48h: numOrNull(stats.mature_48h ?? stats.mature_count ?? stats.mature),
  };
}

function extractCampaigns(raw: any): AbCampaign[] {
  const arr = Array.isArray(raw?.campaigns)
    ? raw.campaigns
    : Array.isArray(raw?.ab_campaigns)
      ? raw.ab_campaigns
      : Array.isArray(raw?.items)
        ? raw.items
        : Array.isArray(raw)
          ? raw
          : [];

  return arr.map((c: any, idx: number) => ({
    id: String(c?.id ?? c?.campaign_id ?? `camp_${idx}`),
    title: String(c?.title ?? c?.name ?? `A/B Campaign #${idx + 1}`),
    status: String(c?.status ?? (c?.archived ? 'archived' : c?.winner ? 'locked' : 'active')).toLowerCase(),
    hypothesis: c?.hypothesis ? String(c.hypothesis) : c?.notes ? String(c.notes) : undefined,
    winner: c?.winner ? String(c.winner) : null,
    created_at: c?.created_at ? String(c.created_at) : undefined,
    arm_a: extractArm(c?.arm_a ?? c?.arms?.A ?? c?.arms?.a, 'Arm A'),
    arm_b: extractArm(c?.arm_b ?? c?.arms?.B ?? c?.arms?.b, 'Arm B'),
  }));
}

export function StageALabView({
  initialData,
  initialArgs,
  activeModel,
  addSelection,
  selectedIds,
  toast,
}: ViewProps) {
  const model = String(activeModel ?? initialArgs?.model ?? initialData?.model_id ?? 'M1');
  const startTab =
    initialArgs?.tab === 'ab' || initialArgs?.tab === 'ab_campaigns'
      ? 'ab_campaigns'
      : 'stage_a';

  const [subTab, setSubTab] = useState<'stage_a' | 'ab_campaigns'>(startTab);

  // Stage A Visual Picker state
  const initialStageARaw = initialData?.stagea_visual ?? initialData?.stagea ?? initialData;
  const [desireBoard, setDesireBoard] = useState<DesireBoardPayload | null>(() =>
    initialStageARaw?.desire_board && typeof initialStageARaw.desire_board === 'object'
      ? initialStageARaw.desire_board
      : null
  );
  const [candidates, setCandidates] = useState<StageACandidate[]>(() =>
    initialStageARaw ? extractCandidates(initialStageARaw) : []
  );
  const [supply, setSupply] = useState<SupplyBucket[]>(() =>
    initialStageARaw
      ? extractSupply(initialStageARaw, extractCandidates(initialStageARaw))
      : []
  );
  const [activeLane, setActiveLane] = useState<string>('all');
  const [sortBy, setSortBy] = useState<'desire' | 'us_pct' | 'views'>('desire');
  const [pickingId, setPickingId] = useState<string | null>(null);

  // A/B Campaigns Lab state
  const [campaigns, setCampaigns] = useState<AbCampaign[]>(() =>
    initialData ? extractCampaigns(initialData.ab_campaigns ?? initialData) : []
  );
  const [abStatusFilter, setAbStatusFilter] = useState<'active' | 'all' | 'archived'>('active');
  const [reelUrlByCamp, setReelUrlByCamp] = useState<Record<string, string>>({});
  const [reelArmByCamp, setReelArmByCamp] = useState<Record<string, 'A' | 'B'>>({});
  const [busyCampId, setBusyCampId] = useState<string | null>(null);

  const [loadingStageA, setLoadingStageA] = useState<boolean>(false);
  const [loadingAb, setLoadingAb] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const loadStageA = useCallback(async () => {
    setLoadingStageA(true);
    setError(null);
    try {
      const res = await callAppTool<any>('app_stagea_action', {
        model,
        action: 'visual',
        path: '/api/birdseye/v2/stagea-visual',
      });
      const cands = extractCandidates(res);
      setCandidates(cands);
      setSupply(extractSupply(res, cands));
      if (res?.desire_board && typeof res.desire_board === 'object') {
        setDesireBoard(res.desire_board);
      }
    } catch (err: any) {
      setError(String(err?.message ?? err ?? 'Failed to load Stage A Visual Picker'));
    } finally {
      setLoadingStageA(false);
    }
  }, [model]);

  const loadCampaigns = useCallback(async () => {
    setLoadingAb(true);
    setError(null);
    try {
      const res = await callAppTool<any>('app_ab_campaign_save', {
        model,
        action: 'list',
      });
      setCampaigns(extractCampaigns(res));
    } catch (err: any) {
      setError(String(err?.message ?? err ?? 'Failed to load A/B Campaigns'));
    } finally {
      setLoadingAb(false);
    }
  }, [model]);

  useEffect(() => {
    if (subTab === 'stage_a') {
      void loadStageA();
    } else {
      void loadCampaigns();
    }
  }, [subTab, loadStageA, loadCampaigns]);

  // Filtered & sorted Stage A candidates
  const lanes = useMemo(() => {
    const set = new Set<string>();
    candidates.forEach((c) => set.add(c.lane));
    return Array.from(set);
  }, [candidates]);

  const filteredCandidates = useMemo(() => {
    const list =
      activeLane === 'all'
        ? [...candidates]
        : candidates.filter((c) => c.lane === activeLane);
    list.sort((a, b) => {
      const av = a[sortBy] ?? -1;
      const bv = b[sortBy] ?? -1;
      return bv - av;
    });
    return list;
  }, [candidates, activeLane, sortBy]);

  // Batch fetch thumbnails for visible Stage A candidates
  const mediaReqs = useMemo<MediaReq[]>(() => {
    if (subTab !== 'stage_a') return [];
    return filteredCandidates
      .slice(0, 48)
      .filter((c) => Boolean(c.thumb_url))
      .map((c) => ({
        key: `sa_${c.id}`,
        url: c.thumb_url,
        kind: 'dash',
        w: 360,
      }));
  }, [subTab, filteredCandidates]);

  const mediaUrls = useMediaUrls(mediaReqs);

  const handlePickLane = async (cand: StageACandidate) => {
    setPickingId(cand.id);
    try {
      await callAppTool('app_stagea_action', {
        model,
        action: 'pick_lane',
        override: true,
        lane: cand.lane,
        candidate_id: cand.id,
        reel_id: cand.reel_id ?? cand.id,
      });
      setCandidates((prev) =>
        prev.map((c) => ({ ...c, picked: c.id === cand.id }))
      );
      toast(`Picked lane "${cand.lane}" (@${cand.creator}) ✓`);
    } catch (err: any) {
      toast(`Override failed: ${err?.message ?? err}`);
    } finally {
      setPickingId(null);
    }
  };

  const handlePinCandidate = (cand: StageACandidate) => {
    const pinId = `stagea:${cand.id}`;
    addSelection({
      id: pinId,
      kind: 'stagea_outlier',
      title: `Stage A · @${cand.creator} (${cand.lane})`,
      subtitle: `Desire ${fmtScore(cand.desire)} · US ${fmtPct(cand.us_pct)}`,
      thumbUrl: mediaUrls[`sa_${cand.id}`],
      workspace: 'stage_a',
      payload: {
        model,
        id: cand.id,
        reel_id: cand.reel_id,
        lane: cand.lane,
        creator: cand.creator,
        desire: cand.desire,
        us_pct: cand.us_pct,
      },
    });
    toast(`Pinned @${cand.creator} to Co-Steer Tray`);
  };

  const handleAddReel = async (camp: AbCampaign) => {
    const url = (reelUrlByCamp[camp.id] ?? '').trim();
    const arm = reelArmByCamp[camp.id] ?? 'A';
    if (!url) {
      toast('Paste an Instagram Reel URL first');
      return;
    }
    setBusyCampId(camp.id);
    try {
      await callAppTool('app_ab_campaign_save', {
        action: 'add_reel',
        campaign_id: camp.id,
        arm,
        url,
      });
      setReelUrlByCamp((prev) => ({ ...prev, [camp.id]: '' }));
      toast(`Added IG Reel to ${camp.title} (Arm ${arm}) ✓`);
      void loadCampaigns();
    } catch (err: any) {
      toast(`Add Reel failed: ${err?.message ?? err}`);
    } finally {
      setBusyCampId(null);
    }
  };

  const handleLockWinner = async (camp: AbCampaign, winner: 'A' | 'B') => {
    setBusyCampId(camp.id);
    try {
      await callAppTool('app_ab_campaign_save', {
        action: 'lock_winner',
        campaign_id: camp.id,
        winner,
      });
      setCampaigns((prev) =>
        prev.map((c) =>
          c.id === camp.id ? { ...c, winner, status: 'locked' } : c
        )
      );
      toast(`Locked Winner: Arm ${winner} on "${camp.title}" ✓`);
    } catch (err: any) {
      toast(`Lock Winner failed: ${err?.message ?? err}`);
    } finally {
      setBusyCampId(null);
    }
  };

  const handleArchiveCampaign = async (camp: AbCampaign) => {
    setBusyCampId(camp.id);
    try {
      await callAppTool('app_ab_campaign_save', {
        action: 'archive',
        campaign_id: camp.id,
      });
      setCampaigns((prev) =>
        prev.map((c) => (c.id === camp.id ? { ...c, status: 'archived' } : c))
      );
      toast(`Archived "${camp.title}"`);
    } catch (err: any) {
      toast(`Archive failed: ${err?.message ?? err}`);
    } finally {
      setBusyCampId(null);
    }
  };

  const handlePinCampaign = (camp: AbCampaign) => {
    const pinId = `ab_campaign:${camp.id}`;
    addSelection({
      id: pinId,
      kind: 'ab_campaign',
      title: `A/B · ${camp.title}`,
      subtitle: `A med ${fmtCompact(camp.arm_a.median_views)} vs B med ${fmtCompact(camp.arm_b.median_views)}${camp.winner ? ` · Winner ${camp.winner}` : ''}`,
      workspace: 'stage_a',
      payload: {
        campaign_id: camp.id,
        status: camp.status,
        winner: camp.winner,
        arm_a: camp.arm_a,
        arm_b: camp.arm_b,
      },
    });
    toast(`Pinned "${camp.title}" to Co-Steer Tray`);
  };

  const totalSupply = supply.reduce((acc, s) => acc + s.count, 0);

  const desireNameByKey = useMemo(() => {
    const map: Record<string, { name: string; truth_tier?: string }> = {};
    const rows = Array.isArray(desireBoard?.desires) ? desireBoard.desires : [];
    for (const d of rows) {
      if (d?.key) {
        map[d.key] = { name: String(d.name || d.key), truth_tier: d.truth_tier };
      }
    }
    return map;
  }, [desireBoard]);

  const startingDesiresList = useMemo(() => {
    const list = desireBoard?.starting_desires ?? desireBoard?.round_state?.starting_desires ?? [];
    return Array.isArray(list) ? list.map((k) => String(k)) : [];
  }, [desireBoard]);

  const currentRound = Number(desireBoard?.round_state?.current_round ?? 1) === 2 ? 2 : 1;
  const perDesireRound = desireBoard?.round_state?.per_desire ?? {};

  const winningDesires: string[] = useMemo(() => {
    const raw =
      desireBoard?.round_state?.winning_desires ??
      desireBoard?.winning_desires ??
      Object.entries(perDesireRound)
        .filter(([, entry]) => Boolean(entry?.round1_passed || String(entry?.status || '').toLowerCase() === 'round1_passed'))
        .map(([k]) => k);
    return Array.isArray(raw) ? raw.map((k) => String(k)) : [];
  }, [desireBoard, perDesireRound]);

  const compatibleNextDesires: CompatibleNextDesire[] = useMemo(() => {
    const raw =
      desireBoard?.round_state?.compatible_next_desires ??
      desireBoard?.compatible_next_desires ??
      [];
    if (!Array.isArray(raw)) return [];
    return raw
      .map((item: any): CompatibleNextDesire | null => {
        if (typeof item === 'string') {
          return { key: item, name: desireNameByKey[item]?.name || item.replace(/_/g, ' ') };
        }
        if (item && typeof item === 'object' && (item.key || item.desire_key)) {
          const k = String(item.key || item.desire_key);
          return {
            key: k,
            name: String(item.name || desireNameByKey[k]?.name || k.replace(/_/g, ' ')),
            shared_creators: numOrNull(item.shared_creators) ?? undefined,
            overlap_pct: numOrNull(item.overlap_pct) ?? undefined,
            tier: item.tier ? String(item.tier) : undefined,
            from_desire: item.from_desire ? String(item.from_desire) : undefined,
          };
        }
        return null;
      })
      .filter((x): x is CompatibleNextDesire => x !== null);
  }, [desireBoard, desireNameByKey]);

  const usableFloor = useMemo(() => {
    const raw = desireBoard?.usable_floor ?? initialStageARaw?.need;
    const n = numOrNull(raw);
    return n !== null && n > 0 ? Math.round(n) : 14;
  }, [desireBoard, initialStageARaw]);

  const visibleCampaigns = useMemo(() => {
    if (abStatusFilter === 'all') return campaigns;
    if (abStatusFilter === 'archived') {
      return campaigns.filter((c) => c.status === 'archived');
    }
    return campaigns.filter((c) => c.status !== 'archived');
  }, [campaigns, abStatusFilter]);

  return (
    <div className="hs-col" style={{ gap: 10 }}>
      {/* Sub-tabs */}
      <div className="subtabs" style={{ justifyContent: 'space-between' }}>
        <div className="hs-row" style={{ gap: 6 }}>
          <button
            type="button"
            className={`subtab ${subTab === 'stage_a' ? 'active' : ''}`}
            onClick={() => setSubTab('stage_a')}
          >
            Stage A Visual Picker ({candidates.length})
          </button>
          <button
            type="button"
            className={`subtab ${subTab === 'ab_campaigns' ? 'active' : ''}`}
            onClick={() => setSubTab('ab_campaigns')}
          >
            A/B Campaigns Lab ({campaigns.length})
          </button>
        </div>

        <button
          type="button"
          className="btn btn-sm"
          disabled={subTab === 'stage_a' ? loadingStageA : loadingAb}
          onClick={() =>
            subTab === 'stage_a' ? void loadStageA() : void loadCampaigns()
          }
        >
          {subTab === 'stage_a'
            ? loadingStageA
              ? 'Loading…'
              : '↻ Refresh'
            : loadingAb
              ? 'Loading…'
              : '↻ Refresh'}
        </button>
      </div>

      {error && <div className="banner-warn">⚠ {error}</div>}

      {/* SUB-TAB 1: STAGE A VISUAL PICKER */}
      {subTab === 'stage_a' && (
        <div className="hs-col" style={{ gap: 10 }}>
          {/* Wire #2: 2-Round Desire -> Format Router Card (Multi-Desire Compatible Stacking) */}
          <div className="card hs-col" style={{ gap: 8 }}>
            <div className="hs-row" style={{ justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
              <div className="hs-row" style={{ gap: 6, flexWrap: 'wrap' }}>
                <strong style={{ fontSize: 12.5 }}>2-Round Desire → Format Router</strong>
                <span className={`badge ${currentRound === 2 ? 'badge-success' : 'badge-accent'}`}>
                  {currentRound === 2
                    ? 'Round 2: Expand ONLY to Distinct Market-Proven Format'
                    : 'Round 1: Test Format #1 per Starting Desire'}
                </span>
                {winningDesires.length >= 2 && (
                  <span className="badge badge-success">
                    ★ Stacked Winning Desires ({winningDesires.length} Active)
                  </span>
                )}
              </div>
              <span className="hs-muted" style={{ fontSize: 11 }}>
                Model {model} · {startingDesiresList.length} starting desire{startingDesiresList.length === 1 ? '' : 's'}
              </span>
            </div>
            <span className="hs-muted" style={{ fontSize: 11 }}>
              Round 2 expands strictly to another market-proven distinct format already doing that desire (&gt;={usableFloor} usable Reels, &gt;=5 creators — zero invented formats). Multiple compatible winning desires stack together in Production.
            </span>

            {/* Stacked Winning Desires Highlight Banner (2+ starting desires passed Round 1) */}
            {winningDesires.length >= 2 && (
              <div
                style={{
                  background: 'color-mix(in srgb, var(--hs-success) 12%, var(--hs-bg))',
                  border: '1px solid var(--hs-success)',
                  borderRadius: 'var(--hs-radius-sm)',
                  padding: '7px 10px',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 5,
                }}
              >
                <div className="hs-row" style={{ justifyContent: 'space-between', gap: 6, flexWrap: 'wrap' }}>
                  <strong style={{ fontSize: 11.5 }}>
                    Stacked Winning Desires ({winningDesires.length} Passed Round 1 → Active Production Lanes)
                  </strong>
                  <span className="badge badge-success">Compatible Stack Active</span>
                </div>
                <div className="hs-row" style={{ gap: 6, flexWrap: 'wrap' }}>
                  {winningDesires.map((wkey) => (
                    <span key={wkey} className="badge badge-success">
                      ✓ {desireNameByKey[wkey]?.name || wkey.replace(/_/g, ' ')}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {startingDesiresList.length > 0 ? (
              <div
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))',
                  gap: 8,
                }}
              >
                {startingDesiresList.map((dkey, idx) => {
                  const info = desireNameByKey[dkey];
                  const entry = perDesireRound[dkey];
                  const st = formatRoundStatus(entry);
                  const tier = info?.truth_tier ? formatTruthTierBadge(info.truth_tier) : null;
                  const isWinner = winningDesires.includes(dkey);
                  return (
                    <div
                      key={dkey}
                      style={{
                        background: 'var(--hs-bg)',
                        border: `1px solid ${isWinner ? 'var(--hs-success)' : 'var(--hs-border)'}`,
                        borderRadius: 'var(--hs-radius-sm)',
                        padding: '7px 9px',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: 4,
                      }}
                    >
                      <div className="hs-row" style={{ justifyContent: 'space-between', gap: 6 }}>
                        <strong style={{ fontSize: 12 }}>
                          #{idx + 1} · {info?.name || dkey.replace(/_/g, ' ')}
                        </strong>
                        {tier && <span className={tier.cls}>{tier.label}</span>}
                      </div>
                      <div className="hs-row" style={{ justifyContent: 'space-between', gap: 6 }}>
                        <span className={st.cls}>{st.label}</span>
                        {entry && typeof entry.formats_total === 'number' && (
                          <span className="hs-muted" style={{ fontSize: 10.5 }}>
                            {entry.formats_tested ?? 0}/{entry.formats_total} formats
                            {entry.formats_passed ? ` · ${entry.formats_passed} passed` : ''}
                          </span>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <span className="hs-muted" style={{ fontSize: 11.5 }}>
                No starting test desires set for {model} yet — pick 2–3 compatible desires in Model Birth Studio to activate Round 1/2 routing.
              </span>
            )}

            {/* Compatible Next Desires Fallback Hints */}
            {compatibleNextDesires.length > 0 && (
              <div
                style={{
                  background: 'var(--hs-bg)',
                  border: '1px solid var(--hs-border)',
                  borderRadius: 'var(--hs-radius-sm)',
                  padding: '7px 10px',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 5,
                }}
              >
                <div className="hs-row" style={{ justifyContent: 'space-between', gap: 6, flexWrap: 'wrap' }}>
                  <strong style={{ fontSize: 11.5 }}>
                    Compatible Next Desires (Proven Stack Fallback)
                  </strong>
                  <span className="hs-muted" style={{ fontSize: 10.5 }}>
                    When no distinct market-proven Round 2 format exists (&gt;={usableFloor} usable, &gt;=5 creators)
                  </span>
                </div>
                <div className="hs-row" style={{ gap: 6, flexWrap: 'wrap' }}>
                  {compatibleNextDesires.map((cand) => (
                    <span key={cand.key} className="badge badge-accent">
                      + {cand.name || cand.key.replace(/_/g, ' ')}
                      {cand.shared_creators !== undefined ? ` · ${cand.shared_creators}c` : ''}
                      {cand.overlap_pct !== undefined ? ` (${Math.round(cand.overlap_pct)}%)` : ''}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Source Supply Bar */}
          <div className="card hs-col" style={{ gap: 8 }}>
            <div className="hs-row" style={{ justifyContent: 'space-between' }}>
              <span style={{ fontWeight: 700, fontSize: 12 }}>
                Source Supply Bar ({totalSupply} ready)
              </span>
              <span className="hs-muted" style={{ fontSize: 11 }}>
                Model {model}
              </span>
            </div>
            {supply.length > 0 && totalSupply > 0 ? (
              <>
                <div
                  style={{
                    display: 'flex',
                    height: 9,
                    borderRadius: 999,
                    overflow: 'hidden',
                    background: 'var(--hs-bg-3)',
                    gap: 1,
                  }}
                >
                  {supply.map((b) => (
                    <div
                      key={b.key}
                      style={{
                        width: `${Math.max(2, (b.count / totalSupply) * 100)}%`,
                        background: b.color,
                      }}
                      title={`${b.label}: ${b.count}`}
                    />
                  ))}
                </div>
                <div className="hs-row" style={{ gap: 6 }}>
                  {supply.map((b) => (
                    <span key={b.key} className="badge" style={{ gap: 5 }}>
                      <span
                        style={{
                          width: 7,
                          height: 7,
                          borderRadius: '50%',
                          background: b.color,
                          display: 'inline-block',
                        }}
                      />
                      {b.label}: {b.count}
                    </span>
                  ))}
                </div>
              </>
            ) : (
              <span className="hs-muted">No supply metrics reported yet.</span>
            )}
          </div>

          {/* Lane Filter + Sort Toolbar */}
          <div className="hs-toolbar" style={{ marginBottom: 0 }}>
            <select
              aria-label="Filter by Lane"
              className="select"
              style={{ width: 'auto', minWidth: 140 }}
              value={activeLane}
              onChange={(e) => setActiveLane(e.target.value)}
            >
              <option value="all">All Lanes ({candidates.length})</option>
              {lanes.map((ln) => (
                <option key={ln} value={ln}>
                  {ln}
                </option>
              ))}
            </select>

            <select
              aria-label="Sort Outliers"
              className="select"
              style={{ width: 'auto', minWidth: 150 }}
              value={sortBy}
              onChange={(e) =>
                setSortBy(e.target.value as 'desire' | 'us_pct' | 'views')
              }
            >
              <option value="desire">Sort: Desire Score</option>
              <option value="us_pct">Sort: US %</option>
              <option value="views">Sort: Views</option>
            </select>
          </div>

          {/* Vertical Outlier Thumbnails Grid */}
          {filteredCandidates.length === 0 ? (
            <div className="empty-state">
              {loadingStageA
                ? 'Loading Stage A outlier candidates…'
                : 'No Stage A outlier candidates in this lane.'}
            </div>
          ) : (
            <div className="grid-cards">
              {filteredCandidates.map((cand) => {
                const imgSrc = mediaUrls[`sa_${cand.id}`];
                const pinId = `stagea:${cand.id}`;
                const isPinned = selectedIds.has(pinId);
                return (
                  <div
                    key={cand.id}
                    className={`hs-frame-card ${cand.picked || isPinned ? 'selected' : ''}`}
                  >
                    <div className="hs-thumb-wrap">
                      {imgSrc ? (
                        <img
                          src={imgSrc}
                          alt={`@${cand.creator} outlier`}
                          className="hs-thumb-img"
                        />
                      ) : (
                        <div className="hs-thumb-placeholder">Outlier Frame</div>
                      )}
                      <div className="hs-thumb-badges">
                        <span className="hs-overlay-pill">{cand.lane}</span>
                        {cand.picked && (
                          <span className="hs-overlay-pill accent">PICKED</span>
                        )}
                      </div>
                    </div>

                    <div className="hs-card-body">
                      <div className="hs-card-title" title={`@${cand.creator}`}>
                        @{cand.creator}
                      </div>

                      {/* Wire #2: Per-vertical Round / Desire / Truth Tier Badges */}
                      {(cand.round_label || cand.desire_name || cand.truth_tier) && (
                        <div className="hs-row" style={{ gap: 4 }}>
                          {cand.round_label && (
                            <span className={roundTierBadgeClass(cand.round_tier)}>
                              {cand.round_label}
                            </span>
                          )}
                          {cand.desire_name && (
                            <span
                              className={`badge ${cand.is_starting_desire ? 'badge-accent' : ''}`}
                              title={cand.desire_key || cand.desire_name}
                            >
                              {cand.desire_name}
                            </span>
                          )}
                          {cand.truth_tier && (
                            <span className={formatTruthTierBadge(cand.truth_tier).cls}>
                              {formatTruthTierBadge(cand.truth_tier).label}
                            </span>
                          )}
                        </div>
                      )}

                      {/* Desire / US Score Pills */}
                      <div className="hs-row" style={{ gap: 4 }}>
                        <span className="badge badge-accent">
                          Des {fmtScore(cand.desire)}
                        </span>
                        <span className="badge badge-success">
                          US {fmtPct(cand.us_pct)}
                        </span>
                      </div>

                      {cand.hook && (
                        <div
                          className="hs-muted"
                          style={{
                            fontSize: 11,
                            display: '-webkit-box',
                            WebkitLineClamp: 2,
                            WebkitBoxOrient: 'vertical',
                            overflow: 'hidden',
                          }}
                          title={cand.hook}
                        >
                          {cand.hook}
                        </div>
                      )}

                      <div className="hs-card-actions">
                        <button
                          type="button"
                          className={`btn btn-sm ${cand.picked ? 'btn-success' : 'btn-primary'}`}
                          disabled={pickingId === cand.id}
                          onClick={() => void handlePickLane(cand)}
                        >
                          {pickingId === cand.id
                            ? '…'
                            : cand.picked
                              ? '✓ Picked'
                              : 'Pick Lane'}
                        </button>
                        <button
                          type="button"
                          className={`btn btn-sm ${isPinned ? 'btn-success' : ''}`}
                          onClick={() => handlePinCandidate(cand)}
                        >
                          {isPinned ? '✓ Pin' : '+ Pin'}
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

      {/* SUB-TAB 2: A/B CAMPAIGNS LAB */}
      {subTab === 'ab_campaigns' && (
        <div className="hs-col" style={{ gap: 10 }}>
          <div className="hs-row" style={{ gap: 6 }}>
            {(['active', 'all', 'archived'] as const).map((st) => (
              <button
                key={st}
                type="button"
                className={`hs-toggle ${abStatusFilter === st ? 'on' : ''}`}
                onClick={() => setAbStatusFilter(st)}
              >
                {st === 'active'
                  ? 'Active & Locked'
                  : st === 'archived'
                    ? 'Archived'
                    : 'All Campaigns'}
              </button>
            ))}
          </div>

          {visibleCampaigns.length === 0 ? (
            <div className="empty-state">
              {loadingAb
                ? 'Loading A/B campaigns…'
                : 'No A/B campaigns match this filter.'}
            </div>
          ) : (
            <div className="hs-col" style={{ gap: 12 }}>
              {visibleCampaigns.map((camp) => {
                const isBusy = busyCampId === camp.id;
                const pinId = `ab_campaign:${camp.id}`;
                const isPinned = selectedIds.has(pinId);
                const selectedArm = reelArmByCamp[camp.id] ?? 'A';
                const pasteUrl = reelUrlByCamp[camp.id] ?? '';

                return (
                  <div key={camp.id} className="card hs-col" style={{ gap: 10 }}>
                    {/* Campaign Header */}
                    <div
                      className="hs-row"
                      style={{ justifyContent: 'space-between', alignItems: 'flex-start' }}
                    >
                      <div className="hs-col" style={{ gap: 3 }}>
                        <div className="hs-row" style={{ gap: 6 }}>
                          <span style={{ fontWeight: 700, fontSize: 14 }}>
                            {camp.title}
                          </span>
                          <span
                            className={`badge ${
                              camp.winner
                                ? 'badge-success'
                                : camp.status === 'archived'
                                  ? ''
                                  : 'badge-accent'
                            }`}
                          >
                            {camp.winner ? `Winner: Arm ${camp.winner}` : camp.status}
                          </span>
                        </div>
                        {camp.hypothesis && (
                          <span className="hs-muted">{camp.hypothesis}</span>
                        )}
                      </div>

                      <div className="hs-row" style={{ gap: 5 }}>
                        <button
                          type="button"
                          className={`btn btn-sm ${isPinned ? 'btn-success' : ''}`}
                          onClick={() => handlePinCampaign(camp)}
                        >
                          {isPinned ? '✓ Pinned' : '+ Pin'}
                        </button>
                        {camp.status !== 'archived' && (
                          <button
                            type="button"
                            className="btn btn-sm btn-ghost"
                            disabled={isBusy}
                            onClick={() => void handleArchiveCampaign(camp)}
                          >
                            Archive
                          </button>
                        )}
                      </div>
                    </div>

                    {/* Side-by-side Arm A vs Arm B Scoreboard */}
                    <div
                      style={{
                        display: 'grid',
                        gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
                        gap: 10,
                      }}
                    >
                      {([
                        { key: 'A' as const, arm: camp.arm_a, other: camp.arm_b },
                        { key: 'B' as const, arm: camp.arm_b, other: camp.arm_a },
                      ]).map(({ key, arm, other }) => {
                        const isWinner = camp.winner?.toUpperCase() === key;
                        const metrics: Array<{
                          label: string;
                          val: string;
                          leads?: boolean;
                        }> = [
                          {
                            label: 'Median Views',
                            val: fmtCompact(arm.median_views),
                            leads:
                              arm.median_views !== null &&
                              other.median_views !== null &&
                              arm.median_views > other.median_views,
                          },
                          {
                            label: 'Avg Views',
                            val: fmtCompact(arm.avg_views),
                            leads:
                              arm.avg_views !== null &&
                              other.avg_views !== null &&
                              arm.avg_views > other.avg_views,
                          },
                          {
                            label: 'Skip %',
                            val: fmtPct(arm.skip_pct),
                            leads:
                              arm.skip_pct !== null &&
                              other.skip_pct !== null &&
                              arm.skip_pct < other.skip_pct,
                          },
                          {
                            label: 'Watch',
                            val: fmtWatch(arm.watch_sec),
                            leads:
                              arm.watch_sec !== null &&
                              other.watch_sec !== null &&
                              arm.watch_sec > other.watch_sec,
                          },
                          {
                            label: 'US %',
                            val: fmtPct(arm.us_pct),
                            leads:
                              arm.us_pct !== null &&
                              other.us_pct !== null &&
                              arm.us_pct > other.us_pct,
                          },
                          {
                            label: 'PVR %',
                            val: fmtPct(arm.pvr_pct),
                            leads:
                              arm.pvr_pct !== null &&
                              other.pvr_pct !== null &&
                              arm.pvr_pct > other.pvr_pct,
                          },
                          {
                            label: 'Mature 48h',
                            val:
                              arm.mature_48h !== null
                                ? `${arm.mature_48h}/${arm.reels_count || arm.mature_48h}`
                                : `${arm.reels_count} reels`,
                          },
                        ];

                        return (
                          <div
                            key={key}
                            style={{
                              background: 'var(--hs-bg)',
                              border: isWinner
                                ? '1.5px solid var(--hs-success)'
                                : '1px solid var(--hs-border)',
                              borderRadius: 'var(--hs-radius-sm)',
                              padding: 10,
                              display: 'flex',
                              flexDirection: 'column',
                              gap: 8,
                            }}
                          >
                            <div
                              className="hs-row"
                              style={{ justifyContent: 'space-between' }}
                            >
                              <div className="hs-row" style={{ gap: 6 }}>
                                <span
                                  className={`badge ${key === 'A' ? 'badge-accent' : 'badge-warn'}`}
                                >
                                  Arm {key}
                                </span>
                                <span style={{ fontWeight: 700, fontSize: 12 }}>
                                  {arm.label}
                                </span>
                              </div>
                              {isWinner ? (
                                <span className="badge badge-success">★ Winner</span>
                              ) : (
                                camp.status !== 'archived' && (
                                  <button
                                    type="button"
                                    className="btn btn-sm"
                                    disabled={isBusy}
                                    onClick={() => void handleLockWinner(camp, key)}
                                  >
                                    Lock Winner
                                  </button>
                                )
                              )}
                            </div>

                            <div
                              style={{
                                display: 'grid',
                                gridTemplateColumns: 'repeat(2, minmax(0, 1fr))',
                                gap: 6,
                              }}
                            >
                              {metrics.map((m) => (
                                <div
                                  key={m.label}
                                  style={{
                                    padding: '5px 7px',
                                    borderRadius: 6,
                                    background: m.leads
                                      ? 'var(--hs-success-bg)'
                                      : 'var(--hs-bg-2)',
                                    display: 'flex',
                                    justifyContent: 'space-between',
                                    alignItems: 'center',
                                    gap: 4,
                                  }}
                                >
                                  <span
                                    style={{
                                      fontSize: 10.5,
                                      color: 'var(--hs-text-2)',
                                    }}
                                  >
                                    {m.label}
                                  </span>
                                  <span
                                    style={{
                                      fontSize: 11.5,
                                      fontWeight: 700,
                                      color: m.leads
                                        ? 'var(--hs-success)'
                                        : 'var(--hs-text)',
                                    }}
                                  >
                                    {m.val}
                                  </span>
                                </div>
                              ))}
                            </div>
                          </div>
                        );
                      })}
                    </div>

                    {/* Inline + Paste IG Reel URL */}
                    {camp.status !== 'archived' && (
                      <div className="hs-row" style={{ gap: 6 }}>
                        <select
                          aria-label="Target Arm"
                          className="select"
                          style={{ width: 88, flexShrink: 0 }}
                          value={selectedArm}
                          onChange={(e) =>
                            setReelArmByCamp((prev) => ({
                              ...prev,
                              [camp.id]: e.target.value === 'B' ? 'B' : 'A',
                            }))
                          }
                        >
                          <option value="A">Arm A</option>
                          <option value="B">Arm B</option>
                        </select>
                        <input
                          type="url"
                          className="input"
                          style={{ flex: 1, minWidth: 160 }}
                          placeholder="+ Paste IG Reel URL (https://www.instagram.com/reel/...)"
                          value={pasteUrl}
                          onChange={(e) =>
                            setReelUrlByCamp((prev) => ({
                              ...prev,
                              [camp.id]: e.target.value,
                            }))
                          }
                          onKeyDown={(e) => {
                            if (e.key === 'Enter') {
                              e.preventDefault();
                              void handleAddReel(camp);
                            }
                          }}
                        />
                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          disabled={isBusy || !pasteUrl.trim()}
                          onClick={() => void handleAddReel(camp)}
                        >
                          {isBusy ? 'Adding…' : '+ Add Reel'}
                        </button>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  callAppTool,
  type MediaReq,
  useMediaUrls,
  type ViewProps,
  type WorkspaceKey,
} from '../lib/bridge';

export interface BirdsEyeTestsViewProps extends ViewProps {
  onNavigate?: (ws: WorkspaceKey) => void;
}

type SubTabKey = 'map' | 'tests' | 'desires' | 'stories' | 'decisions';
type TestFilterKey = 'all' | 'running' | 'reel' | 'carousel' | 'ab';

interface StationItem {
  id: string;
  key: string;
  name: string;
  label: string;
  state: 'ok' | 'warn' | 'red' | 'na';
  summary: string;
  now: number | string | null;
  bar: number | string | null;
  n: number | null;
  unit: string;
  sub: string;
  owner: string;
  mine: boolean;
  tight: boolean;
}

interface UnifiedTestItem {
  id: string;
  title: string;
  domain: 'reel' | 'carousel' | 'ab';
  stage: string;
  status: string;
  account: string;
  handle: string;
  posted_n: number | null;
  target_n: number | null;
  us_pct: number | null;
  pvr_pct: number | null;
  views: number | null;
  verdict: string;
  created_at: string;
  extra?: string;
}

interface DecisionOption {
  index: number | string;
  label: string;
}

interface DecisionItem {
  key: string;
  title: string;
  question: string;
  options: DecisionOption[];
  why: string;
  what_changes: string;
  owner: string;
  bot: string;
  age_h: number | null;
  recommended: string;
  severity: string;
  answer_via: string;
}

interface ManualFlagItem {
  shortcode: string;
  account: string;
  reason: string;
  flagged_at: string;
  raw?: any;
}

interface StoryPreviewItem {
  filename: string;
  url: string;
  mtime?: string | number;
}

interface DesireBoardMoney {
  total_credited_net_usd?: number | null;
  traced_net_usd?: number | null;
  whales_200_plus?: number | null;
  net_per_1m_views?: number | null;
  verdict?: string;
}

interface DesireBoardRow {
  key: string;
  name: string;
  sells?: string;
  truth_tier?: string;
  has_verified_buyers?: boolean;
  count?: number | null;
  creators?: number | null;
  outlier_rate?: number | null;
  contrarian_pick?: boolean;
  contrarian_score?: number | null;
  status?: string;
  ceo_money?: DesireBoardMoney | null;
}

interface MarketDesireStackItem {
  id: string;
  label: string;
  desire_keys: string[];
  desire_names: string[];
  shared_creators_2plus: number | null;
  shared_creators_3plus: number | null;
  has_verified_buyers: boolean;
  top_creators: string[];
}

const TRUTH_TIER_RANK: Record<string, number> = {
  verified_real_buyer_desire: 1,
  validated_attention_or_pvr: 2,
  market_proven: 3,
  market_signal: 4,
  emerging: 5,
  empty_reach_or_weak: 6,
};

function truthTierMeta(tier?: string, hasBuyers?: boolean): { label: string; cls: string; rank: number } {
  const t = String(tier || '').toLowerCase();
  if (hasBuyers || t === 'verified_real_buyer_desire') {
    return { label: 'Verified Buyer Desire', cls: 'badge badge-success', rank: 1 };
  }
  if (t === 'validated_attention_or_pvr') {
    return { label: 'Validated PVR', cls: 'badge badge-accent', rank: 2 };
  }
  if (t === 'market_proven') {
    return { label: 'Market Proven', cls: 'badge badge-warn', rank: 3 };
  }
  if (t === 'market_signal') {
    return { label: 'Market Signal', cls: 'badge', rank: 4 };
  }
  if (t === 'empty_reach_or_weak') {
    return { label: 'Weak Reach', cls: 'badge badge-danger', rank: 6 };
  }
  return { label: 'Emerging', cls: 'badge', rank: TRUTH_TIER_RANK[t] ?? 5 };
}

function fmtUsd(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '—';
  return `$${v.toLocaleString(undefined, { minimumFractionDigits: 0, maximumFractionDigits: 2 })}`;
}

function formatDesireRoundStatus(entry: any, isStarting: boolean): { label: string; cls: string } | null {
  if (!isStarting && !entry) return null;
  const st = String(entry?.status || '').toLowerCase();
  if (entry?.round1_passed || st === 'round1_passed') {
    return { label: 'Round 2 · Expand #2–#3', cls: 'badge badge-success' };
  }
  if (entry?.round1_running || st === 'round1_running') {
    return { label: 'Round 1 · Running', cls: 'badge badge-accent' };
  }
  if (entry?.round1_failed || st === 'round1_failed') {
    return { label: 'Round 1 · Failed', cls: 'badge badge-danger' };
  }
  return { label: 'Round 1 · Pending', cls: 'badge badge-warn' };
}

const STATION_WORKSPACE_JUMP: Record<string, { ws: WorkspaceKey; label: string }> = {
  creators: { ws: 'persona_visits', label: 'Persona Visits' },
  sources: { ws: 'persona_visits', label: 'Persona Visits' },
  carousels: { ws: 'profile_grid', label: 'IG Grid' },
  chat: { ws: 'bridge_page', label: 'Bridge Link' },
  stage_a: { ws: 'stage_a', label: 'Stage A & A/B' },
};

function numOrNull(v: unknown): number | null {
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

function fmtAge(ageH: number | null | undefined): string {
  if (ageH === null || ageH === undefined || !Number.isFinite(ageH)) return '';
  if (ageH >= 24) return `${(ageH / 24).toFixed(1)}d`;
  return `${Math.round(ageH)}h`;
}

function normalizeState(s: unknown): 'ok' | 'warn' | 'red' | 'na' {
  const v = String(s ?? '').toLowerCase();
  if (v === 'ok' || v === 'green' || v === 'good' || v === 'pass') return 'ok';
  if (v === 'warn' || v === 'yellow' || v === 'amber') return 'warn';
  if (v === 'red' || v === 'danger' || v === 'fail' || v === 'error' || v === 'down') return 'red';
  return 'na';
}

function stateDotColor(state: 'ok' | 'warn' | 'red' | 'na'): string {
  if (state === 'ok') return 'var(--hs-success)';
  if (state === 'warn') return 'var(--hs-warn)';
  if (state === 'red') return 'var(--hs-danger)';
  return 'var(--hs-text-3)';
}

function stateBadgeClass(state: string): string {
  const s = state.toLowerCase();
  if (['ok', 'green', 'passed', 'pass', 'winner', 'locked', 'done'].includes(s)) {
    return 'badge badge-success';
  }
  if (['running', 'active', 'planned', 'open'].includes(s)) {
    return 'badge badge-accent';
  }
  if (['warn', 'yellow', 'amber', 'pending', 'paused', 'medium'].includes(s)) {
    return 'badge badge-warn';
  }
  if (['red', 'failed', 'fail', 'killed', 'danger', 'high', 'critical', 'down'].includes(s)) {
    return 'badge badge-danger';
  }
  return 'badge';
}

function parseStations(raw: any): StationItem[] {
  const arr = Array.isArray(raw?.stations) ? raw.stations : [];
  return arr.map((st: any, idx: number) => ({
    id: String(st?.id ?? st?.key ?? `st_${idx}`),
    key: String(st?.key ?? st?.id ?? `st_${idx}`),
    name: String(st?.name ?? st?.label ?? st?.key ?? `Station ${idx + 1}`),
    label: String(st?.label ?? st?.name ?? st?.key ?? `Station ${idx + 1}`),
    state: normalizeState(st?.state),
    summary: String(st?.summary ?? ''),
    now: st?.now ?? null,
    bar: st?.bar ?? null,
    n: numOrNull(st?.n),
    unit: String(st?.unit ?? ''),
    sub: String(st?.sub ?? ''),
    owner: String(st?.owner ?? ''),
    mine: Boolean(st?.mine),
    tight: Boolean(st?.tight),
  }));
}

function formatStationNow(st: StationItem): string | null {
  const rawNow = st.now !== null && st.now !== undefined ? String(st.now).trim() : '';
  const unit = st.unit.trim();
  if (!rawNow) {
    if (st.n !== null) {
      return unit ? `${st.n} ${unit}` : String(st.n);
    }
    return null;
  }
  if (!unit) return rawNow;
  const isBareNumber = /^-?\d+(?:\.\d+)?$/.test(rawNow);
  if (isBareNumber && !rawNow.toLowerCase().includes(unit.toLowerCase())) {
    return `${rawNow} ${unit}`;
  }
  return rawNow;
}

function deriveTargetFromStation(st: StationItem): string | null {
  const unit = st.unit.trim();
  const sub = st.sub.trim();
  const ofMatch = /^of\s+(\d+)$/i.exec(unit);
  if (ofMatch) {
    const goal = ofMatch[1];
    switch (st.key) {
      case 'making':
      case 'sources':
        return `${goal}/wk`;
      case 'posting':
        return `${goal}/day`;
      case 'accounts':
        return `${goal} spares`;
      case 'clusters':
        return `${goal} ready`;
      case 'stage_a':
        return `${goal} Reels`;
      case 'production':
        return `${goal} read`;
      default:
        return goal;
    }
  }
  if (st.key === 'stories') {
    const m = /of\s+(\d+d)/i.exec(sub);
    return m ? `${m[1]} runway` : '14d runway';
  }
  if (st.key === 'carousels') {
    const m = /\/(\d+)\s+posted\s+(\d+d)/i.exec(sub);
    return m ? `${m[1]} / ${m[2]}` : '6 / 7d';
  }
  if (st.key === 'review') return '0 (<24h)';
  if (st.key === 'decisions') return '0 waiting';
  if (st.key === 'creators') return '5 / 14d';
  if (st.key === 'chat') return '12% DM→PPV';
  if (st.key === 'scoring' || st.key === 'reads') return 'live';
  return null;
}

function formatStationTarget(st: StationItem): string | null {
  const rawBar = st.bar !== null && st.bar !== undefined ? String(st.bar).trim() : '';
  const sub = st.sub.trim();
  const unit = st.unit.trim();

  if (!rawBar || (sub && rawBar.toLowerCase() === sub.toLowerCase())) {
    return deriveTargetFromStation(st);
  }
  const isBareNumber = /^-?\d+(?:\.\d+)?$/.test(rawBar);
  if (isBareNumber && unit && !/^of\s+/i.test(unit) && !rawBar.toLowerCase().includes(unit.toLowerCase())) {
    return `${rawBar} ${unit}`;
  }
  return rawBar;
}

function formatStationSubtitle(
  st: StationItem,
  nowText: string | null,
  targetText: string | null
): string | null {
  const sub = st.sub.trim();
  if (sub) {
    if (targetText && sub.toLowerCase() === targetText.toLowerCase()) return null;
    if (nowText && sub.toLowerCase() === nowText.toLowerCase()) return null;
    return sub;
  }
  const summary = st.summary.trim();
  if (!summary) return null;
  if (nowText && summary.toLowerCase() === nowText.toLowerCase()) return null;
  if (targetText && summary.toLowerCase() === targetText.toLowerCase()) return null;
  return summary;
}

function parseTests(raw: any): UnifiedTestItem[] {
  const testsObj = raw?.tests && typeof raw.tests === 'object' ? raw.tests : {};
  const out: UnifiedTestItem[] = [];

  const pushDomainTests = (list: any[], fallbackDomain: 'reel' | 'carousel') => {
    for (let i = 0; i < list.length; i++) {
      const t = list[i];
      if (!t || typeof t !== 'object') continue;
      const dom =
        String(t.domain ?? fallbackDomain).toLowerCase() === 'carousel' ? 'carousel' : 'reel';
      out.push({
        id: String(t.id ?? `${dom}_${i}`),
        title: String(t.title ?? t.name ?? `${dom} test #${i + 1}`),
        domain: dom,
        stage: String(t.stage ?? ''),
        status: String(t.status ?? 'planned').toLowerCase(),
        account: String(t.account ?? ''),
        handle: String(t.handle ?? t.account ?? '').replace(/^@/, ''),
        posted_n: numOrNull(t.posted_n),
        target_n: numOrNull(t.target_n),
        us_pct: numOrNull(t.us_pct),
        pvr_pct: numOrNull(t.pvr_pct),
        views: numOrNull(t.views),
        verdict: String(t.verdict ?? ''),
        created_at: String(t.created_at ?? ''),
      });
    }
  };

  if (Array.isArray(testsObj.reel_tests)) pushDomainTests(testsObj.reel_tests, 'reel');
  if (Array.isArray(testsObj.carousel_tests)) pushDomainTests(testsObj.carousel_tests, 'carousel');

  const abList = Array.isArray(testsObj.ab_campaigns) ? testsObj.ab_campaigns : [];
  for (let i = 0; i < abList.length; i++) {
    const c = abList[i];
    if (!c || typeof c !== 'object') continue;
    const armA = c.arm_a ?? c.arms?.A ?? c.arms?.a ?? {};
    const armB = c.arm_b ?? c.arms?.B ?? c.arms?.b ?? {};
    const statsA = armA?.stats ?? armA ?? {};
    const statsB = armB?.stats ?? armB ?? {};
    const countA =
      Number(armA?.reels_count ?? statsA?.reels_count ?? (Array.isArray(armA?.reels) ? armA.reels.length : 0)) || 0;
    const countB =
      Number(armB?.reels_count ?? statsB?.reels_count ?? (Array.isArray(armB?.reels) ? armB.reels.length : 0)) || 0;
    const statusRaw = String(c.status ?? (c.archived ? 'archived' : c.winner ? 'passed' : 'running')).toLowerCase();
    const normStatus = statusRaw === 'active' ? 'running' : statusRaw;
    const usA = numOrNull(statsA?.us_pct ?? statsA?.us_share);
    const usB = numOrNull(statsB?.us_pct ?? statsB?.us_share);
    const pvrA = numOrNull(statsA?.pvr_pct ?? statsA?.pvr);
    const pvrB = numOrNull(statsB?.pvr_pct ?? statsB?.pvr);
    const viewsA = numOrNull(statsA?.median_views ?? statsA?.avg_views);
    const viewsB = numOrNull(statsB?.median_views ?? statsB?.avg_views);

    out.push({
      id: String(c.id ?? c.campaign_id ?? `ab_${i}`),
      title: String(c.title ?? c.name ?? `A/B Campaign #${i + 1}`),
      domain: 'ab',
      stage: c.winner ? `Winner: ${c.winner}` : 'A vs B',
      status: normStatus,
      account: String(c.account ?? c.model ?? ''),
      handle: String(c.handle ?? c.account ?? '').replace(/^@/, ''),
      posted_n: countA + countB,
      target_n: numOrNull(c.target_n),
      us_pct: usA ?? usB,
      pvr_pct: pvrA ?? pvrB,
      views: viewsA ?? viewsB,
      verdict: String(c.verdict ?? (c.winner ? `Winner ${c.winner}` : '')),
      created_at: String(c.created_at ?? ''),
      extra: `${armA?.label ?? 'Arm A'} (${countA}) vs ${armB?.label ?? 'Arm B'} (${countB})`,
    });
  }

  return out;
}

function parseDecisions(raw: any): DecisionItem[] {
  const arr = Array.isArray(raw?.decisions) ? raw.decisions : [];
  return arr.map((d: any, idx: number) => {
    const rawOpts = Array.isArray(d?.options) ? d.options : [];
    const options: DecisionOption[] = rawOpts.map((opt: any, oIdx: number) => {
      if (typeof opt === 'string') return { index: oIdx + 1, label: opt };
      return {
        index: opt?.index ?? oIdx + 1,
        label: String(opt?.label ?? opt?.text ?? opt?.value ?? `Option ${oIdx + 1}`),
      };
    });
    return {
      key: String(d?.key ?? d?.id ?? `DEC-${idx}`),
      title: String(d?.title ?? d?.key ?? `Decision ${idx + 1}`),
      question: String(d?.question ?? ''),
      options,
      why: String(d?.why ?? ''),
      what_changes: String(d?.what_changes ?? ''),
      owner: String(d?.owner ?? ''),
      bot: String(d?.bot ?? ''),
      age_h: numOrNull(d?.age_h),
      recommended: String(d?.recommended ?? ''),
      severity: String(d?.severity ?? ''),
      answer_via: String(d?.answer_via ?? ''),
    };
  });
}

function parseManualFlags(rawArchive: any): ManualFlagItem[] {
  const mf = rawArchive?.manual_flags;
  if (Array.isArray(mf)) {
    return mf
      .map((item: any) => {
        if (typeof item === 'string') {
          return { shortcode: item, account: '', reason: 'Manual flag', flagged_at: '' };
        }
        return {
          shortcode: String(item?.shortcode ?? item?.code ?? item?.id ?? ''),
          account: String(item?.account ?? item?.handle ?? ''),
          reason: String(item?.reason ?? item?.note ?? 'Manual flag'),
          flagged_at: String(item?.flagged_at ?? item?.ts ?? item?.created_at ?? ''),
          raw: item,
        };
      })
      .filter((x) => x.shortcode);
  }
  if (mf && typeof mf === 'object') {
    return Object.entries(mf)
      .map(([code, val]: [string, any]) => ({
        shortcode: String(val?.shortcode ?? code),
        account: String(val?.account ?? val?.handle ?? ''),
        reason: typeof val === 'string' ? val : String(val?.reason ?? val?.note ?? 'Manual flag'),
        flagged_at: String(val?.flagged_at ?? val?.ts ?? ''),
        raw: val,
      }))
      .filter((x) => x.shortcode);
  }
  return [];
}

function describeAlert(item: any): string {
  if (typeof item === 'string') return item;
  if (!item || typeof item !== 'object') return String(item ?? '');
  const parts = [
    item.title ?? item.name ?? item.service ?? item.station ?? item.key,
    item.message ?? item.summary ?? item.detail ?? item.reason ?? item.state,
  ].filter(Boolean);
  return parts.join(' — ') || JSON.stringify(item);
}

function describeMove(move: any): { headline: string; detail: string } | null {
  if (!move) return null;
  if (typeof move === 'string') return { headline: move, detail: '' };
  if (typeof move !== 'object') return null;
  const headline = String(
    move.title ?? move.move ?? move.action ?? move.label ?? move.summary ?? ''
  ).trim();
  const detail = String(
    move.detail ?? move.why ?? move.reason ?? move.next ?? move.sub ?? ''
  ).trim();
  if (!headline && !detail) return null;
  return { headline: headline || detail, detail: headline ? detail : '' };
}

export function BirdsEyeTestsView({
  initialData,
  initialArgs,
  activeModel,
  onModelChange,
  addSelection,
  selectedIds,
  toast,
  onNavigate,
}: BirdsEyeTestsViewProps) {
  const [model, setModel] = useState<string>(() =>
    String(activeModel ?? initialArgs?.model ?? initialData?.model_id ?? 'M1')
  );
  useEffect(() => {
    if (activeModel && activeModel !== model) {
      setModel(activeModel);
    }
  }, [activeModel]);
  const [subTab, setSubTab] = useState<SubTabKey>(() => {
    const t = String(initialArgs?.tab ?? 'map').toLowerCase();
    if (t === 'tests' || t === 'desires' || t === 'stories' || t === 'decisions') return t;
    return 'map';
  });

  const [data, setData] = useState<any>(() =>
    initialData &&
    (initialData.stations || initialData.tests || initialData.decisions || initialData.desire_board)
      ? initialData
      : null
  );
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  // Map sub-tab selected station for quick inspection
  const [selectedStationKey, setSelectedStationKey] = useState<string | null>(null);

  // Tests sub-tab filter
  const [testFilter, setTestFilter] = useState<TestFilterKey>('all');

  // Desires sub-tab Market Desire Stack filter ('all' or stack id e.g. 'STK-1')
  const [activeStackFilter, setActiveStackFilter] = useState<string>('all');

  // Decisions sub-tab inputs & busy states
  const [answerDraftByKey, setAnswerDraftByKey] = useState<Record<string, string>>({});
  const [selectedOptByKey, setSelectedOptByKey] = useState<Record<string, DecisionOption | null>>({});
  const [submittingDecisionKey, setSubmittingDecisionKey] = useState<string | null>(null);

  // Archive unflag busy state
  const [unflaggingCode, setUnflaggingCode] = useState<string | null>(null);

  const loadData = useCallback(
    async (opts?: { refresh?: boolean; quiet?: boolean }) => {
      if (!opts?.quiet) setLoading(true);
      setError(null);
      try {
        const res = await callAppTool<any>('app_stagea_action', {
          model,
          action: 'birdseye_full',
          ...(opts?.refresh ? { refresh: 1 } : {}),
        });
        if (res && res.ok === false && res.error) {
          setError(String(res.error));
        } else if (res) {
          setData(res);
        }
      } catch (err: any) {
        setError(err?.message ? String(err.message) : 'Failed to load Bird\'s-Eye data');
      } finally {
        setLoading(false);
      }
    },
    [model]
  );

  useEffect(() => {
    if (
      initialData &&
      (initialData.stations || initialData.tests || initialData.decisions || initialData.desire_board)
    ) {
      setData(initialData);
    }
  }, [initialData]);

  // Zero-restart live load on mount / model change
  useEffect(() => {
    void loadData();
  }, [loadData]);

  const stations = useMemo(() => parseStations(data), [data]);
  const allTests = useMemo(() => parseTests(data), [data]);
  const decisions = useMemo(() => parseDecisions(data), [data]);

  // Wire #3: Open Desire Truth Board
  const desireBoard =
    data?.desire_board && typeof data.desire_board === 'object' ? data.desire_board : null;

  const desireRows: DesireBoardRow[] = useMemo(() => {
    const arr = Array.isArray(desireBoard?.desires) ? desireBoard.desires : [];
    const parsed: DesireBoardRow[] = arr
      .filter((d: any) => d && typeof d === 'object' && d.key)
      .map((d: any) => ({
        key: String(d.key),
        name: String(d.name ?? d.viewer_feeling ?? d.key),
        sells: d.sells ? String(d.sells) : undefined,
        truth_tier: d.truth_tier ? String(d.truth_tier) : undefined,
        has_verified_buyers: Boolean(d.has_verified_buyers || d.verification?.has_verified_buyers),
        count: numOrNull(d.count),
        creators: numOrNull(d.creators),
        outlier_rate: numOrNull(d.outlier_rate),
        contrarian_pick: Boolean(d.contrarian_pick),
        contrarian_score: numOrNull(d.contrarian_score),
        status: d.status ? String(d.status) : undefined,
        ceo_money:
          d.ceo_money && typeof d.ceo_money === 'object'
            ? {
                total_credited_net_usd: numOrNull(d.ceo_money.total_credited_net_usd),
                traced_net_usd: numOrNull(d.ceo_money.traced_net_usd),
                whales_200_plus: numOrNull(d.ceo_money.whales_200_plus),
                net_per_1m_views: numOrNull(d.ceo_money.net_per_1m_views),
                verdict: d.ceo_money.verdict ? String(d.ceo_money.verdict) : undefined,
              }
            : null,
      }));
    parsed.sort((a, b) => {
      const ra = truthTierMeta(a.truth_tier, a.has_verified_buyers).rank;
      const rb = truthTierMeta(b.truth_tier, b.has_verified_buyers).rank;
      if (ra !== rb) return ra - rb;
      return (b.count ?? 0) - (a.count ?? 0);
    });
    return parsed;
  }, [desireBoard]);

  const emergingDesires: DesireBoardRow[] = useMemo(() => {
    const arr = Array.isArray(desireBoard?.emerging) ? desireBoard.emerging : [];
    return arr
      .filter((d: any) => d && typeof d === 'object' && (d.key || d.name))
      .map((d: any, idx: number) => ({
        key: String(d.key ?? `em_${idx}`),
        name: String(d.name ?? d.viewer_feeling ?? d.key ?? `Emerging #${idx + 1}`),
        sells: d.sells ? String(d.sells) : undefined,
        truth_tier: d.truth_tier ? String(d.truth_tier) : 'emerging',
        has_verified_buyers: Boolean(d.has_verified_buyers || d.verification?.has_verified_buyers),
        count: numOrNull(d.count),
        creators: numOrNull(d.creators),
        outlier_rate: numOrNull(d.outlier_rate),
        contrarian_pick: Boolean(d.contrarian_pick),
        contrarian_score: numOrNull(d.contrarian_score),
        status: d.status ? String(d.status) : undefined,
      }));
  }, [desireBoard]);

  const boardStartingDesires: string[] = useMemo(() => {
    const arr = desireBoard?.starting_desires ?? desireBoard?.round_state?.starting_desires ?? [];
    return Array.isArray(arr) ? arr.map((k: any) => String(k)) : [];
  }, [desireBoard]);

  const boardPerDesireRound: Record<string, any> = useMemo(() => {
    const p = desireBoard?.round_state?.per_desire;
    return p && typeof p === 'object' ? p : {};
  }, [desireBoard]);

  const boardHasCeoMoney = useMemo(
    () => desireRows.some((d) => d.ceo_money !== null && d.ceo_money !== undefined),
    [desireRows]
  );

  const marketStacks: MarketDesireStackItem[] = useMemo(() => {
    const arr = Array.isArray(desireBoard?.stacks) ? desireBoard.stacks : [];
    return arr
      .filter((s: any) => s && typeof s === 'object' && Array.isArray(s.desire_keys) && s.desire_keys.length > 0)
      .map((s: any, idx: number) => ({
        id: String(s.id ?? `STK-${idx + 1}`),
        label: String(s.label ?? s.name ?? `Market Stack ${idx + 1}`),
        desire_keys: s.desire_keys.map((k: any) => String(k)),
        desire_names: Array.isArray(s.desire_names) ? s.desire_names.map((n: any) => String(n)) : [],
        shared_creators_2plus: numOrNull(s.shared_creators_2plus),
        shared_creators_3plus: numOrNull(s.shared_creators_3plus),
        has_verified_buyers: Boolean(s.has_verified_buyers),
        top_creators: Array.isArray(s.top_creators)
          ? s.top_creators.map((c: any) => {
              const h = String(c ?? '').trim();
              return h.startsWith('@') ? h : `@${h}`;
            })
          : [],
      }));
  }, [desireBoard]);

  const activeStackObj = useMemo(
    () => (activeStackFilter === 'all' ? null : marketStacks.find((s) => s.id === activeStackFilter) ?? null),
    [activeStackFilter, marketStacks]
  );

  const filteredDesireRows: DesireBoardRow[] = useMemo(() => {
    if (!activeStackObj) return desireRows;
    const allowed = new Set(activeStackObj.desire_keys);
    return desireRows.filter((d) => allowed.has(d.key));
  }, [desireRows, activeStackObj]);

  const storiesObj = data?.stories && typeof data.stories === 'object' ? data.stories : {};
  const storiesStation = useMemo(
    () => stations.find((s) => s.key === 'stories' || s.id === 'stories') ?? null,
    [stations]
  );

  const readyPreviews: StoryPreviewItem[] = useMemo(() => {
    const arr = Array.isArray(storiesObj.ready_previews) ? storiesObj.ready_previews : [];
    return arr
      .map((p: any) => ({
        filename: String(p?.filename ?? p?.name ?? ''),
        url: String(p?.url ?? ''),
        mtime: p?.mtime,
      }))
      .filter((p: StoryPreviewItem) => p.url);
  }, [storiesObj]);

  const storyMediaReqs: MediaReq[] = useMemo(
    () =>
      subTab === 'stories'
        ? readyPreviews.slice(0, 12).map((p, idx) => ({
            key: `story_prev_${idx}_${p.filename}`,
            url: p.url,
            kind: 'dash',
            w: 240,
          }))
        : [],
    [subTab, readyPreviews]
  );
  const storyMediaUrls = useMediaUrls(storyMediaReqs);

  const archiveQueue =
    data?.archive_queue && typeof data.archive_queue === 'object' ? data.archive_queue : null;
  const manualFlags = useMemo(() => parseManualFlags(archiveQueue), [archiveQueue]);

  const downAlerts: any[] = Array.isArray(data?.down_alerts) ? data.down_alerts : [];
  const blockers: any[] = Array.isArray(data?.blockers) ? data.blockers : [];
  const tgFunnel =
    data?.telegram_funnel && typeof data.telegram_funnel === 'object' ? data.telegram_funnel : null;
  const tgTotals = tgFunnel?.totals && typeof tgFunnel.totals === 'object' ? tgFunnel.totals : null;
  const tgDays = Number(tgFunnel?.days ?? 7) || 7;
  const tgRecentSales: any[] = Array.isArray(tgFunnel?.recent_ppv_sales)
    ? tgFunnel.recent_ppv_sales
    : [];
  const tightestStation: StationItem | null = useMemo(() => {
    if (data?.tightest_station && typeof data.tightest_station === 'object') {
      const parsed = parseStations({ stations: [data.tightest_station] });
      return parsed[0] ?? null;
    }
    return stations.find((s) => s.tight) ?? null;
  }, [data, stations]);
  const recommendedMove = useMemo(() => describeMove(data?.recommended_move), [data]);

  const filteredTests = useMemo(() => {
    return allTests.filter((t) => {
      if (testFilter === 'all') return true;
      if (testFilter === 'running') return t.status === 'running' || t.status === 'planned';
      if (testFilter === 'reel') return t.domain === 'reel';
      if (testFilter === 'carousel') return t.domain === 'carousel';
      if (testFilter === 'ab') return t.domain === 'ab';
      return true;
    });
  }, [allTests, testFilter]);

  const testCounts = useMemo(() => {
    let running = 0;
    let reel = 0;
    let carousel = 0;
    let ab = 0;
    for (const t of allTests) {
      if (t.status === 'running' || t.status === 'planned') running++;
      if (t.domain === 'reel') reel++;
      else if (t.domain === 'carousel') carousel++;
      else if (t.domain === 'ab') ab++;
    }
    return { all: allTests.length, running, reel, carousel, ab };
  }, [allTests]);

  const stationHealthSummary = useMemo(() => {
    let ok = 0;
    let warn = 0;
    let red = 0;
    for (const s of stations) {
      if (s.state === 'ok') ok++;
      else if (s.state === 'warn') warn++;
      else if (s.state === 'red') red++;
    }
    return { ok, warn, red, total: stations.length };
  }, [stations]);

  const handleSubmitDecision = useCallback(
    async (dec: DecisionItem) => {
      const selectedOpt = selectedOptByKey[dec.key] ?? null;
      const customText = (answerDraftByKey[dec.key] ?? '').trim();
      const ownerWords = customText || (selectedOpt ? selectedOpt.label : '');
      if (!ownerWords) {
        toast('Pick an option or enter a custom answer first');
        return;
      }
      setSubmittingDecisionKey(dec.key);
      try {
        const res = await callAppTool<any>('app_stagea_action', {
          model,
          action: 'answer_decision',
          key: dec.key,
          owner_words: ownerWords,
          ...(selectedOpt ? { option: selectedOpt.index } : {}),
        });
        if (res?.ok === false) {
          toast(res?.error ? String(res.error) : `Failed to submit ${dec.key}`);
        } else {
          toast(`Decision ${dec.key} submitted`);
          setAnswerDraftByKey((prev) => ({ ...prev, [dec.key]: '' }));
          setSelectedOptByKey((prev) => ({ ...prev, [dec.key]: null }));
          await loadData({ refresh: true, quiet: true });
        }
      } catch (err: any) {
        toast(err?.message ? String(err.message) : `Error submitting ${dec.key}`);
      } finally {
        setSubmittingDecisionKey(null);
      }
    },
    [answerDraftByKey, selectedOptByKey, model, toast, loadData]
  );

  const handleUnflagArchive = useCallback(
    async (shortcode: string) => {
      if (!shortcode) return;
      setUnflaggingCode(shortcode);
      try {
        const res = await callAppTool<any>('app_stagea_action', {
          model,
          action: 'archive_unflag',
          shortcode,
        });
        if (res?.ok === false) {
          toast(res?.error ? String(res.error) : `Failed to remove ${shortcode}`);
        } else {
          toast(`Removed manual archive flag: ${shortcode}`);
          await loadData({ refresh: true, quiet: true });
        }
      } catch (err: any) {
        toast(err?.message ? String(err.message) : `Error removing ${shortcode}`);
      } finally {
        setUnflaggingCode(null);
      }
    },
    [model, toast, loadData]
  );

  const activeStation = useMemo(
    () => stations.find((s) => s.key === selectedStationKey) ?? null,
    [stations, selectedStationKey]
  );

  const carouselFlow = data?.tests?.carousel_flow;
  const rotation14d = storiesObj?.rotation_14d;
  const highlightCadence = storiesObj?.highlight_cta_cadence;
  const queueCounts = storiesObj?.queue_counts;

  const rotationAccounts: Array<{ handle: string; days_left?: number; count?: number; state?: string; raw?: any }> =
    useMemo(() => {
      const acc = rotation14d?.accounts;
      if (Array.isArray(acc)) {
        return acc.map((a: any, idx: number) => ({
          handle: String(a?.handle ?? a?.account ?? a?.username ?? `acct_${idx}`),
          days_left: numOrNull(a?.days_left ?? a?.runway_days ?? a?.days) ?? undefined,
          count: numOrNull(a?.count ?? a?.ready ?? a?.queued ?? a?.finished) ?? undefined,
          state: a?.state ? String(a.state) : undefined,
          raw: a,
        }));
      }
      if (acc && typeof acc === 'object') {
        return Object.entries(acc).map(([handle, v]: [string, any]) => ({
          handle,
          days_left:
            typeof v === 'number'
              ? v
              : (numOrNull(v?.days_left ?? v?.runway_days ?? v?.days) ?? undefined),
          count: numOrNull(v?.count ?? v?.ready ?? v?.queued ?? v?.finished) ?? undefined,
          state: v?.state ? String(v.state) : undefined,
          raw: v,
        }));
      }
      return [];
    }, [rotation14d]);

  const archiveAccounts: Array<any> = useMemo(() => {
    const acc = archiveQueue?.accounts;
    if (Array.isArray(acc)) return acc;
    if (acc && typeof acc === 'object') {
      return Object.entries(acc).map(([handle, v]: [string, any]) =>
        typeof v === 'object' && v !== null ? { handle, ...v } : { handle, value: v }
      );
    }
    return [];
  }, [archiveQueue]);

  return (
    <div className="hs-col" style={{ gap: 12 }}>
      {/* Header Toolbar */}
      <div className="hs-toolbar" style={{ justifyContent: 'space-between', marginBottom: 0 }}>
        <div className="hs-row" style={{ gap: 6 }}>
          <strong style={{ fontSize: 14 }}>Bird&apos;s-Eye &amp; Tests</strong>
          <select
            className="select"
            style={{ width: 'auto', padding: '4px 8px' }}
            value={model}
            onChange={(e) => {
              setModel(e.target.value);
              onModelChange?.(e.target.value);
            }}
            aria-label="Select model"
          >
            <option value="M1">M1 (Scarlett)</option>
            <option value="M2">M2 (Vivian)</option>
          </select>
          {data?.read_ict && (
            <span className="badge" title="Snapshot timestamp (ICT)">
              ICT {String(data.read_ict)}
            </span>
          )}
          {stationHealthSummary.total > 0 && (
            <span className="hs-row" style={{ gap: 4 }}>
              <span className="badge badge-success">{stationHealthSummary.ok} ok</span>
              {stationHealthSummary.warn > 0 && (
                <span className="badge badge-warn">{stationHealthSummary.warn} warn</span>
              )}
              {stationHealthSummary.red > 0 && (
                <span className="badge badge-danger">{stationHealthSummary.red} red</span>
              )}
            </span>
          )}
        </div>
        <div className="hs-row" style={{ gap: 6 }}>
          <button
            type="button"
            className="btn btn-sm"
            disabled={loading}
            onClick={() => void loadData({ refresh: true })}
          >
            {loading ? 'Refreshing…' : 'Refresh'}
          </button>
        </div>
      </div>

      {/* 5 Crisp Sub-Tabs */}
      <div className="subtabs" style={{ marginBottom: 4 }}>
        <button
          type="button"
          className={`subtab${subTab === 'map' ? ' active' : ''}`}
          onClick={() => setSubTab('map')}
        >
          Map (15 Stations)
        </button>
        <button
          type="button"
          className={`subtab${subTab === 'tests' ? ' active' : ''}`}
          onClick={() => setSubTab('tests')}
        >
          Tests (Reels · Carousels · A/B)
          {testCounts.running > 0 ? ` · ${testCounts.running}` : ''}
        </button>
        <button
          type="button"
          className={`subtab${subTab === 'desires' ? ' active' : ''}`}
          onClick={() => setSubTab('desires')}
        >
          Desires
          {desireRows.length > 0 ? ` · ${desireRows.length}` : ''}
        </button>
        <button
          type="button"
          className={`subtab${subTab === 'stories' ? ' active' : ''}`}
          onClick={() => setSubTab('stories')}
        >
          Stories
          {rotation14d?.min_days_left !== undefined
            ? ` · ${Number(rotation14d.min_days_left).toFixed(1)}d`
            : ''}
        </button>
        <button
          type="button"
          className={`subtab${subTab === 'decisions' ? ' active' : ''}`}
          onClick={() => setSubTab('decisions')}
        >
          Decisions &amp; Archive
          {decisions.length > 0 ? ` · ${decisions.length}` : ''}
        </button>
      </div>

      {error && (
        <div className="banner-warn" role="alert">
          <span>{error}</span>
        </div>
      )}

      {loading && !data && (
        <div className="empty-state">Loading live Bird&apos;s-Eye &amp; Tests snapshot…</div>
      )}

      {/* ==================== SUB-TAB 1: MAP (15 STATIONS) ==================== */}
      {subTab === 'map' && data && (
        <div className="hs-col" style={{ gap: 10 }}>
          {/* Tightest Bottleneck & Recommended Move Banner */}
          {(tightestStation || recommendedMove) && (
            <div className="banner-info" style={{ alignItems: 'flex-start' }}>
              <div className="hs-col" style={{ gap: 4, flex: 1, minWidth: 220 }}>
                {tightestStation && (
                  <div className="hs-row" style={{ gap: 6 }}>
                    <span
                      style={{
                        width: 8,
                        height: 8,
                        borderRadius: 999,
                        background: stateDotColor(tightestStation.state),
                        display: 'inline-block',
                        flexShrink: 0,
                      }}
                    />
                    <strong>
                      Tightest Bottleneck: {tightestStation.label}
                    </strong>
                    {tightestStation.summary && (
                      <span style={{ opacity: 0.9 }}>— {tightestStation.summary}</span>
                    )}
                  </div>
                )}
                {recommendedMove && (
                  <div style={{ fontSize: 12 }}>
                    <strong>Recommended Move:</strong> {recommendedMove.headline}
                    {recommendedMove.detail ? ` — ${recommendedMove.detail}` : ''}
                  </div>
                )}
              </div>
              {tightestStation && STATION_WORKSPACE_JUMP[tightestStation.key] && onNavigate && (
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={() => onNavigate(STATION_WORKSPACE_JUMP[tightestStation.key].ws)}
                >
                  Open {STATION_WORKSPACE_JUMP[tightestStation.key].label} →
                </button>
              )}
            </div>
          )}

          {/* Down-Alerts & Blockers Banner */}
          {(downAlerts.length > 0 || blockers.length > 0) && (
            <div
              className="banner-warn"
              style={{
                flexDirection: 'column',
                gap: 6,
                background: 'var(--hs-danger-bg)',
                color: 'var(--hs-danger)',
                borderColor: 'color-mix(in srgb, var(--hs-danger) 35%, transparent)',
              }}
            >
              <div className="hs-row" style={{ justifyContent: 'space-between', width: '100%' }}>
                <strong>
                  Down Alerts ({downAlerts.length})
                  {blockers.length > 0 ? ` · Blockers (${blockers.length})` : ''}
                </strong>
              </div>
              <div className="hs-row" style={{ gap: 6 }}>
                {downAlerts.map((a, idx) => (
                  <span
                    key={idx}
                    className="badge badge-danger"
                    style={{ whiteSpace: 'normal', textAlign: 'left' }}
                  >
                    {describeAlert(a)}
                  </span>
                ))}
                {blockers.map((b, idx) => (
                  <span
                    key={`blk_${idx}`}
                    className="badge badge-warn"
                    style={{ whiteSpace: 'normal', textAlign: 'left' }}
                  >
                    Blocker: {describeAlert(b)}
                  </span>
                ))}
              </div>
            </div>
          )}

          {/* Quick Jump Bar */}
          {onNavigate && (
            <div className="hs-row" style={{ gap: 6 }}>
              <span className="hs-muted">Jump to workspace:</span>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => onNavigate('persona_visits')}
              >
                Creators / Sources → Persona Visits
              </button>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => onNavigate('profile_grid')}
              >
                Carousels → IG Grid
              </button>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => onNavigate('bridge_page')}
              >
                Chat → Bridge Link
              </button>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => onNavigate('stage_a')}
              >
                Stage A → Stage A &amp; A/B
              </button>
            </div>
          )}

          {/* Live Conversion Funnel Strip: Bio/Bridge -> TG Group Joins -> TG DMs to Scarlett -> PPV Sold */}
          {tgTotals && (
            <div className="card hs-col" style={{ gap: 8, padding: 10 }}>
              <div className="hs-row" style={{ justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                <div className="hs-row" style={{ gap: 6 }}>
                  <strong style={{ fontSize: 12.5 }}>
                    Live Conversion Funnel ({tgDays}d)
                  </strong>
                  <span className="hs-muted" style={{ fontSize: 11 }}>
                    Bio/Bridge → TG Group Joins → TG DMs ({model === 'M1' ? 'Scarlett' : model === 'M2' ? 'Vivian' : model}) → PPV Sold
                  </span>
                </div>
                {onNavigate && (
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => onNavigate('bridge_page')}
                  >
                    Bridge &amp; Funnel →
                  </button>
                )}
              </div>
              <div
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fit, minmax(165px, 1fr))',
                  gap: 8,
                }}
              >
                <div
                  style={{
                    background: 'var(--hs-bg)',
                    border: '1px solid var(--hs-border)',
                    borderRadius: 'var(--hs-radius-sm)',
                    padding: '7px 9px',
                  }}
                >
                  <div className="hs-muted" style={{ fontSize: 10.5, fontWeight: 600 }}>
                    1. Bio / Bridge Clicks
                  </div>
                  <div className="hs-row" style={{ gap: 6, marginTop: 2 }}>
                    <strong style={{ fontSize: 16 }}>
                      {fmtCompact(numOrNull(tgTotals.clicks) ?? 0)}
                    </strong>
                    {tgTotals.card_ctr_pct != null && (
                      <span className="badge badge-accent">{tgTotals.card_ctr_pct}% CTR</span>
                    )}
                  </div>
                  <div className="hs-muted" style={{ fontSize: 10.5, marginTop: 2 }}>
                    {tgTotals.visits ?? 0} bio visits · {tgTotals.us_clicks ?? 0} US clicks
                  </div>
                </div>

                <div
                  style={{
                    background: 'var(--hs-bg)',
                    border: '1px solid var(--hs-border)',
                    borderRadius: 'var(--hs-radius-sm)',
                    padding: '7px 9px',
                  }}
                >
                  <div className="hs-muted" style={{ fontSize: 10.5, fontWeight: 600 }}>
                    2. → Telegram Group Joins
                  </div>
                  <div className="hs-row" style={{ gap: 6, marginTop: 2 }}>
                    <strong style={{ fontSize: 16 }}>
                      {fmtCompact(numOrNull(tgTotals.current_subscribers) ?? 0)}
                    </strong>
                    <span className="badge">
                      +{tgTotals.joins ?? 0} ({tgDays}d)
                    </span>
                  </div>
                  <div className="hs-muted" style={{ fontSize: 10.5, marginTop: 2 }}>
                    live t.me group subs
                    {Number(tgTotals.clicks || 0) > 0
                      ? ` · ${((Number(tgTotals.joins || 0) / Number(tgTotals.clicks)) * 100).toFixed(1)}% click→join`
                      : ''}
                  </div>
                </div>

                <div
                  style={{
                    background: 'var(--hs-bg)',
                    border: '1px solid var(--hs-border)',
                    borderRadius: 'var(--hs-radius-sm)',
                    padding: '7px 9px',
                  }}
                >
                  <div className="hs-muted" style={{ fontSize: 10.5, fontWeight: 600 }}>
                    3. → Telegram DMs ({model === 'M1' ? 'Scarlett' : model === 'M2' ? 'Vivian' : model})
                  </div>
                  <div className="hs-row" style={{ gap: 6, marginTop: 2 }}>
                    <strong style={{ fontSize: 16 }}>
                      {fmtCompact(numOrNull(tgTotals.dm_fans ?? tgTotals.unique_messagers) ?? 0)} fans
                    </strong>
                    {tgTotals.dm_new_fans != null && (
                      <span className="badge badge-accent">+{tgTotals.dm_new_fans} new</span>
                    )}
                  </div>
                  <div className="hs-muted" style={{ fontSize: 10.5, marginTop: 2 }}>
                    {tgTotals.dm_inbound_messages ?? tgTotals.messages ?? 0} msgs ·{' '}
                    {tgTotals.dm_fans_all_time ?? tgTotals.dm_fans ?? 0} all-time fans
                  </div>
                </div>

                <div
                  style={{
                    background: 'var(--hs-bg)',
                    border: '1px solid var(--hs-border)',
                    borderRadius: 'var(--hs-radius-sm)',
                    padding: '7px 9px',
                  }}
                >
                  <div className="hs-muted" style={{ fontSize: 10.5, fontWeight: 600 }}>
                    4. → PPV Sold ($ &amp; Buyers)
                  </div>
                  <div className="hs-row" style={{ gap: 6, marginTop: 2 }}>
                    <strong style={{ fontSize: 16 }}>
                      ${Math.round(Number(tgTotals.ppv_revenue_usd ?? tgTotals.sales_revenue_usd ?? 0)).toLocaleString()}
                    </strong>
                    <span
                      className={
                        Number(tgTotals.ppv_buyers ?? 0) > 0
                          ? 'badge badge-success'
                          : 'badge badge-warn'
                      }
                    >
                      {tgTotals.ppv_buyers ?? 0}b ({tgDays}d)
                    </span>
                  </div>
                  <div className="hs-muted" style={{ fontSize: 10.5, marginTop: 2 }}>
                    30d: ${Math.round(Number(tgTotals.ppv_revenue_30d_usd ?? 0)).toLocaleString()} (
                    {tgTotals.ppv_buyers_30d ?? 0}b · {tgTotals.ppv_sales_30d ?? 0} PPVs)
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* 15 Stations Visual Flow Grid */}
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fill, minmax(210px, 1fr))',
              gap: 8,
            }}
          >
            {stations.map((st, idx) => {
              const jump = STATION_WORKSPACE_JUMP[st.key];
              const isSelected = selectedStationKey === st.key;
              const pinId = `birdseye:station:${st.key}`;
              const isPinned = selectedIds.has(pinId);
              const nowText = formatStationNow(st);
              const barText = formatStationTarget(st);
              const subtitleText = formatStationSubtitle(st, nowText, barText);

              return (
                <div
                  key={st.key}
                  className="card"
                  onClick={() => setSelectedStationKey(isSelected ? null : st.key)}
                  style={{
                    cursor: 'pointer',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 6,
                    padding: 10,
                    borderColor: st.tight
                      ? 'var(--hs-danger)'
                      : isSelected
                        ? 'var(--hs-accent)'
                        : undefined,
                    boxShadow: st.tight
                      ? '0 0 0 1px color-mix(in srgb, var(--hs-danger) 35%, transparent)'
                      : undefined,
                  }}
                >
                  <div
                    className="hs-row"
                    style={{ justifyContent: 'space-between', alignItems: 'center', gap: 4 }}
                  >
                    <div className="hs-row" style={{ gap: 6, flexWrap: 'nowrap', minWidth: 0 }}>
                      <span
                        title={`State: ${st.state}`}
                        style={{
                          width: 9,
                          height: 9,
                          borderRadius: 999,
                          background: stateDotColor(st.state),
                          flexShrink: 0,
                          display: 'inline-block',
                        }}
                      />
                      <span
                        style={{
                          fontSize: 10,
                          fontWeight: 700,
                          color: 'var(--hs-text-3)',
                          flexShrink: 0,
                        }}
                      >
                        {String(idx + 1).padStart(2, '0')}
                      </span>
                      <strong
                        style={{
                          fontSize: 12,
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          whiteSpace: 'nowrap',
                        }}
                      >
                        {st.label}
                      </strong>
                    </div>
                    <span className={stateBadgeClass(st.state)}>
                      {st.tight ? 'TIGHT' : st.state.toUpperCase()}
                    </span>
                  </div>

                  {/* Current vs Target */}
                  {(nowText || barText) && (
                    <div
                      className="hs-row"
                      style={{
                        justifyContent: 'space-between',
                        gap: 6,
                        fontSize: 12,
                        background: 'var(--hs-bg)',
                        border: '1px solid var(--hs-border)',
                        borderRadius: 'var(--hs-radius-sm)',
                        padding: '5px 8px',
                      }}
                    >
                      <span>
                        <span className="hs-muted" style={{ fontSize: 10 }}>
                          Now{' '}
                        </span>
                        <strong>{nowText ?? '—'}</strong>
                      </span>
                      {barText && (
                        <span>
                          <span className="hs-muted" style={{ fontSize: 10 }}>
                            Target{' '}
                          </span>
                          <strong>{barText}</strong>
                        </span>
                      )}
                    </div>
                  )}

                  {subtitleText && (
                    <div style={{ fontSize: 11, color: 'var(--hs-text-2)', lineHeight: 1.35 }}>
                      {subtitleText}
                    </div>
                  )}

                  <div
                    className="hs-row"
                    style={{
                      marginTop: 'auto',
                      justifyContent: 'space-between',
                      paddingTop: 4,
                      borderTop: '1px solid var(--hs-border)',
                    }}
                    onClick={(e) => e.stopPropagation()}
                  >
                    <span style={{ fontSize: 10, color: 'var(--hs-text-3)' }}>
                      {st.owner ? `Owner: ${st.owner}` : st.key}
                    </span>
                    <div className="hs-row" style={{ gap: 4 }}>
                      {jump && onNavigate && (
                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          onClick={() => onNavigate(jump.ws)}
                        >
                          {jump.label} →
                        </button>
                      )}
                      {!jump && st.key === 'stories' && (
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => setSubTab('stories')}
                        >
                          Stories →
                        </button>
                      )}
                      {!jump && st.key === 'decisions' && (
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => setSubTab('decisions')}
                        >
                          Decide →
                        </button>
                      )}
                      <button
                        type="button"
                        className={`btn btn-sm${isPinned ? ' btn-success' : ''}`}
                        onClick={() =>
                          addSelection({
                            id: pinId,
                            kind: 'station',
                            title: `Station: ${st.label}`,
                            subtitle: `${st.state.toUpperCase()}${st.summary ? ` · ${st.summary}` : ''}`,
                            workspace: 'birdseye',
                            payload: {
                              key: st.key,
                              state: st.state,
                              now: st.now,
                              bar: st.bar,
                              summary: st.summary,
                            },
                          })
                        }
                      >
                        {isPinned ? 'Pinned' : '+ Pin'}
                      </button>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>

          {activeStation && (() => {
            const detailNow = formatStationNow(activeStation) ?? '—';
            const detailTarget = formatStationTarget(activeStation);
            const detailSub = formatStationSubtitle(activeStation, detailNow, detailTarget);
            return (
              <div className="card" style={{ borderColor: 'var(--hs-accent)' }}>
                <div className="hs-row" style={{ justifyContent: 'space-between' }}>
                  <strong>
                    Station Detail: {activeStation.label} ({activeStation.key})
                  </strong>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={() => setSelectedStationKey(null)}
                  >
                    Close
                  </button>
                </div>
                <div className="hs-row" style={{ marginTop: 6, gap: 12, fontSize: 12 }}>
                  <span>
                    State: <strong>{activeStation.state}</strong>
                  </span>
                  <span>
                    Now: <strong>{detailNow}</strong>
                  </span>
                  {detailTarget && (
                    <span>
                      Target: <strong>{detailTarget}</strong>
                    </span>
                  )}
                  {activeStation.owner && (
                    <span>
                      Owner: <strong>{activeStation.owner}</strong>
                    </span>
                  )}
                </div>
                {detailSub && (
                  <div className="hs-muted" style={{ marginTop: 6, fontSize: 12 }}>
                    {detailSub}
                  </div>
                )}
                {activeStation.key === 'chat' && tgTotals && (
                  <div className="hs-col" style={{ marginTop: 8, gap: 6, fontSize: 11.5 }}>
                    <div className="hs-row" style={{ gap: 10 }}>
                      <span>
                        Bridge Clicks ({tgDays}d): <strong>{tgTotals.clicks ?? 0}</strong> ({tgTotals.visits ?? 0} visits)
                      </span>
                      <span>
                        TG Group: <strong>{tgTotals.current_subscribers ?? 0} subs</strong> (+{tgTotals.joins ?? 0})
                      </span>
                      <span>
                        TG DMs ({tgDays}d): <strong>{tgTotals.dm_fans ?? 0} fans</strong> ({tgTotals.dm_inbound_messages ?? 0} msgs · {tgTotals.dm_fans_all_time ?? 0} total)
                      </span>
                      <span>
                        PPV 30d: <strong>${Math.round(Number(tgTotals.ppv_revenue_30d_usd ?? 0)).toLocaleString()}</strong> ({tgTotals.ppv_buyers_30d ?? 0} buyers · {tgTotals.ppv_sales_30d ?? 0} PPVs)
                      </span>
                    </div>
                    {tgRecentSales.length > 0 && (
                      <div className="hs-muted" style={{ fontSize: 11 }}>
                        Latest PPVs:{' '}
                        {tgRecentSales
                          .slice(0, 4)
                          .map(
                            (r) =>
                              `${r.day} $${Math.round(Number(r.net_usd || 0))} (${r.channel === 'telegram_ppv' ? 'TG' : 'Stacked'})`
                          )
                          .join(' · ')}
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })()}
        </div>
      )}

      {/* ==================== SUB-TAB 2: TESTS (REELS · CAROUSELS · A/B) ==================== */}
      {subTab === 'tests' && data && (
        <div className="hs-col" style={{ gap: 10 }}>
          {/* Filter Pills */}
          <div className="hs-toolbar" style={{ marginBottom: 0 }}>
            {(
              [
                ['all', `All (${testCounts.all})`],
                ['running', `Running (${testCounts.running})`],
                ['reel', `Reel Tests (${testCounts.reel})`],
                ['carousel', `Carousel Reach (${testCounts.carousel})`],
                ['ab', `Custom A/B (${testCounts.ab})`],
              ] as Array<[TestFilterKey, string]>
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                className={`hs-toggle${testFilter === key ? ' on' : ''}`}
                onClick={() => setTestFilter(key)}
              >
                {label}
              </button>
            ))}
          </div>

          {/* Carousel Flow Summary Strip (when viewing All or Carousel Reach) */}
          {carouselFlow && (testFilter === 'all' || testFilter === 'carousel') && (
            <div className="card" style={{ padding: '8px 12px' }}>
              <div className="hs-row" style={{ justifyContent: 'space-between' }}>
                <div className="hs-row" style={{ gap: 8 }}>
                  <strong style={{ fontSize: 12 }}>Carousel Reach Flow</strong>
                  <span className="badge badge-accent">
                    Planned: {carouselFlow.planned_count ?? 0}
                  </span>
                  <span className="badge">
                    Created: {carouselFlow.created_count ?? 0}
                  </span>
                  <span className="badge">
                    Decisions: {carouselFlow.decisions_count ?? 0}
                  </span>
                  {carouselFlow.last_run && (
                    <span className="hs-muted" style={{ fontSize: 11 }}>
                      Last run: {String(carouselFlow.last_run)}
                    </span>
                  )}
                </div>
                {onNavigate && (
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => onNavigate('profile_grid')}
                  >
                    Open IG Grid →
                  </button>
                )}
              </div>
            </div>
          )}

          {/* Tests List */}
          {filteredTests.length === 0 ? (
            <div className="empty-state">No tests match this filter.</div>
          ) : (
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fill, minmax(290px, 1fr))',
                gap: 8,
              }}
            >
              {filteredTests.map((t) => {
                const pinId = `birdseye:test:${t.domain}:${t.id}`;
                const isPinned = selectedIds.has(pinId);
                const progressStr =
                  t.posted_n !== null && t.target_n !== null
                    ? `${t.posted_n}/${t.target_n}`
                    : t.posted_n !== null
                      ? `${t.posted_n} posted`
                      : '—';
                const progressPct =
                  t.posted_n !== null && t.target_n && t.target_n > 0
                    ? Math.min(100, Math.round((t.posted_n / t.target_n) * 100))
                    : null;
                const domainLabel =
                  t.domain === 'reel'
                    ? 'Reel Test'
                    : t.domain === 'carousel'
                      ? 'Carousel Reach'
                      : 'Custom A/B';

                return (
                  <div
                    key={`${t.domain}_${t.id}`}
                    className="card"
                    style={{ display: 'flex', flexDirection: 'column', gap: 7, padding: 10 }}
                  >
                    <div
                      className="hs-row"
                      style={{ justifyContent: 'space-between', alignItems: 'flex-start' }}
                    >
                      <div className="hs-row" style={{ gap: 5 }}>
                        <span className="badge badge-accent">{domainLabel}</span>
                        {t.stage && <span className="badge">{t.stage}</span>}
                        <span className={stateBadgeClass(t.status)}>{t.status}</span>
                      </div>
                      <button
                        type="button"
                        className={`btn btn-sm${isPinned ? ' btn-success' : ''}`}
                        onClick={() =>
                          addSelection({
                            id: pinId,
                            kind: `test_${t.domain}`,
                            title: t.title,
                            subtitle: `${domainLabel} · ${t.status}${t.handle ? ` · @${t.handle}` : ''}`,
                            workspace: 'birdseye',
                            payload: {
                              id: t.id,
                              domain: t.domain,
                              stage: t.stage,
                              status: t.status,
                              account: t.account,
                              handle: t.handle,
                              posted_n: t.posted_n,
                              target_n: t.target_n,
                              us_pct: t.us_pct,
                              pvr_pct: t.pvr_pct,
                              views: t.views,
                              verdict: t.verdict,
                            },
                          })
                        }
                      >
                        {isPinned ? 'Pinned' : '+ Pin'}
                      </button>
                    </div>

                    <div style={{ fontWeight: 700, fontSize: 12.5, lineHeight: 1.35 }}>
                      {t.title}
                    </div>

                    <div className="hs-row" style={{ justifyContent: 'space-between', fontSize: 11 }}>
                      <span className="hs-muted">
                        {t.handle ? `@${t.handle}` : t.account || 'All accounts'}
                      </span>
                      <span style={{ fontWeight: 600 }}>Progress: {progressStr}</span>
                    </div>

                    {progressPct !== null && (
                      <div
                        style={{
                          height: 5,
                          borderRadius: 999,
                          background: 'var(--hs-bg-3)',
                          overflow: 'hidden',
                        }}
                      >
                        <div
                          style={{
                            height: '100%',
                            width: `${progressPct}%`,
                            background: 'var(--hs-accent)',
                          }}
                        />
                      </div>
                    )}

                    {t.extra && (
                      <div className="hs-muted" style={{ fontSize: 11 }}>
                        {t.extra}
                      </div>
                    )}

                    {/* Metrics Row: US%, PVR%, Views */}
                    <div
                      style={{
                        display: 'grid',
                        gridTemplateColumns: 'repeat(3, minmax(0, 1fr))',
                        gap: 6,
                        background: 'var(--hs-bg)',
                        border: '1px solid var(--hs-border)',
                        borderRadius: 'var(--hs-radius-sm)',
                        padding: '5px 7px',
                        fontSize: 11,
                      }}
                    >
                      <div>
                        <div className="hs-muted" style={{ fontSize: 10 }}>
                          US%
                        </div>
                        <strong>{fmtPct(t.us_pct)}</strong>
                      </div>
                      <div>
                        <div className="hs-muted" style={{ fontSize: 10 }}>
                          PVR%
                        </div>
                        <strong>{fmtPct(t.pvr_pct)}</strong>
                      </div>
                      <div>
                        <div className="hs-muted" style={{ fontSize: 10 }}>
                          Views
                        </div>
                        <strong>{fmtCompact(t.views)}</strong>
                      </div>
                    </div>

                    {/* Verdict + Timestamp */}
                    {(t.verdict || t.created_at) && (
                      <div
                        className="hs-row"
                        style={{ justifyContent: 'space-between', marginTop: 'auto' }}
                      >
                        {t.verdict ? (
                          <span className={stateBadgeClass(t.verdict)}>{t.verdict}</span>
                        ) : (
                          <span />
                        )}
                        {t.created_at && (
                          <span style={{ fontSize: 10, color: 'var(--hs-text-3)' }}>
                            {t.created_at.slice(0, 10)}
                          </span>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* ==================== SUB-TAB: OPEN DESIRE TRUTH BOARD ==================== */}
      {subTab === 'desires' && data && (
        <div className="hs-col" style={{ gap: 12 }}>
          {/* Auto-Discovered Market Desire Stacks Filterable Cards */}
          <div className="card hs-col" style={{ gap: 8 }}>
            <div className="hs-row" style={{ justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
              <div className="hs-row" style={{ gap: 6 }}>
                <strong style={{ fontSize: 12.5 }}>
                  Auto-Discovered Market Desire Stacks ({marketStacks.length})
                </strong>
                <span className="badge">Creator Co-Occurrence Graph</span>
              </div>
              <span className="hs-muted" style={{ fontSize: 11 }}>
                Click any stack card to filter the 2-Sided Truth Ladder below
              </span>
            </div>

            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))',
                gap: 8,
              }}
            >
              {/* All Desires filter card */}
              <button
                type="button"
                onClick={() => setActiveStackFilter('all')}
                style={{
                  textAlign: 'left',
                  cursor: 'pointer',
                  background: activeStackFilter === 'all' ? 'var(--hs-accent-bg)' : 'var(--hs-bg)',
                  border: `1px solid ${activeStackFilter === 'all' ? 'var(--hs-accent)' : 'var(--hs-border)'}`,
                  borderRadius: 'var(--hs-radius-sm)',
                  padding: '8px 10px',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 5,
                  color: 'var(--hs-text)',
                  font: 'inherit',
                }}
              >
                <div className="hs-row" style={{ justifyContent: 'space-between', gap: 6 }}>
                  <strong style={{ fontSize: 12 }}>All Desires</strong>
                  <span className={`badge ${activeStackFilter === 'all' ? 'badge-accent' : ''}`}>
                    {desireRows.length} active
                  </span>
                </div>
                <span className="hs-muted" style={{ fontSize: 11 }}>
                  Show the complete 2-Sided Truth Ladder across all active viewer desires.
                </span>
              </button>

              {marketStacks.map((stk) => {
                const isSelected = activeStackFilter === stk.id;
                const creatorsCount = stk.shared_creators_2plus ?? stk.shared_creators_3plus ?? 0;
                const topCreatorsStr = stk.top_creators.slice(0, 3).join(', ');
                return (
                  <button
                    key={stk.id}
                    type="button"
                    onClick={() => setActiveStackFilter(isSelected ? 'all' : stk.id)}
                    style={{
                      textAlign: 'left',
                      cursor: 'pointer',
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
                        {stk.id} · {stk.label}
                      </strong>
                      <span className={`badge ${isSelected ? 'badge-accent' : ''}`} style={{ flexShrink: 0 }}>
                        {stk.desire_keys.length} desires
                      </span>
                    </div>

                    <div className="hs-row" style={{ gap: 4, flexWrap: 'wrap' }}>
                      {creatorsCount > 0 && (
                        <span className="badge badge-accent">{creatorsCount} shared creators</span>
                      )}
                      {stk.shared_creators_3plus !== null && stk.shared_creators_3plus > 0 && (
                        <span className="badge">{stk.shared_creators_3plus} (3+ desires)</span>
                      )}
                      {stk.has_verified_buyers && (
                        <span className="badge badge-success">✓ Verified Buyers</span>
                      )}
                    </div>

                    {topCreatorsStr && (
                      <div className="hs-muted" style={{ fontSize: 10.5, lineHeight: 1.3 }}>
                        Top creators: {topCreatorsStr}
                      </div>
                    )}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="card hs-col" style={{ gap: 10 }}>
            <div className="hs-row" style={{ justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
              <div className="hs-col" style={{ gap: 2 }}>
                <div className="hs-row" style={{ gap: 6 }}>
                  <strong style={{ fontSize: 13 }}>
                    Open Desire Truth Ladder ({filteredDesireRows.length}
                    {activeStackObj ? ` of ${desireRows.length} · ${activeStackObj.id}` : ' active'})
                  </strong>
                  <span className="badge badge-accent">
                    Model {model} · Round {Number(desireBoard?.round_state?.current_round ?? 1)}
                  </span>
                  {boardStartingDesires.length > 0 && (
                    <span className="badge badge-success">
                      {boardStartingDesires.length} starting desire{boardStartingDesires.length === 1 ? '' : 's'}
                    </span>
                  )}
                  {activeStackObj && (
                    <button
                      type="button"
                      className="btn btn-sm btn-ghost"
                      onClick={() => setActiveStackFilter('all')}
                    >
                      Clear Stack Filter
                    </button>
                  )}
                </div>
                <span className="hs-muted" style={{ fontSize: 11 }}>
                  2-Sided Truth Ladder: Verified Buyer Desire → Validated PVR → Market Proven → Market Signal
                </span>
              </div>
              {onNavigate && (
                <div className="hs-row" style={{ gap: 6 }}>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => onNavigate('model_birth')}
                  >
                    Edit Starting Desires →
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm btn-primary"
                    onClick={() => onNavigate('stage_a')}
                  >
                    Stage A Router →
                  </button>
                </div>
              )}
            </div>

            {filteredDesireRows.length === 0 ? (
              <div className="empty-state">
                {activeStackObj
                  ? `No active desires match stack ${activeStackObj.id}. Click "All Desires" to reset.`
                  : `No desire board data reported yet for ${model}. Click Refresh to reload.`}
              </div>
            ) : (
              <div style={{ overflowX: 'auto' }}>
                <table
                  style={{
                    width: '100%',
                    borderCollapse: 'collapse',
                    fontSize: 12,
                  }}
                >
                  <thead>
                    <tr
                      style={{
                        borderBottom: '1px solid var(--hs-border)',
                        textAlign: 'left',
                        fontSize: 11,
                        color: 'var(--hs-text-3)',
                      }}
                    >
                      <th style={{ padding: '6px 8px' }}>Viewer Feeling</th>
                      <th style={{ padding: '6px 8px' }}>Truth Tier</th>
                      <th style={{ padding: '6px 8px' }}>Market (Reels / Creators)</th>
                      <th style={{ padding: '6px 8px' }}>Outlier %</th>
                      <th style={{ padding: '6px 8px' }}>Contrarian</th>
                      <th style={{ padding: '6px 8px' }}>{model} Round Status</th>
                      {boardHasCeoMoney && (
                        <th style={{ padding: '6px 8px' }}>CEO Money (Net / Whales $200+)</th>
                      )}
                    </tr>
                  </thead>
                  <tbody>
                    {filteredDesireRows.map((d) => {
                      const tier = truthTierMeta(d.truth_tier, d.has_verified_buyers);
                      const isStarting = boardStartingDesires.includes(d.key);
                      const roundEntry = boardPerDesireRound[d.key];
                      const roundBadge = formatDesireRoundStatus(roundEntry, isStarting);
                      const money = d.ceo_money;
                      const creditedUsd =
                        money?.total_credited_net_usd ?? money?.traced_net_usd ?? null;

                      return (
                        <tr
                          key={d.key}
                          style={{
                            borderBottom: '1px solid var(--hs-border)',
                            background: isStarting ? 'color-mix(in srgb, var(--hs-accent-bg) 45%, transparent)' : undefined,
                          }}
                        >
                          <td style={{ padding: '8px', minWidth: 200 }}>
                            <div className="hs-col" style={{ gap: 2 }}>
                              <div className="hs-row" style={{ gap: 5 }}>
                                <strong>{d.name}</strong>
                                {isStarting && (
                                  <span className="badge badge-accent">Starting #{boardStartingDesires.indexOf(d.key) + 1}</span>
                                )}
                              </div>
                              {d.sells && (
                                <span className="hs-muted" style={{ fontSize: 11 }}>
                                  {d.sells}
                                </span>
                              )}
                            </div>
                          </td>
                          <td style={{ padding: '8px', whiteSpace: 'nowrap' }}>
                            <div className="hs-col" style={{ gap: 4, alignItems: 'flex-start' }}>
                              <span className={tier.cls}>{tier.label}</span>
                              {d.has_verified_buyers && (
                                <span className="badge badge-success">✓ Verified Buyers</span>
                              )}
                            </div>
                          </td>
                          <td style={{ padding: '8px', whiteSpace: 'nowrap' }}>
                            <strong>{d.count ?? 0}</strong> reels ·{' '}
                            <span>{d.creators ?? 0}</span> creators
                          </td>
                          <td style={{ padding: '8px', whiteSpace: 'nowrap' }}>
                            <strong>{fmtPct(d.outlier_rate)}</strong>
                          </td>
                          <td style={{ padding: '8px', whiteSpace: 'nowrap' }}>
                            <div className="hs-row" style={{ gap: 4 }}>
                              {d.contrarian_pick && (
                                <span className="badge badge-accent">Contrarian</span>
                              )}
                              <span>
                                {d.contrarian_score !== null && d.contrarian_score !== undefined
                                  ? d.contrarian_score.toFixed(2)
                                  : '—'}
                              </span>
                            </div>
                          </td>
                          <td style={{ padding: '8px', whiteSpace: 'nowrap' }}>
                            {roundBadge ? (
                              <span className={roundBadge.cls}>{roundBadge.label}</span>
                            ) : (
                              <span className="hs-muted">—</span>
                            )}
                          </td>
                          {boardHasCeoMoney && (
                            <td style={{ padding: '8px', whiteSpace: 'nowrap' }}>
                              {money ? (
                                <div className="hs-col" style={{ gap: 2 }}>
                                  <div className="hs-row" style={{ gap: 6 }}>
                                    <strong>{fmtUsd(creditedUsd)}</strong>
                                    {money.whales_200_plus !== null &&
                                      money.whales_200_plus !== undefined && (
                                        <span className="badge badge-success">
                                          {money.whales_200_plus} whale{money.whales_200_plus === 1 ? '' : 's'} $200+
                                        </span>
                                      )}
                                  </div>
                                  {money.verdict && (
                                    <span className="hs-muted" style={{ fontSize: 10.5 }}>
                                      {money.verdict}
                                    </span>
                                  )}
                                </div>
                              ) : (
                                <span className="hs-muted">—</span>
                              )}
                            </td>
                          )}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Compact Self-Born Emerging Desires List */}
          <div className="card hs-col" style={{ gap: 8 }}>
            <div className="hs-row" style={{ justifyContent: 'space-between' }}>
              <strong style={{ fontSize: 12.5 }}>
                Self-Born Emerging Desires ({emergingDesires.length})
              </strong>
              <span className="hs-muted" style={{ fontSize: 11 }}>
                Candidate viewer feelings discovered from unlabeled market outliers
              </span>
            </div>
            {emergingDesires.length === 0 ? (
              <div className="hs-muted" style={{ fontSize: 11.5 }}>
                No self-born emerging desires queued yet.
              </div>
            ) : (
              <div
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))',
                  gap: 6,
                }}
              >
                {emergingDesires.map((em) => {
                  const tier = truthTierMeta(em.truth_tier, em.has_verified_buyers);
                  return (
                    <div
                      key={em.key}
                      style={{
                        background: 'var(--hs-bg)',
                        border: '1px solid var(--hs-border)',
                        borderRadius: 'var(--hs-radius-sm)',
                        padding: '6px 9px',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: 4,
                      }}
                    >
                      <strong style={{ fontSize: 11.5 }}>{em.name}</strong>
                      <div className="hs-row" style={{ gap: 4 }}>
                        <span className={tier.cls}>{tier.label}</span>
                        <span className="hs-muted" style={{ fontSize: 10.5 }}>
                          {em.count ?? 0}r · {em.creators ?? 0}c
                        </span>
                        {em.outlier_rate !== null && em.outlier_rate !== undefined && (
                          <span className="badge">{fmtPct(em.outlier_rate)}</span>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}

      {/* ==================== SUB-TAB 3: STORIES ==================== */}
      {subTab === 'stories' && data && (
        <div className="hs-col" style={{ gap: 10 }}>
          {/* Stories Station Health + 14-Day Rotation + Highlight CTA Cadence */}
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))',
              gap: 10,
            }}
          >
            {/* Card 1: Station Health */}
            <div className="card hs-col" style={{ gap: 6 }}>
              <div className="hs-row" style={{ justifyContent: 'space-between' }}>
                <strong>Stories Station Health</strong>
                <span
                  className={stateBadgeClass(
                    storiesStation?.state ?? rotation14d?.state ?? 'na'
                  )}
                >
                  {(storiesStation?.state ?? rotation14d?.state ?? 'na').toUpperCase()}
                </span>
              </div>
              {storiesStation?.summary && (
                <div style={{ fontSize: 12 }}>{storiesStation.summary}</div>
              )}
              {storiesStation?.sub &&
                (!storiesStation.summary ||
                  !storiesStation.summary.toLowerCase().includes(storiesStation.sub.toLowerCase())) && (
                  <div className="hs-muted">{storiesStation.sub}</div>
                )}
              {queueCounts && (
                <div
                  style={{
                    display: 'grid',
                    gridTemplateColumns: 'repeat(3, minmax(0, 1fr))',
                    gap: 6,
                    marginTop: 4,
                  }}
                >
                  <div className="card" style={{ padding: 7, background: 'var(--hs-bg)' }}>
                    <div className="hs-muted" style={{ fontSize: 10 }}>
                      Finished
                    </div>
                    <strong>{queueCounts.finished ?? 0}</strong>
                  </div>
                  <div className="card" style={{ padding: 7, background: 'var(--hs-bg)' }}>
                    <div className="hs-muted" style={{ fontSize: 10 }}>
                      Ready Files
                    </div>
                    <strong>{queueCounts.ready_media_files ?? 0}</strong>
                  </div>
                  <div className="card" style={{ padding: 7, background: 'var(--hs-bg)' }}>
                    <div className="hs-muted" style={{ fontSize: 10 }}>
                      Scheduled
                    </div>
                    <strong>{queueCounts.scheduled ?? 0}</strong>
                  </div>
                </div>
              )}
            </div>

            {/* Card 2: 14-Day Daily Life Rotation */}
            <div className="card hs-col" style={{ gap: 6 }}>
              <div className="hs-row" style={{ justifyContent: 'space-between' }}>
                <strong>14-Day Daily Life Rotation</strong>
                <span
                  className={
                    rotation14d?.meets_target
                      ? 'badge badge-success'
                      : stateBadgeClass(rotation14d?.state ?? 'warn')
                  }
                >
                  {rotation14d?.meets_target
                    ? 'On Target'
                    : `${rotation14d?.min_days_left ?? '—'}d / ${rotation14d?.target_days ?? 14}d`}
                </span>
              </div>
              <div className="hs-row" style={{ gap: 10, fontSize: 12 }}>
                <span>
                  Min Runway:{' '}
                  <strong>
                    {rotation14d?.min_days_left !== undefined
                      ? `${Number(rotation14d.min_days_left).toFixed(1)} days`
                      : '—'}
                  </strong>
                </span>
                <span>
                  Pace: <strong>{rotation14d?.per_day ?? 3}/day</strong>
                </span>
                <span>
                  Target: <strong>{rotation14d?.target_days ?? 14}d</strong>
                </span>
              </div>
              {rotation14d?.runway_at && (
                <div className="hs-muted" style={{ fontSize: 11 }}>
                  Measured: {String(rotation14d.runway_at)}
                </div>
              )}
              {rotationAccounts.length > 0 && (
                <div className="hs-row" style={{ gap: 5, marginTop: 2 }}>
                  {rotationAccounts.map((a) => (
                    <span
                      key={a.handle}
                      className={
                        a.state
                          ? stateBadgeClass(a.state)
                          : a.days_left !== undefined &&
                              a.days_left < (rotation14d?.target_days ?? 14)
                            ? 'badge badge-warn'
                            : 'badge'
                      }
                    >
                      @{a.handle.replace(/^@/, '')}:{' '}
                      {a.days_left !== undefined ? `${a.days_left.toFixed(1)}d` : `${a.count ?? '—'}`}
                    </span>
                  ))}
                </div>
              )}
            </div>

            {/* Card 3: Story-Highlight CTA Cadence */}
            <div className="card hs-col" style={{ gap: 6 }}>
              <div className="hs-row" style={{ justifyContent: 'space-between' }}>
                <strong>Story-Highlight CTA Cadence</strong>
                <span className="badge badge-accent">
                  {highlightCadence?.cta_per_day ?? 1}/day
                </span>
              </div>
              {highlightCadence?.policy && (
                <div style={{ fontSize: 12 }}>{String(highlightCadence.policy)}</div>
              )}
              <div className="hs-row" style={{ gap: 10, fontSize: 12 }}>
                <span>
                  Highlight Finished:{' '}
                  <strong>
                    {highlightCadence?.highlight_finished_total ??
                      queueCounts?.highlight_finished ??
                      0}
                  </strong>
                </span>
                <span>
                  CTA Finished:{' '}
                  <strong>
                    {highlightCadence?.cta_finished_total ?? queueCounts?.cta_finished ?? 0}
                  </strong>
                </span>
              </div>
              {queueCounts?.picks_accounts !== undefined && (
                <div className="hs-muted" style={{ fontSize: 11 }}>
                  Active Story Pick Accounts: {queueCounts.picks_accounts}
                </div>
              )}
            </div>
          </div>

          {/* Ready Story Queue Previews */}
          <div className="card hs-col" style={{ gap: 8 }}>
            <div className="hs-row" style={{ justifyContent: 'space-between' }}>
              <strong>Ready Story Queue ({readyPreviews.length} previews)</strong>
              {queueCounts?.ready_media_files !== undefined && (
                <span className="hs-muted">
                  Total ready media files: {queueCounts.ready_media_files}
                </span>
              )}
            </div>

            {readyPreviews.length === 0 ? (
              <div className="empty-state">No ready story previews available.</div>
            ) : (
              <div className="grid-cards">
                {readyPreviews.slice(0, 12).map((p, idx) => {
                  const mediaKey = `story_prev_${idx}_${p.filename}`;
                  const thumbSrc = storyMediaUrls[mediaKey];
                  const pinId = `birdseye:story:${p.filename}`;
                  const isPinned = selectedIds.has(pinId);
                  return (
                    <div
                      key={mediaKey}
                      className={`hs-frame-card${isPinned ? ' selected' : ''}`}
                    >
                      <div className="hs-thumb-wrap">
                        {thumbSrc ? (
                          <img
                            src={thumbSrc}
                            alt={p.filename}
                            className="hs-thumb-img"
                            loading="lazy"
                          />
                        ) : (
                          <div className="hs-thumb-placeholder">Loading…</div>
                        )}
                      </div>
                      <div className="hs-card-body">
                        <div className="hs-card-title" title={p.filename}>
                          {p.filename}
                        </div>
                        <div className="hs-card-actions">
                          <button
                            type="button"
                            className={`btn btn-sm${isPinned ? ' btn-success' : ''}`}
                            onClick={() =>
                              addSelection({
                                id: pinId,
                                kind: 'story_ready',
                                title: p.filename,
                                subtitle: 'Ready Story',
                                thumbUrl: thumbSrc,
                                workspace: 'birdseye',
                                payload: { filename: p.filename, url: p.url },
                              })
                            }
                          >
                            {isPinned ? 'Pinned' : '+ Pin'}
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
      )}

      {/* ==================== SUB-TAB 4: DECISIONS & ARCHIVE ==================== */}
      {subTab === 'decisions' && data && (
        <div className="hs-col" style={{ gap: 14 }}>
          {/* Section A: Open CEO Decisions */}
          <div className="hs-col" style={{ gap: 8 }}>
            <div className="hs-row" style={{ justifyContent: 'space-between' }}>
              <strong style={{ fontSize: 13 }}>
                Open CEO Decisions ({decisions.length})
              </strong>
            </div>

            {decisions.length === 0 ? (
              <div className="empty-state">Zero open CEO decisions. Queue is clear.</div>
            ) : (
              <div className="hs-col" style={{ gap: 8 }}>
                {decisions.map((dec) => {
                  const selectedOpt = selectedOptByKey[dec.key] ?? null;
                  const draft = answerDraftByKey[dec.key] ?? '';
                  const isSubmitting = submittingDecisionKey === dec.key;
                  const pinId = `birdseye:decision:${dec.key}`;
                  const isPinned = selectedIds.has(pinId);

                  return (
                    <div key={dec.key} className="card hs-col" style={{ gap: 8 }}>
                      <div
                        className="hs-row"
                        style={{ justifyContent: 'space-between', alignItems: 'flex-start' }}
                      >
                        <div className="hs-row" style={{ gap: 6 }}>
                          <span className="badge badge-accent">{dec.key}</span>
                          {dec.severity && (
                            <span className={stateBadgeClass(dec.severity)}>
                              {dec.severity}
                            </span>
                          )}
                          {dec.bot && <span className="badge">{dec.bot}</span>}
                          {dec.owner && <span className="badge">{dec.owner}</span>}
                          {dec.age_h !== null && (
                            <span className="hs-muted" style={{ fontSize: 11 }}>
                              {fmtAge(dec.age_h)} old
                            </span>
                          )}
                        </div>
                        <button
                          type="button"
                          className={`btn btn-sm${isPinned ? ' btn-success' : ''}`}
                          onClick={() =>
                            addSelection({
                              id: pinId,
                              kind: 'decision',
                              title: `${dec.key}: ${dec.title}`,
                              subtitle: dec.question || dec.recommended,
                              workspace: 'birdseye',
                              payload: {
                                key: dec.key,
                                title: dec.title,
                                question: dec.question,
                                recommended: dec.recommended,
                              },
                            })
                          }
                        >
                          {isPinned ? 'Pinned' : '+ Pin'}
                        </button>
                      </div>

                      <div style={{ fontWeight: 700, fontSize: 13 }}>{dec.title}</div>
                      {dec.question && <div style={{ fontSize: 12 }}>{dec.question}</div>}

                      {(dec.why || dec.what_changes || dec.recommended) && (
                        <div
                          className="hs-col"
                          style={{
                            gap: 3,
                            fontSize: 11.5,
                            background: 'var(--hs-bg)',
                            border: '1px solid var(--hs-border)',
                            borderRadius: 'var(--hs-radius-sm)',
                            padding: '7px 9px',
                          }}
                        >
                          {dec.recommended && (
                            <div>
                              <strong>Recommended:</strong> {dec.recommended}
                            </div>
                          )}
                          {dec.why && (
                            <div className="hs-muted">
                              <strong>Why:</strong> {dec.why}
                            </div>
                          )}
                          {dec.what_changes && (
                            <div className="hs-muted">
                              <strong>What changes:</strong> {dec.what_changes}
                            </div>
                          )}
                        </div>
                      )}

                      {/* Quick Option Buttons */}
                      {dec.options.length > 0 && (
                        <div className="hs-row" style={{ gap: 6 }}>
                          {dec.options.map((opt) => {
                            const active =
                              selectedOpt !== null &&
                              String(selectedOpt.index) === String(opt.index);
                            return (
                              <button
                                key={String(opt.index)}
                                type="button"
                                className={`btn btn-sm${active ? ' btn-primary' : ''}`}
                                onClick={() => {
                                  setSelectedOptByKey((prev) => ({
                                    ...prev,
                                    [dec.key]: active ? null : opt,
                                  }));
                                  if (!active) {
                                    setAnswerDraftByKey((prev) => ({
                                      ...prev,
                                      [dec.key]: opt.label,
                                    }));
                                  }
                                }}
                              >
                                {opt.index}. {opt.label}
                              </button>
                            );
                          })}
                        </div>
                      )}

                      {/* Custom Answer Input + Submit Decision */}
                      <div className="hs-row" style={{ gap: 6, flexWrap: 'nowrap' }}>
                        <input
                          type="text"
                          className="input"
                          placeholder="Custom answer or edit selected option…"
                          value={draft}
                          onChange={(e) =>
                            setAnswerDraftByKey((prev) => ({
                              ...prev,
                              [dec.key]: e.target.value,
                            }))
                          }
                          onKeyDown={(e) => {
                            if (e.key === 'Enter' && !isSubmitting) {
                              void handleSubmitDecision(dec);
                            }
                          }}
                        />
                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          disabled={isSubmitting || (!draft.trim() && !selectedOpt)}
                          onClick={() => void handleSubmitDecision(dec)}
                        >
                          {isSubmitting ? 'Submitting…' : 'Submit Decision'}
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Section B: Live Archive Queue */}
          <div className="card hs-col" style={{ gap: 10 }}>
            <div className="hs-row" style={{ justifyContent: 'space-between' }}>
              <div className="hs-row" style={{ gap: 6 }}>
                <strong style={{ fontSize: 13 }}>Live Archive Queue</strong>
                <span
                  className={
                    archiveQueue?.on ? 'badge badge-success' : 'badge badge-warn'
                  }
                >
                  {archiveQueue?.on ? 'Auto ON' : 'Auto OFF'}
                </span>
                <span className="badge">Queued: {archiveQueue?.n ?? 0}</span>
                <span className="badge badge-accent">
                  Manual Flags: {archiveQueue?.manual_count ?? manualFlags.length}
                </span>
              </div>
              {archiveQueue?.cap && (
                <div className="hs-row" style={{ gap: 6 }}>
                  <span className="badge">
                    Today&apos;s Cap: {archiveQueue.cap.done_today ?? 0} /{' '}
                    {archiveQueue.cap.per_day ?? 0}
                  </span>
                  <span className="badge badge-success">
                    Room: {archiveQueue.cap.room ?? 0}
                  </span>
                  {(archiveQueue.cap.held_back ?? 0) > 0 && (
                    <span className="badge badge-warn">
                      Held back: {archiveQueue.cap.held_back}
                    </span>
                  )}
                </div>
              )}
            </div>

            {/* Manual Flags List with Remove button */}
            <div className="hs-col" style={{ gap: 6 }}>
              <span className="hs-label" style={{ marginBottom: 0 }}>
                Manual Archive Flags ({manualFlags.length})
              </span>
              {manualFlags.length === 0 ? (
                <div className="hs-muted">No manual archive flags active.</div>
              ) : (
                manualFlags.map((flag) => {
                  const busy = unflaggingCode === flag.shortcode;
                  return (
                    <div
                      key={flag.shortcode}
                      className="hs-row"
                      style={{
                        justifyContent: 'space-between',
                        padding: '6px 9px',
                        background: 'var(--hs-bg)',
                        border: '1px solid var(--hs-border)',
                        borderRadius: 'var(--hs-radius-sm)',
                      }}
                    >
                      <div className="hs-row" style={{ gap: 6 }}>
                        <strong style={{ fontFamily: 'monospace', fontSize: 12 }}>
                          {flag.shortcode}
                        </strong>
                        {flag.account && (
                          <span className="badge">@{flag.account.replace(/^@/, '')}</span>
                        )}
                        {flag.reason && (
                          <span className="hs-muted" style={{ fontSize: 11 }}>
                            {flag.reason}
                          </span>
                        )}
                      </div>
                      <button
                        type="button"
                        className="btn btn-sm"
                        disabled={busy}
                        onClick={() => void handleUnflagArchive(flag.shortcode)}
                      >
                        {busy ? 'Removing…' : 'Remove'}
                      </button>
                    </div>
                  );
                })
              )}
            </div>

            {/* Auto Archive Queue Accounts Breakdown */}
            {archiveAccounts.length > 0 && (
              <div className="hs-col" style={{ gap: 6 }}>
                <span className="hs-label" style={{ marginBottom: 0 }}>
                  Auto Queue by Account ({archiveAccounts.length})
                </span>
                <div
                  style={{
                    display: 'grid',
                    gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))',
                    gap: 8,
                  }}
                >
                  {archiveAccounts.map((acc: any, idx: number) => {
                    const handle = String(
                      acc?.handle ?? acc?.account ?? acc?.username ?? `Account ${idx + 1}`
                    ).replace(/^@/, '');
                    const queuedCount =
                      acc?.queued ??
                      acc?.n ??
                      acc?.count ??
                      (Array.isArray(acc?.items) ? acc.items.length : undefined);
                    const doneToday = acc?.done_today ?? acc?.archived_today;
                    const held = acc?.held_back;
                    return (
                      <div
                        key={handle}
                        className="card"
                        style={{ padding: 8, background: 'var(--hs-bg)' }}
                      >
                        <div className="hs-row" style={{ justifyContent: 'space-between' }}>
                          <strong style={{ fontSize: 12 }}>@{handle}</strong>
                          {queuedCount !== undefined && (
                            <span className="badge">{queuedCount} queued</span>
                          )}
                        </div>
                        <div className="hs-row" style={{ marginTop: 4, gap: 6, fontSize: 11 }}>
                          {doneToday !== undefined && (
                            <span className="hs-muted">Done today: {doneToday}</span>
                          )}
                          {held !== undefined && (
                            <span className="hs-muted">Held: {held}</span>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

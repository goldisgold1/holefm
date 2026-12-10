import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  callAppTool,
  useMediaUrls,
  type MediaReq,
  type ViewProps,
} from '../lib/bridge';
import { PersonaComparatorPanel } from '../components/PersonaComparatorPanel';

type SubTab = 'outfits' | 'hair' | 'cues';

interface WardrobeItem {
  id: string;
  tag?: string;
  img?: string | null;
}

interface CreatorSummary {
  handle: string;
  display_handle?: string;
  distinct_outfits?: number;
  raw_reels?: number;
  similarity?: number;
  similar?: boolean;
  real_persona?: string;
  real_persona_short?: string;
  polish_label?: string;
}

interface MarketFrame {
  id?: string;
  code?: string;
  rel?: string;
  frame_rel?: string;
  handle?: string;
  display_handle?: string;
  thumb_url?: string;
  media_url?: string;
  hair_url?: string;
  url?: string;
  caption?: string;
  views?: number;
  similarity?: number;
  similar?: boolean;
  outfit_cluster_id?: string;
  duplicate_count?: number;
  duplicate_codes?: string[];
  tag?: string;
  desc?: string;
  real_persona?: string;
  real_persona_short?: string;
  polish_label?: string;
  fashion_summary?: string;
  hair_summary?: string;
  feeling_summary?: string;
}

interface UsrCue {
  key?: string;
  label?: string;
  category?: string;
  us_lift?: number | string;
  sample_n?: number;
  verdict?: string;
  notes?: string;
}

interface StudioTake {
  gen_id?: string;
  id?: string;
  url?: string;
  media_url?: string;
  thumb_url?: string;
  prompt?: string;
  created_at?: string;
  ai_model?: string;
}

function frameKey(item: MarketFrame, idx: number): string {
  return String(item.frame_rel || item.rel || item.code || item.id || `frame-${idx}`);
}

function frameThumbUrl(item: MarketFrame, preferHair = false): string {
  if (preferHair && item.hair_url) return item.hair_url;
  return item.thumb_url || item.media_url || item.url || '';
}

function formatViews(v?: number): string {
  if (typeof v !== 'number' || !Number.isFinite(v)) return '';
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`;
  if (v >= 1_000) return `${(v / 1_000).toFixed(1)}k`;
  return String(v);
}

export function PersonaVisitsView({
  initialData,
  initialArgs,
  activeModel,
  onModelChange,
  addSelection,
  selectedIds,
  toast,
}: ViewProps) {
  const initTab: SubTab =
    initialArgs?.tab === 'hair' || initialArgs?.tab === 'cues'
      ? initialArgs.tab
      : 'outfits';

  const [subTab, setSubTab] = useState<SubTab>(initTab);
  const [model, setModel] = useState<string>(activeModel || initialArgs?.model || 'M1');
  useEffect(() => {
    if (activeModel && activeModel !== model) {
      setModel(activeModel);
    }
  }, [activeModel]);

  // Wardrobe Picker state
  const [scope, setScope] = useState<string>(initialArgs?.scope || 'all');
  const [personaFilter, setPersonaFilter] = useState<string>('');
  const [creator, setCreator] = useState<string>(initialArgs?.creator || '');
  const [creatorSearch, setCreatorSearch] = useState<string>('');
  const [creatorMenuOpen, setCreatorMenuOpen] = useState<boolean>(false);
  const [dedup, setDedup] = useState<boolean>(true);
  const [diverse, setDiverse] = useState<boolean>(true);
  const [queryText, setQueryText] = useState<string>(initialArgs?.q || '');
  const [offset, setOffset] = useState<number>(0);

  const [frames, setFrames] = useState<MarketFrame[]>(
    Array.isArray(initialData?.items) ? initialData.items : []
  );
  const [currentWardrobe, setCurrentWardrobe] = useState<WardrobeItem[]>(
    Array.isArray(initialData?.frames?.current_wardrobe)
      ? initialData.frames.current_wardrobe
      : Array.isArray(initialData?.current_wardrobe)
        ? initialData.current_wardrobe
        : []
  );
  const [creators, setCreators] = useState<CreatorSummary[]>(
    Array.isArray(initialData?.creators) ? initialData.creators : []
  );
  const [coverage, setCoverage] = useState<{
    uniqueCreatorsTotal: number;
    distinctCount: number;
    dedupRemoved: number;
    total: number;
  }>({
    uniqueCreatorsTotal: initialData?.unique_creators_total ?? 145,
    distinctCount:
      initialData?.total ??
      (typeof initialData?.raw_total === 'number' &&
      typeof initialData?.dedup_removed_count === 'number'
        ? initialData.raw_total - initialData.dedup_removed_count
        : 0),
    dedupRemoved: initialData?.dedup_removed_count ?? 0,
    total: initialData?.total ?? 0,
  });
  const [loadingFrames, setLoadingFrames] = useState<boolean>(false);
  const [savingFrameId, setSavingFrameId] = useState<string | null>(null);
  const [savedFrameIds, setSavedFrameIds] = useState<Set<string>>(() => new Set());
  const creatorPickerRef = useRef<HTMLDivElement | null>(null);

  // Hair Lab state
  const [hairFrames, setHairFrames] = useState<MarketFrame[]>([]);
  const [loadingHair, setLoadingHair] = useState<boolean>(false);
  const [hairCurrentUrl, setHairCurrentUrl] = useState<string>('');
  const [hairTakes, setHairTakes] = useState<StudioTake[]>([]);
  const [selectedHairRef, setSelectedHairRef] = useState<MarketFrame | null>(null);
  const [hairPrompt, setHairPrompt] = useState<string>(
    'Natural glossy blowout, effortless volume, soft face-framing layers, realistic iPhone daylight'
  );
  const [hairAiModel, setHairAiModel] = useState<string>('nano-banana-2');
  const [generatingHair, setGeneratingHair] = useState<boolean>(false);
  const [activeHairTakeId, setActiveHairTakeId] = useState<string | null>(null);
  const [lockingHair, setLockingHair] = useState<boolean>(false);

  // US Cues Vault state
  const [cues, setCues] = useState<UsrCue[]>([]);
  const [personaNotes, setPersonaNotes] = useState<string>('');
  const [cueFilter, setCueFilter] = useState<'all' | 'positive' | 'negative'>('all');
  const [loadingCues, setLoadingCues] = useState<boolean>(false);

  // Sync if host sends new initialArgs / initialData
  useEffect(() => {
    if (initialArgs?.tab === 'hair' || initialArgs?.tab === 'cues' || initialArgs?.tab === 'outfits') {
      setSubTab(initialArgs.tab);
    }
    if (initialArgs?.model) setModel(String(initialArgs.model));
    if (initialArgs?.scope) setScope(String(initialArgs.scope));
    if (typeof initialArgs?.creator === 'string') setCreator(initialArgs.creator);
    if (typeof initialArgs?.q === 'string') setQueryText(initialArgs.q);
  }, [initialArgs]);

  useEffect(() => {
    if (!initialData || typeof initialData !== 'object') return;
    const framesObj = initialData.frames && typeof initialData.frames === 'object' ? initialData.frames : initialData;
    const cuesObj = initialData.cues && typeof initialData.cues === 'object' && !Array.isArray(initialData.cues)
      ? initialData.cues
      : initialData;
    if (Array.isArray(framesObj.items)) {
      setFrames(framesObj.items);
    }
    if (Array.isArray(framesObj.current_wardrobe)) {
      setCurrentWardrobe(framesObj.current_wardrobe);
    }
    if (Array.isArray(framesObj.creators)) {
      setCreators(framesObj.creators);
    }
    if (
      typeof framesObj.unique_creators_total === 'number' ||
      typeof framesObj.total === 'number'
    ) {
      setCoverage({
        uniqueCreatorsTotal: framesObj.unique_creators_total ?? 145,
        distinctCount:
          framesObj.total ??
          Math.max(
            0,
            (framesObj.raw_total ?? 0) - (framesObj.dedup_removed_count ?? 0)
          ),
        dedupRemoved: framesObj.dedup_removed_count ?? 0,
        total: framesObj.total ?? framesObj.items?.length ?? 0,
      });
    }
    if (Array.isArray(cuesObj.cues)) {
      setCues(cuesObj.cues);
    } else if (Array.isArray(initialData.cues)) {
      setCues(initialData.cues);
    }
    if (typeof cuesObj.persona_notes === 'string') {
      setPersonaNotes(cuesObj.persona_notes);
    }
  }, [initialData]);

  // Close creator dropdown on outside click
  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (
        creatorPickerRef.current &&
        !creatorPickerRef.current.contains(e.target as Node)
      ) {
        setCreatorMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', onDocClick);
    return () => document.removeEventListener('mousedown', onDocClick);
  }, []);

  const loadWardrobeFrames = useCallback(
    async (nextOffset = 0) => {
      setLoadingFrames(true);
      try {
        const res = await callAppTool<any>('app_query_frames', {
          model,
          mode: 'outfit',
          scope,
          creator,
          persona: personaFilter,
          dedup,
          diverse,
          q: queryText.trim(),
          limit: 48,
          offset: nextOffset,
        });
        const items = Array.isArray(res?.items) ? res.items : [];
        setFrames(items);
        if (Array.isArray(res?.current_wardrobe)) {
          setCurrentWardrobe(res.current_wardrobe);
        }
        if (Array.isArray(res?.creators) && res.creators.length > 0) {
          setCreators(res.creators);
        }
        setCoverage({
          uniqueCreatorsTotal: res?.unique_creators_total ?? creators.length ?? 145,
          distinctCount:
            res?.total ??
            (typeof res?.raw_total === 'number'
              ? Math.max(0, res.raw_total - (res?.dedup_removed_count ?? 0))
              : items.length),
          dedupRemoved: res?.dedup_removed_count ?? 0,
          total: res?.total ?? items.length,
        });
        setOffset(nextOffset);
      } catch (err: any) {
        toast(`Failed to load outfits: ${err?.message || 'error'}`);
      } finally {
        setLoadingFrames(false);
      }
    },
    [model, scope, creator, personaFilter, dedup, diverse, queryText, creators.length, toast]
  );

  // Load outfits when filters change on Outfits tab
  useEffect(() => {
    if (subTab !== 'outfits') return;
    void loadWardrobeFrames(0);
  }, [subTab, model, scope, creator, personaFilter, dedup, diverse]);

  const loadHairLab = useCallback(async () => {
    setLoadingHair(true);
    try {
      const [framesRes, studioRes] = await Promise.all([
        callAppTool<any>('app_query_frames', {
          model,
          mode: 'hair',
          scope: 'all',
          persona: personaFilter,
          dedup: true,
          diverse: true,
          limit: 24,
          offset: 0,
        }),
        callAppTool<any>('app_studio_state', {
          model,
          slot: 'hair',
        }),
      ]);
      setHairFrames(Array.isArray(framesRes?.items) ? framesRes.items : []);
      const curUrl =
        studioRes?.current_url ||
        studioRes?.current?.url ||
        studioRes?.slot_ref?.url ||
        studioRes?.ref_url ||
        '';
      setHairCurrentUrl(curUrl);
      const takes = Array.isArray(studioRes?.takes)
        ? studioRes.takes
        : Array.isArray(studioRes?.generations)
          ? studioRes.generations
          : [];
      setHairTakes(takes);
      if (takes.length > 0) {
        setActiveHairTakeId(String(takes[0].gen_id || takes[0].id || 'take-0'));
      }
    } catch (err: any) {
      toast(`Failed to load Hair Lab: ${err?.message || 'error'}`);
    } finally {
      setLoadingHair(false);
    }
  }, [model, personaFilter, toast]);

  useEffect(() => {
    if (subTab === 'hair') {
      void loadHairLab();
    }
  }, [subTab, loadHairLab]);

  const loadUsrCues = useCallback(async () => {
    setLoadingCues(true);
    try {
      const res = await callAppTool<any>('app_get_usr_cues', { model });
      setCues(Array.isArray(res?.cues) ? res.cues : []);
      setPersonaNotes(
        typeof res?.persona_notes === 'string'
          ? res.persona_notes
          : res?.persona_notes
            ? JSON.stringify(res.persona_notes)
            : ''
      );
    } catch (err: any) {
      toast(`Failed to load US cues: ${err?.message || 'error'}`);
    } finally {
      setLoadingCues(false);
    }
  }, [model, personaFilter, toast]);

  useEffect(() => {
    if (subTab === 'cues') {
      void loadUsrCues();
    }
  }, [subTab, loadUsrCues]);

  // Batch media requests for active tab
  const mediaReqs = useMemo<MediaReq[]>(() => {
    const reqs: MediaReq[] = [];
    if (subTab === 'outfits') {
      currentWardrobe.forEach((w) => {
        if (w.img) reqs.push({ key: `wb:${w.id}`, url: w.img, kind: 'dash', w: 240 });
      });
      frames.forEach((f, idx) => {
        const u = frameThumbUrl(f, false);
        if (u) reqs.push({ key: `outfit:${frameKey(f, idx)}`, url: u, kind: 'dash', w: 360 });
      });
    } else if (subTab === 'hair') {
      if (hairCurrentUrl) {
        reqs.push({ key: 'hair:current', url: hairCurrentUrl, kind: 'dash', w: 480 });
      }
      hairFrames.forEach((f, idx) => {
        const u = frameThumbUrl(f, true);
        if (u) reqs.push({ key: `hairframe:${frameKey(f, idx)}`, url: u, kind: 'dash', w: 360 });
      });
      hairTakes.forEach((t, idx) => {
        const u = t.url || t.media_url || t.thumb_url || '';
        const id = String(t.gen_id || t.id || `take-${idx}`);
        if (u) reqs.push({ key: `hairtake:${id}`, url: u, kind: 'dash', w: 480 });
      });
    }
    return reqs;
  }, [subTab, currentWardrobe, frames, hairCurrentUrl, hairFrames, hairTakes]);

  const mediaUrls = useMediaUrls(mediaReqs);

  const filteredCreators = useMemo(() => {
    const needle = creatorSearch.trim().toLowerCase().replace(/^@/, '');
    if (!needle) return creators;
    return creators.filter((c) => {
      const dh = (c.display_handle || c.handle || '').toLowerCase();
      const h = (c.handle || '').toLowerCase();
      return dh.includes(needle) || h.includes(needle);
    });
  }, [creators, creatorSearch]);

  const activeCreatorLabel = useMemo(() => {
    if (!creator) return `All ${coverage.uniqueCreatorsTotal || 145} Models`;
    const match = creators.find(
      (c) =>
        c.handle.toLowerCase() === creator.toLowerCase() ||
        (c.display_handle || '').toLowerCase() === creator.toLowerCase()
    );
    return `@${match?.display_handle || creator}`;
  }, [creator, creators, coverage.uniqueCreatorsTotal]);

  const handleSaveOutfit = async (item: MarketFrame, idx: number) => {
    const rel = item.frame_rel || item.rel || item.code || '';
    const key = frameKey(item, idx);
    setSavingFrameId(key);
    try {
      const saveRes = await callAppTool<any>('app_pick_outfit', {
        model,
        frame_rel: rel,
        tag: item.tag || item.outfit_cluster_id || 'market_pick',
        desc:
          item.desc ||
          `@${item.display_handle || item.handle || 'creator'} outfit (${item.code || rel})`,
        action: 'add',
      });
      setSavedFrameIds((prev) => new Set(prev).add(key));
      if (Array.isArray(saveRes?.current_wardrobe)) {
        setCurrentWardrobe(saveRes.current_wardrobe);
      } else {
        void callAppTool<any>('app_query_frames', { model, mode: 'outfit', scope: 'all', limit: 1, offset: 0 })
          .then((r) => {
            if (Array.isArray(r?.current_wardrobe)) setCurrentWardrobe(r.current_wardrobe);
          })
          .catch(() => {});
      }
      toast(`Saved @${item.display_handle || item.handle || 'outfit'} to ${model} Wardrobe ✓`);
    } catch (err: any) {
      toast(`Save failed: ${err?.message || 'error'}`);
    } finally {
      setSavingFrameId(null);
    }
  };

  const handleGenerateHair = async () => {
    if (!hairPrompt.trim()) {
      toast('Enter a hair prompt first');
      return;
    }
    setGeneratingHair(true);
    try {
      const res = await callAppTool<any>('app_studio_generate', {
        model,
        slot: 'hair',
        ai_model: hairAiModel,
        prompt: hairPrompt.trim(),
        frame_rel: selectedHairRef?.frame_rel || selectedHairRef?.rel || '',
        params: {},
      });
      const newTake: StudioTake = res?.take || res?.generation || {
        gen_id: res?.gen_id || res?.id || `gen-${Date.now()}`,
        url: res?.url || res?.media_url || res?.thumb_url || '',
        prompt: hairPrompt.trim(),
        ai_model: hairAiModel,
      };
      setHairTakes((prev) => [newTake, ...prev]);
      setActiveHairTakeId(String(newTake.gen_id || newTake.id));
      toast('Generated new hair take ✓');
    } catch (err: any) {
      toast(`Generation failed: ${err?.message || 'error'}`);
    } finally {
      setGeneratingHair(false);
    }
  };

  const activeHairTake = useMemo(() => {
    if (!activeHairTakeId) return hairTakes[0] || null;
    return (
      hairTakes.find((t, i) => String(t.gen_id || t.id || `take-${i}`) === activeHairTakeId) ||
      hairTakes[0] ||
      null
    );
  }, [hairTakes, activeHairTakeId]);

  const handleLockHair = async () => {
    if (!activeHairTake) return;
    const genId = String(activeHairTake.gen_id || activeHairTake.id || '');
    setLockingHair(true);
    try {
      await callAppTool('app_studio_save', {
        model,
        slot: 'hair',
        gen_id: genId,
        tag: 'hair_lock',
        desc: activeHairTake.prompt || hairPrompt,
      });
      if (activeHairTake.url || activeHairTake.media_url) {
        setHairCurrentUrl(activeHairTake.url || activeHairTake.media_url || '');
      }
      toast(`Locked Hair slot on ${model} ✓`);
    } catch (err: any) {
      toast(`Lock Hair failed: ${err?.message || 'error'}`);
    } finally {
      setLockingHair(false);
    }
  };

  const filteredCues = useMemo(() => {
    return cues.filter((c) => {
      const liftNum = typeof c.us_lift === 'number' ? c.us_lift : parseFloat(String(c.us_lift ?? '0'));
      const verdict = (c.verdict || '').toLowerCase();
      const isNeg = liftNum < 0 || verdict.includes('avoid') || verdict.includes('neg');
      if (cueFilter === 'positive') return !isNeg;
      if (cueFilter === 'negative') return isNeg;
      return true;
    });
  }, [cues, cueFilter]);

  return (
    <div className="hs-col">
      <div className="subtabs">
        <button
          type="button"
          className={`subtab${subTab === 'outfits' ? ' active' : ''}`}
          onClick={() => setSubTab('outfits')}
        >
          Wardrobe Picker
        </button>
        <button
          type="button"
          className={`subtab${subTab === 'hair' ? ' active' : ''}`}
          onClick={() => setSubTab('hair')}
        >
          Hair Lab
        </button>
        <button
          type="button"
          className={`subtab${subTab === 'cues' ? ' active' : ''}`}
          onClick={() => setSubTab('cues')}
        >
          US Cues Vault
        </button>
        <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 6 }}>
          <select
            className="select"
            style={{ width: 'auto', padding: '4px 8px' }}
            aria-label="Target model"
            value={model}
            onChange={(e) => {
              setModel(e.target.value);
              onModelChange?.(e.target.value);
            }}
          >
            <option value="M1">M1 · Scarlett</option>
            <option value="M2">M2 · Vivian</option>
          </select>
        </div>
      </div>

      {/* Market Persona Comparator (Reel Half: Fashion · Hair · Feeling) */}
      <PersonaComparatorPanel
        model={model}
        mode="reel"
        activePersonaFilter={personaFilter}
        onPersonaFilterChange={(pid) => {
          setPersonaFilter(pid);
          setCreator('');
        }}
        onInspectCreator={(handle) => {
          setSubTab('outfits');
          setCreator(handle);
          setPersonaFilter('');
        }}
        toast={toast}
        modelContextNote={`${currentWardrobe.length} locked outfits`}
      />

      {/* SUB-TAB 1: WARDROBE PICKER */}
      {subTab === 'outfits' && (
        <div className="hs-col">
          {/* Active Locked Wardrobe Strip */}
          <div className="card" style={{ padding: '10px 12px' }}>
            <div className="hs-row" style={{ justifyContent: 'space-between', marginBottom: 8 }}>
              <strong style={{ fontSize: 13 }}>
                Active {model} Wardrobe ({currentWardrobe.length})
              </strong>
              <span className="hs-muted" style={{ fontSize: 11 }}>
                Locked looks used by Stage A &amp; Reels
              </span>
            </div>
            {currentWardrobe.length === 0 ? (
              <div className="hs-muted" style={{ fontSize: 12 }}>
                No outfits locked yet — click &ldquo;Save to Wardrobe&rdquo; on any outfit below.
              </div>
            ) : (
              <div
                style={{
                  display: 'flex',
                  gap: 8,
                  overflowX: 'auto',
                  paddingBottom: 4,
                }}
              >
                {currentWardrobe.map((w) => {
                  const thumb = mediaUrls[`wb:${w.id}`];
                  return (
                    <div
                      key={w.id}
                      style={{
                        flex: '0 0 88px',
                        border: '1px solid var(--hs-border)',
                        borderRadius: 8,
                        overflow: 'hidden',
                        background: 'var(--color-background-secondary, #f5f5f5)',
                      }}
                      title={`${w.tag || w.id} (${w.id})`}
                    >
                      <div style={{ width: 88, height: 112, background: 'rgba(128,128,128,0.12)' }}>
                        {thumb ? (
                          <img
                            src={thumb}
                            alt={w.tag || w.id}
                            style={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }}
                          />
                        ) : (
                          <div
                            className="hs-muted"
                            style={{
                              width: '100%',
                              height: '100%',
                              display: 'flex',
                              alignItems: 'center',
                              justifyContent: 'center',
                              fontSize: 10,
                            }}
                          >
                            Loading…
                          </div>
                        )}
                      </div>
                      <div style={{ padding: '4px 5px' }}>
                        <div
                          style={{
                            fontSize: 10,
                            fontWeight: 600,
                            whiteSpace: 'nowrap',
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                          }}
                        >
                          {w.tag || w.id}
                        </div>
                        <div className="hs-muted" style={{ fontSize: 9 }}>
                          {w.id}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          <div className="banner-info">
            <span>
              <strong>{coverage.uniqueCreatorsTotal || 145} models</strong> ·{' '}
              <strong>{coverage.distinctCount.toLocaleString()}</strong> distinct outfits ·{' '}
              <strong>{coverage.dedupRemoved.toLocaleString()}</strong> duplicates hidden
            </span>
            <div className="hs-row" style={{ gap: 4 }}>
              {(['all', 'similar', 'outliers'] as const).map((sc) => (
                <button
                  key={sc}
                  type="button"
                  className={`btn btn-sm${scope === sc ? ' btn-primary' : ''}`}
                  onClick={() => setScope(sc)}
                >
                  {sc === 'all' ? 'All' : sc === 'similar' ? 'Similar' : 'Outliers'}
                </button>
              ))}
            </div>
          </div>

          <div className="hs-toolbar">
            {/* Searchable All 145 Models Dropdown */}
            <div className="hs-creator-picker" ref={creatorPickerRef}>
              <button
                type="button"
                className="btn"
                style={{ width: '100%', justifyContent: 'space-between' }}
                onClick={() => setCreatorMenuOpen((v) => !v)}
              >
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>
                  {activeCreatorLabel}
                </span>
                <span>▾</span>
              </button>
              {creatorMenuOpen && (
                <div className="hs-creator-menu">
                  <div style={{ padding: 6, borderBottom: '1px solid var(--hs-border)' }}>
                    <input
                      type="text"
                      className="input"
                      placeholder="Search 145 models…"
                      value={creatorSearch}
                      onChange={(e) => setCreatorSearch(e.target.value)}
                      autoFocus
                    />
                  </div>
                  <button
                    type="button"
                    className={`hs-creator-opt${!creator ? ' active' : ''}`}
                    onClick={() => {
                      setCreator('');
                      setCreatorMenuOpen(false);
                    }}
                  >
                    <strong>All {coverage.uniqueCreatorsTotal || 145} Models</strong>
                    <span className="badge">{coverage.distinctCount}</span>
                  </button>
                  {filteredCreators.map((c) => {
                    const handle = c.display_handle || c.handle;
                    const isActive =
                      creator.toLowerCase() === c.handle.toLowerCase() ||
                      creator.toLowerCase() === handle.toLowerCase();
                    return (
                      <button
                        key={c.handle}
                        type="button"
                        className={`hs-creator-opt${isActive ? ' active' : ''}`}
                        onClick={() => {
                          setCreator(c.handle);
                          setCreatorMenuOpen(false);
                        }}
                      >
                        <span>
                          @{handle}{' '}
                          {c.similar && <span className="badge badge-accent">Similar</span>}
                          {c.real_persona_short && (
                            <span className="badge" style={{ fontSize: 9.5, marginLeft: 3 }}>
                              {c.real_persona_short}
                            </span>
                          )}
                        </span>
                        <span className="hs-muted">{c.distinct_outfits ?? c.raw_reels ?? ''}</span>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            <button
              type="button"
              className={`hs-toggle${dedup ? ' on' : ''}`}
              onClick={() => setDedup((v) => !v)}
            >
              {dedup ? '✓ Dedup ON' : 'Dedup OFF'}
            </button>

            <button
              type="button"
              className={`hs-toggle${diverse ? ' on' : ''}`}
              onClick={() => setDiverse((v) => !v)}
            >
              {diverse ? '✓ All-Models Spread ON' : 'Spread OFF'}
            </button>

            <form
              className="hs-row"
              style={{ flex: '1 1 160px', gap: 4 }}
              onSubmit={(e) => {
                e.preventDefault();
                void loadWardrobeFrames(0);
              }}
            >
              <input
                type="search"
                className="input"
                placeholder="Filter outfits / captions…"
                value={queryText}
                onChange={(e) => setQueryText(e.target.value)}
              />
              <button type="submit" className="btn btn-sm">
                Go
              </button>
            </form>
          </div>

          {loadingFrames ? (
            <div className="empty-state">Loading market outfits…</div>
          ) : frames.length === 0 ? (
            <div className="empty-state">
              No outfits match current filters. Try clearing creator or search text.
            </div>
          ) : (
            <div className="grid-cards">
              {frames.map((item, idx) => {
                const key = frameKey(item, idx);
                const selId = `outfit:${key}`;
                const isSelected = selectedIds.has(selId);
                const isSaved = savedFrameIds.has(key);
                const thumb = mediaUrls[`outfit:${key}`];
                const handle = item.display_handle || item.handle || 'creator';
                const dupCount = item.duplicate_count ?? 1;

                return (
                  <div
                    key={key}
                    className={`hs-frame-card${isSelected ? ' selected' : ''}`}
                  >
                    <div
                      className="hs-thumb-wrap"
                      onClick={() =>
                        addSelection({
                          id: selId,
                          kind: 'outfit',
                          title: `@${handle}`,
                          subtitle: item.code || item.outfit_cluster_id || key,
                          thumbUrl: thumb,
                          workspace: 'persona_visits',
                          payload: {
                            model,
                            frame_rel: item.frame_rel || item.rel,
                            handle,
                            code: item.code,
                            outfit_cluster_id: item.outfit_cluster_id,
                            duplicate_count: dupCount,
                          },
                        })
                      }
                    >
                      {thumb ? (
                        <img
                          className="hs-thumb-img"
                          src={thumb}
                          alt={`@${handle} outfit`}
                        />
                      ) : (
                        <div className="hs-thumb-placeholder">Loading…</div>
                      )}
                      <div className="hs-thumb-badges">
                        {dupCount > 1 ? (
                          <span className="hs-overlay-pill">×{dupCount} reels</span>
                        ) : (
                          <span />
                        )}
                        {isSelected && (
                          <span className="hs-overlay-pill accent">✓ Pack</span>
                        )}
                      </div>
                    </div>

                    <div className="hs-card-body">
                      <div className="hs-card-title" title={`@${handle}`}>
                        @{handle}
                      </div>
                      <div className="hs-card-meta">
                        <span>{formatViews(item.views) || item.code || 'Market'}</span>
                        {typeof item.similarity === 'number' && (
                          <span>{Math.round(item.similarity * 100)}% sim</span>
                        )}
                      </div>
                      {(item.real_persona_short || item.polish_label) && (
                        <div
                          style={{ display: 'flex', flexWrap: 'wrap', gap: 3, marginTop: 2 }}
                          title={[item.fashion_summary, item.hair_summary, item.feeling_summary].filter(Boolean).join(' · ')}
                        >
                          {item.real_persona_short && (
                            <span className="badge badge-accent" style={{ fontSize: 9.5 }}>
                              {item.real_persona_short}
                            </span>
                          )}
                          {item.polish_label && (
                            <span className="badge" style={{ fontSize: 9.5 }}>
                              {item.polish_label}
                            </span>
                          )}
                        </div>
                      )}
                      <div className="hs-card-actions">
                        <button
                          type="button"
                          className={`btn${isSelected ? ' btn-primary' : ''}`}
                          onClick={() =>
                            addSelection({
                              id: selId,
                              kind: 'outfit',
                              title: `@${handle}`,
                              subtitle: item.code || item.outfit_cluster_id || key,
                              thumbUrl: thumb,
                              workspace: 'persona_visits',
                              payload: {
                                model,
                                frame_rel: item.frame_rel || item.rel,
                                handle,
                                code: item.code,
                                outfit_cluster_id: item.outfit_cluster_id,
                              },
                            })
                          }
                        >
                          {isSelected ? '✓ In Pack' : '+ Pack'}
                        </button>
                        <button
                          type="button"
                          className={`btn${isSaved ? ' btn-success' : ''}`}
                          disabled={savingFrameId === key}
                          onClick={() => void handleSaveOutfit(item, idx)}
                        >
                          {savingFrameId === key
                            ? '…'
                            : isSaved
                              ? 'Saved ✓'
                              : 'Save'}
                        </button>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {coverage.total > 48 && (
            <div className="hs-row" style={{ justifyContent: 'center', marginTop: 6 }}>
              <button
                type="button"
                className="btn btn-sm"
                disabled={offset === 0 || loadingFrames}
                onClick={() => void loadWardrobeFrames(Math.max(0, offset - 48))}
              >
                ← Prev
              </button>
              <span className="hs-muted">
                Showing {offset + 1}–{Math.min(offset + frames.length, coverage.total)} of{' '}
                {coverage.total.toLocaleString()}
              </span>
              <button
                type="button"
                className="btn btn-sm"
                disabled={offset + 48 >= coverage.total || loadingFrames}
                onClick={() => void loadWardrobeFrames(offset + 48)}
              >
                Next →
              </button>
            </div>
          )}
        </div>
      )}

      {/* SUB-TAB 2: HAIR LAB */}
      {subTab === 'hair' && (
        <div className="hs-studio-split">
          <div className="card hs-col">
            <div className="hs-row" style={{ justifyContent: 'space-between' }}>
              <strong>Hair Studio · {model}</strong>
              <span className="badge badge-success">Hair Slot Editable</span>
            </div>

            <div className="hs-compare-row">
              <div className="hs-compare-box">
                <div className="hs-compare-label">
                  <span>Current Hair Ref</span>
                  <span>{model}</span>
                </div>
                <div className="hs-thumb-wrap square">
                  {mediaUrls['hair:current'] ? (
                    <img
                      className="hs-thumb-img"
                      src={mediaUrls['hair:current']}
                      alt="Current hair reference"
                    />
                  ) : (
                    <div className="hs-thumb-placeholder">No current ref</div>
                  )}
                </div>
              </div>

              <div className="hs-compare-box">
                <div className="hs-compare-label">
                  <span>Generated Take</span>
                  <span>{hairTakes.length} takes</span>
                </div>
                <div className="hs-thumb-wrap square">
                  {activeHairTake &&
                  mediaUrls[
                    `hairtake:${String(activeHairTake.gen_id || activeHairTake.id || 'take-0')}`
                  ] ? (
                    <img
                      className="hs-thumb-img"
                      src={
                        mediaUrls[
                          `hairtake:${String(activeHairTake.gen_id || activeHairTake.id || 'take-0')}`
                        ]
                      }
                      alt="Generated hair take"
                    />
                  ) : (
                    <div className="hs-thumb-placeholder">Generate to compare</div>
                  )}
                </div>
              </div>
            </div>

            {selectedHairRef && (
              <div className="badge badge-accent" style={{ alignSelf: 'flex-start' }}>
                Ref: @{selectedHairRef.display_handle || selectedHairRef.handle || 'crop'}
                <button
                  type="button"
                  className="btn-ghost"
                  style={{ border: 'none', cursor: 'pointer', padding: '0 4px' }}
                  onClick={() => setSelectedHairRef(null)}
                >
                  ×
                </button>
              </div>
            )}

            <div>
              <label className="hs-label" htmlFor="hs-hair-prompt">
                Hair Prompt
              </label>
              <textarea
                id="hs-hair-prompt"
                className="textarea"
                value={hairPrompt}
                onChange={(e) => setHairPrompt(e.target.value)}
              />
            </div>

            <div className="hs-row">
              <select
                className="select"
                style={{ width: 'auto' }}
                value={hairAiModel}
                onChange={(e) => setHairAiModel(e.target.value)}
              >
                <option value="nano-banana-2">Nano Banana 2</option>
                <option value="flux-pro">Flux Pro</option>
                <option value="seedream">SeeDream</option>
              </select>
              <button
                type="button"
                className="btn btn-primary"
                disabled={generatingHair}
                onClick={() => void handleGenerateHair()}
              >
                {generatingHair ? 'Generating…' : 'Generate Hair'}
              </button>
              <button
                type="button"
                className="btn btn-success"
                disabled={!activeHairTake || lockingHair}
                onClick={() => void handleLockHair()}
              >
                {lockingHair ? 'Locking…' : 'Lock Hair'}
              </button>
            </div>
          </div>

          <div className="card hs-col">
            <div className="hs-row" style={{ justifyContent: 'space-between' }}>
              <strong>Market Hair Crops</strong>
              <button
                type="button"
                className="btn btn-sm"
                disabled={loadingHair}
                onClick={() => void loadHairLab()}
              >
                ↻ Refresh
              </button>
            </div>
            {loadingHair ? (
              <div className="empty-state">Loading market hair crops…</div>
            ) : hairFrames.length === 0 ? (
              <div className="empty-state">No hair crops available.</div>
            ) : (
              <div className="grid-cards">
                {hairFrames.map((item, idx) => {
                  const key = frameKey(item, idx);
                  const thumb = mediaUrls[`hairframe:${key}`];
                  const handle = item.display_handle || item.handle || 'creator';
                  const isRef =
                    selectedHairRef &&
                    frameKey(selectedHairRef, -1) === key;
                  return (
                    <div
                      key={key}
                      className={`hs-frame-card${isRef ? ' selected' : ''}`}
                    >
                      <div
                        className="hs-thumb-wrap square"
                        onClick={() => {
                          setSelectedHairRef(item);
                          toast(`Selected @${handle} hair crop as reference`);
                        }}
                      >
                        {thumb ? (
                          <img
                            className="hs-thumb-img"
                            src={thumb}
                            alt={`@${handle} hair`}
                          />
                        ) : (
                          <div className="hs-thumb-placeholder">Loading…</div>
                        )}
                      </div>
                      <div className="hs-card-body">
                        <div className="hs-card-title">@{handle}</div>
                        <button
                          type="button"
                          className={`btn btn-sm${isRef ? ' btn-primary' : ''}`}
                          onClick={() => setSelectedHairRef(item)}
                        >
                          {isRef ? '✓ Ref Active' : 'Use as Ref'}
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}

      {/* SUB-TAB 3: US CUES VAULT */}
      {subTab === 'cues' && (
        <div className="hs-col">
          <div className="hs-toolbar" style={{ justifyContent: 'space-between' }}>
            <div className="hs-row" style={{ gap: 4 }}>
              {(['all', 'positive', 'negative'] as const).map((f) => (
                <button
                  key={f}
                  type="button"
                  className={`btn btn-sm${cueFilter === f ? ' btn-primary' : ''}`}
                  onClick={() => setCueFilter(f)}
                >
                  {f === 'all'
                    ? `All (${cues.length})`
                    : f === 'positive'
                      ? 'US Lift (+)'
                      : 'Negative / Avoid (-)'}
                </button>
              ))}
            </div>
            <button
              type="button"
              className="btn btn-sm"
              disabled={loadingCues}
              onClick={() => void loadUsrCues()}
            >
              ↻ Refresh
            </button>
          </div>

          {personaNotes && (
            <div className="card">
              <div className="hs-label">Persona Notes ({model})</div>
              <div className="hs-muted" style={{ whiteSpace: 'pre-wrap' }}>
                {personaNotes}
              </div>
            </div>
          )}

          {loadingCues ? (
            <div className="empty-state">Loading empirical US cues…</div>
          ) : filteredCues.length === 0 ? (
            <div className="empty-state">No US cues found for this filter.</div>
          ) : (
            <div className="hs-cue-list">
              {filteredCues.map((cue, idx) => {
                const cid = `cue:${cue.key || cue.label || idx}`;
                const isPinned = selectedIds.has(cid);
                const liftNum =
                  typeof cue.us_lift === 'number'
                    ? cue.us_lift
                    : parseFloat(String(cue.us_lift ?? '0'));
                const isNeg =
                  liftNum < 0 ||
                  (cue.verdict || '').toLowerCase().includes('avoid') ||
                  (cue.verdict || '').toLowerCase().includes('neg');
                const liftLabel =
                  typeof cue.us_lift === 'number'
                    ? `${cue.us_lift > 0 ? '+' : ''}${cue.us_lift.toFixed(1)}% US`
                    : cue.us_lift
                      ? String(cue.us_lift)
                      : cue.verdict || 'Cue';

                return (
                  <div key={cid} className="hs-cue-card">
                    <div className="hs-row" style={{ justifyContent: 'space-between' }}>
                      <strong>{cue.label || cue.key || `Cue #${idx + 1}`}</strong>
                      <span
                        className={`badge ${isNeg ? 'badge-danger' : 'badge-success'}`}
                      >
                        {liftLabel}
                      </span>
                    </div>
                    <div className="hs-row" style={{ gap: 5 }}>
                      {cue.category && <span className="badge">{cue.category}</span>}
                      {typeof cue.sample_n === 'number' && (
                        <span className="hs-muted">n={cue.sample_n}</span>
                      )}
                      {cue.verdict && <span className="hs-muted">{cue.verdict}</span>}
                    </div>
                    {cue.notes && <div className="hs-muted">{cue.notes}</div>}
                    <div style={{ marginTop: 'auto', paddingTop: 4 }}>
                      <button
                        type="button"
                        className={`btn btn-sm${isPinned ? ' btn-primary' : ''}`}
                        onClick={() =>
                          addSelection({
                            id: cid,
                            kind: 'us_cue',
                            title: cue.label || cue.key || `Cue #${idx + 1}`,
                            subtitle: liftLabel,
                            workspace: 'persona_visits',
                            payload: { model, ...cue },
                          })
                        }
                      >
                        {isPinned ? '✓ Pinned to Tray' : '+ Pin Cue to Co-Steer Tray'}
                      </button>
                    </div>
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

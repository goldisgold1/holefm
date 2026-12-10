import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { callAppTool, useMediaUrls, type MediaReq } from '../lib/bridge';

export interface MarketPersonaCreator {
  handle: string;
  primary_persona: string;
  primary_label: string;
  secondary_personas?: string[];
  secondary_labels?: string[];
  polish: string;
  polish_label: string;
  ethnic?: string;
  same_look?: boolean;
  med_views?: number;
  bio?: string;
  highlights?: string[];
  highlights_n?: number;
  grid_mix?: Record<string, number>;
  carousel_count?: number;
  chips?: string[];
  sample_frame_url?: string;
  sample_frame_urls?: string[];
  sample_carousel_urls?: string[];
}

export interface MarketPersonaBucket {
  id: string;
  label: string;
  short: string;
  polish: string;
  polish_label: string;
  male_bucket: string;
  icp_wallet: string;
  typical_locations: string[];
  creators_count: number;
  same_look_count: number;
  med_views: number;
  median_highlights: number;
  top_creators: MarketPersonaCreator[];
}

export interface TargetPersonaState {
  locked: boolean;
  primary: string;
  primary_label: string;
  secondary?: string;
  secondary_label?: string;
  polish: string;
  polish_label: string;
  visual_identity_log?: {
    locations?: string[];
    usp?: string;
  };
}

export interface PersonaComparatorPayload {
  ok: boolean;
  model_id: string;
  model_name: string;
  model_ethnic: string;
  target_persona: TargetPersonaState;
  active_persona_id: string;
  active_bucket: MarketPersonaBucket;
  buckets: MarketPersonaBucket[];
}

interface Props {
  model: string;
  mode: 'profile' | 'reel';
  activePersonaFilter: string;
  onPersonaFilterChange: (personaId: string) => void;
  onInspectCreator?: (handle: string) => void;
  toast: (msg: string) => void;
  modelContextNote?: string;
}

function fmtViews(v?: number): string {
  if (!v || !Number.isFinite(v) || v <= 0) return '';
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`;
  if (v >= 1_000) return `${Math.round(v / 1_000)}K`;
  return String(Math.round(v));
}

export function PersonaComparatorPanel({
  model,
  mode,
  activePersonaFilter,
  onPersonaFilterChange,
  onInspectCreator,
  toast,
}: Props) {
  const [data, setData] = useState<PersonaComparatorPayload | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [saving, setSaving] = useState<boolean>(false);
  const [selectedId, setSelectedId] = useState<string>('');
  const [expanded, setExpanded] = useState<boolean>(true);
  const [showSetup, setShowSetup] = useState<boolean>(false);

  const [editSecondary, setEditSecondary] = useState<string>('');
  const [editPolish, setEditPolish] = useState<string>('aspirational_baddie');
  const [editLocations, setEditLocations] = useState<string>('');

  const loadPersonas = useCallback(
    async (personaHint = '') => {
      setLoading(true);
      try {
        let res: PersonaComparatorPayload | null = null;
        try {
          res = await callAppTool<PersonaComparatorPayload>('app_get_market_personas', {
            model,
            persona: personaHint,
          });
        } catch {
          res = null;
        }
        if (!res || !Array.isArray(res.buckets)) {
          const fb = await callAppTool<any>('app_get_usr_cues', { model });
          if (fb?.market_personas && Array.isArray(fb.market_personas.buckets)) {
            res = fb.market_personas as PersonaComparatorPayload;
          }
        }
        if (res && Array.isArray(res.buckets)) {
          setData(res);
          const pick =
            (personaHint && res.buckets.some((b) => b.id === personaHint) ? personaHint : '') ||
            res.active_persona_id ||
            res.target_persona?.primary ||
            res.buckets[0]?.id ||
            '';
          setSelectedId(pick);
          const tp = res.target_persona;
          if (tp) {
            setEditSecondary(tp.secondary || '');
            setEditPolish(tp.polish || 'attainable_gnd');
            setEditLocations((tp.visual_identity_log?.locations || []).join(', '));
          }
        }
      } catch (err: any) {
        toast(`Persona load failed: ${err?.message || 'error'}`);
      } finally {
        setLoading(false);
      }
    },
    [model, toast]
  );

  useEffect(() => {
    void loadPersonas(activePersonaFilter || '');
  }, [model]);

  const activeBucket = useMemo<MarketPersonaBucket | null>(() => {
    if (!data?.buckets?.length) return null;
    return (
      data.buckets.find((b) => b.id === selectedId) ||
      data.active_bucket ||
      data.buckets[0] ||
      null
    );
  }, [data, selectedId]);

  const creatorVisuals = useCallback(
    (c: MarketPersonaCreator): string[] => {
      const cars = c.sample_carousel_urls || [];
      const frms =
        c.sample_frame_urls && c.sample_frame_urls.length > 0
          ? c.sample_frame_urls
          : c.sample_frame_url
            ? [c.sample_frame_url]
            : [];
      if (mode === 'profile') {
        return (cars.length > 0 ? cars : frms).slice(0, 3);
      }
      return (frms.length > 0 ? frms : cars).slice(0, 3);
    },
    [mode]
  );

  // Batch fetch cover thumbnails for ALL 10 bucket pills (1 preview thumb each) + 3 big photos per top creator
  const mediaReqs = useMemo<MediaReq[]>(() => {
    const reqs: MediaReq[] = [];
    if (data?.buckets) {
      for (const b of data.buckets) {
        const first = b.top_creators?.[0];
        if (!first) continue;
        const u =
          mode === 'profile'
            ? first.sample_carousel_urls?.[0] || first.sample_frame_url
            : first.sample_frame_url || first.sample_carousel_urls?.[0];
        if (u) reqs.push({ key: `pill:${b.id}`, url: u, kind: 'dash', w: 120 });
      }
    }
    if (expanded && activeBucket) {
      for (const c of (activeBucket.top_creators || []).slice(0, 6)) {
        creatorVisuals(c).forEach((u, idx) => {
          if (u) reqs.push({ key: `v:${mode}:${c.handle}:${idx}`, url: u, kind: 'dash', w: 300 });
        });
      }
    }
    return reqs;
  }, [data, expanded, activeBucket, mode, creatorVisuals]);

  const mediaUrls = useMediaUrls(mediaReqs);

  const handleSelectBucket = (bucket: MarketPersonaBucket) => {
    setSelectedId(bucket.id);
    if (activePersonaFilter) {
      onPersonaFilterChange(bucket.id);
    }
  };

  const handleLockPersona = async () => {
    if (!activeBucket) return;
    setSaving(true);
    try {
      const locs = editLocations
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean)
        .slice(0, 5);
      const payload = {
        model,
        primary: activeBucket.id,
        secondary: editSecondary === activeBucket.id ? '' : editSecondary,
        polish: editPolish || activeBucket.polish,
        visual_identity_log: {
          locations: locs.length > 0 ? locs : activeBucket.typical_locations.slice(0, 4),
        },
      };
      let res: PersonaComparatorPayload | null = null;
      try {
        res = await callAppTool<PersonaComparatorPayload>('app_set_model_persona', payload);
      } catch {
        res = null;
      }
      if (!res || !Array.isArray(res.buckets)) {
        res = await callAppTool<PersonaComparatorPayload>('app_save_profile_bio', {
          _action: 'set_persona',
          ...payload,
        });
      }
      if (res && Array.isArray(res.buckets)) {
        setData(res);
        setSelectedId(activeBucket.id);
      }
      toast(`Locked ${activeBucket.short} on ${model} ✓`);
    } catch (err: any) {
      toast(`Save failed: ${err?.message || 'error'}`);
    } finally {
      setSaving(false);
    }
  };

  const tp = data?.target_persona;
  const isFilterOn = Boolean(activePersonaFilter && activeBucket && activePersonaFilter === activeBucket.id);
  const isLockedToActive = Boolean(tp?.locked && activeBucket && tp.primary === activeBucket.id);

  return (
    <div
      className="card"
      style={{
        padding: '10px 12px',
        display: 'flex',
        flexDirection: 'column',
        gap: 10,
        borderColor: tp?.locked ? 'var(--hs-accent)' : 'var(--hs-border)',
      }}
    >
      {/* Compact Top Bar */}
      <div className="hs-row" style={{ justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 6 }}>
        <div className="hs-row" style={{ alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
          <strong style={{ fontSize: 13 }}>Persona Board</strong>
          {tp && (
            <span className={`badge ${tp.locked ? 'badge-accent' : 'badge-warn'}`} style={{ fontSize: 11 }}>
              {tp.locked ? `★ ${tp.primary_label}` : `Pick Persona (${model})`}
              {tp.locked && tp.secondary_label ? ` + ${tp.secondary_label}` : ''}
            </span>
          )}
          {activeBucket && (
            <span className="hs-muted" style={{ fontSize: 11 }} title={activeBucket.icp_wallet}>
              {activeBucket.polish_label} · {fmtViews(activeBucket.med_views) || '—'} med
            </span>
          )}
        </div>

        <div className="hs-row" style={{ gap: 5, alignItems: 'center', flexWrap: 'wrap' }}>
          {activeBucket && (
            <>
              <button
                type="button"
                className={`hs-toggle ${isFilterOn ? 'on' : ''}`}
                onClick={() => onPersonaFilterChange(isFilterOn ? '' : activeBucket.id)}
              >
                {isFilterOn ? `✓ Filtered: ${activeBucket.short}` : `Filter ${mode === 'profile' ? 'Carousels' : 'Outfits'}`}
              </button>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => setShowSetup((v) => !v)}
              >
                {showSetup ? 'Done' : 'Locations'}
              </button>
              <button
                type="button"
                className={`btn btn-sm ${isLockedToActive ? 'btn-success' : 'btn-primary'}`}
                disabled={saving}
                onClick={() => void handleLockPersona()}
              >
                {saving ? '…' : isLockedToActive ? `✓ Locked (${model})` : `Lock "${activeBucket.short}" on ${model}`}
              </button>
            </>
          )}
          <button type="button" className="btn btn-sm" onClick={() => setExpanded((v) => !v)}>
            {expanded ? '▴' : '▾'}
          </button>
        </div>
      </div>

      {/* Visual Thumbnail Persona Pills (Zero Prose!) */}
      {loading && !data ? (
        <div className="hs-muted" style={{ fontSize: 11.5 }}>Loading visual Persona board…</div>
      ) : (
        <div style={{ display: 'flex', gap: 7, overflowX: 'auto', paddingBottom: 3 }}>
          {(data?.buckets || []).map((b) => {
            const isSel = b.id === activeBucket?.id;
            const isPrim = Boolean(tp?.locked && tp.primary === b.id);
            const pillThumb = mediaUrls[`pill:${b.id}`];
            return (
              <button
                key={b.id}
                type="button"
                onClick={() => handleSelectBucket(b)}
                title={b.male_bucket}
                style={{
                  flex: '0 0 auto',
                  display: 'flex',
                  alignItems: 'center',
                  gap: 7,
                  padding: '4px 9px 4px 4px',
                  borderRadius: 10,
                  cursor: 'pointer',
                  textAlign: 'left',
                  border: isSel ? '2px solid var(--hs-accent)' : '1px solid var(--hs-border)',
                  background: isSel ? 'var(--hs-accent-bg)' : 'var(--hs-bg-2)',
                  color: 'var(--hs-text)',
                }}
              >
                <div
                  style={{
                    width: 34,
                    height: 42,
                    borderRadius: 6,
                    overflow: 'hidden',
                    background: 'var(--hs-bg-3)',
                    flexShrink: 0,
                  }}
                >
                  {pillThumb && (
                    <img
                      src={pillThumb}
                      alt={b.short}
                      style={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }}
                    />
                  )}
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
                  <div style={{ fontSize: 11.5, fontWeight: 700, whiteSpace: 'nowrap' }}>
                    {isPrim ? '★ ' : ''}{b.short}
                  </div>
                  <div className="hs-muted" style={{ fontSize: 10, whiteSpace: 'nowrap' }}>
                    {fmtViews(b.med_views) || `${b.creators_count} girls`}
                    {b.same_look_count > 0 && data?.model_ethnic ? (
                      <span style={{ color: 'var(--hs-accent)', fontWeight: 700 }}>
                        {' '}· {b.same_look_count} {data.model_ethnic}
                      </span>
                    ) : null}
                  </div>
                </div>
              </button>
            );
          })}
        </div>
      )}

      {/* Optional Compact Locations / Secondary Picker */}
      {showSetup && activeBucket && (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
            gap: 8,
            padding: 8,
            borderRadius: 8,
            background: 'var(--hs-bg-2)',
            border: '1px solid var(--hs-border)',
          }}
        >
          <label style={{ display: 'flex', flexDirection: 'column', gap: 2, fontSize: 10.5 }}>
            <strong>Secondary Persona</strong>
            <select className="select" value={editSecondary} onChange={(e) => setEditSecondary(e.target.value)}>
              <option value="">None</option>
              {(data?.buckets || [])
                .filter((b) => b.id !== activeBucket.id)
                .map((b) => (
                  <option key={b.id} value={b.id}>{b.short}</option>
                ))}
            </select>
          </label>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 2, fontSize: 10.5 }}>
            <strong>Polish Vibe</strong>
            <select className="select" value={editPolish} onChange={(e) => setEditPolish(e.target.value)}>
              <option value="attainable_gnd">Everyday Natural</option>
              <option value="aspirational_baddie">Polished Baddie</option>
            </select>
          </label>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 2, fontSize: 10.5 }}>
            <strong>3–5 Repeatable Spots (Talking/Grid/Stories)</strong>
            <input
              type="text"
              className="input"
              value={editLocations}
              onChange={(e) => setEditLocations(e.target.value)}
              placeholder="Pool, Beach, Mirror, Car"
            />
          </label>
        </div>
      )}

      {/* 90% VISUAL PHOTO MOODBOARD — ZERO PARAGRAPHS */}
      {expanded && activeBucket && (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))',
            gap: 8,
          }}
        >
          {(activeBucket.top_creators || []).slice(0, 6).map((c) => {
            const pics = creatorVisuals(c);
            const vTxt = fmtViews(c.med_views);
            return (
              <div
                key={c.handle}
                style={{
                  border: c.same_look ? '2px solid var(--hs-accent)' : '1px solid var(--hs-border)',
                  borderRadius: 10,
                  overflow: 'hidden',
                  background: 'var(--hs-bg)',
                  display: 'flex',
                  flexDirection: 'column',
                }}
              >
                {/* Big Edge-to-Edge 3-Photo Visual Strip */}
                <div
                  style={{
                    display: 'grid',
                    gridTemplateColumns: `repeat(${Math.max(1, pics.length)}, minmax(0, 1fr))`,
                    gap: 2,
                    background: 'var(--hs-bg-3)',
                  }}
                >
                  {(pics.length > 0 ? pics : ['']).map((_, idx) => {
                    const src = mediaUrls[`v:${mode}:${c.handle}:${idx}`];
                    return (
                      <div
                        key={idx}
                        style={{
                          aspectRatio: pics.length === 1 ? '4 / 3' : '3 / 4',
                          background: 'var(--hs-bg-3)',
                          overflow: 'hidden',
                          position: 'relative',
                        }}
                      >
                        {src ? (
                          <img
                            src={src}
                            alt={`@${c.handle} ${idx + 1}`}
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
                            …
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>

                {/* Ultra-Compact Visual Footer */}
                <div style={{ padding: '6px 8px', display: 'flex', flexDirection: 'column', gap: 5 }}>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 4 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 4, minWidth: 0 }}>
                      <strong style={{ fontSize: 12, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        @{c.handle}
                      </strong>
                      {c.same_look && (
                        <span className="badge badge-accent" style={{ fontSize: 9, padding: '1px 5px' }}>
                          Match
                        </span>
                      )}
                    </div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 4, flexShrink: 0 }}>
                      {vTxt && <span className="badge" style={{ fontSize: 9.5 }}>{vTxt}</span>}
                      {onInspectCreator && (
                        <button
                          type="button"
                          className="btn btn-sm"
                          style={{ padding: '2px 7px', fontSize: 10 }}
                          onClick={() => onInspectCreator(c.handle)}
                        >
                          {mode === 'profile' ? 'Grid →' : 'Fits →'}
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Mode-specific ultra-short visual cues (zero essays!) */}
                  {mode === 'profile' ? (
                    <>
                      {c.bio && (
                        <div
                          className="hs-muted"
                          style={{
                            fontSize: 10.5,
                            lineHeight: 1.25,
                            display: '-webkit-box',
                            WebkitLineClamp: 2,
                            WebkitBoxOrient: 'vertical',
                            overflow: 'hidden',
                          }}
                          title={c.bio}
                        >
                          {c.bio}
                        </div>
                      )}
                      {c.highlights && c.highlights.length > 0 && (
                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 3 }}>
                          {c.highlights.slice(0, 4).map((hl, hi) => (
                            <span key={hi} className="badge" style={{ fontSize: 9.5, padding: '1px 5px' }}>
                              ◯ {hl}
                            </span>
                          ))}
                        </div>
                      )}
                    </>
                  ) : (
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 3 }}>
                      <span className="badge" style={{ fontSize: 9.5, padding: '1px 5px' }}>
                        {c.polish_label}
                      </span>
                      {(c.chips || []).slice(0, 3).map((ch) => (
                        <span key={ch} className="badge" style={{ fontSize: 9.5, padding: '1px 5px' }}>
                          {ch}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

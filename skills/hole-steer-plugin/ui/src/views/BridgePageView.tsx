import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  callAppTool,
  MediaReq,
  useMediaUrls,
  ViewProps,
} from '../lib/bridge';

interface BridgeProtection {
  adult: boolean;
  human_check: boolean;
  crawler_blocking: boolean;
}

interface BridgeLinkCard {
  id?: string;
  title: string;
  url: string;
  image?: string;
  subtitle?: string;
  cta?: string;
  raw?: Record<string, unknown>;
}

interface BridgePageRecord {
  id: string;
  slug: string;
  name: string;
  handle: string;
  bio: string;
  avatar: string;
  banner: string;
  enabled: boolean;
  protection: BridgeProtection;
  mainCard: BridgeLinkCard;
  extraLinks: BridgeLinkCard[];
  raw: Record<string, any>;
}

interface FunnelKpis {
  bio_visits: number | null;
  card_clicks: number | null;
  us_clicks: number | null;
  tg_joins: number | null;
  tg_subs: number | null;
  dms: number | null;
  dm_new: number | null;
  dm_msgs: number | null;
  dm_all_time: number | null;
  ppv_sales: number | null;
  ppv_buyers: number | null;
  ppv_usd: number | null;
  ppv_usd_30d: number | null;
  ppv_buyers_30d: number | null;
  window_label?: string;
}

function fmtNum(n: number | null | undefined): string {
  if (n === null || n === undefined || !Number.isFinite(n)) return '—';
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 10_000) return `${(n / 1_000).toFixed(1)}K`;
  return n.toLocaleString();
}

function fmtRate(num: number | null, den: number | null): string | null {
  if (
    num === null ||
    den === null ||
    !Number.isFinite(num) ||
    !Number.isFinite(den) ||
    den <= 0
  ) {
    return null;
  }
  return `${((num / den) * 100).toFixed(1)}%`;
}

function normalizeLinkCard(raw: any): BridgeLinkCard {
  return {
    id: raw?.id ? String(raw.id) : undefined,
    title: String(raw?.title ?? raw?.label ?? raw?.name ?? 'Join my private channel'),
    url: String(raw?.url ?? raw?.href ?? raw?.destination ?? ''),
    image: String(raw?.image ?? raw?.image_url ?? raw?.thumb ?? raw?.cover ?? ''),
    subtitle: raw?.subtitle ? String(raw.subtitle) : undefined,
    cta: raw?.cta ? String(raw.cta) : undefined,
    raw: raw && typeof raw === 'object' ? raw : undefined,
  };
}

function normalizeBridgePages(rawCfg: any): {
  pages: BridgePageRecord[];
  revision: number | null;
  domain: string;
} {
  const cfg = rawCfg?.config ?? rawCfg ?? {};
  const revision =
    typeof rawCfg?.revision === 'number'
      ? rawCfg.revision
      : typeof cfg?.revision === 'number'
        ? cfg.revision
        : null;
  const domain = String(cfg?.shared_domain ?? cfg?.domain ?? 'scarlettroses.com');

  const rawPages = cfg?.pages ?? rawCfg?.pages ?? [];
  const entries: Array<[string, any]> = Array.isArray(rawPages)
    ? rawPages.map((p: any, i: number) => [String(p?.id ?? p?.page_id ?? p?.slug ?? `page_${i}`), p])
    : rawPages && typeof rawPages === 'object'
      ? Object.entries(rawPages)
      : [];

  const pages: BridgePageRecord[] = entries.map(([key, p]) => {
    const id = String(p?.id ?? p?.page_id ?? key);
    const linksArr = Array.isArray(p?.links)
      ? p.links
      : Array.isArray(p?.cards)
        ? p.cards
        : [];
    const mainRaw = p?.main_card ?? p?.primary_link ?? linksArr[0] ?? {};
    const mainCard = normalizeLinkCard(mainRaw);
    if (!mainCard.image && (p?.card_image || p?.main_image)) {
      mainCard.image = String(p.card_image ?? p.main_image);
    }
    const extraLinks = linksArr.slice(1).map(normalizeLinkCard);
    const prot = p?.protection ?? {};

    return {
      id,
      slug: String(p?.slug ?? id),
      name: String(p?.name ?? p?.display_name ?? p?.title ?? id),
      handle: String(p?.handle ?? p?.username ?? `@${id}`),
      bio: String(p?.bio ?? p?.subtitle ?? p?.description ?? ''),
      avatar: String(p?.avatar ?? p?.avatar_url ?? p?.profile_image ?? ''),
      banner: String(p?.banner ?? p?.banner_url ?? p?.cover ?? p?.header_image ?? ''),
      enabled: p?.enabled !== undefined ? Boolean(p.enabled) : true,
      protection: {
        adult: Boolean(prot?.adult ?? p?.adult_gate ?? false),
        human_check: Boolean(prot?.human_check ?? p?.human_check ?? false),
        crawler_blocking: Boolean(prot?.crawler_blocking ?? p?.crawler_blocking ?? false),
      },
      mainCard,
      extraLinks,
      raw: p && typeof p === 'object' ? p : {},
    };
  });

  return { pages, revision, domain };
}

function normalizeFunnel(raw: any): FunnelKpis {
  const f =
    raw?.funnel_7d ??
    raw?.funnel ??
    raw?.kpis_7d ??
    raw?.summary_7d ??
    raw?.totals ??
    raw?.data ??
    raw ??
    {};
  const pickNum = (...keys: string[]): number | null => {
    for (const k of keys) {
      const v = f?.[k];
      if (typeof v === 'number' && Number.isFinite(v)) return v;
      if (typeof v === 'string' && v.trim() !== '' && Number.isFinite(Number(v))) {
        return Number(v);
      }
    }
    return null;
  };
  return {
    bio_visits: pickNum('bio_visits', 'visits', 'page_views', 'views_7d', 'bridge_visits'),
    card_clicks: pickNum('card_clicks', 'clicks', 'link_clicks', 'cta_clicks', 'clicks_7d'),
    us_clicks: pickNum('us_clicks'),
    tg_joins: pickNum('tg_joins', 'joins', 'telegram_joins', 'joins_7d'),
    tg_subs: pickNum('current_subscribers', 'subscribers'),
    dms: pickNum('dm_fans', 'unique_messagers', 'dms', 'tg_dms', 'dm_starts', 'conversations', 'dms_7d'),
    dm_new: pickNum('dm_new_fans'),
    dm_msgs: pickNum('dm_inbound_messages', 'messages'),
    dm_all_time: pickNum('dm_fans_all_time'),
    ppv_sales: pickNum('ppv_sales', 'sales'),
    ppv_buyers: pickNum('ppv_buyers'),
    ppv_usd: pickNum('ppv_revenue_usd', 'sales_revenue_usd'),
    ppv_usd_30d: pickNum('ppv_revenue_30d_usd'),
    ppv_buyers_30d: pickNum('ppv_buyers_30d'),
    window_label: String(
      f?.window_label ?? f?.window ?? (raw?.days ? `${raw.days}d` : '7d')
    ),
  };
}

export function BridgePageView({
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
  const initialPageId = String(
    initialArgs?.page_id ?? initialData?.page_id ?? 'scarlett-isz-rose'
  );

  const initialCfgRaw = initialData?.bridge_config ?? initialData;
  const initialFunnelRaw =
    initialData?.telegram_funnel ?? initialData?.funnel ?? initialData?.bridge_stats ?? initialData?.stats;

  const [pages, setPages] = useState<BridgePageRecord[]>(() =>
    initialCfgRaw ? normalizeBridgePages(initialCfgRaw).pages : []
  );
  const [revision, setRevision] = useState<number | null>(() =>
    initialCfgRaw ? normalizeBridgePages(initialCfgRaw).revision : null
  );
  const [domain, setDomain] = useState<string>(() =>
    initialCfgRaw ? normalizeBridgePages(initialCfgRaw).domain : 'scarlettroses.com'
  );
  const [selectedPageId, setSelectedPageId] = useState<string>(initialPageId);
  const [funnel, setFunnel] = useState<FunnelKpis>(() =>
    normalizeFunnel(initialFunnelRaw)
  );

  // Live form state
  const [name, setName] = useState<string>('');
  const [handle, setHandle] = useState<string>('');
  const [bio, setBio] = useState<string>('');
  const [cardTitle, setCardTitle] = useState<string>('');
  const [cardUrl, setCardUrl] = useState<string>('');
  const [enabled, setEnabled] = useState<boolean>(true);
  const [protAdult, setProtAdult] = useState<boolean>(false);
  const [protHuman, setProtHuman] = useState<boolean>(false);
  const [protCrawler, setProtCrawler] = useState<boolean>(false);
  const [dirty, setDirty] = useState<boolean>(false);

  const [loading, setLoading] = useState<boolean>(false);
  const [saving, setSaving] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const activePage = useMemo(
    () => pages.find((p) => p.id === selectedPageId) ?? pages[0] ?? null,
    [pages, selectedPageId]
  );

  const syncFormFromPage = useCallback((page: BridgePageRecord | null) => {
    if (!page) return;
    setName(page.name);
    setHandle(page.handle);
    setBio(page.bio);
    setCardTitle(page.mainCard.title);
    setCardUrl(page.mainCard.url);
    setEnabled(page.enabled);
    setProtAdult(page.protection.adult);
    setProtHuman(page.protection.human_check);
    setProtCrawler(page.protection.crawler_blocking);
    setDirty(false);
  }, []);

  useEffect(() => {
    syncFormFromPage(activePage);
  }, [activePage, syncFormFromPage]);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [cfgRes, funnelRes] = await Promise.allSettled([
        callAppTool<any>('app_get_bridge_config', { include_stats: true }),
        callAppTool<any>('app_stagea_action', {
          model: activeModel,
          action: 'telegram_funnel',
        }),
      ]);

      if (cfgRes.status === 'fulfilled' && cfgRes.value) {
        const parsed = normalizeBridgePages(cfgRes.value);
        setPages(parsed.pages);
        if (parsed.revision !== null) setRevision(parsed.revision);
        if (parsed.domain) setDomain(parsed.domain);
        if (parsed.pages.length > 0) {
          setSelectedPageId((curr) =>
            parsed.pages.some((p) => p.id === curr) ? curr : parsed.pages[0].id
          );
        }
        if (cfgRes.value.funnel || cfgRes.value.stats) {
          setFunnel(normalizeFunnel(cfgRes.value.funnel ?? cfgRes.value.stats));
        }
      } else if (cfgRes.status === 'rejected') {
        setError(String(cfgRes.reason?.message ?? cfgRes.reason ?? 'Failed to load bridge config'));
      }

      if (funnelRes.status === 'fulfilled' && funnelRes.value) {
        const parsedFunnel = normalizeFunnel(funnelRes.value);
        if (
          parsedFunnel.bio_visits !== null ||
          parsedFunnel.card_clicks !== null ||
          parsedFunnel.tg_joins !== null ||
          parsedFunnel.dms !== null
        ) {
          setFunnel(parsedFunnel);
        }
      }
    } finally {
      setLoading(false);
    }
  }, [activeModel]);

  useEffect(() => {
    if (initialData) {
      const cfgRaw = initialData?.bridge_config ?? initialData;
      const parsed = normalizeBridgePages(cfgRaw);
      if (parsed.pages.length > 0) {
        setPages(parsed.pages);
        if (parsed.revision !== null) setRevision(parsed.revision);
        if (parsed.domain) setDomain(parsed.domain);
      }
      const fRaw = initialData?.telegram_funnel ?? initialData?.funnel ?? initialData?.bridge_stats;
      if (fRaw) {
        setFunnel(normalizeFunnel(fRaw));
      }
    }
    void loadAll();
  }, [initialData, loadAll]);

  // Fetch avatar, banner, and main card image via kind: "bridge"
  const mediaReqs = useMemo<MediaReq[]>(() => {
    if (!activePage) return [];
    const reqs: MediaReq[] = [];
    if (activePage.avatar) {
      reqs.push({ key: 'avatar', url: activePage.avatar, kind: 'bridge', w: 240 });
    }
    if (activePage.banner) {
      reqs.push({ key: 'banner', url: activePage.banner, kind: 'bridge', w: 720 });
    }
    if (activePage.mainCard.image) {
      reqs.push({ key: 'main_card', url: activePage.mainCard.image, kind: 'bridge', w: 720 });
    }
    return reqs;
  }, [activePage]);

  const mediaUrls = useMediaUrls(mediaReqs);

  const handleSaveLive = async () => {
    if (!activePage) return;
    setSaving(true);
    try {
      const existingLinks = Array.isArray(activePage.raw?.links)
        ? [...activePage.raw.links]
        : [];
      const firstLink =
        existingLinks[0] && typeof existingLinks[0] === 'object'
          ? { ...existingLinks[0], title: cardTitle, url: cardUrl }
          : { title: cardTitle, url: cardUrl, image: activePage.mainCard.image || undefined };
      const nextLinks = [firstLink, ...existingLinks.slice(1)];

      const patch: Record<string, unknown> = {
        name,
        handle,
        bio,
        enabled,
        protection: {
          adult: protAdult,
          human_check: protHuman,
          crawler_blocking: protCrawler,
        },
        links: nextLinks,
      };

      const res = await callAppTool<any>('app_save_bridge_page', {
        page_id: activePage.id,
        patch,
      });

      const nextRev =
        typeof res?.revision === 'number'
          ? res.revision
          : revision !== null
            ? revision + 1
            : null;
      if (nextRev !== null) setRevision(nextRev);

      setPages((prev) =>
        prev.map((p) =>
          p.id === activePage.id
            ? {
                ...p,
                name,
                handle,
                bio,
                enabled,
                protection: {
                  adult: protAdult,
                  human_check: protHuman,
                  crawler_blocking: protCrawler,
                },
                mainCard: { ...p.mainCard, title: cardTitle, url: cardUrl },
                raw: { ...p.raw, ...patch },
              }
            : p
        )
      );
      setDirty(false);
      toast(
        nextRev !== null
          ? `Saved live · rev ${nextRev} ✓`
          : `Saved live (${activePage.id}) ✓`
      );
    } catch (err: any) {
      toast(`Bridge save failed: ${err?.message ?? err}`);
    } finally {
      setSaving(false);
    }
  };

  const handlePinPage = () => {
    if (!activePage) return;
    const pinId = `bridge_page:${activePage.id}`;
    addSelection({
      id: pinId,
      kind: 'bridge_page',
      title: `Bridge Page · ${activePage.id}`,
      subtitle: `${name} (${handle}) · ${enabled ? 'Enabled' : 'Disabled'}${revision !== null ? ` · rev ${revision}` : ''}`,
      thumbUrl: mediaUrls['main_card'] ?? mediaUrls['avatar'],
      workspace: 'bridge_page',
      payload: {
        page_id: activePage.id,
        revision,
        name,
        handle,
        bio,
        main_card_title: cardTitle,
        destination_url: cardUrl,
        enabled,
        protection: {
          adult: protAdult,
          human_check: protHuman,
          crawler_blocking: protCrawler,
        },
      },
    });
    toast(`Pinned bridge page "${activePage.id}" to Co-Steer Tray`);
  };

  const ctr = fmtRate(funnel.card_clicks, funnel.bio_visits);
  const joinRate = fmtRate(funnel.tg_joins, funnel.card_clicks);
  const dmRate = fmtRate(funnel.dms, funnel.tg_joins && funnel.tg_joins > 0 ? funnel.tg_joins : funnel.tg_subs);
  const ppvRate = fmtRate(funnel.ppv_buyers, funnel.dms);
  const pinId = activePage ? `bridge_page:${activePage.id}` : '';

  return (
    <div className="hs-col" style={{ gap: 12 }}>
      {/* Live Conversion Funnel KPI Strip: Bio/Bridge -> TG Group Joins -> TG DMs to Scarlett -> PPV Sold */}
      <div
        className="card"
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))',
          gap: 8,
          padding: '10px 12px',
        }}
      >
        <div className="hs-col" style={{ gap: 2 }}>
          <span className="hs-muted" style={{ fontSize: 11 }}>
            Bio Visits ({funnel.window_label || '7d'})
          </span>
          <span style={{ fontWeight: 700, fontSize: 16 }}>
            {fmtNum(funnel.bio_visits)}
          </span>
        </div>
        <div className="hs-col" style={{ gap: 2 }}>
          <span className="hs-muted" style={{ fontSize: 11 }}>
            → Bridge Clicks
          </span>
          <div className="hs-row" style={{ gap: 6 }}>
            <span style={{ fontWeight: 700, fontSize: 16 }}>
              {fmtNum(funnel.card_clicks)}
            </span>
            {ctr && <span className="badge badge-accent">{ctr}</span>}
          </div>
          {funnel.us_clicks !== null && (
            <span className="hs-muted" style={{ fontSize: 10 }}>
              {fmtNum(funnel.us_clicks)} US
            </span>
          )}
        </div>
        <div className="hs-col" style={{ gap: 2 }}>
          <span className="hs-muted" style={{ fontSize: 11 }}>
            → TG Group Joins
          </span>
          <div className="hs-row" style={{ gap: 6 }}>
            <span style={{ fontWeight: 700, fontSize: 16 }}>
              {funnel.tg_subs !== null ? fmtNum(funnel.tg_subs) : fmtNum(funnel.tg_joins)}
            </span>
            {funnel.tg_subs !== null ? (
              <span className="badge">+{fmtNum(funnel.tg_joins ?? 0)}</span>
            ) : (
              joinRate && <span className="badge badge-success">{joinRate}</span>
            )}
          </div>
          {funnel.tg_subs !== null && (
            <span className="hs-muted" style={{ fontSize: 10 }}>
              live group subs
            </span>
          )}
        </div>
        <div className="hs-col" style={{ gap: 2 }}>
          <span className="hs-muted" style={{ fontSize: 11 }}>
            → TG DMs ({activeModel === 'M1' ? 'Scarlett' : activeModel === 'M2' ? 'Vivian' : activeModel})
          </span>
          <div className="hs-row" style={{ gap: 6 }}>
            <span style={{ fontWeight: 700, fontSize: 16 }}>
              {fmtNum(funnel.dms)}
            </span>
            {funnel.dm_new !== null ? (
              <span className="badge badge-accent">+{fmtNum(funnel.dm_new)} new</span>
            ) : (
              dmRate && <span className="badge badge-warn">{dmRate}</span>
            )}
          </div>
          {(funnel.dm_msgs !== null || funnel.dm_all_time !== null) && (
            <span className="hs-muted" style={{ fontSize: 10 }}>
              {funnel.dm_msgs !== null ? `${fmtNum(funnel.dm_msgs)} msgs` : ''}
              {funnel.dm_msgs !== null && funnel.dm_all_time !== null ? ' · ' : ''}
              {funnel.dm_all_time !== null ? `${fmtNum(funnel.dm_all_time)} total` : ''}
            </span>
          )}
        </div>
        <div className="hs-col" style={{ gap: 2 }}>
          <span className="hs-muted" style={{ fontSize: 11 }}>
            → PPV Sold ($ &amp; Buyers)
          </span>
          <div className="hs-row" style={{ gap: 6 }}>
            <span style={{ fontWeight: 700, fontSize: 16 }}>
              {funnel.ppv_usd !== null ? `$${Math.round(funnel.ppv_usd).toLocaleString()}` : '—'}
            </span>
            {funnel.ppv_buyers !== null && (
              <span className={funnel.ppv_buyers > 0 ? 'badge badge-success' : 'badge badge-warn'}>
                {funnel.ppv_buyers}b{ppvRate ? ` (${ppvRate})` : ''}
              </span>
            )}
          </div>
          {funnel.ppv_usd_30d !== null && (
            <span className="hs-muted" style={{ fontSize: 10 }}>
              30d: ${Math.round(funnel.ppv_usd_30d).toLocaleString()} ({funnel.ppv_buyers_30d ?? 0}b)
            </span>
          )}
        </div>
      </div>

      {/* Page Selector Toolbar */}
      <div className="hs-toolbar" style={{ justifyContent: 'space-between', marginBottom: 0 }}>
        <div className="hs-row" style={{ gap: 8 }}>
          <select
            aria-label="Bridge Page Selector"
            className="select"
            style={{ width: 'auto', minWidth: 210, fontWeight: 600 }}
            value={activePage?.id ?? selectedPageId}
            onChange={(e) => setSelectedPageId(e.target.value)}
          >
            {pages.length === 0 ? (
              <option value={selectedPageId}>{selectedPageId}</option>
            ) : (
              pages.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.id} {p.enabled ? '' : '(disabled)'}
                </option>
              ))
            )}
          </select>
          {revision !== null && (
            <span className="badge badge-accent">rev {revision}</span>
          )}
          <span className="badge">
            {pages.length} {pages.length === 1 ? 'page' : 'pages'}
          </span>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => void loadAll()}
            disabled={loading}
          >
            {loading ? 'Loading…' : '↻ Reload'}
          </button>
        </div>

        <button
          type="button"
          className={`btn btn-sm ${pinId && selectedIds.has(pinId) ? 'btn-success' : ''}`}
          disabled={!activePage}
          onClick={handlePinPage}
        >
          {pinId && selectedIds.has(pinId) ? '✓ Pinned' : '+ Pin Page'}
        </button>
      </div>

      {error && <div className="banner-warn">⚠ {error}</div>}

      {/* Main Split: Mobile Bridge Page Preview + Live Editor Form */}
      <div className="hs-studio-split">
        {/* Left: Pixel-Accurate Mobile Bridge Page Preview */}
        <div
          className="card"
          style={{
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            gap: 10,
          }}
        >
          <div
            className="hs-row"
            style={{ width: '100%', justifyContent: 'space-between' }}
          >
            <span style={{ fontWeight: 700, fontSize: 12 }}>
              Mobile Preview · {domain}/{activePage?.slug ?? selectedPageId}
            </span>
            <span className={`badge ${enabled ? 'badge-success' : 'badge-danger'}`}>
              {enabled ? 'LIVE' : 'DISABLED'}
            </span>
          </div>

          <div
            style={{
              width: '100%',
              maxWidth: 336,
              borderRadius: 26,
              border: '3px solid var(--hs-border-2)',
              background: '#0f1116',
              color: '#f8fafc',
              overflow: 'hidden',
              boxShadow: '0 12px 30px rgba(0,0,0,0.22)',
              opacity: enabled ? 1 : 0.65,
            }}
          >
            {/* Mobile URL bar */}
            <div
              style={{
                padding: '7px 14px',
                background: 'rgba(255,255,255,0.06)',
                borderBottom: '1px solid rgba(255,255,255,0.08)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                fontSize: 10.5,
                color: '#cbd5e1',
              }}
            >
              <span>🔒 {domain}/{activePage?.slug ?? selectedPageId}</span>
              <div style={{ display: 'flex', gap: 4 }}>
                {protAdult && (
                  <span
                    style={{
                      background: '#dc2626',
                      color: '#fff',
                      fontSize: 9.5,
                      fontWeight: 800,
                      padding: '1px 5px',
                      borderRadius: 999,
                    }}
                  >
                    18+
                  </span>
                )}
                {protHuman && (
                  <span
                    style={{
                      background: '#2563eb',
                      color: '#fff',
                      fontSize: 9.5,
                      fontWeight: 700,
                      padding: '1px 5px',
                      borderRadius: 999,
                    }}
                  >
                    Human Check
                  </span>
                )}
              </div>
            </div>

            {/* Banner */}
            <div
              style={{
                position: 'relative',
                height: 112,
                background:
                  'linear-gradient(135deg, #312e81 0%, #831843 55%, #1e1b4b 100%)',
                overflow: 'hidden',
              }}
            >
              {mediaUrls['banner'] && (
                <img
                  src={mediaUrls['banner']}
                  alt="Bridge banner"
                  style={{ width: '100%', height: '100%', objectFit: 'cover' }}
                />
              )}
              {protCrawler && (
                <span
                  style={{
                    position: 'absolute',
                    top: 8,
                    right: 8,
                    background: 'rgba(15, 23, 42, 0.78)',
                    color: '#93c5fd',
                    border: '1px solid rgba(147,197,253,0.35)',
                    fontSize: 9.5,
                    fontWeight: 700,
                    padding: '2px 6px',
                    borderRadius: 999,
                  }}
                >
                  🛡 Anti-Bot
                </span>
              )}
            </div>

            {/* Avatar + Profile Header */}
            <div style={{ padding: '0 16px 16px', marginTop: -34, position: 'relative' }}>
              <div
                style={{
                  width: 68,
                  height: 68,
                  borderRadius: '50%',
                  border: '3px solid #0f1116',
                  overflow: 'hidden',
                  background: '#1e293b',
                  margin: '0 auto',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  fontSize: 22,
                  fontWeight: 700,
                  color: '#f8fafc',
                }}
              >
                {mediaUrls['avatar'] ? (
                  <img
                    src={mediaUrls['avatar']}
                    alt={name}
                    style={{ width: '100%', height: '100%', objectFit: 'cover' }}
                  />
                ) : (
                  (name || 'S').slice(0, 1).toUpperCase()
                )}
              </div>

              <div style={{ textAlign: 'center', marginTop: 8 }}>
                <div style={{ fontWeight: 700, fontSize: 15 }}>
                  {name || (activeModel === 'M1' ? 'Scarlett Rose' : activeModel === 'M2' ? 'Vivian' : activeModel)}
                </div>
                <div style={{ fontSize: 11.5, color: '#94a3b8', marginTop: 1 }}>
                  {handle || (activeModel === 'M1' ? '@scarlett.isz.rose' : '')}
                </div>
                {bio && (
                  <div
                    style={{
                      fontSize: 12,
                      color: '#e2e8f0',
                      marginTop: 6,
                      whiteSpace: 'pre-wrap',
                      lineHeight: 1.4,
                    }}
                  >
                    {bio}
                  </div>
                )}
              </div>

              {/* Active Protection Pills inside page */}
              {(protAdult || protHuman) && (
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'center',
                    gap: 6,
                    marginTop: 10,
                    flexWrap: 'wrap',
                  }}
                >
                  {protAdult && (
                    <span
                      style={{
                        fontSize: 10,
                        fontWeight: 700,
                        padding: '2px 8px',
                        borderRadius: 999,
                        background: 'rgba(220, 38, 38, 0.2)',
                        color: '#fca5a5',
                        border: '1px solid rgba(220, 38, 38, 0.4)',
                      }}
                    >
                      18+ Age Gate Active
                    </span>
                  )}
                  {protHuman && (
                    <span
                      style={{
                        fontSize: 10,
                        fontWeight: 700,
                        padding: '2px 8px',
                        borderRadius: 999,
                        background: 'rgba(37, 99, 235, 0.22)',
                        color: '#93c5fd',
                        border: '1px solid rgba(59, 130, 246, 0.4)',
                      }}
                    >
                      ✓ Human Verification
                    </span>
                  )}
                </div>
              )}

              {/* Main Link Card */}
              <div
                style={{
                  marginTop: 14,
                  borderRadius: 16,
                  overflow: 'hidden',
                  background: '#181c24',
                  border: '1px solid rgba(255,255,255,0.1)',
                }}
              >
                <div
                  style={{
                    width: '100%',
                    aspectRatio: '16 / 10',
                    background: '#1e2430',
                    overflow: 'hidden',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    color: '#64748b',
                    fontSize: 11,
                  }}
                >
                  {mediaUrls['main_card'] ? (
                    <img
                      src={mediaUrls['main_card']}
                      alt={cardTitle}
                      style={{ width: '100%', height: '100%', objectFit: 'cover' }}
                    />
                  ) : (
                    'Main Link Card Image'
                  )}
                </div>

                <div style={{ padding: 12 }}>
                  <div style={{ fontWeight: 700, fontSize: 13.5, color: '#fff' }}>
                    {cardTitle || 'Join my private Telegram'}
                  </div>
                  <div
                    style={{
                      fontSize: 10.5,
                      color: '#94a3b8',
                      marginTop: 3,
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {cardUrl || 'https://t.me/...'}
                  </div>
                  <div
                    style={{
                      marginTop: 10,
                      width: '100%',
                      padding: '9px 12px',
                      borderRadius: 10,
                      background:
                        'linear-gradient(90deg, #ec4899 0%, #f43f5e 100%)',
                      color: '#fff',
                      fontWeight: 700,
                      fontSize: 12.5,
                      textAlign: 'center',
                    }}
                  >
                    {activePage?.mainCard.cta || 'Open Now →'}
                  </div>
                </div>
              </div>

              {/* Extra links preview if any */}
              {activePage && activePage.extraLinks.length > 0 && (
                <div style={{ marginTop: 8, display: 'flex', flexDirection: 'column', gap: 6 }}>
                  {activePage.extraLinks.slice(0, 3).map((lnk, idx) => (
                    <div
                      key={lnk.id ?? idx}
                      style={{
                        padding: '8px 12px',
                        borderRadius: 10,
                        background: 'rgba(255,255,255,0.06)',
                        border: '1px solid rgba(255,255,255,0.08)',
                        fontSize: 11.5,
                        fontWeight: 600,
                        display: 'flex',
                        justifyContent: 'space-between',
                        color: '#e2e8f0',
                      }}
                    >
                      <span
                        style={{
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          whiteSpace: 'nowrap',
                        }}
                      >
                        {lnk.title}
                      </span>
                      <span style={{ opacity: 0.6 }}>↗</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Right: Live Editor Form */}
        <div className="card hs-col" style={{ gap: 10 }}>
          <div className="hs-row" style={{ justifyContent: 'space-between' }}>
            <span style={{ fontWeight: 700, fontSize: 13 }}>
              Live Editor · {activePage?.id ?? selectedPageId}
            </span>
            {dirty && <span className="badge badge-warn">Unsaved changes</span>}
          </div>

          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))',
              gap: 8,
            }}
          >
            <div>
              <label className="hs-label" htmlFor="bp-name">
                Display Name
              </label>
              <input
                id="bp-name"
                type="text"
                className="input"
                value={name}
                onChange={(e) => {
                  setName(e.target.value);
                  setDirty(true);
                }}
              />
            </div>
            <div>
              <label className="hs-label" htmlFor="bp-handle">
                Handle
              </label>
              <input
                id="bp-handle"
                type="text"
                className="input"
                value={handle}
                onChange={(e) => {
                  setHandle(e.target.value);
                  setDirty(true);
                }}
              />
            </div>
          </div>

          <div>
            <label className="hs-label" htmlFor="bp-bio">
              Bio
            </label>
            <textarea
              id="bp-bio"
              className="textarea"
              rows={3}
              value={bio}
              onChange={(e) => {
                setBio(e.target.value);
                setDirty(true);
              }}
            />
          </div>

          <div>
            <label className="hs-label" htmlFor="bp-card-title">
              Main Card Title
            </label>
            <input
              id="bp-card-title"
              type="text"
              className="input"
              value={cardTitle}
              onChange={(e) => {
                setCardTitle(e.target.value);
                setDirty(true);
              }}
            />
          </div>

          <div>
            <label className="hs-label" htmlFor="bp-card-url">
              Destination URL
            </label>
            <input
              id="bp-card-url"
              type="url"
              className="input"
              value={cardUrl}
              onChange={(e) => {
                setCardUrl(e.target.value);
                setDirty(true);
              }}
              placeholder="https://t.me/..."
            />
          </div>

          {/* Protection & Status Toggles */}
          <div
            style={{
              padding: 10,
              borderRadius: 'var(--hs-radius-sm)',
              background: 'var(--hs-bg)',
              border: '1px solid var(--hs-border)',
              display: 'flex',
              flexDirection: 'column',
              gap: 8,
            }}
          >
            <span className="hs-label" style={{ marginBottom: 0 }}>
              Page Status &amp; Protection Gates
            </span>
            <div className="hs-row" style={{ gap: 8, flexWrap: 'wrap' }}>
              <button
                type="button"
                role="switch"
                aria-checked={enabled}
                className={`hs-toggle ${enabled ? 'on' : ''}`}
                onClick={() => {
                  setEnabled((v) => !v);
                  setDirty(true);
                }}
              >
                {enabled ? '● Enabled: ON' : '○ Enabled: OFF'}
              </button>

              <button
                type="button"
                role="switch"
                aria-checked={protAdult}
                className={`hs-toggle ${protAdult ? 'on' : ''}`}
                onClick={() => {
                  setProtAdult((v) => !v);
                  setDirty(true);
                }}
              >
                {protAdult ? '● 18+ Adult Gate: ON' : '○ 18+ Adult Gate: OFF'}
              </button>

              <button
                type="button"
                role="switch"
                aria-checked={protHuman}
                className={`hs-toggle ${protHuman ? 'on' : ''}`}
                onClick={() => {
                  setProtHuman((v) => !v);
                  setDirty(true);
                }}
              >
                {protHuman ? '● Human Check: ON' : '○ Human Check: OFF'}
              </button>

              <button
                type="button"
                role="switch"
                aria-checked={protCrawler}
                className={`hs-toggle ${protCrawler ? 'on' : ''}`}
                onClick={() => {
                  setProtCrawler((v) => !v);
                  setDirty(true);
                }}
              >
                {protCrawler
                  ? '● Crawler Blocking: ON'
                  : '○ Crawler Blocking: OFF'}
              </button>
            </div>
          </div>

          <div
            className="hs-row"
            style={{ justifyContent: 'space-between', marginTop: 4 }}
          >
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              disabled={!dirty || saving}
              onClick={() => syncFormFromPage(activePage)}
            >
              Revert Changes
            </button>
            <button
              type="button"
              className="btn btn-primary"
              disabled={!activePage || saving}
              onClick={() => void handleSaveLive()}
            >
              {saving ? 'Saving Live…' : 'Save Live'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

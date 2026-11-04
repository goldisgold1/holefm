import { useEffect, useMemo, useRef, useState } from 'react'
import { BookOpen, ExternalLink, Maximize2, Minimize2, RefreshCcw, Save, Trash2 } from 'lucide-react'
import type { EntityRecord } from '@shared/contracts'
import { useWorkspaceRecords } from '../hooks'
import { Button, Empty, Field, PageHeader, StatusBadge, TextArea } from '../components/ui'

type SopTool = 'Google Docs' | 'Canva' | 'Other'

const LAUNCH_URLS: Record<Exclude<SopTool, 'Other'>, string> = {
  'Google Docs': 'https://docs.google.com/document/u/0/',
  Canva: 'https://www.canva.com/'
}

function safeUrl(value: string): string {
  const trimmed = value.trim()
  if (!trimmed) return LAUNCH_URLS['Google Docs']
  if (/^https?:\/\//i.test(trimmed)) return trimmed
  return `https://${trimmed}`
}

function inferTool(url: string): SopTool {
  try {
    const host = new URL(url).hostname.toLowerCase()
    if (host.includes('docs.google.com')) return 'Google Docs'
    if (host.includes('canva.com')) return 'Canva'
  } catch {
    // Fall back to manual user choice.
  }
  return 'Other'
}

function toolLaunchUrl(tool: SopTool): string {
  return tool === 'Canva' ? LAUNCH_URLS.Canva : LAUNCH_URLS['Google Docs']
}

function shortUrl(value: unknown): string {
  const text = String(value ?? '')
  try {
    const url = new URL(text)
    return `${url.hostname}${url.pathname === '/' ? '' : url.pathname}`
  } catch {
    return text || 'No URL saved'
  }
}

export function SopLibraryPage() {
  const records = useWorkspaceRecords('db_sop_library')
  const target = useRef<HTMLDivElement>(null)
  const [tool, setTool] = useState<SopTool>('Google Docs')
  const [url, setUrl] = useState(LAUNCH_URLS['Google Docs'])
  const [urlDraft, setUrlDraft] = useState(LAUNCH_URLS['Google Docs'])
  const [titleDraft, setTitleDraft] = useState('')
  const [noteDraft, setNoteDraft] = useState('')
  const [zoom, setZoom] = useState(1)
  const [fullscreen, setFullscreen] = useState(false)
  const [workspaceOpen, setWorkspaceOpen] = useState(false)
  const [selectedId, setSelectedId] = useState<string>()
  const [error, setError] = useState('')
  const embedId = `sop-library-${tool.toLowerCase().replace(/\s+/g, '-')}`

  const savedCards = useMemo(
    () => [...records.records].sort((a, b) => String(b.savedAt ?? '').localeCompare(String(a.savedAt ?? ''))),
    [records.records]
  )
  const selectedCard = savedCards.find((record) => record.id === selectedId)

  useEffect(() => {
    const content = document.querySelector<HTMLElement>('.content')
    if (!workspaceOpen || !target.current || !content || !url) {
      void window.transcendence.embeds.hide(embedId)
      return
    }
    let frame = 0
    const position = (): void => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        if (!target.current) return
        const bounds = target.current.getBoundingClientRect()
        const viewport = content.getBoundingClientRect()
        const left = Math.max(bounds.left, viewport.left)
        const top = Math.max(bounds.top, viewport.top)
        const right = Math.min(bounds.right, viewport.right)
        const bottom = Math.min(bounds.bottom, viewport.bottom)
        const visible = right - left > 180 && bottom - top > 140
        if (!visible) {
          void window.transcendence.embeds.hide(embedId)
          return
        }
        const clipped = {
          x: Math.round(left),
          y: Math.round(top),
          width: Math.round(right - left),
          height: Math.round(bottom - top)
        }
        void window.transcendence.embeds.show(embedId, url, clipped, true)
          .then(() => window.transcendence.embeds.setZoom(embedId, zoom))
          .catch((cause) => setError(cause instanceof Error ? cause.message : String(cause)))
      })
    }
    const observer = new ResizeObserver(position)
    observer.observe(target.current)
    observer.observe(content)
    content.addEventListener('scroll', position, { passive: true })
    window.addEventListener('resize', position)
    position()
    return () => {
      cancelAnimationFrame(frame)
      observer.disconnect()
      content.removeEventListener('scroll', position)
      window.removeEventListener('resize', position)
      void window.transcendence.embeds.hide(embedId)
    }
  }, [embedId, fullscreen, url, workspaceOpen, zoom])

  function openTool(nextTool: SopTool, nextUrl = toolLaunchUrl(nextTool)): void {
    const normalized = safeUrl(nextUrl)
    setTool(nextTool)
    setUrl(normalized)
    setUrlDraft(normalized)
    setSelectedId(undefined)
    setWorkspaceOpen(true)
  }

  function openCard(record: EntityRecord): void {
    const nextUrl = safeUrl(String(record.url ?? toolLaunchUrl(inferTool(String(record.url ?? '')))))
    const nextTool = String(record.tool ?? inferTool(nextUrl)) as SopTool
    setTool(nextTool === 'Other' ? inferTool(nextUrl) : nextTool)
    setUrl(nextUrl)
    setUrlDraft(nextUrl)
    setTitleDraft(String(record.title ?? ''))
    setNoteDraft(String(record.description ?? ''))
    setSelectedId(String(record.id))
    setWorkspaceOpen(true)
  }

  async function saveCurrent(): Promise<void> {
    setError('')
    const currentUrl = safeUrl(await window.transcendence.embeds.getUrl(embedId).catch(() => url) ?? url)
    const currentTool = inferTool(currentUrl)
    const id = selectedCard?.id ? String(selectedCard.id) : `sop_${crypto.randomUUID()}`
    const title = titleDraft.trim() || selectedCard?.title?.toString() || (currentTool === 'Canva' ? 'Canva SOP design' : 'Google Docs SOP')
    await records.save({
      ...(selectedCard ?? {}),
      id,
      title,
      status: String(selectedCard?.status ?? 'Draft'),
      tool: currentTool,
      url: currentUrl,
      description: noteDraft,
      savedAt: new Date().toISOString()
    })
    setTool(currentTool)
    setUrl(currentUrl)
    setUrlDraft(currentUrl)
    setSelectedId(id)
  }

  async function renameCard(record: EntityRecord, title: string): Promise<void> {
    const nextTitle = title.trim()
    if (!nextTitle || nextTitle === record.title) return
    await records.save({ ...record, title: nextTitle })
  }

  async function changeZoom(delta: number): Promise<void> {
    const next = await window.transcendence.embeds.setZoom(embedId, Number((zoom + delta).toFixed(2)))
    setZoom(next)
  }

  return (
    <div className={`sop-library ${fullscreen ? 'sop-library-fullscreen' : ''}`}>
      <PageHeader
        eyebrow="SOP Workbench"
        title="SOP Library"
        description="Write in Google Docs, design in Canva, then save the exact page as a local card."
        actions={
          <div className="sop-actions">
            <Button variant="secondary" onClick={() => openTool('Google Docs')}>Open Docs workspace</Button>
            <Button variant="secondary" onClick={() => openTool('Canva')}>Open Canva workspace</Button>
            {workspaceOpen && <Button onClick={() => void saveCurrent()}><Save size={16} /> Save current page</Button>}
          </div>
        }
      />
      <div className="sop-layout">
        {!fullscreen && (
          <section className="sop-card-rail">
            <div className="sop-panel-heading">
              <div>
                <span className="eyebrow">Saved pages</span>
                <h2>Master shelf</h2>
              </div>
              <StatusBadge>{savedCards.length}</StatusBadge>
            </div>
            {!savedCards.length && <Empty>No SOP pages saved yet.</Empty>}
            <div className="sop-card-list">
              {savedCards.map((record) => (
                <article className={`sop-save-card ${record.id === selectedId ? 'active' : ''}`} key={String(record.id)}>
                  <button className="sop-save-card-main" onClick={() => openCard(record)}>
                    <BookOpen size={17} />
                    <span>
                      <input
                        defaultValue={String(record.title ?? 'Untitled SOP')}
                        onClick={(event) => event.stopPropagation()}
                        onBlur={(event) => void renameCard(record, event.target.value)}
                      />
                      <small>{shortUrl(record.url)}</small>
                    </span>
                  </button>
                  <div className="sop-card-meta">
                    <StatusBadge tone={record.tool === 'Canva' ? 'warning' : 'neutral'}>{String(record.tool ?? 'Link')}</StatusBadge>
                    <button aria-label="Delete saved SOP" onClick={() => void records.archive(String(record.id))}><Trash2 size={14} /></button>
                  </div>
                </article>
              ))}
            </div>
          </section>
        )}
        <section className="sop-workbench">
          <div className="sop-workbench-top">
            <div>
              <span className="eyebrow">{workspaceOpen ? tool : 'Launcher'}</span>
              <h2>{workspaceOpen ? selectedCard ? String(selectedCard.title) : tool === 'Canva' ? 'Canva design session' : 'Google Docs writing session' : 'Open or save SOP documents'}</h2>
            </div>
            <div className="sop-embed-controls">
              {!workspaceOpen && <button onClick={() => openTool(tool)}><ExternalLink size={14} /> Open workspace</button>}
              {workspaceOpen && <>
                <button onClick={() => void window.transcendence.embeds.reload(embedId)}><RefreshCcw size={14} /> Reload</button>
                <button onClick={() => void changeZoom(-0.1)}>-</button>
                <span>{Math.round(zoom * 100)}%</span>
                <button onClick={() => void changeZoom(0.1)}>+</button>
                <button onClick={() => setFullscreen((value) => !value)}>{fullscreen ? <Minimize2 size={15} /> : <Maximize2 size={15} />} {fullscreen ? 'Exit full screen' : 'Full screen'}</button>
                <button onClick={() => { setWorkspaceOpen(false); setFullscreen(false); void window.transcendence.embeds.hide(embedId) }}>Close workspace</button>
              </>}
            </div>
          </div>
          {!fullscreen && (
            <div className="sop-launch-panel">
              <div className="sop-launch-buttons">
                <button className={tool === 'Google Docs' ? 'active' : ''} onClick={() => openTool('Google Docs')}>Google Docs</button>
                <button className={tool === 'Canva' ? 'active' : ''} onClick={() => openTool('Canva')}>Canva</button>
              </div>
              <Field label="Open URL" value={urlDraft} onChange={(event) => setUrlDraft(event.target.value)} onBlur={() => {
                const next = safeUrl(urlDraft)
                setUrl(next)
                setTool(inferTool(next))
              }} />
              <Field label="Card name" placeholder="SOP name..." value={titleDraft} onChange={(event) => setTitleDraft(event.target.value)} />
              <TextArea label="Notes" placeholder="Use case, owner, checklist, links..." value={noteDraft} onChange={(event) => setNoteDraft(event.target.value)} />
              <div className="sop-launch-footer">
                <Button variant="secondary" onClick={() => {
                  const next = safeUrl(urlDraft)
                  setUrl(next)
                  setTool(inferTool(next))
                  setWorkspaceOpen(true)
                }}><ExternalLink size={15} /> Go</Button>
                {workspaceOpen ? <Button onClick={() => void saveCurrent()}><Save size={15} /> Save as card</Button> : <Button onClick={async () => {
                  const currentTool = inferTool(safeUrl(urlDraft))
                  await records.save({
                    id: `sop_${crypto.randomUUID()}`,
                    title: titleDraft.trim() || (currentTool === 'Canva' ? 'Canva SOP design' : 'Google Docs SOP'),
                    status: 'Draft',
                    tool: currentTool,
                    url: safeUrl(urlDraft),
                    description: noteDraft,
                    savedAt: new Date().toISOString()
                  })
                }}><Save size={15} /> Save link</Button>}
              </div>
            </div>
          )}
          {error && <div className="notice notice-error">{error}</div>}
          {workspaceOpen ? (
            <div className="sop-embed-shell">
              <div ref={target} className="sop-embed-target">
                <span>Loading {tool}...</span>
              </div>
            </div>
          ) : (
            <div className="sop-empty-workspace">
              <BookOpen size={34} />
              <h3>No live workspace open</h3>
              <p>Your master page stays clean. Open Canva or Google Docs only when you want to work, then save the exact URL as a card.</p>
              <div><Button onClick={() => openTool('Google Docs')}>Open Docs</Button><Button variant="secondary" onClick={() => openTool('Canva')}>Open Canva</Button></div>
            </div>
          )}
        </section>
      </div>
    </div>
  )
}

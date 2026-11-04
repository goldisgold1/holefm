import { BrowserWindow, WebContentsView, shell, type WebContents } from 'electron'
import type { BrowserViewBounds, BrowserViewState, EntityRecord } from '../shared/contracts.js'
import type { AppDatabase } from './database.js'
import { localDateKey } from '../shared/dates.js'

export class BrowserManager {
  private view?: WebContentsView
  private visible = false
  private attackMode = false
  private activeTab?: EntityRecord
  private insets = { top: 0, left: 0, right: 0, bottom: 0 }
  private exactBounds?: BrowserViewBounds
  private readonly embeds = new Map<string, { view: WebContentsView; bounds: BrowserViewBounds; url: string }>()

  constructor(
    private readonly window: BrowserWindow,
    private readonly database: AppDatabase
  ) {
    window.on('resize', () => this.layout())
    window.on('close', () => this.destroy())
    window.on('closed', () => this.destroy())
  }

  private contents(view = this.view): WebContents | undefined {
    const contents = (view as (WebContentsView & { webContents?: WebContents }) | undefined)?.webContents
    return contents && !contents.isDestroyed() ? contents : undefined
  }

  private discardView(): void {
    const view = this.view
    if (!view) return
    const contents = this.contents(view)
    this.view = undefined
    try {
      this.window.contentView.removeChildView(view)
    } catch {
      // The native view may already have been detached after a renderer failure.
    }
    if (contents) {
      contents.stop()
      contents.close({ waitForBeforeUnload: false })
    }
  }

  private ensureView(): WebContentsView {
    if (this.view && this.contents(this.view)) return this.view
    if (this.view) this.discardView()
    const view = new WebContentsView({
      webPreferences: {
        nodeIntegration: false,
        contextIsolation: true,
        sandbox: true,
        partition: 'persist:transcendence-browser',
        webSecurity: true
      }
    })
    view.setBackgroundColor('#090d12')
    this.window.contentView.addChildView(view)
    this.view = view
    const contents = this.contents(view)
    if (!contents) {
      this.discardView()
      throw new Error('The embedded browser could not be created. Retry or restart TranscendenceOS.')
    }
    this.configureNavigation(view, contents)
    contents.setZoomFactor(Number(this.database.getSetting('browser_zoom') || 1))
    this.layout()
    return view
  }

  private configureNavigation(view: WebContentsView, contents: WebContents): void {
    const guard = (event: Electron.Event, url: string): void => {
      if (this.isAllowed(url)) return
      event.preventDefault()
      this.logBlocked(url)
    }
    contents.on('will-navigate', guard)
    contents.on('will-redirect', guard)
    contents.setWindowOpenHandler(({ url }) => {
      if (!this.isAllowed(url)) {
        this.logBlocked(url)
        return { action: 'deny' }
      }
      const host = new URL(url).hostname
      if (host === new URL(contents.getURL()).hostname) void contents.loadURL(url)
      else void shell.openExternal(url)
      return { action: 'deny' }
    })
    contents.on('did-navigate', () => this.emitState())
    contents.on('did-navigate-in-page', () => this.emitState())
    contents.on('page-title-updated', () => this.emitState())
    contents.once('destroyed', () => {
      if (this.view === view) {
        this.view = undefined
        this.visible = false
        this.emitState()
      }
    })
  }

  private createEmbedView(id: string, persistent: boolean): WebContentsView {
    const view = new WebContentsView({
      webPreferences: {
        nodeIntegration: false,
        contextIsolation: true,
        sandbox: true,
        partition: persistent ? `persist:transcendence-embed-${id}` : `transcendence-embed-${id}`,
        webSecurity: true
      }
    })
    view.setBackgroundColor('#090d12')
    this.window.contentView.addChildView(view)
    const contents = this.contents(view)
    if (!contents) throw new Error('The secure embed could not be created.')
    const guard = (event: Electron.Event, url: string): void => {
      if (this.isAllowed(url)) return
      event.preventDefault()
      this.logBlocked(url)
    }
    contents.on('will-navigate', guard)
    contents.on('will-redirect', guard)
    contents.setWindowOpenHandler(({ url }) => {
      if (this.isAllowed(url)) void contents.loadURL(url)
      else this.logBlocked(url)
      return { action: 'deny' }
    })
    contents.on('did-navigate', () => {
      const entry = this.embeds.get(id)
      if (entry) entry.url = contents.getURL()
    })
    contents.on('did-navigate-in-page', () => {
      const entry = this.embeds.get(id)
      if (entry) entry.url = contents.getURL()
    })
    contents.once('destroyed', () => this.embeds.delete(id))
    return view
  }

  async showEmbed(id: string, url: string, bounds: BrowserViewBounds, persistent = true): Promise<void> {
    if (!/^https?:\/\//i.test(url) && !/^file:\/\//i.test(url)) throw new Error('Secure embeds require an http, https, or file URL.')
    let entry = this.embeds.get(id)
    if (!entry || !this.contents(entry.view)) {
      const view = this.createEmbedView(id, persistent)
      entry = { view, bounds, url }
      this.embeds.set(id, entry)
    }
    const safeBounds = this.clampEmbedBounds(bounds)
    entry.bounds = safeBounds
    entry.view.setBounds(safeBounds)
    entry.view.setVisible(true)
    const contents = this.contents(entry.view)
    if (!contents) throw new Error('The secure embed became unavailable.')
    if (entry.url !== url || contents.getURL() !== url) {
      entry.url = url
      await contents.loadURL(url)
    }
  }

  hideEmbed(id: string): void {
    this.embeds.get(id)?.view.setVisible(false)
  }

  setEmbedBounds(id: string, bounds: BrowserViewBounds): void {
    const entry = this.embeds.get(id)
    if (!entry) return
    const safeBounds = this.clampEmbedBounds(bounds)
    entry.bounds = safeBounds
    entry.view.setBounds(safeBounds)
  }

  private clampEmbedBounds(bounds: BrowserViewBounds): BrowserViewBounds {
    const content = this.window.getContentBounds()
    const scaleX = bounds.viewportWidth && bounds.viewportWidth > 0 ? content.width / bounds.viewportWidth : 1
    const scaleY = bounds.viewportHeight && bounds.viewportHeight > 0 ? content.height / bounds.viewportHeight : 1
    const x = Math.max(0, Math.min(content.width - 1, Math.round(bounds.x * scaleX)))
    const y = Math.max(0, Math.min(content.height - 1, Math.round(bounds.y * scaleY)))
    return {
      x,
      y,
      width: Math.max(1, Math.min(Math.round(bounds.width * scaleX), content.width - x)),
      height: Math.max(1, Math.min(Math.round(bounds.height * scaleY), content.height - y))
    }
  }

  getEmbedBounds(id: string): BrowserViewBounds | null {
    return this.embeds.get(id)?.bounds ?? null
  }

  getEmbedUrl(id: string): string | null {
    const entry = this.embeds.get(id)
    return this.contents(entry?.view)?.getURL() || entry?.url || null
  }

  reloadEmbed(id: string): void {
    this.contents(this.embeds.get(id)?.view)?.reload()
  }

  async navigateEmbed(id: string, url: string): Promise<void> {
    const entry = this.embeds.get(id)
    if (!entry) throw new Error('Embed is not active.')
    if (!this.isAllowed(url)) {
      this.logBlocked(url)
      return
    }
    entry.url = url
    await this.contents(entry.view)?.loadURL(url)
  }

  setEmbedZoom(id: string, factor: number): number {
    const normalized = Math.min(2, Math.max(0.5, factor))
    this.contents(this.embeds.get(id)?.view)?.setZoomFactor(normalized)
    return normalized
  }

  private destroyEmbeds(): void {
    for (const [id, entry] of this.embeds) {
      const contents = this.contents(entry.view)
      try {
        this.window.contentView.removeChildView(entry.view)
      } catch {
        // The window may already be tearing down.
      }
      contents?.close({ waitForBeforeUnload: false })
      this.embeds.delete(id)
    }
  }

  private isAllowed(rawUrl: string): boolean {
    if (!this.attackMode) return true
    let host = ''
    try {
      host = new URL(rawUrl).hostname.toLowerCase()
    } catch {
      return false
    }
    const rules = this.database.list('browserRules')
    const matching = rules.filter(
      (rule) =>
        rule.active === true &&
        rule.mode === 'attack' &&
        (host === rule.pattern || host.endsWith(`.${String(rule.pattern)}`))
    )
    if (matching.some((rule) => rule.behavior === 'block')) return false
    return matching.some((rule) => rule.behavior === 'allow')
  }

  private logBlocked(url: string): void {
    this.database.upsert('driftEvents', {
      id: `drift_browser_${Date.now()}`,
      date: localDateKey(),
      type: 'blocked_site_attempt',
      severity: 'high',
      note: url
    })
    this.emitState()
  }

  private layout(): void {
    if (!this.view || !this.visible || this.window.isDestroyed()) return
    if (this.exactBounds) {
      this.view.setBounds(this.exactBounds)
      return
    }
    const size = this.window.getContentSize()
    const width = size[0] ?? 1100
    const height = size[1] ?? 720
    this.view.setBounds({
      x: 252 + this.insets.left,
      y: 64 + this.insets.top,
      width: Math.max(320, width - 252 - this.insets.left - this.insets.right),
      height: Math.max(240, height - 64 - this.insets.top - this.insets.bottom)
    })
  }

  private state(): BrowserViewState {
    const contents = this.contents()
    const currentUrl = contents?.getURL()
    const currentTitle = contents?.getTitle()
    return {
      visible: this.visible,
      tabId: String(this.activeTab?.id ?? ''),
      url: currentUrl || String(this.activeTab?.url ?? ''),
      title: currentTitle || String(this.activeTab?.title ?? ''),
      canGoBack: contents?.canGoBack() ?? false,
      canGoForward: contents?.canGoForward() ?? false,
      attackMode: this.attackMode,
      zoomFactor: contents?.getZoomFactor() ?? 1
    }
  }

  private emitState(): void {
    if (!this.window.isDestroyed()) {
      this.window.webContents.send('browser:state', this.state())
    }
  }

  async show(tabId: string): Promise<BrowserViewState> {
    const configured = this.database.get('browserTabs', tabId) ?? this.database.list('browserTabs')[0]
    const tab = configured && typeof configured.url === 'string' && configured.url.startsWith('https://')
      ? configured
      : undefined
    if (!tab) throw new Error('No browser tab is configured.')
    this.activeTab = tab
    const view = this.ensureView()
    this.visible = true
    view.setVisible(true)
    this.layout()
    const url = String(tab.url)
    const contents = this.contents(view)
    if (!contents) {
      this.discardView()
      throw new Error('The embedded browser became unavailable. Retry to recreate it.')
    }
    if (contents.getURL() !== url) {
      void contents.loadURL(url).catch(() => this.emitState())
    }
    this.emitState()
    return this.state()
  }

  hide(): void {
    this.visible = false
    this.view?.setVisible(false)
    this.emitState()
  }

  setLayout(insets: { top?: number; left?: number; right?: number; bottom?: number }): BrowserViewState {
    this.exactBounds = undefined
    this.insets = {
      top: Math.max(0, Math.round(insets.top ?? 0)),
      left: Math.max(0, Math.round(insets.left ?? 0)),
      right: Math.max(0, Math.round(insets.right ?? 0)),
      bottom: Math.max(0, Math.round(insets.bottom ?? 0))
    }
    this.layout()
    return this.state()
  }

  setBounds(bounds: BrowserViewBounds): BrowserViewState {
    this.exactBounds = {
      x: Math.max(0, Math.round(bounds.x)),
      y: Math.max(0, Math.round(bounds.y)),
      width: Math.max(1, Math.round(bounds.width)),
      height: Math.max(1, Math.round(bounds.height))
    }
    this.layout()
    return this.state()
  }

  async navigate(url: string): Promise<BrowserViewState> {
    const view = this.ensureView()
    if (!this.isAllowed(url)) {
      this.logBlocked(url)
      return this.state()
    }
    const contents = this.contents(view)
    if (!contents) throw new Error('The embedded browser became unavailable. Retry to recreate it.')
    await contents.loadURL(url)
    return this.state()
  }

  back(): BrowserViewState {
    const contents = this.contents()
    if (contents?.canGoBack()) contents.goBack()
    return this.state()
  }

  forward(): BrowserViewState {
    const contents = this.contents()
    if (contents?.canGoForward()) contents.goForward()
    return this.state()
  }

  reload(): BrowserViewState {
    this.contents()?.reload()
    return this.state()
  }

  setZoom(factor: number): BrowserViewState {
    const normalized = Math.min(2, Math.max(0.5, factor))
    this.contents()?.setZoomFactor(normalized)
    this.database.setSetting('browser_zoom', String(normalized))
    this.emitState()
    return this.state()
  }

  setAttackMode(enabled: boolean): BrowserViewState {
    this.attackMode = enabled
    const current = this.contents()?.getURL()
    if (enabled && current && !this.isAllowed(current)) {
      this.logBlocked(current)
      const fallback = this.database
        .list('browserTabs')
        .find((tab) => tab.allowedInAttackMode === true)
      if (fallback) void this.navigate(String(fallback.url))
    }
    this.emitState()
    return this.state()
  }

  destroy(): void {
    this.destroyEmbeds()
    this.discardView()
  }
}

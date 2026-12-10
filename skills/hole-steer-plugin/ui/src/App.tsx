import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  isWorkspaceKey,
  sendToAgent,
  useBridgeSnapshot,
  type SelectionItem,
  type WorkspaceKey,
} from './lib/bridge';
import { BirdsEyeTestsView } from './views/BirdsEyeTestsView';
import { PersonaVisitsView } from './views/PersonaVisitsView';
import { ProfileGridView } from './views/ProfileGridView';
import { BridgePageView } from './views/BridgePageView';
import { ModelBirthView } from './views/ModelBirthView';
import { StageALabView } from './views/StageALabView';

const WORKSPACES: Array<{ key: WorkspaceKey; label: string }> = [
  { key: 'birdseye', label: "Bird's-Eye & Tests" },
  { key: 'persona_visits', label: 'Persona Visits' },
  { key: 'profile_grid', label: 'IG Grid' },
  { key: 'bridge_page', label: 'Bridge Link' },
  { key: 'model_birth', label: 'Model Birth' },
  { key: 'stage_a', label: 'Stage A & A/B' },
];

export function App() {
  const bridge = useBridgeSnapshot();
  const [activeWorkspace, setActiveWorkspace] = useState<WorkspaceKey>('persona_visits');
  const [activeModel, setActiveModel] = useState<string>('M1');
  const [workspaceData, setWorkspaceData] = useState<
    Partial<Record<WorkspaceKey, { initialData?: any; initialArgs?: any }>>
  >({});
  const [selections, setSelections] = useState<SelectionItem[]>([]);
  const [sendingTray, setSendingTray] = useState(false);
  const [toastMsg, setToastMsg] = useState<string | null>(null);
  const toastTimerRef = useRef<number | null>(null);

  const toast = useCallback((msg: string) => {
    setToastMsg(msg);
    if (toastTimerRef.current !== null) {
      window.clearTimeout(toastTimerRef.current);
    }
    toastTimerRef.current = window.setTimeout(() => {
      setToastMsg(null);
      toastTimerRef.current = null;
    }, 3200);
  }, []);

  useEffect(() => {
    return () => {
      if (toastTimerRef.current !== null) {
        window.clearTimeout(toastTimerRef.current);
      }
    };
  }, []);

  // Automatically switch workspace and sync activeModel when host delivers ontoolresult
  useEffect(() => {
    const env = bridge.lastEnvelope;
    if (!env) return;
    const ws: WorkspaceKey = isWorkspaceKey(env.workspace)
      ? env.workspace
      : activeWorkspace;
    const envModel = env.initial_args?.model ?? env.data?.model_id;
    if (typeof envModel === 'string' && envModel.trim()) {
      setActiveModel(envModel.trim().toUpperCase());
    }
    setActiveWorkspace(ws);
    setWorkspaceData((prev) => ({
      ...prev,
      [ws]: {
        initialData: env.data,
        initialArgs: env.initial_args,
      },
    }));
  }, [bridge.lastEnvelope]);

  const addSelection = useCallback((item: SelectionItem) => {
    setSelections((prev) => {
      const exists = prev.some((x) => x.id === item.id);
      if (exists) {
        return prev.filter((x) => x.id !== item.id);
      }
      return [...prev, item];
    });
  }, []);

  const removeSelection = useCallback((id: string) => {
    setSelections((prev) => prev.filter((x) => x.id !== id));
  }, []);

  const clearSelections = useCallback(() => {
    setSelections([]);
  }, []);

  const selectedIds = useMemo(
    () => new Set(selections.map((s) => s.id)),
    [selections]
  );

  const handleSendTray = useCallback(async () => {
    if (selections.length === 0) return;
    setSendingTray(true);
    try {
      const summaryLines = selections.map(
        (s, idx) =>
          `${idx + 1}. [${s.workspace}/${s.kind}] ${s.title}${s.subtitle ? ` (${s.subtitle})` : ''}`
      );
      const summaryText = `Co-Steer Selection (${selections.length} item${selections.length === 1 ? '' : 's'}):\n${summaryLines.join('\n')}`;
      const res = await sendToAgent(summaryText, {
        workspace: activeWorkspace,
        count: selections.length,
        items: selections.map(({ id, kind, title, subtitle, workspace, payload }) => ({
          id,
          kind,
          title,
          subtitle,
          workspace,
          payload,
        })),
      });
      if (res.ok) {
        toast(
          res.mode === 'message'
            ? `Sent ${selections.length} selection${selections.length === 1 ? '' : 's'} to agent`
            : `Attached ${selections.length} selection${selections.length === 1 ? '' : 's'} to next message`
        );
      } else {
        toast(res.error || 'Cannot send from this surface');
      }
    } finally {
      setSendingTray(false);
    }
  }, [selections, activeWorkspace, toast]);

  const activeProps = workspaceData[activeWorkspace] ?? {};
  const canSendToAgent =
    bridge.capabilities.canMessage || bridge.capabilities.canUpdateContext;

  return (
    <div className="hs-shell">
      <header className="hs-topbar">
        <div className="hs-brand">
          <span className="hs-brand-dot" />
          <span>Hole.fm Steer</span>
        </div>
        <nav className="hs-tabs" aria-label="Steering workspaces">
          {WORKSPACES.map((ws) => (
            <button
              key={ws.key}
              type="button"
              className={`hs-tab${activeWorkspace === ws.key ? ' active' : ''}`}
              onClick={() => setActiveWorkspace(ws.key)}
            >
              {ws.label}
            </button>
          ))}
        </nav>
        <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 6 }}>
          <select
            aria-label="Active Model"
            className="select"
            style={{ width: 'auto', padding: '4px 8px', fontSize: 12, fontWeight: 600 }}
            value={activeModel}
            onChange={(e) => setActiveModel(e.target.value)}
          >
            <option value="M1">M1 · Scarlett</option>
            <option value="M2">M2 · Vivian</option>
          </select>
        </div>
      </header>

      <main className="hs-main">
        {activeWorkspace === 'birdseye' && (
          <BirdsEyeTestsView
            initialData={activeProps.initialData}
            initialArgs={activeProps.initialArgs}
            activeModel={activeModel}
            onModelChange={setActiveModel}
            addSelection={addSelection}
            selectedIds={selectedIds}
            toast={toast}
            onNavigate={setActiveWorkspace}
          />
        )}
        {activeWorkspace === 'persona_visits' && (
          <PersonaVisitsView
            initialData={activeProps.initialData}
            initialArgs={activeProps.initialArgs}
            activeModel={activeModel}
            onModelChange={setActiveModel}
            addSelection={addSelection}
            selectedIds={selectedIds}
            toast={toast}
          />
        )}
        {activeWorkspace === 'profile_grid' && (
          <ProfileGridView
            initialData={activeProps.initialData}
            initialArgs={activeProps.initialArgs}
            activeModel={activeModel}
            onModelChange={setActiveModel}
            addSelection={addSelection}
            selectedIds={selectedIds}
            toast={toast}
          />
        )}
        {activeWorkspace === 'bridge_page' && (
          <BridgePageView
            initialData={activeProps.initialData}
            initialArgs={activeProps.initialArgs}
            activeModel={activeModel}
            onModelChange={setActiveModel}
            addSelection={addSelection}
            selectedIds={selectedIds}
            toast={toast}
          />
        )}
        {activeWorkspace === 'model_birth' && (
          <ModelBirthView
            initialData={activeProps.initialData}
            initialArgs={activeProps.initialArgs}
            activeModel={activeModel}
            onModelChange={setActiveModel}
            addSelection={addSelection}
            selectedIds={selectedIds}
            toast={toast}
          />
        )}
        {activeWorkspace === 'stage_a' && (
          <StageALabView
            initialData={activeProps.initialData}
            initialArgs={activeProps.initialArgs}
            activeModel={activeModel}
            onModelChange={setActiveModel}
            addSelection={addSelection}
            selectedIds={selectedIds}
            toast={toast}
          />
        )}
      </main>

      <footer className="hs-tray" aria-label="Co-Steer Selection Tray">
        <div className="hs-tray-items">
          <span className="badge badge-accent">
            Tray: {selections.length}
          </span>
          {selections.length === 0 ? (
            <span className="hs-muted">
              Select outfits, cues, grid plans, or birth takes to co-steer with your agent
            </span>
          ) : (
            selections.map((item) => (
              <span key={item.id} className="hs-tray-chip" title={item.subtitle || item.title}>
                <span>{item.title}</span>
                <button
                  type="button"
                  aria-label={`Remove ${item.title}`}
                  onClick={() => removeSelection(item.id)}
                >
                  ×
                </button>
              </span>
            ))
          )}
        </div>
        <div className="hs-tray-actions">
          <button
            type="button"
            className="btn btn-sm"
            disabled={selections.length === 0}
            onClick={clearSelections}
          >
            Clear
          </button>
          {canSendToAgent ? (
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={selections.length === 0 || sendingTray}
              onClick={handleSendTray}
            >
              {sendingTray ? 'Sending…' : `Send Selection to Agent (${selections.length})`}
            </button>
          ) : (
            <span className="badge" title="Global view has no chat thread; open in Side Pane to message agent">
              Side Pane to send
            </span>
          )}
        </div>
      </footer>

      {toastMsg && (
        <div className="hs-toast" role="status" aria-live="polite">
          {toastMsg}
        </div>
      )}
    </div>
  );
}

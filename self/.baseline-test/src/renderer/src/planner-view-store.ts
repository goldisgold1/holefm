import { useMemo, useSyncExternalStore } from 'react'
import { localDateKey } from '@shared/dates'
import { createPlannerViewStore, parsePlannerView, PLANNER_VIEW_KEY } from '@shared/planner-view'

const changedEvent = 'war-map-view-changed'
const store = createPlannerViewStore(() => window.localStorage, localDateKey,
  () => window.dispatchEvent(new Event(changedEvent)))

function subscribe(onChanged: () => void): () => void {
  const onStorage = (event: StorageEvent) => {
    if (event.key === PLANNER_VIEW_KEY || event.key === null) onChanged()
  }
  // Storage events reach other windows, not the writer. The local event updates
  // another planner mounted in this renderer too, with no polling or extra IPC.
  window.addEventListener('storage', onStorage)
  window.addEventListener(changedEvent, onChanged)
  return () => {
    window.removeEventListener('storage', onStorage)
    window.removeEventListener(changedEvent, onChanged)
  }
}

export function usePlannerView() {
  const serialized = useSyncExternalStore(subscribe, store.getSnapshot, store.getSnapshot)
  const state = useMemo(() => parsePlannerView(serialized, localDateKey()), [serialized])
  return [state, store.update] as const
}

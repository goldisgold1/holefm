import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { AppEntity, EntityRecord, PageBlock, WorkspacePage } from '@shared/contracts'

export function useBootstrap() {
  return useQuery({
    queryKey: ['bootstrap'],
    queryFn: () => window.transcendence.bootstrap()
  })
}

export function useEntities(entity: AppEntity) {
  const queryClient = useQueryClient()
  const query = useQuery({
    queryKey: ['entities', entity],
    queryFn: () => window.transcendence.entities.list(entity)
  })
  const save = useMutation({
    mutationFn: (record: EntityRecord) => window.transcendence.entities.upsert(entity, record),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['entities', entity] })
      await queryClient.invalidateQueries({ queryKey: ['bootstrap'] })
      await queryClient.invalidateQueries({ queryKey: ['gamification'] })
      await queryClient.invalidateQueries({ queryKey: ['command-center'] })
    }
  })
  const remove = useMutation({
    mutationFn: (id: string) => window.transcendence.entities.remove(entity, id),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['entities', entity] })
      await queryClient.invalidateQueries({ queryKey: ['bootstrap'] })
      await queryClient.invalidateQueries({ queryKey: ['gamification'] })
      await queryClient.invalidateQueries({ queryKey: ['command-center'] })
    }
  })
  return {
    ...query,
    records: query.data ?? [],
    save: save.mutateAsync,
    remove: remove.mutateAsync,
    saving: save.isPending
  }
}

export function usePreset() {
  return useQuery({
    queryKey: ['preset'],
    queryFn: () => window.transcendence.presets.exportCurrent()
  })
}

export function useWorkspace() {
  return useQuery({
    queryKey: ['workspace'],
    queryFn: () => window.transcendence.workspace.get()
  })
}

export function useWorkspaceRecords(databaseId: string | undefined) {
  const queryClient = useQueryClient()
  const query = useQuery({
    queryKey: ['workspace-records', databaseId],
    queryFn: () => window.transcendence.workspace.listRecords(databaseId!),
    enabled: Boolean(databaseId)
  })
  const save = useMutation({
    mutationFn: (record: EntityRecord) => window.transcendence.workspace.saveRecord(databaseId!, record),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['workspace-records', databaseId] })
      if (databaseId === 'db_resistance' || databaseId === 'db_identity_votes') await queryClient.invalidateQueries({ queryKey: ['hud'] })
      await queryClient.invalidateQueries({ queryKey: ['calendar-items'] })
      await queryClient.invalidateQueries({ queryKey: ['command-center'] })
      await queryClient.invalidateQueries({ queryKey: ['floors'] })
      await queryClient.invalidateQueries({ queryKey: ['level'] })
      await queryClient.invalidateQueries({ queryKey: ['preset'] })
      await queryClient.invalidateQueries({ queryKey: ['workspace'] })
      await queryClient.invalidateQueries({ queryKey: ['bootstrap'] })
      await queryClient.invalidateQueries({ queryKey: ['gamification'] })
    }
  })
  const archive = useMutation({
    mutationFn: (id: string) => window.transcendence.workspace.archiveRecord(databaseId!, id),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['workspace-records'] })
      await queryClient.invalidateQueries({ queryKey: ['areas'] })
      await queryClient.invalidateQueries({ queryKey: ['hud'] })
      if (databaseId === 'db_resistance' || databaseId === 'db_identity_votes') await queryClient.invalidateQueries({ queryKey: ['hud'] })
      await queryClient.invalidateQueries({ queryKey: ['calendar-items'] })
      await queryClient.invalidateQueries({ queryKey: ['command-center'] })
      await queryClient.invalidateQueries({ queryKey: ['floors'] })
      await queryClient.invalidateQueries({ queryKey: ['level'] })
      await queryClient.invalidateQueries({ queryKey: ['preset'] })
      await queryClient.invalidateQueries({ queryKey: ['bootstrap'] })
      await queryClient.invalidateQueries({ queryKey: ['gamification'] })
    }
  })
  return {
    ...query,
    records: query.data ?? [],
    save: save.mutateAsync,
    archive: archive.mutateAsync
  }
}

export function useWorkspacePages() {
  const queryClient = useQueryClient()
  const query = useQuery({ queryKey: ['workspace-pages'], queryFn: () => window.transcendence.workspace.listPages() })
  const save = useMutation({
    mutationFn: (page: WorkspacePage) => window.transcendence.workspace.savePage(page),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['workspace-pages'] })
      await queryClient.invalidateQueries({ queryKey: ['workspace'] })
    }
  })
  const archive = useMutation({
    mutationFn: (id: string) => window.transcendence.workspace.archivePage(id),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['workspace-pages'] })
      await queryClient.invalidateQueries({ queryKey: ['workspace'] })
      await queryClient.invalidateQueries({ queryKey: ['trash'] })
    }
  })
  const duplicate = useMutation({
    mutationFn: (id: string) => window.transcendence.workspace.duplicatePage(id),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['workspace-pages'] })
      await queryClient.invalidateQueries({ queryKey: ['workspace'] })
    }
  })
  return { ...query, pages: query.data ?? [], save: save.mutateAsync, archive: archive.mutateAsync, duplicate: duplicate.mutateAsync }
}

export function usePageBlocks(pageId: string | undefined) {
  const queryClient = useQueryClient()
  const query = useQuery({
    queryKey: ['page-blocks', pageId],
    queryFn: () => window.transcendence.workspace.listBlocks(pageId!),
    enabled: Boolean(pageId)
  })
  const save = useMutation({
    mutationFn: (block: PageBlock) => window.transcendence.workspace.saveBlock(block),
    onSuccess: async () => queryClient.invalidateQueries({ queryKey: ['page-blocks', pageId] })
  })
  const archive = useMutation({
    mutationFn: (id: string) => window.transcendence.workspace.archiveBlock(id),
    onSuccess: async () => queryClient.invalidateQueries({ queryKey: ['page-blocks', pageId] })
  })
  return { ...query, blocks: query.data ?? [], save: save.mutateAsync, archive: archive.mutateAsync }
}

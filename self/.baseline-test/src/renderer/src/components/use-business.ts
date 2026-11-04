import { useQuery } from '@tanstack/react-query'
import { serverRequest } from '../platform/server-api'
import type { Business } from './BusinessPanel'

export function useBusiness(enabled = true) {
  return useQuery({
    queryKey: ['business'],
    queryFn: () => serverRequest<Business>('GET', '/business'),
    enabled: enabled && window.transcendence.runtime.kind === 'web',
    staleTime: 60_000,
    refetchInterval: 5 * 60_000
  })
}

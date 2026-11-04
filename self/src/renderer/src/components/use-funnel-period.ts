import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { serverRequest } from '../platform/server-api'
import { customRangeError, funnelBlock, funnelQuery, isFunnelData, type FunnelData, type FunnelPeriodKey } from '../../../shared/funnel'

export const day = (offset = 0) => new Date(Date.now() - offset * 86_400_000).toISOString().slice(0, 10)

/** One period/account state for the Conquer bento and its evidence: cached 7/30/all from the business view, a live read when
 * the cache is missing, and custom ranges on request. */
export function useFunnelPeriod(cached?: Partial<Record<'7' | '30' | 'all', FunnelData>>) {
  const [period, setPeriod] = useState<FunnelPeriodKey>('7')
  const [account, setAccount] = useState('all')
  const [from, setFrom] = useState(day(13))
  const [to, setTo] = useState(day())
  const [custom, setCustom] = useState<Partial<Record<string, FunnelData>>>({})
  const [customLoading, setCustomLoading] = useState(false)
  const [customError, setCustomError] = useState('')
  const cachedPeriod = period !== 'custom' && isFunnelData(cached?.[period]) ? cached?.[period] : undefined
  const standard = useQuery({
    queryKey: ['business-funnel', period],
    queryFn: async () => {
      const result = await serverRequest<unknown>('GET', '/business/funnel?' + funnelQuery(period))
      if (!isFunnelData(result)) throw new Error('Marketing returned an older or incomplete funnel. Refresh after it is updated.')
      return result
    },
    enabled: period !== 'custom' && !cachedPeriod,
    staleTime: 60_000,
    refetchInterval: 60_000,
    retry: false
  })
  const loadCustom = async () => {
    setCustomLoading(true); setCustomError('')
    const rangeKey = from + ':' + to
    try {
      const result = await serverRequest<unknown>('GET', '/business/funnel?' + funnelQuery('custom', from, to))
      if (!isFunnelData(result)) throw new Error('Marketing returned an incomplete funnel.')
      setCustom(prev => ({ ...prev, [rangeKey]: result }))
    } catch (err) { setCustomError(err instanceof Error ? err.message : 'The funnel could not be read. Try again.') }
    finally { setCustomLoading(false) }
  }
  const loading = period === 'custom' ? customLoading : standard.isFetching
  const error = period === 'custom' ? customError : standard.isError ? (standard.error instanceof Error ? standard.error.message : 'The funnel could not be read.') : ''
  const data = period === 'custom' ? custom[from + ':' + to] : cachedPeriod ?? standard.data
  const rangeError = period === 'custom' ? customRangeError(from, to, day()) : null
  const block = data ? funnelBlock(data, account) : undefined
  const focused = data?.accounts.find(a => a.profile_id === account)
  return { period, setPeriod, account, setAccount, from, setFrom, to, setTo, loadCustom, loading, error, data, rangeError, block, focused }
}
export type FunnelPeriodState = ReturnType<typeof useFunnelPeriod>

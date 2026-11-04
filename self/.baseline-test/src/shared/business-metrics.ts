import type { MetricObservation } from './contracts.js'

export type BusinessCellAggregate = 'sum' | 'average' | 'last' | 'min' | 'max' | 'count' | 'percent_true'

export type BusinessMetricCell = {
  raw?: string
  formula?: string
  metricId?: string
  aggregate?: BusinessCellAggregate
  from?: string
  until?: string
}

export type BusinessMetricCells = Record<string, BusinessMetricCell>

export function columnName(index: number): string {
  let value = index + 1
  let name = ''
  while (value > 0) {
    const remainder = (value - 1) % 26
    name = String.fromCharCode(65 + remainder) + name
    value = Math.floor((value - 1) / 26)
  }
  return name
}

export function cellKey(columnIndex: number, rowIndex: number): string {
  return `${columnName(columnIndex)}${rowIndex + 1}`
}

export function parseCellKey(key: string): { column: number; row: number } | null {
  const match = /^([A-Z]+)(\d+)$/i.exec(key.trim())
  if (!match) return null
  const letters = match[1]!.toUpperCase()
  let column = 0
  for (const letter of letters) column = column * 26 + (letter.charCodeAt(0) - 64)
  return { column: column - 1, row: Number(match[2]) - 1 }
}

export function expandRange(range: string): string[] {
  const [from, to] = range.split(':').map((value) => parseCellKey(value ?? ''))
  if (!from || !to) return []
  const minColumn = Math.min(from.column, to.column)
  const maxColumn = Math.max(from.column, to.column)
  const minRow = Math.min(from.row, to.row)
  const maxRow = Math.max(from.row, to.row)
  const keys: string[] = []
  for (let row = minRow; row <= maxRow; row += 1) {
    for (let column = minColumn; column <= maxColumn; column += 1) keys.push(cellKey(column, row))
  }
  return keys
}

function observationValue(observation: MetricObservation): number | null {
  if (typeof observation.numericValue === 'number') return observation.numericValue
  if (typeof observation.booleanValue === 'boolean') return observation.booleanValue ? 1 : 0
  return null
}

export function aggregateMetricValue(cell: BusinessMetricCell, observations: MetricObservation[]): number | null {
  if (!cell.metricId) return null
  const matches = observations
    .filter((observation) => observation.metricId === cell.metricId)
    .filter((observation) => !cell.from || observation.date >= cell.from)
    .filter((observation) => !cell.until || observation.date <= cell.until)
    .sort((a, b) => a.date.localeCompare(b.date))
  const aggregate = cell.aggregate ?? 'sum'
  if (aggregate === 'count') return matches.length
  if (aggregate === 'last') return matches.length ? observationValue(matches[matches.length - 1]!) : null
  const values = matches.map(observationValue).filter((value): value is number => typeof value === 'number' && Number.isFinite(value))
  if (!values.length) return null
  if (aggregate === 'sum') return values.reduce((sum, value) => sum + value, 0)
  if (aggregate === 'average') return values.reduce((sum, value) => sum + value, 0) / values.length
  if (aggregate === 'min') return Math.min(...values)
  if (aggregate === 'max') return Math.max(...values)
  if (aggregate === 'percent_true') return (values.filter((value) => value > 0).length / values.length) * 100
  return null
}

export function evaluateBusinessFormula(formula: string, getValue: (key: string) => number | null): number | null {
  const source = formula.trim().replace(/^=/, '')
  if (!source) return null
  let expression = source.replace(/\b(SUM|AVG|MIN|MAX)\(([A-Z]+\d+:[A-Z]+\d+)\)/gi, (_match, functionName: string, range: string) => {
    const values = expandRange(range).map(getValue).filter((value): value is number => typeof value === 'number' && Number.isFinite(value))
    if (!values.length) return '0'
    if (functionName.toUpperCase() === 'SUM') return String(values.reduce((sum, value) => sum + value, 0))
    if (functionName.toUpperCase() === 'AVG') return String(values.reduce((sum, value) => sum + value, 0) / values.length)
    if (functionName.toUpperCase() === 'MIN') return String(Math.min(...values))
    return String(Math.max(...values))
  })
  expression = expression.replace(/\b[A-Z]+\d+\b/gi, (key) => String(getValue(key.toUpperCase()) ?? 0))
  if (!/^[\d+\-*/().\s]+$/.test(expression)) return null
  try {
    const result = Function(`"use strict"; return (${expression})`)() as unknown
    return typeof result === 'number' && Number.isFinite(result) ? result : null
  } catch {
    return null
  }
}


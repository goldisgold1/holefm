import { readFileSync } from 'node:fs'
import { randomUUID } from 'node:crypto'
import OpenAI from 'openai'
import type { CoachRequest, CoachResponse, MealEstimateRequest, MealEstimateResponse } from '../shared/contracts.js'
import type { AppDatabase } from './database.js'

function offlineCoach(request: CoachRequest): CoachResponse {
  const text = request.input.toLowerCase()
  const patterns: Array<[RegExp, string, string]> = [
    [/research|learn|course|tutorial/, 'learning', 'Open the scheduled deliverable and work on it for five minutes before consuming more information.'],
    [/perfect|ready|polish/, 'perfection', 'Ship the smallest version that satisfies the configured success condition.'],
    [/tired|burnout|exhaust/, 'burnout_claim', 'Check the recovery evidence, follow its prescription, and complete only the safe required floor.'],
    [/scared|fear|judge|fail/, 'fear', 'Name the feared outcome, then perform one reversible five-minute action.'],
    [/later|tomorrow|wait/, 'procrastination', 'Start the first physical action now and run a five-minute timer.'],
    [/youtube|scroll|instagram|tiktok|reddit/, 'instant_gratification', 'Close the stimulus, remove access, and resume the current scheduled block.']
  ]
  const match = patterns.find(([pattern]) => pattern.test(text))
  return {
    diagnosis: match
      ? `The input most closely matches ${match[1].replaceAll('_', ' ')} resistance.`
      : 'The input describes resistance but does not provide enough evidence for a narrower classification.',
    pattern: match?.[1] ?? 'uncertainty',
    recommendedAction:
      match?.[2] ?? 'Reduce the current mission to one visible five-minute action and begin it now.',
    cautions: [
      'Use measured recovery evidence rather than pushing through illness, injury, or severe exhaustion.',
      'The coach cannot unlock gates or alter strategy outside Weekly Floor Review.'
    ],
    source: 'offline'
  }
}

function roundMacro(value: unknown): number {
  return Math.max(0, Math.round(Number(value || 0) * 10) / 10)
}

function offlineMealEstimate(request: MealEstimateRequest): MealEstimateResponse {
  const text = request.text ?? ''
  const segments = text
    .split(/\n+|(?:^|\s)(?:breakfast|lunch|dinner|snack|meal\s*\d+)[:-]/i)
    .map((segment) => segment.trim())
    .filter(Boolean)
  const parsedMeals = segments.map((segment, index) => {
    const calories = Number(segment.match(/(\d+(?:\.\d+)?)\s*(?:cal|kcal|calories)/i)?.[1] ?? 0)
    const proteinGrams = Number(segment.match(/(\d+(?:\.\d+)?)\s*g?\s*(?:protein|prot)/i)?.[1] ?? 0)
    const carbsGrams = Number(segment.match(/(\d+(?:\.\d+)?)\s*g?\s*(?:carbs|carbohydrate)/i)?.[1] ?? 0)
    const fatGrams = Number(segment.match(/(\d+(?:\.\d+)?)\s*g?\s*(?:fat)/i)?.[1] ?? 0)
    if (calories <= 0) return null
    return {
      name: `Meal ${index + 1}`,
      description: segment,
      calories,
      proteinGrams,
      carbsGrams,
      fatGrams,
      confidence: 0.45,
      items: [{ name: 'Parsed meal', quantity: segment.slice(0, 90) || 'from text', calories, proteinGrams }],
      notes: 'Offline parser found explicit macro numbers in this meal segment.'
    }
  }).filter((meal): meal is NonNullable<typeof meal> => meal !== null)
  const meals = parsedMeals.length ? parsedMeals : []
  const calories = meals.reduce((sum, meal) => sum + meal.calories, 0)
  const proteinGrams = meals.reduce((sum, meal) => sum + meal.proteinGrams, 0)
  const carbsGrams = meals.reduce((sum, meal) => sum + meal.carbsGrams, 0)
  const fatGrams = meals.reduce((sum, meal) => sum + meal.fatGrams, 0)
  return {
    calories,
    proteinGrams,
    carbsGrams,
    fatGrams,
    confidence: calories > 0 ? 0.45 : 0.1,
    meals,
    items: meals.flatMap((meal) => meal.items),
    notes: calories > 0
      ? `Offline parser found explicit macro numbers across ${meals.length} meal${meals.length === 1 ? '' : 's'}. Add an OpenAI key for image and natural-language estimation.`
      : 'No OpenAI key found and no explicit calories were parsed.',
    source: 'offline'
  }
}

export async function estimateMeal(
  database: AppDatabase,
  request: MealEstimateRequest,
  apiKey?: string
): Promise<MealEstimateResponse> {
  if (!apiKey) {
    const result = offlineMealEstimate(request)
    if (request.apply && result.calories > 0) database.applyMealEstimate(request.date, result, request.text)
    return result
  }
  const client = new OpenAI({ apiKey })
  const profile = database.getWorkspaceRecord('db_fitness', 'fitness_profile_default')
  const model = String(profile?.aiModel ?? database.getSetting('openai_calorie_model') ?? 'gpt-5-mini')
  const content: Array<Record<string, unknown>> = [
    {
      type: 'input_text',
      text: `Estimate nutrition for every meal/snack in this prompt. Split separate lines, bullets, times, meal names, breakfast/lunch/dinner/snack labels, or clearly separate food groups into meals[]. Also return total day fields. If quantities are ratios, infer reasonable portions and state uncertainty. Return conservative estimates only.\n\nUser text:\n${request.text ?? ''}`
    }
  ]
  if (request.imageDataUrl) content.push({ type: 'input_image', image_url: request.imageDataUrl })
  const response = await client.responses.create({
    model,
    instructions: 'You are a nutrition estimate helper inside a local productivity app. Produce structured estimates only. Do not provide medical advice. If uncertain, lower confidence and explain what to verify.',
    input: [{ role: 'user', content }],
    text: {
      format: {
        type: 'json_schema',
        name: 'meal_estimate',
        strict: true,
        schema: {
          type: 'object',
          additionalProperties: false,
          required: ['calories', 'proteinGrams', 'carbsGrams', 'fatGrams', 'confidence', 'meals', 'items', 'notes'],
          properties: {
            calories: { type: 'number' },
            proteinGrams: { type: 'number' },
            carbsGrams: { type: 'number' },
            fatGrams: { type: 'number' },
            confidence: { type: 'number', minimum: 0, maximum: 1 },
            meals: {
              type: 'array',
              items: {
                type: 'object',
                additionalProperties: false,
                required: ['name', 'description', 'calories', 'proteinGrams', 'carbsGrams', 'fatGrams', 'confidence', 'items', 'notes'],
                properties: {
                  name: { type: 'string' },
                  description: { type: 'string' },
                  calories: { type: 'number' },
                  proteinGrams: { type: 'number' },
                  carbsGrams: { type: 'number' },
                  fatGrams: { type: 'number' },
                  confidence: { type: 'number', minimum: 0, maximum: 1 },
                  items: {
                    type: 'array',
                    items: {
                      type: 'object',
                      additionalProperties: false,
                      required: ['name', 'quantity', 'calories', 'proteinGrams'],
                      properties: {
                        name: { type: 'string' },
                        quantity: { type: 'string' },
                        calories: { type: 'number' },
                        proteinGrams: { type: 'number' }
                      }
                    }
                  },
                  notes: { type: 'string' }
                }
              }
            },
            items: {
              type: 'array',
              items: {
                type: 'object',
                additionalProperties: false,
                required: ['name', 'quantity', 'calories', 'proteinGrams'],
                properties: {
                  name: { type: 'string' },
                  quantity: { type: 'string' },
                  calories: { type: 'number' },
                  proteinGrams: { type: 'number' }
                }
              }
            },
            notes: { type: 'string' }
          }
        }
      }
    }
  } as any)
  const parsed = JSON.parse(response.output_text) as Omit<MealEstimateResponse, 'source'>
  const parsedMeals = Array.isArray(parsed.meals)
    ? parsed.meals.map((meal, index) => ({
      name: String(meal.name || `Meal ${index + 1}`),
      description: String(meal.description ?? ''),
      calories: Math.round(roundMacro(meal.calories)),
      proteinGrams: roundMacro(meal.proteinGrams),
      carbsGrams: roundMacro(meal.carbsGrams),
      fatGrams: roundMacro(meal.fatGrams),
      confidence: Math.max(0, Math.min(1, Number(meal.confidence ?? parsed.confidence ?? 0))),
      items: Array.isArray(meal.items) ? meal.items.map((item) => ({
        name: String(item.name || 'Food item'),
        quantity: String(item.quantity || 'estimated'),
        calories: Math.round(roundMacro(item.calories)),
        proteinGrams: roundMacro(item.proteinGrams)
      })) : [],
      notes: String(meal.notes ?? '')
    }))
    : []
  const totalCalories = parsedMeals.length ? parsedMeals.reduce((sum, meal) => sum + meal.calories, 0) : Number(parsed.calories)
  const totalProtein = parsedMeals.length ? parsedMeals.reduce((sum, meal) => sum + meal.proteinGrams, 0) : Number(parsed.proteinGrams)
  const totalCarbs = parsedMeals.length ? parsedMeals.reduce((sum, meal) => sum + meal.carbsGrams, 0) : Number(parsed.carbsGrams)
  const totalFat = parsedMeals.length ? parsedMeals.reduce((sum, meal) => sum + meal.fatGrams, 0) : Number(parsed.fatGrams)
  const result: MealEstimateResponse = {
    ...parsed,
    calories: Math.max(0, Math.round(totalCalories)),
    proteinGrams: roundMacro(totalProtein),
    carbsGrams: roundMacro(totalCarbs),
    fatGrams: roundMacro(totalFat),
    confidence: Math.max(0, Math.min(1, Number(parsed.confidence))),
    meals: parsedMeals.length ? parsedMeals : undefined,
    items: parsedMeals.length ? parsedMeals.flatMap((meal) => meal.items) : parsed.items,
    source: 'openai'
  }
  if (request.apply) database.applyMealEstimate(request.date, result, request.text)
  return result
}

export async function runCoach(
  database: AppDatabase,
  request: CoachRequest,
  apiKey?: string
): Promise<CoachResponse> {
  if (!apiKey) {
    const response = offlineCoach(request)
    database.upsert('coachRuns', {
      id: randomUUID(),
      mode: request.mode,
      request,
      response,
      source: 'offline'
    })
    return response
  }
  const client = new OpenAI({ apiKey })
  const model = database.getSetting('openai_model') || 'gpt-5.5'
  const response = await client.responses.create({
    model,
    instructions:
      'You are an advisory coach inside TranscendenceOS. Diagnose evidence, recommend one safe next action, and never claim authority to unlock gates, override recovery safety, change strategy outside weekly review, or bypass browser restrictions.',
    input: JSON.stringify(request),
    text: {
      format: {
        type: 'json_schema',
        name: 'coach_response',
        strict: true,
        schema: {
          type: 'object',
          additionalProperties: false,
          required: ['diagnosis', 'pattern', 'recommendedAction', 'cautions'],
          properties: {
            diagnosis: { type: 'string' },
            pattern: { type: 'string' },
            recommendedAction: { type: 'string' },
            cautions: { type: 'array', items: { type: 'string' } }
          }
        }
      }
    }
  } as any)
  const parsed = JSON.parse(response.output_text) as Omit<CoachResponse, 'source'>
  const result: CoachResponse = { ...parsed, source: 'openai' }
  database.upsert('coachRuns', {
    id: randomUUID(),
    mode: request.mode,
    request,
    response: result,
    source: 'openai',
    responseId: response.id
  })
  return result
}

export async function extractPdfText(path: string): Promise<{ title: string; pages: string[] }> {
  const globals = globalThis as any
  if (!globals.DOMMatrix) {
    globals.DOMMatrix = class DOMMatrix {
      a = 1
      b = 0
      c = 0
      d = 1
      e = 0
      f = 0
    }
  }
  if (!globals.ImageData) globals.ImageData = class ImageData {}
  if (!globals.Path2D) globals.Path2D = class Path2D {}
  const pdfjs = await import('pdfjs-dist/legacy/build/pdf.mjs')
  const data = new Uint8Array(readFileSync(path))
  const document = await pdfjs.getDocument({ data, useWorkerFetch: false } as any).promise
  const pages: string[] = []
  for (let index = 1; index <= document.numPages; index += 1) {
    const page = await document.getPage(index)
    const content = await page.getTextContent()
    pages.push(
      content.items
        .map((item) => ('str' in item ? item.str : ''))
        .join(' ')
        .replace(/\s+/g, ' ')
        .trim()
    )
  }
  const metadata = document.getMetadata ? ((await document.getMetadata()).info as Record<string, unknown>) : {}
  return { title: String(metadata.Title ?? ''), pages }
}

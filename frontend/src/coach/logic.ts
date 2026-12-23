// Pure helpers for the Coach layer: safe storage, request body + trimming, response guards, money and
// worked-example text. No React and no network, so all of it is unit-tested in the node environment.
import { fmtDate } from '../lib'
import type {
  AnalysisResult, CoachKind, CoachResponse, LabResult, Note, NoteChapter, NoteNumber, NoteQuiz, WorkedExample,
} from '../types'

// ---------- safe storage (localStorage can throw: private mode, blocked cookies, quota) ----------
export const COACH_KEY = 'entryRadar.coach'
export const OPEN_KEY_PREFIX = 'entryRadar.coach.open.'

type Store = Pick<Storage, 'getItem' | 'setItem'>

function defaultStore(): Store | null {
  try {
    return typeof window !== 'undefined' ? window.localStorage : null
  } catch {
    return null
  }
}

export function safeGet(key: string, store: Store | null = defaultStore()): string | null {
  try {
    return store ? store.getItem(key) : null
  } catch {
    return null
  }
}

export function safeSet(key: string, value: string, store: Store | null = defaultStore()): boolean {
  try {
    if (!store) return false
    store.setItem(key, value)
    return true
  } catch {
    return false
  }
}

/** The Coach is ON unless the learner switched it off. Anything unreadable means ON. */
export function loadEnabled(store?: Store | null): boolean {
  return safeGet(COACH_KEY, store) !== '0'
}
export function saveEnabled(on: boolean, store?: Store | null): void {
  safeSet(COACH_KEY, on ? '1' : '0', store)
}
/** Notes are open by default; only an explicit "closed" is remembered. */
export function loadOpen(id: string, store?: Store | null): boolean {
  return safeGet(OPEN_KEY_PREFIX + id, store) !== '0'
}
export function saveOpen(id: string, open: boolean, store?: Store | null): void {
  safeSet(OPEN_KEY_PREFIX + id, open ? '1' : '0', store)
}

// ---------- request body ----------
/** The backend refuses bodies over 6 MB. Stay a little under. */
export const MAX_BODY_BYTES = 5_800_000
export const KEEP_DAYS = 400

const byteLength = (s: string): number => (typeof TextEncoder !== 'undefined' ? new TextEncoder().encode(s).length : s.length)

/** The ISO date `days` before `iso` (UTC arithmetic, so no timezone surprises). Null when `iso` is not a date. */
export function dateMinusDays(iso: string, days: number): string | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso)
  if (!m) return null
  const t = Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])) - days * 86_400_000
  return new Date(t).toISOString().slice(0, 10)
}

/** Keep only the recent window of the long arrays (the story only uses recent data). Pure: returns a new object. */
export function trimAnalysis(a: AnalysisResult, days = KEEP_DAYS): AnalysisResult {
  const last = a.series?.[a.series.length - 1]?.date
  const cutoff = last ? dateMinusDays(last, days) : null
  if (!cutoff) return a
  return {
    ...a,
    series: (a.series ?? []).filter((r) => r.date >= cutoff),
    timeline: (a.timeline ?? []).filter((r) => r.date >= cutoff),
  }
}

export interface CoachBodyOptions {
  kind: CoachKind
  analysis: AnalysisResult
  lab?: LabResult | null
  tries?: number | null
}

/** JSON body for POST /api/coach. Sends everything; only if it is over the limit are old price rows dropped. */
export function buildCoachBody({ kind, analysis, lab, tries }: CoachBodyOptions, maxBytes = MAX_BODY_BYTES): string {
  const make = (a: AnalysisResult): string => {
    const body: Record<string, unknown> = { kind, analysis: a, level: 'beginner' }
    if (kind === 'lab' && lab) {
      body.lab = lab
      if (tries != null && Number.isFinite(tries) && tries >= 0) body.lab_tries = Math.floor(tries)
    }
    return JSON.stringify(body)
  }
  let json = make(analysis)
  if (byteLength(json) > maxBytes) json = make(trimAnalysis(analysis))
  return json
}

// ---------- response guards ----------
const isObj = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v)
const str = (v: unknown, d = ''): string => (typeof v === 'string' ? v : d)
const numOrNull = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)
const strOrNull = (v: unknown): string | null => (typeof v === 'string' && v.trim() ? v : null)

export function normalizeNote(raw: unknown, id: string): Note | null {
  if (!isObj(raw)) return null
  const headline = str(raw.headline).trim()
  const body = str(raw.body).trim()
  if (!headline && !body) return null
  const numbers: NoteNumber[] = (Array.isArray(raw.numbers) ? raw.numbers : [])
    .filter(isObj)
    .map((n) => ({ label: str(n.label).trim(), value: str(n.value).trim(), meaning: str(n.meaning).trim() }))
    .filter((n) => n.label && (n.meaning || n.value))
  const story: NoteChapter[] = (Array.isArray(raw.story) ? raw.story : [])
    .filter(isObj)
    .map((c) => ({ date: str(c.date).trim(), text: str(c.text).trim() }))
    .filter((c) => c.text)
  const q = isObj(raw.quiz) ? { question: str(raw.quiz.question).trim(), answer: str(raw.quiz.answer).trim() } : null
  const quiz: NoteQuiz | null = q && q.question && q.answer ? q : null
  const terms = (Array.isArray(raw.terms) ? raw.terms : []).filter((t): t is string => typeof t === 'string' && t.trim().length > 0)
  return {
    id, origin: raw.origin === 'ai' ? 'ai' : 'template', headline, body, numbers, story: sortStory(story),
    takeaway: str(raw.takeaway).trim(), quiz, terms,
  }
}

export function normalizeWorkedExample(raw: unknown): WorkedExample | null {
  if (!isObj(raw)) return null
  return {
    currency: str(raw.currency, '$') || '$',
    budget: numOrNull(raw.budget),
    fraction_label: strOrNull(raw.fraction_label),
    per_trade: numOrNull(raw.per_trade),
    rule_id: strOrNull(raw.rule_id),
    entry_price: numOrNull(raw.entry_price),
    shares: numOrNull(raw.shares),
    cost: numOrNull(raw.cost),
    stop_price: numOrNull(raw.stop_price),
    loss_if_stop: numOrNull(raw.loss_if_stop),
    loss_pct_of_budget: numOrNull(raw.loss_pct_of_budget),
    target_price: numOrNull(raw.target_price),
    gain_if_target: numOrNull(raw.gain_if_target),
    gain_pct_of_budget: numOrNull(raw.gain_pct_of_budget),
    reward_to_risk: numOrNull(raw.reward_to_risk),
    note: strOrNull(raw.note),
  }
}

/** Throws on a response that is not even an object with `notes`; a bad single note is just dropped (the static one is used). */
export function normalizeCoachResponse(raw: unknown): CoachResponse {
  if (!isObj(raw) || !isObj(raw.notes)) throw new Error('Unexpected coach response')
  const notes: Record<string, Note> = {}
  for (const [id, n] of Object.entries(raw.notes)) {
    const note = normalizeNote(n, id)
    if (note) notes[id] = note
  }
  const gf = isObj(raw.generated_for) ? raw.generated_for : {}
  return {
    kind: raw.kind === 'lab' ? 'lab' : 'analysis',
    source: raw.source === 'ai' || raw.source === 'mixed' ? raw.source : 'template',
    model: strOrNull(raw.model),
    generated_for: { symbol: strOrNull(gf.symbol), as_of: strOrNull(gf.as_of) },
    notes,
    warnings: (Array.isArray(raw.warnings) ? raw.warnings : []).filter((w): w is string => typeof w === 'string'),
    worked_example: normalizeWorkedExample(raw.worked_example),
  }
}

// ---------- story / numbers / quiz rendering helpers ----------
/** Chapters in date order. Undated chapters keep their place at the end. */
export function sortStory(story: NoteChapter[]): NoteChapter[] {
  return story
    .map((c, i) => ({ c, i }))
    .sort((a, b) => (a.c.date && b.c.date ? (a.c.date < b.c.date ? -1 : a.c.date > b.c.date ? 1 : a.i - b.i) : a.i - b.i))
    .map((x) => x.c)
}

export function chapterDate(date: string): string {
  return date ? fmtDate(date) : ''
}

/** The attribution line, or null for a template / static note (no AI badge there). */
export function attribution(note: Pick<Note, 'origin'>, model: string | null): string | null {
  if (note.origin !== 'ai') return null
  return model ? `Written by AI from the numbers above (${model}). Check it against the chart.` : 'Written by AI from the numbers above. Check it against the chart.'
}

/** Whether the note has anything to put in the open panel besides the headline. */
export function hasDetails(n: Note): boolean {
  return !!(n.body || n.numbers.length || n.story.length || n.takeaway || n.quiz || n.terms.length)
}

// ---------- money ----------
/** `₹` uses Indian grouping (1,00,000); other currencies use international grouping. Whole amounts show no decimals. */
export function fmtMoney(n: number | null | undefined, currency = '$'): string {
  if (n == null || !Number.isFinite(n)) return ''
  const whole = Math.abs(n - Math.round(n)) < 1e-9
  const nf = new Intl.NumberFormat(currency === '\u20b9' ? 'en-IN' : 'en-US', {
    minimumFractionDigits: whole ? 0 : 2, maximumFractionDigits: whole ? 0 : 2,
  })
  return `${n < 0 ? '\u2212' : ''}${currency}${nf.format(Math.abs(n))}`
}

const pct1 = (n: number): string => `${n.toFixed(1)}%`

export interface ExampleStep {
  key: 'budget' | 'slice' | 'shares' | 'stop' | 'target' | 'ratio'
  /** Short name of the step. */
  label: string
  /** The one number that matters in this step, shown large. */
  figure: string
  /** One plain sentence. */
  text: string
}

/** Step-by-step text for the pretend-money card. A step whose numbers are missing is left out. */
export function workedExampleSteps(w: WorkedExample): ExampleStep[] {
  const c = w.currency || '$'
  const m = (n: number | null) => fmtMoney(n, c)
  const steps: ExampleStep[] = []
  if (w.budget != null) steps.push({ key: 'budget', label: 'Pretend money', figure: m(w.budget), text: 'A made-up amount to learn with. No real money is used.' })
  if (w.per_trade != null) {
    steps.push({
      key: 'slice', label: `One third (${w.fraction_label ?? '1/3'})`, figure: m(w.per_trade),
      text: 'Only this much goes into one trade. The rest stays back in case the idea is wrong.',
    })
  }
  if (w.entry_price != null && w.shares != null) {
    if (w.shares <= 0) {
      steps.push({
        key: 'shares', label: 'Shares it buys', figure: '0 shares',
        text: `One share costs ${m(w.entry_price)}, which is more than a third of the pretend money. So this example cannot buy even one share.`,
      })
      return steps
    }
    const cost = w.cost != null ? `, costing ${m(w.cost)}` : ''
    steps.push({
      key: 'shares', label: 'Shares it buys', figure: `${w.shares} ${w.shares === 1 ? 'share' : 'shares'}`,
      text: `At ${m(w.entry_price)} a share, that buys ${w.shares} ${w.shares === 1 ? 'share' : 'shares'}${cost}.`,
    })
  }
  if (w.stop_price != null && w.loss_if_stop != null) {
    const share = w.loss_pct_of_budget != null ? ` That is ${pct1(w.loss_pct_of_budget)} of the pretend money.` : ''
    steps.push({
      key: 'stop', label: 'If the stop is hit', figure: `\u2212${m(Math.abs(w.loss_if_stop))}`,
      text: `The price falls to the stop at ${m(w.stop_price)} and the trade closes.${share}`,
    })
  }
  if (w.target_price != null && w.gain_if_target != null) {
    const share = w.gain_pct_of_budget != null ? ` That is ${pct1(w.gain_pct_of_budget)} of the pretend money.` : ''
    steps.push({
      key: 'target', label: 'If the first target is reached', figure: `+${m(Math.abs(w.gain_if_target))}`,
      text: `The price rises to ${m(w.target_price)} and the trade closes with a profit.${share}`,
    })
  }
  if (w.reward_to_risk != null) {
    steps.push({
      key: 'ratio', label: 'Gain compared with loss', figure: `${w.reward_to_risk.toFixed(1)} to 1`,
      text: w.reward_to_risk >= 1
        ? 'The possible gain is bigger than the possible loss. A good plan needs this, but it does not make the trade win.'
        : 'The possible gain is smaller than the possible loss. Plans like this need to win more often to make up for it.',
    })
  }
  return steps
}

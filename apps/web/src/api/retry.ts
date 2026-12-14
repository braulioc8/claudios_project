/**
 * The published API limits requests (3 per second, bursts of 5, in `infra/template.yaml`) and answers 429 above
 * that. A page like the Panel asks for six routes at once, so the first load could fail. A 429 means the request
 * was refused before it ran, so asking again is safe for every method.
 */
export interface RetryOptions {
  /** Extra attempts after the first one. */
  retries?: number
  /** First wait in milliseconds; it doubles on each attempt. */
  baseDelayMs?: number
  /** Longest wait in milliseconds, also for a `Retry-After` header. */
  maxDelayMs?: number
  sleep?: (ms: number) => Promise<void>
  random?: () => number
}

const realSleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms))

/** Milliseconds to wait before attempt `attempt` (0 = the first retry). */
export function retryDelay(attempt: number, retryAfter: string | null, opts: Required<Pick<RetryOptions, 'baseDelayMs' | 'maxDelayMs' | 'random'>>): number {
  const seconds = retryAfter === null ? NaN : Number(retryAfter)
  if (Number.isFinite(seconds) && seconds >= 0) return Math.min(seconds * 1000, opts.maxDelayMs)
  // Exponential backoff with jitter, so requests that failed together do not come back together.
  const exp = opts.baseDelayMs * 2 ** attempt
  return Math.min(exp + opts.random() * opts.baseDelayMs, opts.maxDelayMs)
}

/** Wraps a fetch so that a 429 answer is retried a few times before it reaches the page. */
export function retryOnThrottle(fetchImpl: typeof fetch, options: RetryOptions = {}): typeof fetch {
  const retries = options.retries ?? 4
  const opts = {
    baseDelayMs: options.baseDelayMs ?? 400,
    maxDelayMs: options.maxDelayMs ?? 4000,
    random: options.random ?? Math.random,
  }
  const sleep = options.sleep ?? realSleep
  return async (input, init) => {
    for (let attempt = 0; ; attempt++) {
      const res = await fetchImpl(input, init)
      if (res.status !== 429 || attempt >= retries) return res
      await sleep(retryDelay(attempt, res.headers.get('Retry-After'), opts))
    }
  }
}

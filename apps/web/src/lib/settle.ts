// Lists that stand for a request that failed. A WeakSet keeps them apart from a real empty answer
// without changing the shape the views already destructure.
const missing = new WeakSet<object>()

/**
 * Like `Promise.all` for requests that answer lists, but one failed request does not sink the rest:
 * it gives an empty list that `isMissing` recognises, so the view can say "no pudimos leer" in that card only.
 * If every request fails, it fails too, so the view shows its usual error with «Reintentar».
 */
export async function settleAll<T extends readonly (readonly unknown[])[]>(
  tasks: { readonly [K in keyof T]: Promise<T[K]> },
): Promise<T> {
  const results = await Promise.allSettled(tasks as readonly Promise<readonly unknown[]>[])
  const firstError = results.find((r): r is PromiseRejectedResult => r.status === 'rejected')
  if (firstError && results.every((r) => r.status === 'rejected')) throw firstError.reason
  return results.map((r) => {
    if (r.status === 'fulfilled') return r.value
    const empty: unknown[] = []
    missing.add(empty)
    return empty
  }) as unknown as T
}

/** True when `list` stands for a request that failed, not for an empty answer. */
export function isMissing(list: readonly unknown[]): boolean {
  return missing.has(list)
}

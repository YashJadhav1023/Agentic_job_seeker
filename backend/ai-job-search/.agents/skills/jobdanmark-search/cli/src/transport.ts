// Kept inside each portable CLI so copying a portal does not require another skill.
export const REQUEST_BUDGET_MS = 45_000

export function requestDeadline(): number {
  return Date.now() + REQUEST_BUDGET_MS
}

export function requestSignal(deadline: number): AbortSignal {
  const remaining = deadline - Date.now()
  if (remaining <= 0) throw new Error("Request time budget exhausted")
  return AbortSignal.timeout(Math.max(1, Math.min(15_000, remaining)))
}

export function retryAfterMs(value: string | null, now = Date.now()): number | null {
  if (!value?.trim()) return null
  const text = value.trim()
  if (/^\d+(?:\.\d+)?$/.test(text)) {
    const ms = Number(text) * 1000
    return Number.isFinite(ms) ? ms : null
  }
  const at = Date.parse(text)
  return Number.isFinite(at) ? Math.max(0, at - now) : null
}

export async function waitBeforeRetry(response: Response, delay: number, deadline: number): Promise<void> {
  const serverDelay = retryAfterMs(response.headers.get("retry-after")) ?? 0
  const wait = Math.max(serverDelay, delay + Math.floor(Math.random() * 500))
  if (wait >= deadline - Date.now()) {
    throw new Error("Request time budget exhausted; retry deferred by HTTP " + response.status +
      (serverDelay ? " Retry-After (" + Math.ceil(serverDelay / 1000) + "s)" : ""))
  }
  await response.body?.cancel().catch(() => {})
  await new Promise<void>((resolve) => setTimeout(resolve, wait))
}

export function sourceMetadata(provider: string) {
  return { provider, schema_version: 1, fetched_at: new Date().toISOString() }
}

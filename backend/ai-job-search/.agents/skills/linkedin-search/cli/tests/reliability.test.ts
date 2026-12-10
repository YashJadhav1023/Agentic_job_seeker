import { afterEach, expect, test } from "bun:test"
import { requestSignal, retryAfterMs, waitBeforeRetry, sourceMetadata } from "../src/transport"
import { runCLI } from "./helpers"

const originalSetTimeout = globalThis.setTimeout
afterEach(() => { globalThis.setTimeout = originalSetTimeout })

test("Retry-After supports seconds and HTTP dates", () => {
  const now = Date.parse("2026-12-10T00:00:00Z")
  expect(retryAfterMs("2", now)).toBe(2000)
  expect(retryAfterMs("Thu, 10 Dec 2026 00:00:03 GMT", now)).toBe(3000)
  expect(retryAfterMs("nonsense", now)).toBeNull()
})
test("an expired total budget cannot start another request", () => {
  expect(() => requestSignal(Date.now() - 1)).toThrow(/budget/)
})
test("a long Retry-After fails without retrying early", async () => {
  await expect(waitBeforeRetry(new Response("", { status: 429, headers: { "Retry-After": "3600" } }), 500, Date.now() + 45000))
    .rejects.toThrow(/Retry-After/)
})
test("the server retry minimum is honored", async () => {
  const waits: number[] = []
  globalThis.setTimeout = ((fn: () => void, delay: number) => {
    waits.push(delay)
    return originalSetTimeout(fn, 0)
  }) as unknown as typeof setTimeout
  await waitBeforeRetry(new Response("", { status: 429, headers: { "Retry-After": "2" } }), 500, Date.now() + 45000)
  expect(waits).toEqual([2000])
})
test("source metadata has a stable provider and a real timestamp", () => {
  const source = sourceMetadata("linkedin-search")
  expect(source.provider).toBe("linkedin-search")
  expect(source.schema_version).toBe(1)
  expect(Number.isFinite(Date.parse(source.fetched_at))).toBe(true)
})
test("valid CLI requests cannot reach a public portal in tests", async () => {
  const result = await runCLI(["search", "-l", "Remote", "-q", "engineer"])
  expect(result.exitCode).toBe(1)
  expect(result.stderr).toContain("OFFLINE_TEST")
})

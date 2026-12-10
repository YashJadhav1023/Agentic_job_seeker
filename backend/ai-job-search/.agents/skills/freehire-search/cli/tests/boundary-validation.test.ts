import { afterEach, expect, test } from "bun:test"
import { parseEnvelope, parseJob } from "../src/validation"
import { runSearch } from "../src/commands/search"
import { runCLI } from "./helpers"

const originalFetch = globalThis.fetch
const originalOut = process.stdout.write
const originalErr = process.stderr.write
afterEach(() => {
  globalThis.fetch = originalFetch
  process.stdout.write = originalOut
  process.stderr.write = originalErr
})
for (const flags of [["--country"], ["--country", ","], ["--city"], ["--query"], ["--facet"], ["--facet", "skills="], ["--facet", "limit=100"], ["--remote", "remtoe"], ["--format", "yaml"]]) {
  test("rejects the invalid filter " + flags.join(" "), async () => {
    const r = await runCLI(["search", ...flags])
    expect(r.exitCode).toBe(1)
    expect(JSON.parse(r.stderr).code).toBe("BAD_ARG")
    expect(r.stderr).not.toContain("OFFLINE_TEST")
  })
}
test("required identities are validated; optional fields normalize explicitly", () => {
  const job = parseJob({ public_slug: "engineer", title: "Engineer", url: "https://example.org/jobs/1" })
  expect(job.posted_at).toBeNull()
  expect(job.skills).toEqual([])
  expect(job.enrichment).toEqual({})
  expect(() => parseJob({ public_slug: "engineer", title: "Engineer", url: "javascript:alert(1)" })).toThrow(/url/)
  expect(() => parseJob({ public_slug: "engineer", title: "Engineer", url: "https://example.org", skills: "Python" })).toThrow(/skills/)
})
test("a 200 error envelope and missing data cannot masquerade as no results", () => {
  expect(() => parseEnvelope({ error: "Unavailable" })).toThrow(/Unavailable/)
  expect(() => parseEnvelope({})).toThrow(/data/)
  expect(() => parseEnvelope({ data: [], meta: { total: "10" } })).toThrow(/meta.total/)
})
for (const body of [{}, { data: null }, { data: {} }, { error: "Unavailable" }, { data: [{ title: "No identity" }] }]) {
  test("search rejects invalid successful payload " + JSON.stringify(body), async () => {
    globalThis.fetch = (async () => new Response(JSON.stringify(body))) as typeof fetch
    let out = "", err = ""
    process.stdout.write = ((chunk: unknown) => { out += String(chunk); return true }) as typeof process.stdout.write
    process.stderr.write = ((chunk: unknown) => { err += String(chunk); return true }) as typeof process.stderr.write
    const code = await runSearch({ jobage: 14, page: 1, limit: 10, format: "json", descriptionFormat: "text",
      regions: [], countries: [], cities: [], seniority: [], category: [], skills: [], facets: {} })
    expect(code).toBe(1)
    expect(out).toBe("")
    expect(JSON.parse(err).code).toBe("SEARCH_FAILED")
  })
}

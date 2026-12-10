import { afterEach, expect, test } from "bun:test"
import { parseJobDetail, workTypeFlag } from "../src/helpers"
import { runDetail } from "../src/commands/detail"
import { runCLI } from "./helpers"

const originalFetch = globalThis.fetch
const originalOut = process.stdout.write
const originalErr = process.stderr.write
afterEach(() => {
  globalThis.fetch = originalFetch
  process.stdout.write = originalOut
  process.stderr.write = originalErr
})
for (const flags of [["--remote", "remtoe"], ["--remote"], ["--query"], ["--format", "yaml"]]) {
  test("rejects the invalid filter " + flags.join(" "), async () => {
    const r = await runCLI(["search", "-l", "Remote", ...flags])
    expect(r.exitCode).toBe(1)
    expect(JSON.parse(r.stderr).code).toBe("BAD_ARG")
    expect(r.stderr).not.toContain("OFFLINE_TEST")
  })
}
test("programmatic search callers cannot silently drop work-mode filters", () => {
  expect(() => workTypeFlag("remtoe")).toThrow(/remote/)
  expect(workTypeFlag("REMOTE")).toBe("2")
})
test("description retains paragraph and list boundaries", () => {
  const job = parseJobDetail('<h1 class="topcard__title">Engineer</h1><div class="description__text"><p>First</p><ul><li>Python</li><li>SQL</li></ul></div>', "123456")
  expect(job.description).toBe("First\nPython\nSQL")
  expect(job.availability).toBe("not_known_closed")
})
test("consent pages are unknown, never confirmed active", () => {
  expect(parseJobDetail("<html><h1>Consent required</h1></html>", "123456").availability).toBe("unknown")
})
test("detail rejects HTTP 200 non-job pages without outputting a job", async () => {
  globalThis.fetch = (async () => new Response("<html>Consent required</html>")) as typeof fetch
  let out = "", err = ""
  process.stdout.write = ((chunk: unknown) => { out += String(chunk); return true }) as typeof process.stdout.write
  process.stderr.write = ((chunk: unknown) => { err += String(chunk); return true }) as typeof process.stderr.write
  expect(await runDetail({ id: "123456", format: "json" })).toBe(1)
  expect(out).toBe("")
  expect(JSON.parse(err).code).toBe("UNRECOGNIZED_PAGE")
})
test("plain output explains the limits of availability evidence", async () => {
  globalThis.fetch = (async () => new Response('<h1 class="topcard__title">Engineer</h1><div class="description__text">Build software</div>')) as typeof fetch
  let out = ""
  process.stdout.write = ((chunk: unknown) => { out += String(chunk); return true }) as typeof process.stdout.write
  expect(await runDetail({ id: "123456", format: "plain" })).toBe(0)
  expect(out).toContain("NOT KNOWN CLOSED")
  expect(out).not.toContain("Status: ACTIVE")
})

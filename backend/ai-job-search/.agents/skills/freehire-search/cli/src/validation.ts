import type { Envelope, FreehireJob } from "./helpers.js"

function record(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value)
}
function invalid(field: string): never {
  throw new Error("Invalid freehire response field: " + field)
}
export function parseEnvelope<T>(value: unknown): Envelope<T> {
  if (!record(value)) invalid("envelope")
  if (value.error) throw new Error(typeof value.error === "string" ? value.error : "freehire API returned an error")
  if (!Object.prototype.hasOwnProperty.call(value, "data")) invalid("data (missing)")
  if (value.meta != null) {
    if (!record(value.meta)) invalid("meta")
    for (const key of ["total", "limit", "offset"]) {
      const n = value.meta[key]
      if (n != null && (typeof n !== "number" || !Number.isSafeInteger(n) || n < 0)) invalid("meta." + key)
    }
  }
  return value as unknown as Envelope<T>
}
export function parseJob(value: unknown): FreehireJob {
  if (!record(value)) invalid("job")
  const required = (name: string) => {
    const v = value[name]
    if (typeof v !== "string" || !v.trim()) invalid(name)
    return v.trim()
  }
  const optional = (name: string) => {
    const v = value[name]
    if (v == null) return ""
    if (typeof v !== "string") invalid(name)
    return v
  }
  const strings = (name: string) => {
    const v = value[name]
    if (v == null) return []
    if (!Array.isArray(v) || v.some(x => typeof x !== "string")) invalid(name)
    return v as string[]
  }
  const date = (name: string) => {
    const v = optional(name)
    if (!v) return null
    if (!/^\d{4}-\d{2}-\d{2}(?:T.*)?$/.test(v) || !Number.isFinite(Date.parse(v))) invalid(name)
    return v
  }
  const url = required("url")
  let parsed: URL
  try { parsed = new URL(url) } catch { return invalid("url") }
  if (!["http:", "https:"].includes(parsed.protocol)) invalid("url")
  const enrichment = value.enrichment ?? {}
  if (!record(enrichment)) invalid("enrichment")
  for (const key of ["seniority", "category", "employment_type", "salary_currency", "salary_period"]) {
    if (enrichment[key] != null && typeof enrichment[key] !== "string") invalid("enrichment." + key)
  }
  for (const key of ["salary_min", "salary_max"]) {
    if (enrichment[key] != null && (typeof enrichment[key] !== "number" || !Number.isFinite(enrichment[key]))) invalid("enrichment." + key)
  }
  return {
    public_slug: required("public_slug"), title: required("title"), url,
    source: optional("source"), external_id: optional("external_id"),
    company: optional("company"), company_slug: optional("company_slug"),
    location: optional("location"), description: optional("description"),
    work_mode: optional("work_mode"), regions: strings("regions"),
    countries: strings("countries"), cities: strings("cities"), skills: strings("skills"),
    posted_at: date("posted_at"), created_at: date("created_at"),
    enrichment: enrichment as FreehireJob["enrichment"],
  }
}

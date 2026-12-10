// Test subprocesses may use local fixture servers, never a public portal.
const realFetch = globalThis.fetch
globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
  const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.href : input.url)
  if (["127.0.0.1", "localhost", "[::1]"].includes(url.hostname)) return realFetch(input, init)
  throw new Error("OFFLINE_TEST: public network disabled")
}) as typeof fetch

// AI-001c: the usage ledger's code column follows spec §6.1 for every status the backend can store.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { usageCode } from "../src/lib/ai-usage-codes.ts";

const usage = readFileSync(new URL("../../backend/app/ai/domain/usage.py", import.meta.url), "utf8");
const constants = Object.fromEntries([...usage.matchAll(/^([A-Z_]+) = "([a-z_]+)"$/gm)].map(([, name, value]) => [name, value]));
const names = (block) => [...block.matchAll(/[A-Z_]+/g)].map(([name]) => name);
const statuses = names(usage.match(/USAGE_STATUSES = \(([\s\S]*?)\)/)[1]).map((n) => constants[n]);
const http = Object.fromEntries([...usage.match(/HTTP_CODES[^{]*\{([\s\S]*?)\}/)[1].matchAll(/([A-Z_]+): (\d{3})/g)]
  .map(([, name, code]) => [constants[name], Number(code)]));

test("the backend stores exactly the ten §6.1 statuses", () => {
  assert.deepEqual(statuses, ["succeeded", "disabled", "forbidden", "rate_limited", "cost_cap_reached", "provider_timeout",
    "provider_error", "output_rejected", "pending", "reservation_expired"]);
});

test("every refusal status shows ai_ + its status, and success shows no code", () => {
  for (const status of statuses) {
    const refused = status in http && http[status] !== 200;
    assert.equal(usageCode(status), refused ? `ai_${status}` : null, status);
  }
  assert.equal(Object.keys(http).filter((s) => http[s] !== 200).length, 7);
  assert.equal(usageCode("succeeded"), null);
});

test("the internal states show no code: pending, and reservation_expired even after a provider failure (B-02)", () => {
  // B-02 (Codex, PR #59): the provider fails after a later reservation expired this one. The request answered
  // ai_provider_timeout, but the row keeps reservation_expired and the ledger does not keep the answer, so no code shows.
  assert.equal(usageCode("pending"), null);
  assert.equal(usageCode("reservation_expired"), null);
  assert.ok(!("reservation_expired" in http) && !("pending" in http));
});

test("an unknown status shows no code", () => {
  assert.equal(usageCode("something_new"), null);
});

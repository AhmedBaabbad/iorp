// AI-001c: the frontend AI permission codes equal the backend's single source.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { AI } from "../src/lib/ai-permissions.ts";

const backend = readFileSync(new URL("../../backend/app/ai/domain/permissions.py", import.meta.url), "utf8");

test("every backend AI permission exists in the frontend, and nothing else", () => {
  const block = backend.match(/RESOURCES: dict\[str, tuple\[str, \.\.\.\]\] = \{([\s\S]*?)\r?\n\}/)[1];
  const codes = [];
  for (const [, resource, actions] of block.matchAll(/"([a-z_]+)": \(([^)]*)\)/g)) {
    for (const [, action] of actions.matchAll(/"([a-z_]+)"/g)) codes.push(`ai:${resource}:${action}`);
  }
  assert.equal(codes.length, 3);
  assert.deepEqual(Object.values(AI).sort(), codes.sort());
});

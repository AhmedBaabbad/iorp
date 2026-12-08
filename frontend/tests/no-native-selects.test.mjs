import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import ts from "typescript";

test("dropdowns use the shared Combobox except for pagination page size", () => {
  const root = new URL("../src/", import.meta.url);
  const approved = new Map([["components/pagination/Pagination.tsx", 1]]);
  const found = new Map();
  const jsxFiles = readdirSync(root, {recursive: true}).filter(file => /\.(?:tsx|jsx|js)$/.test(file));
  for (const file of jsxFiles) {
    const path = file.replaceAll("\\", "/");
    const scriptKind = path.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.JSX;
    const source = ts.createSourceFile(path, readFileSync(new URL(path, root), "utf8"), ts.ScriptTarget.Latest, true, scriptKind);
    function visit(node) {
      if ((ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node)) &&
          ["select", "datalist"].includes(node.tagName.getText(source))) {
        found.set(path, (found.get(path) ?? 0) + 1);
      }
      ts.forEachChild(node, visit);
    }
    visit(source);
  }
  assert.deepEqual(found, approved);
});

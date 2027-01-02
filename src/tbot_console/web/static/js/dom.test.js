import assert from "node:assert/strict";
import { test } from "node:test";
import { byRole } from "./dom.js";

test("byRole asks the root for the element with that data-role", () => {
  const found = {};
  const asked = [];
  const root = {
    querySelector(selector) {
      asked.push(selector);
      return found;
    },
  };
  assert.equal(byRole(/** @type {any} */ (root), "age"), found);
  assert.deepEqual(asked, ['[data-role="age"]']);
});

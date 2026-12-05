import test from "node:test";
import assert from "node:assert/strict";
import { createElement as h } from "react";
import { compareText, textOf } from "../src/utils/tableText.js";

test("SmartTable reads text from cells, nested elements and component props", () => {
  const Badge = () => null;
  const cell = h("td", null, h("strong", null, "Kiran"), " ", h(Badge, { status: "approved" }), 42);
  assert.equal(textOf(cell).replace(/\s+/g, " ").trim(), "Kiran approved 42");
});

test("SmartTable ignores buttons and checkboxes when building searchable text", () => {
  const cell = h("td", null, h("button", null, "Approve"), h("input", { type: "checkbox", checked: true, readOnly: true }), "Pending");
  assert.equal(textOf(cell).trim(), "Pending");
});

test("SmartTable sorts amounts, dates and text the way people expect", () => {
  assert.ok(compareText("₹1,20,000", "₹9,500") > 0);
  assert.ok(compareText("05 Jan 2026", "28 Dec 2025") > 0);
  assert.ok(compareText("2026-01-05", "2025-12-28") > 0);
  assert.ok(compareText("Item 2", "Item 10") < 0);
  assert.ok(compareText("—", "Anything") > 0, "blanks sort last");
});

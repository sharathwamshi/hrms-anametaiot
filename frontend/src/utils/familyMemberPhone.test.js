import assert from "node:assert/strict";
import test from "node:test";

import { isValidFamilyPhone, sanitizeFamilyPhone } from "./familyMemberPhone.js";

test("family phone sanitation keeps digits and leading zeroes", () => {
  assert.equal(sanitizeFamilyPhone("09 876-54321"), "0987654321");
  assert.equal(sanitizeFamilyPhone("98765abc10"), "9876510");
});

test("family phone validation accepts exactly ten ASCII digits", () => {
  assert.equal(isValidFamilyPhone("9876543210"), true);
  assert.equal(isValidFamilyPhone("0987654321"), true);
  for (const phone of [
    "",
    "987654321",
    "98765432101",
    "98765abc10",
    "98765@3210",
    "98765 3210",
    "98765.4321",
    "-987654321",
    9876543210,
  ]) {
    assert.equal(isValidFamilyPhone(phone), false, `should reject ${phone}`);
  }
});

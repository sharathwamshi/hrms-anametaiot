import assert from "node:assert/strict";
import test from "node:test";
import {
  filterPayslipsByMonthAndYear,
  getAvailablePayslipYears,
} from "../src/utils/payslipFilters.js";

const records = [
  { id: 1, month: 12, year: 2024, status: "published" },
  { id: 2, month: 1, year: "2025", status: "paid" },
  { id: 3, month: 12, year: 2024, status: "updated" },
  { id: 4, month: 1, year: 2026, status: "draft" },
];

test("available payslip years are unique, published-only, and newest first", () => {
  assert.deepEqual(getAvailablePayslipYears(records), [2025, 2024]);
  assert.deepEqual(getAvailablePayslipYears([]), []);
});

test("month and year filters apply together to published payslips", () => {
  assert.deepEqual(
    filterPayslipsByMonthAndYear(records, 12, "2024").map((payslip) => payslip.id),
    [1, 3],
  );
  assert.deepEqual(
    filterPayslipsByMonthAndYear(records, "", 2025).map((payslip) => payslip.id),
    [2],
  );
});

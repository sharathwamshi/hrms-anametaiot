import assert from "node:assert/strict";
import test from "node:test";
import {
  getVisiblePayslipDeductions,
  normalizeDeductionVisibility,
} from "../src/utils/payslipDeductions.js";

test("legacy payslips keep all deduction components visible", () => {
  const payslip = {
    deductions: [
      { name: "Employee PF", amount: 100 },
      { name: "Insurance", amount: 50 },
    ],
  };

  assert.deepEqual(
    getVisiblePayslipDeductions(payslip).map((item) => item.name),
    ["Employee PF", "Insurance"],
  );
});

test("template preferences filter only unchecked standard deductions", () => {
  const payslip = {
    employee_info: {
      deduction_visibility: {
        employee_pf: false,
        professional_tax: true,
        absent: false,
      },
    },
    deductions: [
      { name: "Employee PF", amount: 100 },
      { name: "Professional Tax", amount: 200 },
      { name: "Absent", amount: 0 },
      { name: "Other Deductions", amount: 25 },
    ],
  };

  assert.deepEqual(
    getVisiblePayslipDeductions(payslip).map((item) => item.name),
    ["Professional Tax", "Other Deductions"],
  );
  assert.deepEqual(normalizeDeductionVisibility({ employee_pf: false }).employee_pf, false);
  assert.equal(normalizeDeductionVisibility({}).insurance, true);
});

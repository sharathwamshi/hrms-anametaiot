import assert from "node:assert/strict";
import test from "node:test";
import {
  NAV_BY_ROLE, NAV_ITEMS, PAYROLL_MANAGEMENT_ROLES, ROLES,
} from "../src/config/roles.js";

const payslipRoles = [
  ROLES.MANAGER,
  ROLES.CONTRACT_EMPLOYEE,
  ROLES.HR_OPERATIONS,
  ROLES.FINANCE_ACCOUNTS,
  ROLES.OPERATIONS,
  ROLES.HR_RECRUITER,
  ROLES.EMPLOYEE,
];

test("all authorized roles see one Payslips navigation item", () => {
  for (const role of payslipRoles) {
    const navItems = NAV_BY_ROLE[role];
    assert.ok(navItems.includes("payslips"), `${role} should see Payslips`);
    assert.equal(navItems.filter((item) => item === "payslips").length, 1);
    assert.ok(!navItems.includes("payroll"), `${role} should not see a duplicate Payroll item`);
    assert.equal(NAV_ITEMS.payslips.path, "/payroll");
  }
});

test("Finance & Accounts and Operations can access payroll management", () => {
  assert.deepEqual(PAYROLL_MANAGEMENT_ROLES, [ROLES.FINANCE_ACCOUNTS, ROLES.OPERATIONS]);
});

test("Finance & Accounts can open the employee directory to manage employee CTC", () => {
  assert.ok(NAV_BY_ROLE[ROLES.FINANCE_ACCOUNTS].includes("employees"));
  assert.ok(NAV_BY_ROLE[ROLES.OPERATIONS].includes("employees"));
});

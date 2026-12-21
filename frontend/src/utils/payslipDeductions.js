export const DEFAULT_DEDUCTION_VISIBILITY = Object.freeze({
  employee_pf: true,
  insurance: true,
  professional_tax: true,
  tds: true,
  employer_pf: true,
  absent: true,
});

const DEDUCTION_VISIBILITY_KEYS = {
  "employee pf": "employee_pf",
  "employee provident fund": "employee_pf",
  "provident fund": "employee_pf",
  "provident fund (pf)": "employee_pf",
  pf: "employee_pf",
  insurance: "insurance",
  "professional tax": "professional_tax",
  tds: "tds",
  "income tax": "tds",
  "income tax (tds)": "tds",
  "employer pf": "employer_pf",
  "employer provident fund": "employer_pf",
  absent: "absent",
};

export function normalizeDeductionVisibility(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return { ...DEFAULT_DEDUCTION_VISIBILITY };
  }
  return Object.fromEntries(
    Object.entries(DEFAULT_DEDUCTION_VISIBILITY).map(([key, defaultValue]) => [
      key,
      typeof value[key] === "boolean" ? value[key] : defaultValue,
    ]),
  );
}

export function isPayslipDeductionVisible(payslip, deduction) {
  const key = DEDUCTION_VISIBILITY_KEYS[
    String(deduction?.name || "").trim().replace(/\s+/g, " ").toLowerCase()
  ];
  return !key || payslip?.employee_info?.deduction_visibility?.[key] !== false;
}

export function getVisiblePayslipDeductions(payslip) {
  return (Array.isArray(payslip?.deductions) ? payslip.deductions : [])
    .filter((deduction) => isPayslipDeductionVisible(payslip, deduction));
}

export function formatPayslipComponentAmount(value) {
  const amount = Number(value || 0);
  return amount === 0
    ? "-"
    : `₹${amount.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

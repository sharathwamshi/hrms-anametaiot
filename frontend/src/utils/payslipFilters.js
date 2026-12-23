const PUBLISHED_STATUSES = new Set(["published", "updated", "paid"]);

function publishedPayslips(payslips) {
  return (Array.isArray(payslips) ? payslips : [])
    .filter((payslip) => PUBLISHED_STATUSES.has(payslip.status));
}

export function getAvailablePayslipYears(payslips) {
  return [...new Set(
    publishedPayslips(payslips)
      .map((payslip) => Number(payslip.year))
      .filter(Number.isInteger),
  )].sort((first, second) => second - first);
}

export function filterPayslipsByMonthAndYear(payslips, month, year) {
  return publishedPayslips(payslips).filter((payslip) => (
    (!month || Number(payslip.month) === Number(month))
    && (!year || Number(payslip.year) === Number(year))
  ));
}

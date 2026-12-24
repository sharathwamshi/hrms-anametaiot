import { Link } from "react-router-dom";
import Loader from "./Loader";
import { isCasualLeave, isSickLeave } from "../utils/leaveCategory";

const quantity = (request) => (
  request.duration && request.duration !== "full_day"
    ? 0.5
    : Number(request.days || 0)
);

export default function LeaveBalanceSummary({
  balances,
  requests = [],
  loading = false,
  error = "",
  showLink = true,
  className = "",
}) {
  const sick = balances.find((balance) => isSickLeave(balance));
  const casualTaken = requests
    .filter((request) => isCasualLeave(request) && request.status === "approved")
    .reduce((total, request) => total + quantity(request), 0);
  const salaryDeductibleDays = casualTaken;

  return (
    <section className={`card section-gap${className ? ` ${className}` : ""}`} aria-labelledby="leave-balance-heading">
      <div className="card-title-row">
        <h3 id="leave-balance-heading">Leave Balances</h3>
        {showLink && <Link className="btn btn-sm btn-outline" to="/leave">View Leave</Link>}
      </div>
      {loading ? (
        <Loader label="Loading leave balances..." />
      ) : error ? (
        <div className="login-error" role="alert">{error}</div>
      ) : balances.length === 0 ? (
        <div className="muted" style={{ fontSize: 13 }}>No leave balances are set up for this year.</div>
      ) : (
        <div className="leave-balance-grid">
          <div className="leave-balance-card">
            <h4>{sick?.leave_type || "Sick Leave"}</h4>
            {sick ? (
              <div className="leave-balance-metrics">
                <div>
                  <span>Allocated</span>
                  <strong>{sick.allocated} days</strong>
                </div>
                <div>
                  <span>Used</span>
                  <strong>{sick.used} days</strong>
                </div>
                <div>
                  <span>Remaining leave</span>
                  <strong>{sick.remaining_leave} days</strong>
                </div>
              </div>
            ) : <p className="muted">No Sick Leave allocation is configured.</p>}
            {sick?.eligibility_status === "not_eligible" && (
              <p className="muted">Eligible from {sick.eligibility_date || "after completing three months of employment"}.</p>
            )}
            <p className="muted">Approved Sick Leave is paid leave — no salary deduction.</p>
          </div>
          <div className="leave-balance-card">
            <h4>Casual Leave</h4>
            <div className="leave-balance-metrics">
              <div><span>Approved days taken</span><strong>{casualTaken} days</strong></div>
              <div><span>Salary-deductible</span><strong>{salaryDeductibleDays} days</strong></div>
              <div><span>Usage limit</span><strong>No fixed limit</strong></div>
            </div>
            <p className="muted">Approved Casual Leave is treated as absence and deducted from salary.</p>
          </div>
        </div>
      )}
    </section>
  );
}

import { Link } from "react-router-dom";
import DashboardAnnouncementSection from "./DashboardAnnouncementSection";
import Badge from "./Badge";
import Loader from "./Loader";
import StatCard from "./StatCard";
import { formatDate } from "../utils/datetime";

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const money = (value) => (value == null ? "—" : `₹${Number(value).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`);

/** Dashboard for contract users: no attendance or leave — pay, insurance, announcements
 *  and the status of an end-of-engagement request. */
export default function ContractDashboard({ summary, loading, error, userId }) {
  if (loading) return <Loader />;
  if (!summary) return <div className="login-error" role="alert">{error || "Could not load the dashboard."}</div>;
  const latest = summary.latest_payslip;
  const exit = summary.exit_request;

  return (
    <div className="contract-dashboard">
      <DashboardAnnouncementSection
        announcements={summary.recent_announcements}
        loading={false}
        error=""
        userId={userId}
      />
      <div className="stat-grid">
        <StatCard
          label="Latest payslip"
          value={latest ? `${MONTHS[latest.month - 1]} ${latest.year}` : "None yet"}
          icon={"₹"} color="indigo"
        />
        <StatCard label="Latest net pay" value={latest ? money(latest.net_pay) : "—"} icon={"✓"} color="green" />
        <StatCard label="Published payslips" value={summary.published_payslips ?? 0} icon={"▤"} color="blue" />
        <StatCard label="Active insurance policies" value={summary.active_insurance_policies ?? 0} icon={"♥"} color="purple" />
      </div>

      <div className="card">
        <div className="card-title-row"><h3>Your engagement</h3></div>
        <p className="muted" style={{ fontSize: 13, marginTop: 0 }}>
          You're set up as a contract user. Your payslips are prepared from the days your manager or Finance
          records each month — there's no clock-in or leave to manage here.
        </p>
        {exit && (
          <div className="callout note" style={{ marginBottom: 12 }}>
            End-of-engagement request · last working day <strong>{formatDate(exit.last_working_date)}</strong>{" "}
            <Badge status={exit.status} />
          </div>
        )}
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <Link className="btn btn-sm btn-primary" to="/payroll">View payslips</Link>
          <Link className="btn btn-sm btn-outline" to="/insurance">Insurance</Link>
          <Link className="btn btn-sm btn-outline" to="/profile">My profile</Link>
          <Link className="btn btn-sm btn-outline" to="/resignation">End of engagement</Link>
        </div>
      </div>
    </div>
  );
}

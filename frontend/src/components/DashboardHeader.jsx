import { Link } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { parseDateKey } from "../utils/attendanceDashboard";
import { localDateStr } from "../utils/attendanceTime";

function departmentName(value) {
  if (typeof value === "string") return value;
  return value?.name || value?.department_name || "";
}

function shiftDescription(identity) {
  const shift = identity?.work_shift || identity?.shift_timings || identity?.shift;
  if (typeof shift === "string" && shift.trim()) return shift;
  if (shift && typeof shift === "object") {
    const start = shift.start_time || shift.start;
    const end = shift.end_time || shift.end;
    if (start && end) return `${start} – ${end}`;
  }
  const start = identity?.custom_shift_start || identity?.shift_start;
  const end = identity?.custom_shift_end || identity?.shift_end;
  return start && end ? `${start} – ${end}` : "Shift timings unavailable";
}

export default function DashboardHeader({
  user,
  identity = user,
  department,
  shiftLabel,
}) {
  const { roleLabel, logout, viewAs, endViewAs, security } = useAuth();
  const isSuperAdmin = user?.role === "super_admin" && !viewAs;
  const fullName = identity?.full_name || user?.full_name || "Employee";
  const today = parseDateKey(localDateStr()).toLocaleDateString("en-IN", {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
  const currentDepartment = departmentName(department || identity?.department || user?.department) || "Department not set";
  const currentShift = shiftLabel || shiftDescription(identity || user);

  return (
    <>
      {viewAs && (
        <div className="view-as-banner" role="status">
          <span>👁 You are viewing the app as <strong>{user?.full_name}</strong> ({roleLabel}). Read-only — nothing can be changed.</span>
          <button type="button" className="btn btn-sm" onClick={endViewAs}>Exit view-as</button>
        </div>
      )}
      {isSuperAdmin && security?.must_enroll_2fa && (
        <div className="view-as-banner warn" role="alert">
          <span>Two-factor sign-in is required for Super Admins in this organisation.</span>
          <Link className="btn btn-sm" to="/admin?tab=security">Set it up now</Link>
        </div>
      )}
      <header className={`dashboard-page-header${isSuperAdmin ? " topbar-super-admin" : ""}`}>
        <div className="dashboard-employee-identity">
          <h2>Hello, {fullName}</h2>
          <p>
            {identity?.designation || user?.designation || "Designation unavailable"}
            {" · "}
            {identity?.employee_code || user?.employee_code || "Employee ID unavailable"}
          </p>
        </div>
        <div className="dashboard-date-card">
          <span>Today</span>
          <strong>{today}</strong>
          <small>{currentDepartment} · {currentShift}</small>
        </div>
        <div className="dashboard-employee-header-actions">
          <span className={`role-pill${isSuperAdmin ? " role-pill-super" : ""}`}>{roleLabel}</span>
          <button type="button" className="logout-btn" onClick={viewAs ? endViewAs : logout}>
            {viewAs ? "Exit view-as" : "Log out"}
          </button>
        </div>
      </header>
    </>
  );
}

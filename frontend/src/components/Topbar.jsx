import { useAuth } from "../context/AuthContext";
import { Link } from "react-router-dom";

function initials(name = "") {
  return name
    .split(" ")
    .map((p) => p[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();
}

export default function Topbar({ title, subtitle }) {
  const { user, roleLabel, logout, viewAs, endViewAs, security } = useAuth();
  const isSuperAdmin = user?.role === "super_admin" && !viewAs;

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
      <header className={`topbar${isSuperAdmin ? " topbar-super-admin" : ""}`}>
        <div className="topbar-title">
          <h1>{title}</h1>
          {subtitle && <p>{subtitle}</p>}
        </div>
        <div className="topbar-right">
          <span className={`role-pill${isSuperAdmin ? " role-pill-super" : ""}`}>{roleLabel}</span>
          <div className="user-chip">
            <div className="avatar-circle">{initials(user?.full_name)}</div>
            <div className="meta">
              <div className="name">{user?.full_name}</div>
              <div className="desg">{user?.designation || user?.employee_code}</div>
            </div>
          </div>
          <button className="logout-btn" onClick={viewAs ? endViewAs : logout}>
            {viewAs ? "Exit view-as" : "Log out"}
          </button>
        </div>
      </header>
    </>
  );
}

import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import client from "../api/client";
import DashboardAccordion from "./DashboardAccordion";
import Loader from "./Loader";
import SmartTable from "./SmartTable";

const READ_REQUESTS_STORAGE_PREFIX = "hrms_manager_pending_requests_read_";

function readRequestKeys(userId) {
  try {
    const stored = JSON.parse(localStorage.getItem(`${READ_REQUESTS_STORAGE_PREFIX}${userId}`) || "[]");
    return new Set(Array.isArray(stored) ? stored.filter((key) => typeof key === "string") : []);
  } catch (error) {
    console.warn("Could not load pending request read state.", error);
    return new Set();
  }
}

function storeRequestKeys(userId, keys) {
  try {
    localStorage.setItem(`${READ_REQUESTS_STORAGE_PREFIX}${userId}`, JSON.stringify([...keys]));
  } catch (error) {
    console.warn("Could not save pending request read state.", error);
  }
}

function PendingRequestsBell({ expanded, unreadCount, onClick }) {
  return (
    <button
      type="button"
      className="dashboard-notification-button"
      aria-label={unreadCount ? `${unreadCount} new pending requests` : "Pending requests"}
      aria-expanded={expanded}
      title="Pending requests"
      onClick={onClick}
    >
      <svg aria-hidden="true" viewBox="0 0 20 20" width="19" height="19" fill="none">
        <path d="M15 7a5 5 0 0 0-10 0c0 6-2 6-2 8h14c0-2-2-2-2-8ZM8 18h4" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      {unreadCount > 0 && <span className="dashboard-notification-dot" aria-hidden="true" />}
    </button>
  );
}

export default function DashboardPendingRequests({ userId, showNotifications = false }) {
  const [requests, setRequests] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [readKeys, setReadKeys] = useState(() => showNotifications ? readRequestKeys(userId) : new Set());
  const expandedRef = useRef(false);

  useEffect(() => {
    if (showNotifications) setReadKeys(readRequestKeys(userId));
  }, [showNotifications]);

  useEffect(() => {
    if (showNotifications) storeRequestKeys(userId, readKeys);
  }, [readKeys, showNotifications, userId]);

  const markRequestsRead = useCallback((keys) => {
    if (!showNotifications || !keys.length) return;
    setReadKeys((current) => {
      const next = new Set(current);
      keys.forEach((key) => next.add(key));
      return next;
    });
  }, [showNotifications, userId]);

  const load = useCallback(async () => {
    setError("");
    try {
      const [leaveResponse, attendanceResponse] = await Promise.all([
        client.get("/leave/pending-approvals"),
        client.get("/attendance/regularization-requests", { params: { status: "pending" } }),
      ]);
      const leaveRequests = leaveResponse.data.map((request) => ({
        ...request,
        requestType: "Leave",
        key: `leave-${request.id}`,
      }));
      const attendanceRequests = attendanceResponse.data.map((request) => ({
        ...request,
        requestType: "Attendance correction",
        key: `attendance-${request.id}`,
      }));
      const nextRequests = [...leaveRequests, ...attendanceRequests].slice(0, 6);
      setRequests(nextRequests);
      if (showNotifications) {
        const activeKeys = nextRequests.map((request) => request.key);
        setReadKeys((current) => {
          const activeKeySet = new Set(activeKeys);
          const next = new Set([...current].filter((key) => activeKeySet.has(key)));
          if (expandedRef.current) activeKeys.forEach((key) => next.add(key));
          return next;
        });
      }
    } catch (err) {
      setError(err?.response?.data?.message || "Could not load pending requests.");
    } finally {
      setLoading(false);
    }
  }, [showNotifications, userId]);

  useEffect(() => {
    load();
    if (!showNotifications) return undefined;
    const refreshVisibleRequests = () => {
      if (document.visibilityState === "visible") load();
    };
    const refreshInterval = window.setInterval(refreshVisibleRequests, 30000);
    document.addEventListener("visibilitychange", refreshVisibleRequests);
    return () => {
      window.clearInterval(refreshInterval);
      document.removeEventListener("visibilitychange", refreshVisibleRequests);
    };
  }, [load, showNotifications]);

  const handleExpandedChange = useCallback((expanded) => {
    expandedRef.current = expanded;
    if (expanded) markRequestsRead(requests.map((request) => request.key));
  }, [markRequestsRead, requests]);

  const unreadCount = requests.reduce(
    (count, request) => count + (readKeys.has(request.key) ? 0 : 1),
    0,
  );

  const decide = async (request, decision) => {
    let comment = "";
    if (decision === "reject" && request.requestType === "Attendance correction") {
      comment = window.prompt("Enter a reason for rejecting this correction request.") || "";
      if (!comment.trim()) return;
    } else if (request.requestType === "Leave") {
      const response = window.prompt(`Optional comment for this ${decision} decision.`);
      if (response === null) return;
      comment = response;
    }

    setBusy(request.key);
    setError("");
    try {
      if (request.requestType === "Leave") {
        await client.post(`/leave/${request.id}/decision`, {
          decision: decision === "approve" ? "approved" : "rejected",
          comment,
        });
      } else {
        await client.post(`/attendance/regularization-requests/${request.id}/${decision}`, { comment });
      }
      await load();
    } catch (err) {
      setError(err?.response?.data?.message || "Could not update this request.");
    } finally {
      setBusy("");
    }
  };

  return (
    <DashboardAccordion
      id="manager-pending-requests"
      icon={<span aria-hidden="true" />}
      title={(
        <span style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <span>Pending Requests</span>
          <span className="muted" style={{ fontSize: 12, fontWeight: 400 }}>
            Leave and attendance correction approvals
          </span>
        </span>
      )}
      actions={showNotifications && requests.length > 0
        ? (expanded, toggleExpanded) => (
          <PendingRequestsBell
            expanded={expanded}
            unreadCount={unreadCount}
            onClick={toggleExpanded}
          />
        )
        : null}
      onExpandedChange={handleExpandedChange}
      contentClassName="dashboard-pending"
    >
      {error && <div className="login-error" role="alert" style={{ marginBottom: 12 }}>{error}</div>}
      {loading ? <Loader /> : requests.length === 0 ? (
        <div className="muted" style={{ fontSize: 13 }}>There are no pending requests in your approval scope.</div>
      ) : (
        <div className="table-wrap dashboard-pending-table-wrap">
          <SmartTable className="data-table dashboard-pending-table">
            <colgroup>
              <col className="dashboard-pending-col-employee" />
              <col className="dashboard-pending-col-request" />
              <col className="dashboard-pending-col-details" />
              <col className="dashboard-pending-col-dates" />
              <col className="dashboard-pending-col-action" />
            </colgroup>
            <thead><tr><th>Employee</th><th>Request</th><th>Details</th><th>Dates</th><th>Action</th></tr></thead>
            <tbody>
              {requests.map((request) => {
                const details = request.requestType === "Leave"
                  ? `${request.leave_type || "Leave"} · ${request.days || 0} day(s)`
                  : `${request.regularization_reason_label || "Punch correction"}${request.regularization_note ? ` · ${request.regularization_note}` : ""}`;
                const dates = request.requestType === "Leave"
                  ? `${request.start_date} – ${request.end_date}`
                  : request.work_date;
                return (
                  <tr key={request.key}>
                    <td data-label="Employee"><strong>{request.employee_name || "Employee"}</strong><div className="muted" style={{ fontSize: 11 }}>{request.employee_code || ""}</div></td>
                    <td data-label="Request">{request.requestType}</td>
                    <td data-label="Details" className="dashboard-pending-details" title={details}>{details}</td>
                    <td data-label="Dates" className="dashboard-pending-dates">{dates}</td>
                    <td data-label="Action" className="dashboard-pending-action">
                      <div className="dashboard-pending-actions">
                        <button className="btn btn-sm btn-success" disabled={busy === request.key} onClick={() => decide(request, "approve")}>Approve</button>
                        <button className="btn btn-sm btn-danger" disabled={busy === request.key} onClick={() => decide(request, "reject")}>Reject</button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </SmartTable>
        </div>
      )}
      <div className="dashboard-request-footer">
        <span className="muted" style={{ fontSize: 11.5 }}>Approval actions use the existing HRMS APIs and permissions.</span>
        <Link to="/leave">View all requests ›</Link>
      </div>
    </DashboardAccordion>
  );
}

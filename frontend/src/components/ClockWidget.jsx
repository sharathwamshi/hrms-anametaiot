import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import client from "../api/client";
import { useAuth } from "../context/AuthContext";
import Loader from "./Loader";
import { getBrowserLocation, mapsUrl } from "../utils/geo";
import { parseUtc } from "../utils/datetime";
import { fmtTime, fmtHours, arrivalLabel, placeLabel, formatCompanyTime, setCompanyTimezone } from "../utils/attendanceTime";
import {
  formatShiftTime,
  formatTotalWorkedDuration,
  getArrivalSummary,
} from "../utils/attendanceSummary";

const istClockFormatter = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata",
  hour: "numeric",
  minute: "2-digit",
  second: "2-digit",
  hour12: true,
  timeZoneName: "short",
});
const istDateFormatter = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata",
  weekday: "long",
  day: "numeric",
  month: "long",
  year: "numeric",
});

const formatElapsedHours = (session, now) => {
  if (!session?.clock_in) return "00:00:00 Hrs";

  const clockIn = parseUtc(session.clock_in);
  const clockOut = session.clock_out ? parseUtc(session.clock_out) : now;
  if (!clockIn || !clockOut || Number.isNaN(clockIn.getTime()) || Number.isNaN(clockOut.getTime())) {
    return "—:—:— Hrs";
  }

  const elapsedSeconds = Math.max(0, Math.floor((clockOut.getTime() - clockIn.getTime()) / 1000));
  const hours = String(Math.floor(elapsedSeconds / 3600)).padStart(2, "0");
  const minutes = String(Math.floor((elapsedSeconds % 3600) / 60)).padStart(2, "0");
  const seconds = String(elapsedSeconds % 60).padStart(2, "0");
  return `${hours}:${minutes}:${seconds} Hrs`;
};

/**
 * Web clock-in/out — the same flow as the mobile app, minus the camera:
 *   • GPS: the browser's location is sent with every punch (soft geofence: it is recorded and
 *     flagged for the manager if outside the office, but never blocks the punch);
 *   • several check-ins a day: after clocking out you can check in again with a reason;
 *   • if the company has switched the selfie policy on, a photo file can still be attached.
 */
export default function ClockWidget({
  onPunch,
  onTimezoneChange,
  presentation = "card",
  minimized = false,
  onToggleMinimized,
  onMinimizedClick,
  dragHandlers,
}) {
  const { hasClockInOut, user } = useAuth();
  const [record, setRecord] = useState(null);
  const [attendancePolicy, setAttendancePolicy] = useState(null);
  const [attendanceLoading, setAttendanceLoading] = useState(true);
  const [attendanceLoadError, setAttendanceLoadError] = useState("");
  const [now, setNow] = useState(new Date());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState(null); // {kind: 'warn'|'info', text}
  const [selfieRequired, setSelfieRequired] = useState(false);
  const [selfie, setSelfie] = useState(null);
  const [reentering, setReentering] = useState(false);
  const [reason, setReason] = useState("");
  const [workLocations, setWorkLocations] = useState([]);
  const [workLocationsLoading, setWorkLocationsLoading] = useState(false);
  const [workLocationsError, setWorkLocationsError] = useState("");
  const [selectedWorkLocationId, setSelectedWorkLocationId] = useState("");
  const [wfhReasonSettings, setWfhReasonSettings] = useState({ enabled: false, reasons: [] });
  const [wfhReasonsError, setWfhReasonsError] = useState("");
  const [wfhReasonsLoading, setWfhReasonsLoading] = useState(true);
  const [selectedWfhReason, setSelectedWfhReason] = useState("");
  const [wfhReasonExplanation, setWfhReasonExplanation] = useState("");
  const [clockInOpen, setClockInOpen] = useState(false);
  const [clockInLocationStatus, setClockInLocationStatus] = useState("idle");
  const [clockInLocation, setClockInLocation] = useState(null);
  const [clockInLocationError, setClockInLocationError] = useState("");
  const [clockOutOpen, setClockOutOpen] = useState(false);
  const [clockOutLocationStatus, setClockOutLocationStatus] = useState("idle");
  const [clockOutLocation, setClockOutLocation] = useState(null);
  const [clockOutLocationError, setClockOutLocationError] = useState("");
  const [showLocationInstructions, setShowLocationInstructions] = useState(false);
  const fileRef = useRef(null);
  const clockInDialogRef = useRef(null);
  const clockOutDialogRef = useRef(null);
  const punchInFlight = useRef(false);
  const isFloating = presentation === "floating";
  const isEmployeeDashboard = presentation === "employee-dashboard";
  const isDashboard = isEmployeeDashboard || presentation === "dashboard";

  const loadWorkLocations = async () => {
    setWorkLocationsLoading(true);
    setWorkLocationsError("");
    try {
      const { data } = await client.get("/attendance/work-locations");
      setWorkLocations(data);
      setSelectedWorkLocationId((current) => (
        data.some((location) => String(location.id) === String(current))
          ? current
          : String(data.find((location) => location.is_default)?.id || data[0]?.id || "")
      ));
    } catch (err) {
      setWorkLocationsError(err?.response?.data?.message || "Could not load work locations.");
    } finally {
      setWorkLocationsLoading(false);
    }
  };

  useEffect(() => {
    client.get("/attendance/policy").then(({ data }) => {
      if (setCompanyTimezone(data.company_timezone)) onTimezoneChange?.();
      setSelfieRequired(!!data.selfie_required);
      setAttendancePolicy(data);
    }).catch(() => {});
  }, []);

  useEffect(() => {
    client.get("/attendance/wfh-reasons")
      .then(({ data }) => setWfhReasonSettings(data))
      .catch((err) => setWfhReasonsError(err?.response?.data?.message || "Could not load WFH reasons."))
      .finally(() => setWfhReasonsLoading(false));
  }, []);

  useEffect(() => {
    if (hasClockInOut) loadWorkLocations();
  }, [hasClockInOut]);

  useEffect(() => {
    const dialogOpen = clockInOpen || clockOutOpen;
    const dialogRef = clockInOpen ? clockInDialogRef : clockOutDialogRef;
    if (!dialogOpen) return undefined;
    const previousOverflow = document.body.style.overflow;
    const previousFocus = document.activeElement;
    document.body.style.overflow = "hidden";
    dialogRef.current?.focus();
    const keepFocusInDialog = (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        return;
      }
      if (event.key !== "Tab") return;
      const focusable = dialogRef.current?.querySelectorAll(
        'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled])'
      );
      if (!focusable?.length) {
        event.preventDefault();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", keepFocusInDialog);
    return () => {
      document.body.style.overflow = previousOverflow;
      document.removeEventListener("keydown", keepFocusInDialog);
      previousFocus?.focus?.();
    };
  }, [clockInOpen, clockOutOpen]);

  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(timer);
  }, []);

  const fetchToday = async () => {
    setAttendanceLoading(true);
    setAttendanceLoadError("");
    try {
      const { data } = await client.get("/attendance/today");
      setRecord(data.record);
      return data.record;
    } catch (err) {
      setAttendanceLoadError(err?.response?.data?.message || "Could not load your attendance status.");
      throw err;
    } finally {
      setAttendanceLoading(false);
    }
  };

  useEffect(() => {
    if (hasClockInOut) fetchToday().catch(() => {});
  }, [hasClockInOut]);

  useEffect(() => {
    if (!hasClockInOut || !isFloating) return undefined;
    const refreshStatus = () => {
      if (document.visibilityState === "visible" && !punchInFlight.current) {
        fetchToday().catch(() => {});
      }
    };
    const interval = window.setInterval(refreshStatus, 60_000);
    window.addEventListener("focus", refreshStatus);
    return () => {
      window.clearInterval(interval);
      window.removeEventListener("focus", refreshStatus);
    };
  }, [hasClockInOut, isFloating]);

  if (!hasClockInOut) {
    return (
      <div className={`card clock-widget${isDashboard ? " clock-widget-dashboard" : ""}`}>
        <div>
          <div className="label" style={{ marginBottom: 4 }}>
            {isDashboard ? "Today's Attendance" : "Attendance"}
          </div>
          <div className="muted" style={{ fontSize: 13.5 }}>
            Contract employees track hours via timesheets — clock in/out isn't applicable to your role.
          </div>
        </div>
      </div>
    );
  }

  const sessions = record?.sessions || [];
  const clockedIn = !!record?.currently_clocked_in;
  // Clocked out earlier today (e.g. by mistake) -> they may check in again, with a reason.
  const canCheckInAgain = !!record?.clock_in && !clockedIn;
  const lastSession = sessions[sessions.length - 1];
  const latestReentryIndex = sessions.reduce(
    (latestIndex, session, index) => Number(session.session_no) > 1 || index > 0 ? index : latestIndex,
    -1,
  );
  const latestReentrySession = latestReentryIndex >= 0 ? sessions[latestReentryIndex] : null;
  const previousReentrySession = latestReentryIndex > 0 ? sessions[latestReentryIndex - 1] : null;
  const timerSession = clockedIn
    ? sessions.find((session) => !session.clock_out) || (record?.clock_in ? { clock_in: record.clock_in } : null)
    : lastSession || (!sessions.length && record?.clock_in
      ? { clock_in: record.clock_in, clock_out: record.clock_out }
      : null);
  const selectedWorkLocation = workLocations.find((location) => String(location.id) === selectedWorkLocationId);
  const isWfhLocation = !!selectedWorkLocation?.is_wfh;
  const wfhReasonRequired = isWfhLocation && wfhReasonSettings.enabled;
  const arrivalSummary = getArrivalSummary(record, user?.work_shift, attendancePolicy);
  const latestSession = sessions[sessions.length - 1];
  const sessionLocation = latestSession
    ? workLocations.find((location) => String(location.id) === String(latestSession.work_location_id))
    : selectedWorkLocation;
  const isWfhSession = Boolean(latestSession?.wfh_reason || sessionLocation?.is_wfh);
  const dashboardWorkMode = isWfhSession
    ? "Work from home"
    : sessionLocation || latestSession?.work_location_name
      ? "Office"
      : "Not specified";
  const dashboardOfficeLocation = latestSession?.work_location_name || selectedWorkLocation?.name || "Not specified";
  const dashboardClockIn = record?.clock_in || sessions[0]?.clock_in;
  const dashboardClockOut = [...sessions].reverse().find((session) => session.clock_out)?.clock_out || record?.clock_out;
  const attendanceStatus = attendanceLoading
    ? "Loading"
    : attendanceLoadError
      ? "Unavailable"
      : record && record.status !== "absent"
        ? "Present"
        : "Absent";
  const attendanceStatusClass = attendanceStatus === "Present"
    ? "present"
    : attendanceStatus === "Absent"
      ? "absent"
      : "neutral";
  const dashboardMapLat = clockedIn
    ? latestSession?.clock_in_lat ?? record?.clock_in_lat
    : latestSession?.clock_out_lat ?? latestSession?.clock_in_lat ?? record?.clock_out_lat ?? record?.clock_in_lat;
  const dashboardMapLng = clockedIn
    ? latestSession?.clock_in_lng ?? record?.clock_in_lng
    : latestSession?.clock_out_lng ?? latestSession?.clock_in_lng ?? record?.clock_out_lng ?? record?.clock_in_lng;
  const dashboardLocationCaptured = dashboardMapLat != null && dashboardMapLng != null;

  const checkClockInLocation = async () => {
    setClockInLocationStatus("loading");
    setClockInLocation(null);
    setClockInLocationError("");
    setShowLocationInstructions(false);
    const location = await getBrowserLocation();
    if (location.error) {
      setClockInLocationStatus("error");
      setClockInLocationError(location.error);
      setShowLocationInstructions(true);
      return;
    }
    try {
      const { data } = await client.post("/attendance/location-check", {
        latitude: location.latitude,
        longitude: location.longitude,
      });
      setClockInLocation({ ...location, ...data });
      setClockInLocationStatus("ready");
    } catch (err) {
      setClockInLocationStatus("error");
      setClockInLocationError(err?.response?.data?.message || "Could not verify your location. Please try again.");
    }
  };

  const checkClockOutLocation = async () => {
    setClockOutLocationStatus("loading");
    setClockOutLocation(null);
    setClockOutLocationError("");
    setShowLocationInstructions(false);
    const location = await getBrowserLocation();
    if (location.error) {
      setClockOutLocation(location);
      setClockOutLocationStatus("error");
      setClockOutLocationError(location.error);
      setShowLocationInstructions(true);
      return;
    }
    try {
      const { data } = await client.post("/attendance/location-check", {
        latitude: location.latitude,
        longitude: location.longitude,
      });
      setClockOutLocation({ ...location, ...data });
      setClockOutLocationStatus("ready");
    } catch (err) {
      setClockOutLocationStatus("error");
      const message = err?.response?.data?.message || "Could not verify your location. Please try again.";
      setClockOutLocation({ error: message });
      setClockOutLocationError(message);
    }
  };

  const openClockIn = () => {
    setError("");
    setNotice(null);
    setClockInLocationStatus("loading");
    setClockInLocation(null);
    setClockInLocationError("");
    setShowLocationInstructions(false);
    setClockInOpen(true);
    setSelectedWorkLocationId((current) => (
      workLocations.some((location) => String(location.id) === String(current))
        ? current
        : String(workLocations.find((location) => location.is_default)?.id || workLocations[0]?.id || "")
    ));
    checkClockInLocation();
  };

  const openClockOut = () => {
    setError("");
    setNotice(null);
    setClockOutLocationStatus("loading");
    setClockOutLocation(null);
    setClockOutLocationError("");
    setShowLocationInstructions(false);
    setClockOutOpen(true);
    checkClockOutLocation();
  };

  const handleClock = async (action) => {
    if (punchInFlight.current) return;
    const isReentry = action === "clock-in" && canCheckInAgain;
    if (isReentry && reason.trim().length < 3) {
      setError("Please give a reason for checking in again — your manager will see it.");
      return;
    }
    if (action === "clock-in" && isWfhLocation && (wfhReasonsLoading || wfhReasonsError)) {
      if (wfhReasonsLoading) {
        setError("Loading WFH reasons. Please wait.");
        return;
      }
      setError(wfhReasonsError);
      return;
    }
    if (action === "clock-in" && wfhReasonRequired && !selectedWfhReason) {
      setError("Choose a reason for working from home.");
      return;
    }
    if (action === "clock-in" && wfhReasonRequired && selectedWfhReason === "other" && wfhReasonExplanation.trim().length < 3) {
      setError("Please explain your WFH reason (at least 3 characters).");
      return;
    }
    if (selfieRequired && !selfie) {
      setError("A photo is required by your company — attach one first.");
      return;
    }
    if (action === "clock-in" && (clockInLocationStatus !== "ready" || !clockInLocation)) {
      setError("Fetch and verify your location before clocking in.");
      return;
    }
    if (action === "clock-out" && !clockOutLocation) {
      setError("Fetch and verify your location before clocking out.");
      return;
    }
    punchInFlight.current = true;
    setBusy(true);
    setError("");
    setNotice(null);
    try {
      const loc = action === "clock-in"
        ? clockInLocation
        : clockOutLocation;
      const coords = loc.error ? {} : { latitude: loc.latitude, longitude: loc.longitude };
      let data;
      if (selfie) {
        const form = new FormData();
        form.append("selfie", selfie);
        Object.entries(coords).forEach(([k, v]) => form.append(k, v));
        if (isReentry) form.append("reason", reason.trim());
        if (action === "clock-in") form.append("work_location_id", selectedWorkLocationId);
        if (action === "clock-in" && wfhReasonRequired) {
          form.append("wfh_reason_id", selectedWfhReason);
          if (selectedWfhReason === "other") form.append("wfh_reason_explanation", wfhReasonExplanation.trim());
        }
        ({ data } = await client.post(`/attendance/${action}`, form));
      } else {
        ({ data } = await client.post(`/attendance/${action}`, {
          ...coords,
          ...(isReentry ? { reason: reason.trim() } : {}),
          ...(action === "clock-in" ? { work_location_id: selectedWorkLocationId } : {}),
          ...(action === "clock-in" && wfhReasonRequired ? {
            wfh_reason_id: selectedWfhReason,
            ...(selectedWfhReason === "other" ? { wfh_reason_explanation: wfhReasonExplanation.trim() } : {}),
          } : {}),
        }));
      }
      if (action === "clock-in") setClockInOpen(false);
      if (action === "clock-out") setClockOutOpen(false);
      if (data.geofence_warning) {
        setNotice({ kind: "warn", text: "You weren't within the office radius. Your attendance is recorded as usual, and it has been flagged for your manager." });
      } else if (loc.error) {
        setNotice({ kind: "info", text: `${loc.error} Your attendance was still recorded.` });
      } else {
        setNotice({ kind: "ok", text: "GPS location captured." });
      }
      setSelfie(null);
      setReason("");
      setSelectedWfhReason("");
      setWfhReasonExplanation("");
      setReentering(false);
      if (fileRef.current) fileRef.current.value = "";
      await fetchToday().catch(() => {});
      onPunch?.();
    } catch (err) {
      setError(err?.response?.data?.message || "Something went wrong.");
      if (err?.response?.data?.selfie_required) setSelfieRequired(true);
    } finally {
      setBusy(false);
      punchInFlight.current = false;
    }
  };

  const noticeStyle = {
    warn: { background: "var(--color-warning-100)", color: "#b54708" },
    info: { background: "var(--color-primary-50)", color: "var(--color-primary-700)" },
    ok: { background: "var(--color-success-100)", color: "#067647" },
  };

  const clockActions = (
    <>
      {(!isFloating || (!attendanceLoading && !attendanceLoadError)) && !record?.clock_in && (
        <button className="btn btn-success" disabled={busy} onClick={openClockIn}>
          {busy ? "Please wait…" : "Clock In"}
        </button>
      )}
      {(!isFloating || (!attendanceLoading && !attendanceLoadError)) && clockedIn && (
        <button className="btn btn-danger" disabled={busy || (isFloating && attendanceLoading)} onClick={openClockOut}>
          {busy ? "Please wait…" : "Clock Out"}
        </button>
      )}
      {(!isFloating || (!attendanceLoading && !attendanceLoadError)) && canCheckInAgain && !reentering && (
        <button className={isFloating ? "btn btn-success" : "btn btn-outline"} onClick={() => setReentering(true)}>
          Check in again
        </button>
      )}
      {(!isFloating || (!attendanceLoading && !attendanceLoadError)) && canCheckInAgain && reentering && (
        <>
          <button className="btn btn-success" disabled={busy} onClick={openClockIn}>
            {busy ? "Please wait…" : "Check In"}
          </button>
          <button className="btn btn-outline" onClick={() => { setReentering(false); setReason(""); setError(""); }}>
            Cancel
          </button>
        </>
      )}
    </>
  );

  return (
    <div className={isFloating ? "quick-attendance" : `card clock-widget${isDashboard ? " clock-widget-dashboard" : ""}`}>
      {isFloating && minimized ? (
        <button
          type="button"
          className="quick-attendance-minimized"
          aria-label="Expand Quick Attendance"
          title="Expand Quick Attendance"
          onClick={onMinimizedClick}
          {...dragHandlers}
        >
          <span aria-hidden="true">◷</span>
        </button>
      ) : (
        <>
          {isFloating && (
            <div className="quick-attendance-header" {...dragHandlers}>
              <span className="quick-attendance-grip" aria-hidden="true">⠿</span>
              <strong>Quick Attendance</strong>
              <button
                type="button"
                className="quick-attendance-toggle"
                data-no-drag
                aria-label="Minimize Quick Attendance"
                title="Minimize"
                onClick={onToggleMinimized}
              >
                −
              </button>
            </div>
          )}
          {isDashboard ? (
            <div className="dashboard-clock-content">
              <div className="dashboard-attendance-header">
                <div className="dashboard-attendance-heading">
                  <div className="dashboard-attendance-title">
                    <svg className="dashboard-attendance-calendar" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
                      <rect x="3.5" y="5" width="17" height="16" rx="2" />
                      <path d="M7.5 3v4M16.5 3v4M3.5 9.5h17" />
                    </svg>
                    <div>
                      <h3>Today's Attendance</h3>
                      <div className="dashboard-attendance-date">{istDateFormatter.format(now)}</div>
                    </div>
                  </div>
                  <div className="dashboard-attendance-header-badges">
                    <span className={`dashboard-attendance-badge ${attendanceStatusClass}`}>{attendanceStatus}</span>
                    {latestReentrySession && (
                      <span className="dashboard-attendance-badge checked-in-again">Checked In Again</span>
                    )}
                    {arrivalSummary && (
                      <span className={`dashboard-attendance-badge ${arrivalSummary.type}`}>
                        {arrivalSummary.type === "on-time"
                          ? "On Time"
                          : `${arrivalSummary.type === "late" ? "Late" : "Early"} by ${arrivalSummary.duration} hrs`}
                      </span>
                    )}
                  </div>
                </div>
                <div className="dashboard-attendance-actions">{clockActions}</div>
              </div>

              {attendanceLoadError && (
                <div className="quick-attendance-error" role="alert">
                  {attendanceLoadError}
                  <button type="button" className="btn btn-sm btn-outline" onClick={() => fetchToday().catch(() => {})}>
                    Retry
                  </button>
                </div>
              )}
              {error && <div className="login-error dashboard-attendance-error" role="alert">{error}</div>}
              {notice && !(latestReentrySession && notice.kind === "ok") && (
                <div className={`dashboard-attendance-notice ${notice.kind}`} role="status">{notice.text}</div>
              )}
              {selfieRequired && clockedIn && !clockOutOpen && (
                <div className="dashboard-attendance-selfie">
                  <label className="muted">Photo required by your company: </label>
                  <input
                    ref={fileRef}
                    type="file"
                    accept="image/*"
                    capture="user"
                    onChange={(event) => setSelfie(event.target.files?.[0] || null)}
                  />
                </div>
              )}

              {latestReentrySession && (
                <>
                  <div className="dashboard-reentry-confirmation" role="status">
                    You have checked in again at {fmtTime(latestReentrySession.clock_in)}.
                  </div>
                  <div className="dashboard-reentry-summary" role="group" aria-label="Check-in again details">
                    <div className="dashboard-reentry-item dashboard-reentry-heading">
                      <strong>Check In Again</strong>
                    </div>
                    <div className="dashboard-reentry-item">
                      <span>First Check-In</span>
                      <strong>{fmtTime(dashboardClockIn)}</strong>
                    </div>
                    <div className="dashboard-reentry-item">
                      <span>Previous Check-Out</span>
                      <strong>{fmtTime(previousReentrySession?.clock_out)}</strong>
                    </div>
                    <div className="dashboard-reentry-item latest">
                      <span>Check-In Again</span>
                      <strong>{fmtTime(latestReentrySession.clock_in)}</strong>
                    </div>
                    <div className="dashboard-reentry-item">
                      <span>Total Worked (Today)</span>
                      <strong>{formatTotalWorkedDuration(sessions, now)}</strong>
                    </div>
                  </div>
                </>
              )}

              <div className="dashboard-attendance-summary-cards">
                <article className="dashboard-attendance-summary-card current-time">
                  <div className="dashboard-attendance-card-label">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
                      <circle cx="12" cy="12" r="8.5" />
                      <path d="M12 7v5l3.5 2" />
                    </svg>
                    <span>Current Time</span>
                  </div>
                  <strong>{istClockFormatter.format(now)}</strong>
                  <small>{istDateFormatter.format(now)}</small>
                </article>
                <article className="dashboard-attendance-summary-card clock-in">
                  <div className="dashboard-attendance-card-label"><span>Clock-In</span></div>
                  <strong>{dashboardClockIn ? fmtTime(dashboardClockIn) : "Not clocked in"}</strong>
                </article>
                <article className="dashboard-attendance-summary-card clock-out">
                  <div className="dashboard-attendance-card-label"><span>Clock-Out</span></div>
                  <strong>{dashboardClockOut ? fmtTime(dashboardClockOut) : "Not clocked out"}</strong>
                </article>
                <article className="dashboard-attendance-summary-card work-mode">
                  <div className="dashboard-attendance-card-label">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
                      <rect x="3" y="4" width="18" height="13" rx="2" />
                      <path d="M8 21h8M12 17v4M7 9h10M7 12h6" />
                    </svg>
                    <span>Work Mode</span>
                  </div>
                  <strong>{dashboardWorkMode}</strong>
                </article>
                <article className="dashboard-attendance-summary-card office-location">
                  <div className="dashboard-attendance-card-label">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
                      <path d="M19 10c0 5-7 11-7 11S5 15 5 10a7 7 0 1 1 14 0Z" />
                      <circle cx="12" cy="10" r="2.2" />
                    </svg>
                    <span>Office Location</span>
                  </div>
                  <strong>{dashboardOfficeLocation}</strong>
                </article>
              </div>

              {arrivalSummary && (
                <div className={`dashboard-attendance-arrival ${arrivalSummary.type}`} role="status">
                  {arrivalSummary.type === "late"
                    ? <>You clocked in at {fmtTime(arrivalSummary.clockIn)}, which is {arrivalSummary.duration} hrs later than your shift start time ({formatShiftTime(arrivalSummary.shiftStart)}).</>
                    : arrivalSummary.type === "early"
                      ? <>You clocked in at {fmtTime(arrivalSummary.clockIn)}, which is {arrivalSummary.duration} hrs earlier than your shift start time ({formatShiftTime(arrivalSummary.shiftStart)}).</>
                      : <>You clocked in at {fmtTime(arrivalSummary.clockIn)}, on time for your shift ({formatShiftTime(arrivalSummary.shiftStart)}).</>}
                </div>
              )}

              <div className="dashboard-attendance-bottom-cards">
                <article className={`dashboard-attendance-bottom-card attendance-status ${attendanceStatusClass}`}>
                  <span className="dashboard-attendance-card-caption">Attendance Status</span>
                  <span className={`dashboard-attendance-badge ${attendanceStatusClass}`}>{attendanceStatus}</span>
                </article>
                <article className={`dashboard-attendance-bottom-card location-status ${dashboardLocationCaptured ? "captured" : "not-captured"}`}>
                  <span className="dashboard-attendance-card-caption">Location Status</span>
                  <span className={`dashboard-attendance-badge ${dashboardLocationCaptured ? "present" : "neutral"}`}>
                    {dashboardLocationCaptured ? "Captured" : "Not Captured"}
                  </span>
                </article>
                <article className="dashboard-attendance-bottom-card map">
                  <span className="dashboard-attendance-card-caption">Map</span>
                  {dashboardLocationCaptured ? (
                    <a className="dashboard-attendance-map-link" href={mapsUrl(dashboardMapLat, dashboardMapLng)} target="_blank" rel="noreferrer">
                      View Map
                    </a>
                  ) : (
                    <span className="dashboard-attendance-map-unavailable">Unavailable</span>
                  )}
                </article>
              </div>

              {canCheckInAgain && !reentering && (
                <div className="muted dashboard-reentry-note">
                  Clocked out{lastSession?.clock_out ? ` at ${fmtTime(lastSession.clock_out)}` : ""}. Clocked out by mistake, or coming back? You can check in again — with a reason your manager can see.
                </div>
              )}
            </div>
          ) : (
            <div className={isFloating ? "quick-attendance-body" : ""}>
              <div style={{ minWidth: 0, flex: 1 }}>
                {!isFloating && <div className="label" style={{ marginBottom: 4 }}>Today's Attendance</div>}
                {isFloating && (
                  <div className="quick-attendance-status" role="status">
                    {attendanceLoading
                      ? "Checking attendance status…"
                      : attendanceLoadError
                        ? "Attendance status unavailable"
                        : clockedIn
                          ? `Clocked in${lastSession?.clock_in ? ` since ${fmtTime(lastSession.clock_in)}` : ""}`
                          : canCheckInAgain && lastSession?.clock_out
                            ? `Clocked out at ${fmtTime(lastSession.clock_out)}`
                            : "Not clocked in"}
                  </div>
                )}
                <div className={isFloating ? "time quick-attendance-time" : "time"}>
                  {isFloating
                    ? formatElapsedHours(timerSession, now)
                    : isEmployeeDashboard
                      ? istClockFormatter.format(now)
                      : formatCompanyTime(now, true)}
                </div>
                {attendanceLoadError && isFloating && (
                  <div className="quick-attendance-error" role="alert">
                    {attendanceLoadError}
                    <button type="button" className="btn btn-sm btn-outline" onClick={() => fetchToday().catch(() => {})}>
                      Retry
                    </button>
                  </div>
                )}
                {error && <div style={{ color: "var(--color-danger)", fontSize: 12.5, marginTop: 6 }}>{error}</div>}
                {notice && (
                  <div style={{ ...noticeStyle[notice.kind], fontSize: 12.5, borderRadius: 6, padding: "7px 10px", marginTop: 8, maxWidth: 520 }}>{notice.text}</div>
                )}
                {selfieRequired && clockedIn && !clockOutOpen && (
                  <div style={{ marginTop: 8, fontSize: 12.5 }}>
                    <label className="muted">Photo required by your company: </label>
                    <input
                      ref={fileRef} type="file" accept="image/*" capture="user"
                      onChange={(event) => setSelfie(event.target.files?.[0] || null)}
                    />
                  </div>
                )}
                {!isFloating && sessions.length > 0 && (
                  <div style={{ fontSize: 12.5, marginTop: 8 }}>
                    {sessions.map((session) => {
                      const place = placeLabel(session.clock_out ? session.clock_out_within_geofence : session.clock_in_within_geofence);
                      return (
                        <div key={session.session_no} className="muted" style={{ marginBottom: 2 }}>
                          <strong style={{ color: "var(--color-text)" }}>{sessions.length > 1 ? `Session ${session.session_no}: ` : "In: "}</strong>
                          {fmtTime(session.clock_in)}{session.clock_out ? <> &ndash; {fmtTime(session.clock_out)}</> : " (now)"}
                          {session.work_location_name && <span className="att-chip" style={{ marginLeft: 8 }}>{session.work_location_name}</span>}
                          {session.wfh_reason && <span className="att-chip" style={{ marginLeft: 8 }}>WFH reason: {session.wfh_reason}{session.wfh_reason_explanation ? ` — ${session.wfh_reason_explanation}` : ""}</span>}
                          {place.cls && <span className={`att-chip ${place.cls}`} style={{ marginLeft: 8 }}>{place.text}</span>}
                          {session.clock_in_lat != null && <a href={mapsUrl(session.clock_in_lat, session.clock_in_lng)} target="_blank" rel="noreferrer" style={{ marginLeft: 8 }}>map</a>}
                          {session.reentry_reason ? <> &middot; <em>{session.reentry_reason}</em></> : null}
                        </div>
                      );
                    })}
                    {record?.check_in_status && <div className={`att-chip ${record.check_in_status === "late" ? "red" : "green"}`} style={{ marginTop: 5 }}>{arrivalLabel(record.check_in_status)}</div>}
                    {record?.total_hours > 0 && <div className="muted">Worked so far: <strong>{fmtHours(record.total_hours)}</strong>{record.away_minutes > 0 ? ` · away ${record.away_minutes} min` : ""}</div>}
                  </div>
                )}
                {!isFloating && canCheckInAgain && !reentering && (
                  <div className="muted" style={{ fontSize: 12.5, marginTop: 8 }}>
                    Clocked out{lastSession?.clock_out ? ` at ${fmtTime(lastSession.clock_out)}` : ""}. Clocked out by mistake, or coming back? You can check in again — with a reason your manager can see.
                  </div>
                )}
              </div>
              <div className={isFloating ? "quick-attendance-actions" : "clock-widget-actions"}>
                {clockActions}
              </div>
            </div>
          )}
        </>
      )}
      {clockInOpen && createPortal(
        <div className="modal-overlay clock-in-location-overlay" role="presentation">
          <div ref={clockInDialogRef} className="modal-box clock-in-location-dialog" role="dialog" aria-modal="true" aria-labelledby="clock-in-location-title" tabIndex={-1}>
            <button
              type="button"
              className="clock-in-location-close"
              aria-label="Close location verification"
              title="Close"
              disabled={busy}
              onClick={() => setClockInOpen(false)}
            >
              <span aria-hidden="true">×</span>
            </button>
            <h3 id="clock-in-location-title" style={{ marginBottom: 6 }}>{canCheckInAgain ? "Check in again" : "Clock in"}</h3>
            <p className="muted" style={{ fontSize: 13, marginBottom: 14 }}>
              We’ll check your location before showing the clock-in options.
            </p>
            {error && <div className="login-error" style={{ marginBottom: 10 }}>{error}</div>}
            {clockInLocationStatus === "loading" && (
              <div className="muted" role="status" style={{ marginBottom: 14 }}>Getting and verifying your location…</div>
            )}
            {clockInLocationStatus === "error" && (
              <div style={{ marginBottom: 14 }}>
                <div className="login-error" role="alert" style={{ marginBottom: 8 }}>{clockInLocationError}</div>
                {showLocationInstructions && (
                  <p className="muted" style={{ fontSize: 12.5, marginBottom: 8 }}>
                    To allow location, click the site controls icon beside the address bar, open site permissions or settings, set Location to Allow, then retry. In other browsers, open this site’s permissions and allow Location.
                  </p>
                )}
                <button type="button" className="btn btn-sm btn-outline" onClick={checkClockInLocation}>Retry location check</button>
              </div>
            )}
            {clockInLocationStatus === "ready" && (
              <div
                role="status"
                style={{
                  background: clockInLocation.office_configured && clockInLocation.within_office
                    ? "var(--color-success-100)"
                    : "var(--color-warning-100)",
                  color: clockInLocation.office_configured && clockInLocation.within_office
                    ? "#067647"
                    : "#b54708",
                  fontSize: 13,
                  borderRadius: 6,
                  padding: "9px 12px",
                  marginBottom: 14,
                }}
              >
                <div>
                  {clockInLocation.office_configured
                    ? clockInLocation.within_office
                      ? "Your location was fetched. You are in the office."
                      : "Your location was fetched. You are out of the office."
                    : "Your location was fetched, but no office geofence is configured, so we could not determine whether you are in or out of the office."}
                </div>
                <div style={{ marginTop: 6 }}>
                  Your location is: {clockInLocation.latitude.toFixed(5)}, {clockInLocation.longitude.toFixed(5)}
                  {Number.isFinite(clockInLocation.accuracy) && ` (accuracy ±${Math.round(clockInLocation.accuracy)} m)`}
                  {" · "}
                  <a href={mapsUrl(clockInLocation.latitude, clockInLocation.longitude)} target="_blank" rel="noreferrer">View on map</a>
                </div>
              </div>
            )}
            {workLocationsError && (
              <div className="login-error" style={{ marginBottom: 10 }}>
                {workLocationsError}{" "}
                <button type="button" className="btn btn-sm btn-outline" onClick={loadWorkLocations}>Retry</button>
              </div>
            )}
            {clockInLocationStatus === "ready" && isWfhLocation && wfhReasonsLoading && (
              <div className="muted" role="status" style={{ marginBottom: 10 }}>Loading WFH reason settings…</div>
            )}
            {clockInLocationStatus === "ready" && isWfhLocation && wfhReasonsError && !wfhReasonSettings.enabled && (
              <div className="login-error" role="alert" style={{ marginBottom: 10 }}>{wfhReasonsError}</div>
            )}
            {clockInLocationStatus === "ready" && (workLocationsLoading ? <Loader /> : workLocations.length > 0 ? (
              <div className="form-field">
                <label>Work location</label>
                <div className="clock-in-location-options">
                  {workLocations.map((location) => (
                    <label key={location.id} className={`clock-in-location-option${String(location.id) === selectedWorkLocationId ? " selected" : ""}`}>
                      <input
                        type="radio"
                        name="work-location"
                        value={location.id}
                        checked={String(location.id) === selectedWorkLocationId}
                        onChange={() => setSelectedWorkLocationId(String(location.id))}
                      />
                      <span>{location.name}</span>
                      {location.is_default && <span className="muted">Default</span>}
                    </label>
                  ))}
                </div>
              </div>
            ) : !workLocationsError ? (
              <p className="login-error">No active work locations are available. Ask your manager to add one.</p>
            ) : null)}
            {clockInLocationStatus === "ready" && isWfhLocation && wfhReasonSettings.enabled && (
              <div className="form-field">
                <label>Reason for working from home</label>
                {wfhReasonsLoading ? <Loader /> : wfhReasonsError ? (
                  <div className="login-error" role="alert">{wfhReasonsError}</div>
                ) : (
                  <div className="clock-in-location-options">
                    {wfhReasonSettings.reasons.map((wfhReason) => (
                      <label key={wfhReason.id} className={`clock-in-location-option${String(wfhReason.id) === selectedWfhReason ? " selected" : ""}`}>
                        <input
                          type="radio"
                          name="wfh-reason"
                          value={wfhReason.id}
                          checked={String(wfhReason.id) === selectedWfhReason}
                          onChange={() => { setSelectedWfhReason(String(wfhReason.id)); setWfhReasonExplanation(""); }}
                        />
                        <span>{wfhReason.label}</span>
                      </label>
                    ))}
                    <label className={`clock-in-location-option${selectedWfhReason === "other" ? " selected" : ""}`}>
                      <input type="radio" name="wfh-reason" value="other" checked={selectedWfhReason === "other"} onChange={() => setSelectedWfhReason("other")} />
                      <span>Other</span>
                    </label>
                  </div>
                )}
                {selectedWfhReason === "other" && (
                  <textarea
                    aria-label="Explain other WFH reason"
                    rows={2}
                    maxLength={255}
                    required
                    value={wfhReasonExplanation}
                    onChange={(event) => setWfhReasonExplanation(event.target.value)}
                    placeholder="Please explain"
                  />
                )}
              </div>
            )}
            {clockInLocationStatus === "ready" && canCheckInAgain && (
              <div className="form-field">
                <label htmlFor="reentry-reason">Reason for checking in again</label>
                <input
                  id="reentry-reason"
                  value={reason}
                  onChange={(event) => setReason(event.target.value)}
                  maxLength={255}
                  placeholder="Your manager will see this"
                />
              </div>
            )}
            {clockInLocationStatus === "ready" && selfieRequired && (
              <div className="form-field">
                <label>Photo required by your company</label>
                <input
                  ref={fileRef}
                  type="file"
                  accept="image/*"
                  capture="user"
                  onChange={(event) => setSelfie(event.target.files?.[0] || null)}
                />
              </div>
            )}
            <div className="form-actions">
              {clockInLocationStatus === "ready" && (
                <button
                  type="button"
                  className="btn btn-success"
                  disabled={busy || workLocationsLoading || !selectedWorkLocationId || workLocations.length === 0 || !!workLocationsError || (selfieRequired && !selfie) || (canCheckInAgain && reason.trim().length < 3) || (isWfhLocation && (wfhReasonsLoading || !!wfhReasonsError)) || (wfhReasonRequired && (!selectedWfhReason || (selectedWfhReason === "other" && wfhReasonExplanation.trim().length < 3)))}
                  onClick={() => handleClock("clock-in")}
                >
                  {busy ? "Clocking in…" : "Choose location and Clock In"}
                </button>
              )}
            </div>
          </div>
        </div>,
        document.body,
      )}
      {clockOutOpen && createPortal(
        <div className="modal-overlay clock-in-location-overlay" role="presentation">
          <div ref={clockOutDialogRef} className="modal-box" role="dialog" aria-modal="true" aria-labelledby="clock-out-location-title" tabIndex={-1}>
            <h3 id="clock-out-location-title" style={{ marginBottom: 6 }}>Clock out</h3>
            <p className="muted" style={{ fontSize: 13, marginBottom: 14 }}>We’ll check your location before clocking you out.</p>
            {error && <div className="login-error" style={{ marginBottom: 10 }}>{error}</div>}
            {clockOutLocationStatus === "loading" && (
              <div className="muted" role="status" style={{ marginBottom: 14 }}>Getting and verifying your location…</div>
            )}
            {clockOutLocationStatus === "error" && (
              <div style={{ marginBottom: 14 }}>
                <div className="login-error" role="alert" style={{ marginBottom: 8 }}>{clockOutLocationError}</div>
                {showLocationInstructions && (
                  <p className="muted" style={{ fontSize: 12.5, marginBottom: 8 }}>
                    Allow Location in this site’s browser permissions, then retry.
                  </p>
                )}
                <button type="button" className="btn btn-sm btn-outline" onClick={checkClockOutLocation}>Retry location check</button>
              </div>
            )}
            {clockOutLocationStatus === "ready" && (
              <div
                role="status"
                style={{
                  background: clockOutLocation.office_configured && clockOutLocation.within_office
                    ? "var(--color-success-100)"
                    : "var(--color-warning-100)",
                  color: clockOutLocation.office_configured && clockOutLocation.within_office ? "#067647" : "#b54708",
                  fontSize: 13, borderRadius: 6, padding: "9px 12px", marginBottom: 14,
                }}
              >
                <div>
                  {clockOutLocation.office_configured
                    ? clockOutLocation.within_office ? "Your location was fetched. You are in the office." : "Your location was fetched. You are out of the office."
                    : "Your location was fetched, but no office geofence is configured."}
                </div>
                <div style={{ marginTop: 6 }}>
                  Your location is: {clockOutLocation.latitude.toFixed(5)}, {clockOutLocation.longitude.toFixed(5)}
                  {Number.isFinite(clockOutLocation.accuracy) && ` (accuracy ±${Math.round(clockOutLocation.accuracy)} m)`}
                  {" · "}
                  <a href={mapsUrl(clockOutLocation.latitude, clockOutLocation.longitude)} target="_blank" rel="noreferrer">View on map</a>
                </div>
              </div>
            )}
            {(clockOutLocationStatus === "ready" || clockOutLocationStatus === "error") && selfieRequired && (
              <div className="form-field">
                <label>Photo required by your company</label>
                <input ref={fileRef} type="file" accept="image/*" capture="user" onChange={(event) => setSelfie(event.target.files?.[0] || null)} />
              </div>
            )}
            <div className="form-actions">
              <button type="button" className="btn btn-outline" disabled={busy} onClick={() => setClockOutOpen(false)}>Cancel</button>
              {(clockOutLocationStatus === "ready" || clockOutLocationStatus === "error") && (
                <button type="button" className="btn btn-danger" disabled={busy || (selfieRequired && !selfie)} onClick={() => handleClock("clock-out")}>
                  {busy ? "Clocking out…" : clockOutLocationStatus === "error" ? "Clock Out without location" : "Clock Out"}
                </button>
              )}
            </div>
          </div>
        </div>,
        document.body,
      )}
    </div>
  );
}

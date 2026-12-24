import { useEffect, useMemo, useRef, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import client from "../api/client";
import Loader from "./Loader";
import ClockWidget from "./ClockWidget";
import DashboardTopWidgets from "./DashboardTopWidgets";
import DashboardAnnouncementSection from "./DashboardAnnouncementSection";
import DashboardAccordion, { DashboardSectionIcon } from "./DashboardAccordion";
import DashboardHeader from "./DashboardHeader";
import DashboardPendingRequests from "./DashboardPendingRequests";
import { buildAttendanceSummaryCsv } from "../utils/attendanceSummaryCsv";
import {
  addDays,
  attendanceMetrics,
  buildAttendanceTrend,
  dateKeys,
  dateRange,
  dateRangeError,
  dayRecordFor,
  formatMinutes,
  formatPercent,
  parseDateKey,
} from "../utils/attendanceDashboard";
import { fmtTime, localDateStr, setCompanyTimezone } from "../utils/attendanceTime";
import { sortAnnouncementsByPublication } from "../utils/officialAnnouncements.js";
import SmartTable from "./SmartTable";

const inputStyle = { border: "1px solid var(--color-border)", borderRadius: 8, padding: "8px 10px", background: "#fff" };
const todayKey = () => localDateStr();
function monthParts(date) {
  const parsed = parseDateKey(date);
  return { year: parsed.getUTCFullYear(), month: parsed.getUTCMonth() + 1 };
}

function formatDate(date, options = { day: "numeric", month: "short" }) {
  return parseDateKey(date).toLocaleDateString("en-IN", { ...options, timeZone: "UTC" });
}

function statusFor(employee, date, holidays, today = todayKey()) {
  const record = dayRecordFor(employee, date);
  if (employee?.approved_leave_dates?.includes(date)) return "On leave";
  if ((holidays || []).some((holiday) => holiday.holiday_date === date) || record?.status === "holiday") return "Holiday";
  if (record && (["present", "regularized", "half_day"].includes(record.status) || record.clock_in)) {
    return record.status === "half_day" ? "Half day" : "Present";
  }
  const weekday = parseDateKey(date).getUTCDay();
  const scheduled = (weekday >= 1 && weekday <= 5) || ["absent", "on_leave"].includes(record?.status);
  if (!scheduled) return "Non-working day";
  if (date === today && !record) return "Not clocked in";
  return date <= today ? "Absent" : "Scheduled";
}

function downloadAttendanceSummary(employees, dates, holidays, policy, range) {
  if (!employees.length) {
    window.alert("No attendance records are available for export.");
    return;
  }
  const csv = buildAttendanceSummaryCsv(employees, dates, holidays, policy, range);
  const url = window.URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `Attendance_Summary_${range.from}_to_${range.to}.csv`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => window.URL.revokeObjectURL(url), 1000);
}

function employeeLeaves(data) {
  const dates = new Set();
  for (const leave of data.leaves || []) {
    if (leave.status !== "approved") continue;
    let current = leave.start_date;
    while (current <= leave.end_date) {
      dates.add(current);
      current = addDays(current, 1);
    }
  }
  return [...dates];
}

function mergeCalendars(payloads, user) {
  const first = payloads[0] || {};
  const records = new Map();
  const holidays = new Map();
  const leaves = new Map();
  for (const payload of payloads) {
    for (const record of payload.records || []) records.set(record.work_date, record);
    for (const holiday of payload.holidays || []) holidays.set(holiday.holiday_date, holiday);
    for (const leave of payload.leaves || []) {
      const key = `${leave.start_date}-${leave.end_date}-${leave.status}`;
      leaves.set(key, leave);
    }
  }
  return {
    user: first.user || user,
    records: [...records.values()].sort((a, b) => a.work_date.localeCompare(b.work_date)),
    holidays: [...holidays.values()],
    leaves: [...leaves.values()],
  };
}

async function fetchMyCalendarRange(user, range) {
  const months = new Map();
  for (const date of dateKeys(range.from, range.to)) {
    const { year, month } = monthParts(date);
    months.set(`${year}-${month}`, { year, month });
  }
  const responses = await Promise.all(
    [...months.values()].map(({ year, month }) => (
      client.get("/attendance/my-calendar", { params: { year, month } })
    )),
  );
  return mergeCalendars(responses.map((response) => response.data), user);
}

async function fetchTeamCalendarRange(employee, range) {
  const months = new Map();
  for (const date of dateKeys(range.from, range.to)) {
    const { year, month } = monthParts(date);
    months.set(`${year}-${month}`, { year, month });
  }
  const responses = await Promise.all(
    [...months.values()].map(({ year, month }) => (
      client.get(`/attendance/team/${employee.id}/calendar`, { params: { year, month } })
    )),
  );
  return mergeCalendars(responses.map((response) => response.data), employee);
}

function normalizeEmployee(employee) {
  return {
    ...employee,
    records: employee.records || [],
    approved_leave_dates: employee.approved_leave_dates || [],
    is_demo_account: Boolean(employee.is_demo_account || employee.employee_code?.startsWith("DEMO-")),
  };
}

function statusClass(status) {
  if (status === "Present") return "dashboard-status present";
  if (status === "Holiday" || status === "Non-working day" || status === "On leave") return "dashboard-status neutral";
  if (status === "Scheduled" || status === "Not clocked in") return "dashboard-status scheduled";
  return "dashboard-status absent";
}

function MetricCard({ label, value, note, color = "blue" }) {
  return (
    <div className={`dashboard-metric dashboard-metric-${color}`}>
      <div className="dashboard-metric-icon" aria-hidden="true">
        {color === "green" ? "✓" : color === "orange" ? "◷" : color === "purple" ? "◉" : "▦"}
      </div>
      <div className="dashboard-metric-label">{label}</div>
      <div className="dashboard-metric-value">{value}</div>
      {note && <div className="dashboard-metric-note">{note}</div>}
    </div>
  );
}

function AttendanceChart({ trend, emptyMessage = "No attendance data is available for this period." }) {
  const chartData = trend.map((item) => ({
    ...item,
    label: formatDate(item.date, { day: "numeric", month: "short" }),
  }));

  if (!chartData.length || chartData.every((item) => item.checkIn === null && item.checkOut === null && item.attendancePct === null)) {
    return <div className="dashboard-chart-empty">{emptyMessage}</div>;
  }

  return (
    <div className="dashboard-chart" role="img" aria-label="Check-in, check-out and attendance trend">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={chartData} margin={{ top: 12, right: 10, bottom: 4, left: 2 }}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e7edf5" />
          <XAxis
            dataKey="label"
            tick={{ fontSize: 10, fill: "#667085" }}
            interval="preserveStartEnd"
            angle={-30}
            textAnchor="end"
            height={52}
            minTickGap={8}
            tickMargin={12}
          />
          <YAxis yAxisId="time" domain={[480, 1200]} tickFormatter={formatMinutes} tick={{ fontSize: 10, fill: "#667085" }} width={65} />
          <YAxis yAxisId="percent" orientation="right" domain={[0, 100]} tickFormatter={(value) => `${value}%`} tick={{ fontSize: 10, fill: "#667085" }} width={42} />
          <Tooltip
            labelFormatter={(label, payload) => payload?.[0]?.payload?.date ? formatDate(payload[0].payload.date, { weekday: "long", day: "numeric", month: "long" }) : label}
            formatter={(value, name) => [
              name === "Attendance" ? formatPercent(value) : formatMinutes(value),
              name,
            ]}
            contentStyle={{ borderRadius: 9, borderColor: "#e4e7ec", fontSize: 12 }}
          />
          <Line yAxisId="time" type="monotone" dataKey="checkIn" name="Check-in" stroke="#2f7cf6" strokeWidth={2.5} dot={{ r: 3 }} activeDot={{ r: 5 }} connectNulls />
          <Line yAxisId="time" type="monotone" dataKey="checkOut" name="Check-out" stroke="#12a361" strokeWidth={2.5} dot={{ r: 3 }} activeDot={{ r: 5 }} connectNulls />
          <Line yAxisId="percent" type="monotone" dataKey="attendancePct" name="Attendance" stroke="#f2650a" strokeWidth={1.75} strokeDasharray="5 4" dot={false} connectNulls />
        </LineChart>
      </ResponsiveContainer>
      <div className="dashboard-chart-legend">
        <span><i style={{ background: "#2f7cf6" }} />Check-in</span>
        <span><i style={{ background: "#12a361" }} />Check-out</span>
        <span><i style={{ background: "#f2650a" }} />Attendance %</span>
      </div>
    </div>
  );
}

function AttendanceRecordsTable({ employee, dates, holidays, title = "My Attendance Details", embedded = false }) {
  const rows = dates.slice().reverse().map((date) => ({
    date,
    record: dayRecordFor(employee, date),
    status: statusFor(employee, date, holidays, todayKey()),
  }));
  return (
    <div className={embedded ? "dashboard-attendance-table" : "card"}>
      <div className="card-title-row">
        {!embedded && <h3>{title}</h3>}
        <span className="muted" style={{ fontSize: 12 }}>{rows.length} date(s)</span>
      </div>
      <div className="table-wrap">
        <SmartTable className="data-table" tableId={embedded ? "employee-attendance-details" : "my-attendance-details"} searchAlways={embedded}>
          <thead><tr><th>Date</th><th>Day</th><th>Check-in</th><th>Check-out</th><th>Status</th></tr></thead>
          <tbody>
            {rows.length === 0 && <tr className="empty-row"><td colSpan={5}>No attendance records are available for this period.</td></tr>}
            {rows.map(({ date, record, status }) => (
              <tr key={date}>
                <td>{formatDate(date, { day: "numeric", month: "short", year: "numeric" })}</td>
                <td>{formatDate(date, { weekday: "long" })}</td>
                <td>{record?.clock_in ? fmtTime(record.clock_in) : "—"}</td>
                <td>{record?.clock_out ? fmtTime(record.clock_out) : "—"}</td>
                <td><span className={statusClass(status)}>{status}</span></td>
              </tr>
            ))}
          </tbody>
        </SmartTable>
      </div>
    </div>
  );
}

function DateRangeFilter({ draft, onChange, onApply, onReset, onExport, error, className = "" }) {
  return (
    <form
      className={`dashboard-date-range${className ? ` ${className}` : ""}`}
      onSubmit={(event) => {
        event.preventDefault();
        onApply();
      }}
    >
      <label className="dashboard-field">
        <span>From Date</span>
        <input type="date" value={draft.from} max={draft.to || undefined} onChange={(event) => onChange({ ...draft, from: event.target.value })} style={inputStyle} />
      </label>
      <label className="dashboard-field">
        <span>To Date</span>
        <input type="date" value={draft.to} min={draft.from || undefined} onChange={(event) => onChange({ ...draft, to: event.target.value })} style={inputStyle} />
      </label>
      <button type="submit" className="btn btn-sm btn-primary">Apply Filter</button>
      <button type="button" className="btn btn-sm btn-outline" onClick={onReset}>Reset</button>
      {onExport && (
        <button
          type="button"
          className="btn btn-sm btn-outline dashboard-date-range-export"
          onClick={onExport}
        >
          Export CSV
        </button>
      )}
      {error && <div className="dashboard-date-range-error" role="alert">{error}</div>}
    </form>
  );
}

function ProgressMetric({ label, value }) {
  const progress = value === null || value === undefined ? 0 : Math.max(0, Math.min(100, value));
  return (
    <div className="dashboard-progress-item">
      <div className="flex-between"><span>{label}</span><strong>{formatPercent(value)}</strong></div>
      <div className="dashboard-progress-track"><span style={{ width: `${progress}%` }} /></div>
    </div>
  );
}

function SummaryCards({ metrics, manager = false, absentToday = 0, totalEmployees = 0, assignedIn, assignedOut }) {
  if (manager) {
    return (
      <div className="dashboard-metric-grid">
        <MetricCard label="Total Employees" value={totalEmployees} note="In your attendance scope" />
        <MetricCard label="On-Time Check-In" value={formatPercent(metrics.onTimeCheckInPct)} note="Selected period" color="blue" />
        <MetricCard label="On-Time Check-Out" value={formatPercent(metrics.onTimeCheckOutPct)} note="Selected period" color="green" />
        <MetricCard label="Employees Absent" value={absentToday} note="Selected date" color="orange" />
      </div>
    );
  }
  return (
    <div className="dashboard-metric-grid employee">
      <MetricCard label="Average Check-In" value={formatMinutes(metrics.averageCheckIn)} note={`${formatPercent(metrics.onTimeCheckInPct)} on time · assigned ${assignedIn}`} />
      <MetricCard label="Average Check-Out" value={formatMinutes(metrics.averageCheckOut)} note={`${formatPercent(metrics.onTimeCheckOutPct)} on time · assigned ${assignedOut}`} color="green" />
      <MetricCard label="Overall Attendance" value={formatPercent(metrics.attendancePct)} note={`${metrics.presentDays} present · ${metrics.absentDays} absent · ${metrics.holidays} holidays`} color="purple" />
    </div>
  );
}

function EmployeeDetail({ employee, from, to, policy, onClose }) {
  const range = { from, to };
  const [payload, setPayload] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const attendanceTrendRef = useRef(null);
  const hasScrolledToDetails = useRef(false);

  useEffect(() => {
    let active = true;
    setPayload(null);
    setError("");
    setLoading(true);

    fetchTeamCalendarRange(employee, range)
      .then((data) => { if (active) setPayload(data); })
      .catch((err) => { if (active) setError(err?.response?.data?.message || "Could not load this employee's attendance."); })
      .finally(() => { if (active) setLoading(false); });

    return () => { active = false; };
  }, [employee, range.from, range.to]);

  useEffect(() => {
    if (loading || error || !payload || hasScrolledToDetails.current) return;
    hasScrolledToDetails.current = true;
    attendanceTrendRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [loading, error, payload]);

  if (loading) return <div className="card"><Loader /></div>;
  if (error) return <div className="login-error" role="alert">{error}</div>;
  if (!payload) return null;

  const detailEmployee = normalizeEmployee({
    ...employee,
    records: payload.records || [],
    approved_leave_dates: employeeLeaves(payload),
  });
  const holidays = payload.holidays || [];
  const dates = dateKeys(range.from, range.to);
  const metrics = attendanceMetrics([detailEmployee], dates, holidays, policy);
  const trend = buildAttendanceTrend([detailEmployee], dates, holidays, policy);

  return (
    <section className="dashboard-detail section-gap">
      <div className="dashboard-section-heading">
        <div><h2>{employee.full_name}</h2><p>{employee.employee_code} · {employee.department || "Unassigned"} · Individual attendance</p></div>
        <button className="btn btn-sm btn-outline" onClick={onClose}>Close details</button>
      </div>
      <div className="dashboard-detail-metrics">
        <MetricCard label="Attendance" value={formatPercent(metrics.attendancePct)} note={`${metrics.presentDays}/${metrics.eligibleDays} eligible days`} />
        <MetricCard label="On-Time Check-In" value={formatPercent(metrics.onTimeCheckInPct)} note="Assigned check-in schedule" />
        <MetricCard label="On-Time Check-Out" value={formatPercent(metrics.onTimeCheckOutPct)} note="Assigned check-out schedule" color="green" />
        <MetricCard label="Average Check-In" value={formatMinutes(metrics.averageCheckIn)} />
        <MetricCard label="Average Check-Out" value={formatMinutes(metrics.averageCheckOut)} color="green" />
      </div>
      <div ref={attendanceTrendRef} className="card manager-employee-attendance-trend">
        <div className="card-title-row"><div><h3>Attendance Trend</h3><span className="muted" style={{ fontSize: 12 }}>{formatDate(range.from)} – {formatDate(range.to)} · {formatPercent(metrics.attendancePct)} attendance</span></div></div>
        <AttendanceChart trend={trend} />
      </div>
      <AttendanceRecordsTable employee={detailEmployee} dates={dates} holidays={holidays} title={`${employee.full_name} Attendance Records`} />
    </section>
  );
}

function TeamAttendanceTable({ employees, dates, holidays, policy, selectedDate, search, teamFilter, statusFilter, onSelectEmployee }) {
  const rows = filterTeamEmployees(employees, selectedDate, holidays, search, teamFilter, statusFilter).map((employee) => {
    const metrics = attendanceMetrics([employee], dates, holidays, policy);
    const status = statusFor(employee, selectedDate, holidays, todayKey());
    return { employee, metrics, status };
  });

  return (
    <div className="card">
      <div className="card-title-row"><div><h3>Employee Attendance Details</h3><div className="muted" style={{ fontSize: 12, marginTop: 3 }}>Select an employee for attendance records within the selected date range</div></div></div>
      <div className="table-wrap">
        <SmartTable className="data-table">
          <thead><tr><th>Employee</th><th>Team</th><th>Avg. Check-In</th><th>Avg. Check-Out</th><th>On-Time In</th><th>On-Time Out</th><th>Status</th><th></th></tr></thead>
          <tbody>
            {rows.length === 0 && <tr className="empty-row"><td colSpan={8}>No employees match these filters.</td></tr>}
            {rows.map(({ employee, metrics, status }) => (
              <tr key={employee.id}>
                <td><strong>{employee.full_name}</strong><div className="muted" style={{ fontSize: 11 }}>{employee.employee_code}{employee.is_demo || employee.is_demo_account ? " · Demo" : ""}</div></td>
                <td>{employee.department || "Unassigned"}</td>
                <td>{formatMinutes(metrics.averageCheckIn)}</td>
                <td>{formatMinutes(metrics.averageCheckOut)}</td>
                <td>{formatPercent(metrics.onTimeCheckInPct)}</td>
                <td>{formatPercent(metrics.onTimeCheckOutPct)}</td>
                <td><span className={statusClass(status)}>{status}</span></td>
                <td><button type="button" className="btn btn-sm btn-outline" onClick={() => onSelectEmployee(employee)}>Details</button></td>
              </tr>
            ))}
          </tbody>
        </SmartTable>
      </div>
    </div>
  );
}

function filterTeamEmployees(employees, selectedDate, holidays, search, teamFilter, statusFilter) {
  return employees.filter((employee) => {
    const status = statusFor(employee, selectedDate, holidays, todayKey());
    return (
      (!teamFilter || (employee.department || "Unassigned") === teamFilter)
      && (!statusFilter || status.toLowerCase() === statusFilter.toLowerCase())
      && (!search || `${employee.full_name} ${employee.employee_code} ${employee.department}`.toLowerCase().includes(search.toLowerCase()))
    );
  });
}

function TeamSummaryTable({ employees, dates, holidays, policy }) {
  const teams = [...new Set(employees.map((employee) => employee.department || "Unassigned"))].sort();
  return (
    <div className="card">
      <div className="card-title-row"><h3>Team-Wise Attendance</h3></div>
      <div className="table-wrap dashboard-team-summary-wrap">
        <SmartTable className="data-table dashboard-team-summary-table">
          <colgroup>
            <col className="dashboard-team-summary-name" />
            <col className="dashboard-team-summary-count" />
            <col className="dashboard-team-summary-time" />
            <col className="dashboard-team-summary-time" />
          </colgroup>
          <thead><tr><th>Team</th><th>Employees</th><th>Avg. Check-In</th><th>Avg. Check-Out</th></tr></thead>
          <tbody>
            {teams.length === 0 && <tr className="empty-row"><td colSpan={4}>No team attendance is available.</td></tr>}
            {teams.map((team) => {
              const members = employees.filter((employee) => (employee.department || "Unassigned") === team);
              const metrics = attendanceMetrics(members, dates, holidays, policy);
              return (
                <tr key={team}>
                  <td><strong>{team}</strong></td><td>{members.length}</td>
                  <td>{formatMinutes(metrics.averageCheckIn)}</td><td>{formatMinutes(metrics.averageCheckOut)}</td>
                </tr>
              );
            })}
          </tbody>
        </SmartTable>
      </div>
    </div>
  );
}

function ManagerDashboard({ user, summary, summaryLoading, summaryError, pendingRequests }) {
  const defaultRange = useMemo(() => dateRange("monthly", todayKey()), []);
  const [draftRange, setDraftRange] = useState(defaultRange);
  const [range, setRange] = useState(defaultRange);
  const [rangeError, setRangeError] = useState("");
  const selectedDate = todayKey();
  const [teamFilter, setTeamFilter] = useState("");
  const [overviewScope, setOverviewScope] = useState("team");
  const [personalOverview, setPersonalOverview] = useState(null);
  const [personalOverviewLoading, setPersonalOverviewLoading] = useState(false);
  const [personalOverviewError, setPersonalOverviewError] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [selectedEmployee, setSelectedEmployee] = useState(null);
  const [response, setResponse] = useState(null);
  const [policy, setPolicy] = useState({ official_check_in: "09:30", official_check_out: "18:30", attendance_buffer_minutes: 10 });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    client.get("/attendance/team/analytics", { params: range })
      .then(({ data }) => {
        if (!active) return;
        if (data.company_timezone) setCompanyTimezone(data.company_timezone);
        if (data.policy) setPolicy(data.policy);
        const employees = (data.employees || []).map(normalizeEmployee);
        setResponse({ ...data, employees });
      })
      .catch((err) => {
        if (active) setError(err?.response?.data?.message || "Could not load team attendance analytics.");
      })
      .finally(() => { if (active) setLoading(false); });

    return () => { active = false; };
  }, [range.from, range.to]);

  useEffect(() => {
    if (overviewScope !== "mine") return undefined;
    let active = true;
    setPersonalOverviewLoading(true);
    setPersonalOverviewError("");
    fetchMyCalendarRange(user, range)
      .then((calendar) => {
        if (!active) return;
        const employee = normalizeEmployee({
          ...user,
          ...(calendar.user || {}),
          records: (calendar.records || []).filter(
            (record) => record.work_date >= range.from && record.work_date <= range.to
          ),
          approved_leave_dates: employeeLeaves(calendar),
        });
        setPersonalOverview({ employee, holidays: calendar.holidays || [] });
      })
      .catch((err) => {
        if (active) {
          setPersonalOverviewError(err?.response?.data?.message || "Could not load your attendance overview.");
        }
      })
      .finally(() => { if (active) setPersonalOverviewLoading(false); });
    return () => { active = false; };
  }, [user, range.from, range.to, overviewScope]);

  const applyRange = () => {
    const validationError = dateRangeError(draftRange.from, draftRange.to);
    setRangeError(validationError);
    if (!validationError) setRange({ ...draftRange });
  };

  const resetRange = () => {
    const nextRange = dateRange("monthly", todayKey());
    setDraftRange(nextRange);
    setRange(nextRange);
    setRangeError("");
  };

  const allEmployees = response?.employees || [];
  const teams = [...new Set(allEmployees.map((employee) => employee.department || "Unassigned"))].sort();
  const employees = allEmployees.filter((employee) => !teamFilter || (employee.department || "Unassigned") === teamFilter);
  const changeTeamFilter = (value) => {
    setTeamFilter(value);
    setOverviewScope("team");
  };
  const dates = dateKeys(range.from, range.to);
  const holidays = response?.holidays || [];
  const metrics = attendanceMetrics(employees, dates, holidays, policy);
  const trend = buildAttendanceTrend(employees, dates, holidays, policy);
  const exportEmployees = filterTeamEmployees(allEmployees, selectedDate, holidays, "", teamFilter, statusFilter);
  const absentSelectedDate = selectedDate > todayKey()
    ? 0
    : employees.filter((employee) => statusFor(employee, selectedDate, holidays, todayKey()) === "Absent").length;
  const overviewEmployees = overviewScope === "mine"
    ? (personalOverview?.employee ? [personalOverview.employee] : [])
    : employees;
  const overviewHolidays = overviewScope === "mine" ? personalOverview?.holidays || [] : holidays;
  const overviewMetrics = attendanceMetrics(overviewEmployees, dates, overviewHolidays, policy);
  const overviewTrend = buildAttendanceTrend(overviewEmployees, dates, overviewHolidays, policy);
  const overviewAttendanceLabel = overviewScope === "mine" && (personalOverviewLoading || personalOverviewError)
    ? "—"
    : formatPercent(overviewMetrics.attendancePct);

  return (
    <div className="attendance-dashboard">
      <DashboardHeader
        user={user}
        shiftLabel={`${policy.official_check_in} – ${policy.official_check_out}`}
      />
      <DashboardTopWidgets
        summary={summary}
        loading={summaryLoading}
        error={summaryError}
        userId={user.id}
        pendingRequests={pendingRequests}
      />

      {error && <div className="login-error" role="alert">{error}</div>}
      {loading ? <Loader /> : response && (
        <>
          <DashboardAccordion
            id="manager-attendance-stats"
            title="Attendance Stats"
            icon={<DashboardSectionIcon type="stats" />}
          >
            <SummaryCards manager totalEmployees={employees.length} metrics={metrics} absentToday={absentSelectedDate} />
            <DateRangeFilter
              draft={draftRange}
              onChange={setDraftRange}
              onApply={applyRange}
              onReset={resetRange}
              onExport={() => downloadAttendanceSummary(exportEmployees, dates, holidays, policy, range)}
              error={rangeError}
              className="dashboard-aligned-date-range"
            />
            <div className="card dashboard-analytics-card">
              <div className="card-title-row dashboard-analytics-header">
                <div><h3>{overviewScope === "mine" ? "My Attendance Overview" : "Team Attendance Overview"}</h3><div className="muted" style={{ fontSize: 12, marginTop: 3 }}>{formatDate(range.from, { day: "numeric", month: "short" })} – {formatDate(range.to, { day: "numeric", month: "short", year: "numeric" })} · Attendance {overviewAttendanceLabel}</div></div>
                <div className="dashboard-controls">
                  <select
                    value={overviewScope === "mine" ? "__my_attendance__" : teamFilter}
                    onChange={(event) => {
                      if (event.target.value === "__my_attendance__") {
                        setOverviewScope("mine");
                      } else {
                        changeTeamFilter(event.target.value);
                      }
                    }}
                    aria-label="Attendance overview"
                    style={inputStyle}
                  >
                    <option value="">All teams</option>
                    {teams.map((team) => <option key={team} value={team}>{team}</option>)}
                    <option value="__my_attendance__">My attendance</option>
                  </select>
                </div>
              </div>
              {overviewScope === "mine" && personalOverviewLoading ? (
                <Loader label="Loading your attendance overview..." />
              ) : overviewScope === "mine" && personalOverviewError ? (
                <div className="login-error" role="alert">{personalOverviewError}</div>
              ) : (
                <AttendanceChart
                  trend={overviewTrend}
                  emptyMessage={overviewScope === "mine" ? "No personal attendance data is available for this period." : undefined}
                />
              )}
            </div>
            <div className="two-col dashboard-table-row">
              <TeamSummaryTable employees={allEmployees} dates={dates} holidays={holidays} policy={policy} />
              <div className="card dashboard-period-summary">
                <div className="card-title-row"><h3>Period Summary</h3></div>
                <ProgressMetric label="Overall attendance" value={metrics.attendancePct} />
                <ProgressMetric label="On-time check-in" value={metrics.onTimeCheckInPct} />
                <ProgressMetric label="On-time check-out" value={metrics.onTimeCheckOutPct} />
                <div className="muted" style={{ fontSize: 11, marginTop: 14 }}>
                  {metrics.eligibleDays} eligible employee-days · {metrics.totalDays} calendar days. Holidays and approved leave are excluded.
                </div>
              </div>
            </div>
          </DashboardAccordion>
          <DashboardAccordion
            id="manager-attendance-details"
            title="Team Attendance Details"
            icon={<DashboardSectionIcon type="details" />}
          >
            <div className="dashboard-filter-row">
              <label className="dashboard-field"><span>Team</span><select value={teamFilter} onChange={(event) => changeTeamFilter(event.target.value)} style={inputStyle}><option value="">All teams</option>{teams.map((team) => <option key={team} value={team}>{team}</option>)}</select></label>
              <label className="dashboard-field"><span>Status on selected date</span><select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)} style={inputStyle}><option value="">All statuses</option>{["Present", "Absent", "On leave", "Holiday", "Non-working day", "Scheduled", "Not clocked in"].map((status) => <option key={status} value={status}>{status}</option>)}</select></label>
            </div>
            <TeamAttendanceTable
              employees={allEmployees}
              dates={dates}
              holidays={holidays}
              policy={policy}
              selectedDate={selectedDate}
              search=""
              teamFilter={teamFilter}
              statusFilter={statusFilter}
              onSelectEmployee={setSelectedEmployee}
            />
            {selectedEmployee && (
              <EmployeeDetail
                key={`${selectedEmployee.id}-${range.from}-${range.to}`}
                employee={selectedEmployee}
                from={range.from}
                to={range.to}
                policy={policy}
                onClose={() => setSelectedEmployee(null)}
              />
            )}
          </DashboardAccordion>
        </>
      )}
    </div>
  );
}

function EmployeeDashboard({ user }) {
  const defaultRange = useMemo(() => dateRange("monthly", todayKey()), []);
  const [draftRange, setDraftRange] = useState(defaultRange);
  const [range, setRange] = useState(defaultRange);
  const [rangeError, setRangeError] = useState("");
  const [calendar, setCalendar] = useState(null);
  const [announcements, setAnnouncements] = useState([]);
  const [announcementLoading, setAnnouncementLoading] = useState(true);
  const [announcementError, setAnnouncementError] = useState("");
  const [announcementRefresh, setAnnouncementRefresh] = useState(0);
  const [policy, setPolicy] = useState({ official_check_in: "09:30", official_check_out: "18:30", attendance_buffer_minutes: 10 });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    Promise.all([
      fetchMyCalendarRange(user, range),
      client.get("/attendance/policy"),
    ])
      .then(([data, policyResponse]) => {
        if (!active) return;
        const currentPolicy = policyResponse.data;
        setPolicy(currentPolicy);
        if (currentPolicy.company_timezone) setCompanyTimezone(currentPolicy.company_timezone);
        const employee = normalizeEmployee({
          id: user.id,
          employee_code: user.employee_code,
          full_name: user.full_name,
          designation: user.designation,
          department: user.department,
          records: (data.records || []).filter((record) => record.work_date >= range.from && record.work_date <= range.to),
          approved_leave_dates: employeeLeaves(data),
        });
        setCalendar({ ...data, employee });
      })
      .catch((err) => { if (active) setError(err?.response?.data?.message || "Could not load your attendance."); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [user, range.from, range.to]);

  useEffect(() => {
    let active = true;
    setAnnouncementLoading(true);
    setAnnouncementError("");
    Promise.all([
      client.get("/announcements", { params: { scope: "visible" } }),
      client.get("/polls", { params: { scope: "visible" } }),
    ])
      .then(([announcementResponse, pollResponse]) => {
        if (!active) return;
        const polls = (Array.isArray(pollResponse.data) ? pollResponse.data : [])
          .filter((poll) => poll.status === "active")
          .map((poll) => ({
            ...poll,
            kind: "poll",
            message: poll.description?.trim() || "Share your response in the company poll.",
            priority: "normal",
            publish_at: poll.published_at || poll.created_at,
            expires_at: poll.end_at,
          }));
        const items = [
          ...(Array.isArray(announcementResponse.data) ? announcementResponse.data : []),
          ...polls,
        ];
        setAnnouncements(sortAnnouncementsByPublication(items));
      })
      .catch((err) => {
        if (active) setAnnouncementError(err?.response?.data?.message || "Could not load announcements.");
      })
      .finally(() => {
        if (active) setAnnouncementLoading(false);
      });
    return () => { active = false; };
  }, [user.id, announcementRefresh]);

  const applyRange = () => {
    const validationError = dateRangeError(draftRange.from, draftRange.to);
    setRangeError(validationError);
    if (!validationError) setRange({ ...draftRange });
  };

  const resetRange = () => {
    const nextRange = dateRange("monthly", todayKey());
    setDraftRange(nextRange);
    setRange(nextRange);
    setRangeError("");
  };

  const employee = calendar?.employee;
  const dates = dateKeys(range.from, range.to);
  const holidays = calendar?.holidays || [];
  const metrics = attendanceMetrics(employee ? [employee] : [], dates, holidays, policy);
  const trend = buildAttendanceTrend(employee ? [employee] : [], dates, holidays, policy);

  return (
    <div className="attendance-dashboard employee-dashboard">
      <DashboardHeader
        user={user}
        identity={employee || user}
        department={calendar?.user?.department || user.department}
        shiftLabel={calendar
          ? `${policy.official_check_in || "—"} – ${policy.official_check_out || "—"}`
          : "Shift timings loading"}
      />

      {error && <div className="login-error" role="alert">{error}</div>}
      {!employee && loading ? <Loader /> : employee && (
        <>
          <ClockWidget presentation="employee-dashboard" />

          <DashboardAnnouncementSection
            id="employee-announcements"
            announcements={announcements}
            loading={announcementLoading}
            error={announcementError}
            userId={user.id}
            showAll
            showAllPriorities
            onOpen={() => setAnnouncementRefresh((current) => current + 1)}
          />

          <DashboardAccordion
            id="employee-attendance-stats"
            title="Attendance Stats"
            icon={<DashboardSectionIcon type="stats" />}
            contentClassName="dashboard-attendance-stats-content"
          >
            <SummaryCards
              metrics={metrics}
              assignedIn={formatMinutes(Number(policy.official_check_in.split(":")[0]) * 60 + Number(policy.official_check_in.split(":")[1]))}
              assignedOut={formatMinutes(Number(policy.official_check_out.split(":")[0]) * 60 + Number(policy.official_check_out.split(":")[1]))}
            />
            <div className="dashboard-working-summary">
              <span><strong>{metrics.eligibleDays}</strong> eligible working days</span>
              <span><strong>{metrics.totalDays}</strong> days in selected period</span>
              <span><strong>{metrics.holidays}</strong> holidays / non-working dates</span>
              <span><strong>{metrics.presentDays}</strong> present</span>
              <span><strong>{metrics.absentDays}</strong> absent</span>
            </div>
            <DateRangeFilter
              draft={draftRange}
              onChange={setDraftRange}
              onApply={applyRange}
              onReset={resetRange}
              onExport={() => downloadAttendanceSummary([employee], dates, holidays, policy, range)}
              error={rangeError}
              className="dashboard-aligned-date-range"
            />
            <div className="card">
              <div className="card-title-row">
                <div><h3>Attendance Trend</h3><div className="muted" style={{ fontSize: 12, marginTop: 3 }}>{formatDate(range.from)} – {formatDate(range.to)}</div></div>
              </div>
              <AttendanceChart trend={trend} />
              <div className="dashboard-progress-list">
                <ProgressMetric label="Overall attendance" value={metrics.attendancePct} />
                <ProgressMetric label="On-time check-in" value={metrics.onTimeCheckInPct} />
                <ProgressMetric label="On-time check-out" value={metrics.onTimeCheckOutPct} />
              </div>
              <div className="muted" style={{ fontSize: 11, marginTop: 10 }}>Rates use eligible scheduled workdays. Holidays and approved leave are excluded; missing punches are not on time.</div>
            </div>
          </DashboardAccordion>

          <DashboardAccordion
            id="employee-attendance-details"
            title="My Attendance Details"
            icon={<DashboardSectionIcon type="details" />}
          >
            <AttendanceRecordsTable employee={employee} dates={dates} holidays={holidays} embedded />
          </DashboardAccordion>
        </>
      )}
    </div>
  );
}

export default function AttendanceDashboard({
  user,
  manager,
  summary,
  summaryLoading,
  summaryError,
  pendingRequests,
}) {
  return manager
    ? <ManagerDashboard user={user} summary={summary} summaryLoading={summaryLoading} summaryError={summaryError} pendingRequests={pendingRequests} />
    : <EmployeeDashboard user={user} />;
}

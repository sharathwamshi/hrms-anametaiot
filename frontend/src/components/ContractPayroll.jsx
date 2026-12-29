import { useCallback, useEffect, useMemo, useState } from "react";
import client from "../api/client";
import Badge from "./Badge";
import Loader from "./Loader";
import SmartTable from "./SmartTable";
import { downloadFile } from "../utils/download";
import { PAYROLL_COMPANY_LABELS } from "../config/companies";

const MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const PUBLISHED = ["published", "updated", "paid"];
const DAY_FIELDS = ["working_days", "days_worked", "paid_days", "lop_days"];
const money = (value) => (value == null ? "—" : `₹${Number(value).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`);
const OPTIONAL_EARNING_NAMES = new Set(["bonus", "incentives", "last month arrears"]);
const dayInput = { width: 62, padding: "6px 6px", border: "1px solid var(--color-border)", borderRadius: 6 };

function optionalEarningsSummary(payslip) {
  return (payslip?.earnings || [])
    .filter((item) => OPTIONAL_EARNING_NAMES.has(String(item.name || "").trim().toLowerCase()))
    .map((item) => `${item.name}: ${money(item.amount)}`)
    .join(" · ");
}

function previousMonth() {
  const now = new Date();
  return now.getMonth() === 0 ? { month: 12, year: now.getFullYear() - 1 } : { month: now.getMonth(), year: now.getFullYear() };
}

function asNumber(value) {
  if (value === "" || value == null) return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : value;
}

/**
 * Contract Payroll — contract users have no attendance, so their month is entered here
 * (typed in, or imported from the Excel template), turned into DRAFT payslips with a PDF,
 * checked, and published by hand. Nothing here runs automatically, and published payslips
 * are never changed from this screen (use Payslip Management's revision flow instead).
 * Managers see only the contract users who report to them.
 */
export default function ContractPayroll({
  isManager = false,
  initialMonth,
  initialYear,
}) {
  const initial = previousMonth();
  const hasInitialPeriod = Number.isInteger(Number(initialMonth))
    && Number(initialMonth) >= 1
    && Number(initialMonth) <= 12
    && Number.isInteger(Number(initialYear))
    && Number(initialYear) >= 2000
    && Number(initialYear) <= 2200;
  const [month, setMonth] = useState(hasInitialPeriod ? Number(initialMonth) : initial.month);
  const [year, setYear] = useState(hasInitialPeriod ? Number(initialYear) : initial.year);
  const [company, setCompany] = useState("");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [edits, setEdits] = useState({});
  const [selected, setSelected] = useState(new Set());
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState(null);
  const [rowErrors, setRowErrors] = useState({});
  const [importState, setImportState] = useState(null); // { file, preview, error }
  const [fillDays, setFillDays] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const { data: payload } = await client.get("/payroll/contract", {
        params: { month, year, ...(company ? { company } : {}) },
      });
      setData(payload);
      setEdits({});
      setRowErrors({});
      setSelected(new Set());
    } catch (err) {
      setError(err?.response?.data?.message || "Could not load contract payroll.");
    } finally {
      setLoading(false);
    }
  }, [month, year, company]);

  useEffect(() => { load(); }, [load]);

  const rows = useMemo(() => data?.rows || [], [data]);
  const isLocked = (row) => PUBLISHED.includes(row.payslip?.status);
  const valueFor = (row, field) => {
    if (edits[row.user_id] && field in edits[row.user_id]) return edits[row.user_id][field];
    const stored = row.days?.[field];
    return stored == null ? "" : stored;
  };
  const setField = (row, field, value) => {
    setEdits((current) => ({ ...current, [row.user_id]: { ...(current[row.user_id] || {}), [field]: value } }));
    setRowErrors((current) => ({ ...current, [row.user_id]: undefined }));
  };
  const dirtyIds = Object.keys(edits).map(Number);

  const toggle = (id) => setSelected((current) => {
    const next = new Set(current);
    if (next.has(id)) next.delete(id); else next.add(id);
    return next;
  });
  const allIds = rows.map((row) => row.user_id);
  const allSelected = allIds.length > 0 && allIds.every((id) => selected.has(id));

  const fillBlankWorkingDays = () => {
    const value = asNumber(fillDays);
    if (value === null || typeof value !== "number") return;
    setEdits((current) => {
      const next = { ...current };
      rows.forEach((row) => {
        if (isLocked(row) || valueFor(row, "working_days") !== "") return;
        next[row.user_id] = { ...(next[row.user_id] || {}), working_days: value };
        if (valueFor(row, "days_worked") === "") next[row.user_id].days_worked = value;
      });
      return next;
    });
  };

  const saveDays = async () => {
    if (!dirtyIds.length) return;
    setBusy("save");
    setError("");
    setNotice(null);
    const payloadRows = dirtyIds.map((id) => {
      const row = rows.find((item) => item.user_id === id);
      const out = { user_id: id, note: valueFor(row, "note") };
      DAY_FIELDS.forEach((field) => {
        const value = valueFor(row, field);
        // Paid / LOP left blank → the server works them out from the other two.
        out[field] = asNumber(value);
      });
      if (!(edits[id] && ("paid_days" in edits[id]))) {
        if (edits[id] && ("days_worked" in edits[id] || "working_days" in edits[id])) out.paid_days = null;
      }
      if (!(edits[id] && ("lop_days" in edits[id]))) {
        if (edits[id] && ("days_worked" in edits[id] || "working_days" in edits[id] || "paid_days" in edits[id])) out.lop_days = null;
      }
      return out;
    });
    try {
      const { data: result } = await client.put("/payroll/contract/days", { month, year, rows: payloadRows });
      setNotice({ kind: "note", text: result.message });
      await load();
    } catch (err) {
      const errors = err?.response?.data?.errors || [];
      const byUser = {};
      errors.forEach((item) => {
        const index = (item.row || 1) - 1;
        const id = payloadRows[index]?.user_id;
        if (id) byUser[id] = item.message;
      });
      setRowErrors(byUser);
      setError(err?.response?.data?.message || "Could not save the days.");
    } finally {
      setBusy("");
    }
  };

  const generate = async () => {
    const ids = selected.size ? [...selected] : null;
    setBusy("generate");
    setError("");
    setNotice(null);
    try {
      const { data: result } = await client.post("/payroll/contract/generate", {
        month, year, ...(ids ? { user_ids: ids } : company ? { company } : {}),
      });
      setNotice({ kind: result.skipped?.length ? "warn" : "note", text: result.message, skipped: result.skipped });
      await load();
    } catch (err) {
      setError(err?.response?.data?.message || "Could not generate the draft payslips.");
    } finally {
      setBusy("");
    }
  };

  const publish = async () => {
    const ids = rows.filter((row) => selected.has(row.user_id) && row.payslip?.status === "draft").map((row) => row.payslip.id);
    if (!ids.length) {
      setError("Select one or more rows that have a draft payslip.");
      return;
    }
    setBusy("publish");
    setError("");
    setNotice(null);
    try {
      const { data: result } = await client.post("/payroll/contract/publish", { payslip_ids: ids });
      setNotice({ kind: result.skipped?.length ? "warn" : "note", text: result.message, skipped: result.skipped });
      await load();
    } catch (err) {
      setError(err?.response?.data?.message || "Could not publish.");
    } finally {
      setBusy("");
    }
  };

  const downloadTemplate = async () => {
    setError("");
    try {
      await downloadFile("/payroll/contract/template.xlsx", `Contract_Days_${year}_${String(month).padStart(2, "0")}.xlsx`,
        { month, year, ...(company ? { company } : {}) });
    } catch (err) {
      setError(err.message || "Could not download the template.");
    }
  };

  const openPdf = async (row) => {
    setError("");
    try {
      const { data: blob } = await client.get(`/payroll/payslips/${row.payslip.id}/pdf`, { responseType: "blob" });
      const url = URL.createObjectURL(blob);
      window.open(url, "_blank", "noopener");
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (err) {
      setError(err?.response?.data?.message || "Could not open the payslip PDF.");
    }
  };

  const previewImport = async (file) => {
    setImportState({ file, preview: null, error: "", loading: true });
    const form = new FormData();
    form.append("file", file);
    form.append("month", String(month));
    form.append("year", String(year));
    try {
      const { data: preview } = await client.post("/payroll/contract/import", form, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setImportState({ file, preview, error: "", loading: false });
    } catch (err) {
      setImportState({ file, preview: null, error: err?.response?.data?.message || "Could not read that file.", loading: false });
    }
  };

  const confirmImport = async () => {
    const preview = importState?.preview;
    if (!preview?.valid) return;
    setBusy("import");
    try {
      const { data: result } = await client.put("/payroll/contract/days", {
        month, year, source: "import",
        rows: preview.rows.map((row) => ({
          user_id: row.user_id, working_days: row.working_days, days_worked: row.days_worked,
          paid_days: row.paid_days, lop_days: row.lop_days, note: row.note,
        })),
      });
      setImportState(null);
      setNotice({ kind: "note", text: `Imported: ${result.message}` });
      await load();
    } catch (err) {
      setImportState((current) => ({ ...current, error: err?.response?.data?.message || "Could not save the imported days." }));
    } finally {
      setBusy("");
    }
  };

  const summary = data?.summary;
  const selectedDrafts = rows.filter((row) => selected.has(row.user_id) && row.payslip?.status === "draft").length;

  return (
    <div className="card section-gap contract-payroll">
      <div className="card-title-row" style={{ alignItems: "flex-start" }}>
        <div>
          <h3>Contract Payroll</h3>
          <p className="muted" style={{ fontSize: 12.5, margin: "4px 0 0", maxWidth: 720 }}>
            Contract users have no attendance. Enter each person's days for the month (or import them from Excel),
            generate draft payslips, check the PDFs, then publish. Nothing is published automatically, and they are
            not part of the regular Generate Payslips run.
            {isManager ? " You see the contract users who report to you." : ""}
          </p>
        </div>
      </div>

      <div style={{ display: "flex", gap: 10, alignItems: "flex-end", flexWrap: "wrap", marginBottom: 12 }}>
        <div className="form-field" style={{ marginBottom: 0 }}>
          <label htmlFor="cp-month">Month</label>
          <select id="cp-month" value={month} onChange={(e) => setMonth(Number(e.target.value))}>
            {MONTH_NAMES.map((name, index) => <option key={name} value={index + 1}>{name}</option>)}
          </select>
        </div>
        <div className="form-field" style={{ marginBottom: 0 }}>
          <label htmlFor="cp-year">Year</label>
          <input id="cp-year" type="number" value={year} style={{ width: 100 }} onChange={(e) => setYear(Number(e.target.value))} />
        </div>
        <div className="form-field" style={{ marginBottom: 0 }}>
          <label htmlFor="cp-company">Company</label>
          <select id="cp-company" value={company} onChange={(e) => setCompany(e.target.value)}>
            <option value="">All companies</option>
            {(data?.companies || []).map((name) => <option key={name} value={name}>{PAYROLL_COMPANY_LABELS[name] || name}</option>)}
          </select>
        </div>
        <div style={{ flex: 1 }} />
        <button type="button" className="btn btn-outline btn-sm" onClick={downloadTemplate}>Download Excel template</button>
        <label className="btn btn-outline btn-sm" style={{ cursor: "pointer", marginBottom: 0 }}>
          Import Excel
          <input type="file" accept=".xlsx" hidden onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) previewImport(f); }} />
        </label>
      </div>

      {summary && (
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
          <span className="chip blue">{summary.people} contract user{summary.people === 1 ? "" : "s"}</span>
          <span className="chip green">{summary.days_entered} with days entered</span>
          <span className="chip orange">{summary.drafts} draft{summary.drafts === 1 ? "" : "s"}</span>
          <span className="chip purple">{summary.published} published</span>
          {summary.needs_setup > 0 && <span className="chip red">{summary.needs_setup} need setup</span>}
          {data?.days_in_month && <span className="muted" style={{ fontSize: 12, alignSelf: "center" }}>{data.days_in_month} days in {MONTH_NAMES[month - 1]} {year}</span>}
        </div>
      )}

      {error && <div className="login-error" role="alert">{error}</div>}
      {notice && (
        <div className={`callout ${notice.kind}`} role="status" style={{ marginBottom: 12 }}>
          {notice.text}
          {notice.skipped?.length > 0 && (
            <ul style={{ margin: "6px 0 0" }}>
              {notice.skipped.map((item, index) => (
                <li key={`${item.user_id || item.payslip_id}-${index}`}>
                  {item.full_name ? `${item.full_name}${item.employee_code ? ` (${item.employee_code})` : ""}: ` : ""}{item.reason}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {loading ? <Loader label="Loading contract payroll..." /> : rows.length === 0 ? (
        <p className="muted">
          {isManager ? "No active contract users report to you." : "No active contract users for this filter."}
        </p>
      ) : (
        <>
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", marginBottom: 10 }}>
            <input type="number" min="0" max="31" step="0.5" placeholder="e.g. 22" value={fillDays}
              onChange={(e) => setFillDays(e.target.value)} style={{ ...dayInput, width: 90 }} aria-label="Working days to fill" />
            <button type="button" className="btn btn-outline btn-sm" onClick={fillBlankWorkingDays} disabled={fillDays === ""}>
              Fill blank rows
            </button>
            <span className="muted" style={{ fontSize: 12 }}>Paid days default to days worked; LOP to working − paid.</span>
            <div style={{ flex: 1 }} />
            <button type="button" className="btn btn-primary btn-sm" disabled={!dirtyIds.length || !!busy} onClick={saveDays}>
              {busy === "save" ? "Saving…" : `Save days${dirtyIds.length ? ` (${dirtyIds.length})` : ""}`}
            </button>
            <button type="button" className="btn btn-outline btn-sm" disabled={!!busy || dirtyIds.length > 0} onClick={generate}
              title={dirtyIds.length ? "Save your changes first" : ""}>
              {busy === "generate" ? "Generating…" : selected.size ? `Generate drafts (${selected.size})` : "Generate drafts"}
            </button>
            <button type="button" className="btn btn-outline btn-sm" disabled={!!busy || !selectedDrafts} onClick={publish}>
              {busy === "publish" ? "Publishing…" : `Publish selected${selectedDrafts ? ` (${selectedDrafts})` : ""}`}
            </button>
          </div>

          <div className="table-wrap">
            <SmartTable className="data-table" plain exportName={`Contract_Payroll_${year}_${String(month).padStart(2, "0")}`}>
              <thead>
                <tr>
                  <th><input type="checkbox" aria-label="Select all" checked={allSelected}
                    onChange={() => setSelected(allSelected ? new Set() : new Set(allIds))} /></th>
                  <th>Contract user</th>
                  <th>Company / Vendor</th>
                  <th>Working days</th>
                  <th>Days worked</th>
                  <th>Paid days</th>
                  <th>LOP days</th>
                  <th>Note</th>
                  <th>Payslip</th>
                  <th>Net pay</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => {
                  const locked = isLocked(row);
                  const dirty = !!edits[row.user_id];
                  return (
                    <tr key={row.user_id} style={dirty ? { background: "var(--chip-amber-bg)" } : undefined}>
                      <td><input type="checkbox" aria-label={`Select ${row.full_name}`} checked={selected.has(row.user_id)} onChange={() => toggle(row.user_id)} /></td>
                      <td>
                        {row.full_name}
                        <small>{row.employee_code}{!isManager && row.manager_name ? ` · ${row.manager_name}` : ""}</small>
                        {row.structure_problem && <small style={{ color: "var(--color-danger, #c0392b)" }}>{row.structure_problem}</small>}
                        {rowErrors[row.user_id] && <small style={{ color: "var(--color-danger, #c0392b)" }} role="alert">{rowErrors[row.user_id]}</small>}
                      </td>
                      <td>{PAYROLL_COMPANY_LABELS[row.company_name] || row.company_name || "—"}<small>{row.vendor_name || ""}</small></td>
                      {DAY_FIELDS.map((field) => (
                        <td key={field}>
                          <input type="number" min="0" max="31" step="0.5" style={dayInput} disabled={locked}
                            aria-label={`${field.replace(/_/g, " ")} for ${row.full_name}`}
                            placeholder={field === "paid_days" || field === "lop_days" ? "auto" : ""}
                            value={valueFor(row, field)} onChange={(e) => setField(row, field, e.target.value)} />
                        </td>
                      ))}
                      <td>
                        <input type="text" maxLength={255} style={{ ...dayInput, width: 130 }} disabled={locked}
                          aria-label={`Note for ${row.full_name}`} value={valueFor(row, "note")}
                          onChange={(e) => setField(row, "note", e.target.value)} />
                      </td>
                      <td>{row.payslip ? <Badge status={row.payslip.status} /> : <span className="muted">—</span>}</td>
                      <td>
                        {row.payslip ? money(row.payslip.net_pay) : "—"}
                        {optionalEarningsSummary(row.payslip) && (
                          <small className="payslip-component-rate">
                            {optionalEarningsSummary(row.payslip)}
                          </small>
                        )}
                      </td>
                      <td>{row.payslip?.has_pdf && <button type="button" className="btn btn-outline btn-sm" onClick={() => openPdf(row)}>PDF</button>}</td>
                    </tr>
                  );
                })}
              </tbody>
            </SmartTable>
          </div>
          <p className="muted" style={{ fontSize: 12, marginTop: 8 }}>
            Rows with a published payslip are locked. To correct one, use Payslip Management — it keeps a revision.
          </p>
        </>
      )}

      {importState && (
        <div className="modal-overlay" onClick={() => busy !== "import" && setImportState(null)}>
          <div className="modal-box" style={{ width: 860, maxWidth: "95vw" }} onClick={(e) => e.stopPropagation()}>
            <h3 style={{ marginBottom: 4 }}>Import days — {MONTH_NAMES[month - 1]} {year}</h3>
            <p className="muted" style={{ fontSize: 12.5, marginBottom: 12 }}>{importState.file?.name}</p>
            {importState.loading && <Loader label="Checking the file..." />}
            {importState.error && <div className="login-error" role="alert">{importState.error}</div>}
            {importState.preview && (
              <>
                <div className={`callout ${importState.preview.valid ? "note" : "warn"}`} style={{ marginBottom: 10 }}>
                  {importState.preview.valid
                    ? `${importState.preview.rows.length} row(s) are ready. Nothing is saved until you confirm.`
                    : `${importState.preview.error_count} problem(s) found. Fix them in the file and import again — nothing was saved.`}
                </div>
                <div className="table-wrap" style={{ maxHeight: 360, overflow: "auto" }}>
                  <SmartTable className="data-table" plain exportable={false}>
                    <thead><tr><th>Row</th><th>Code</th><th>Name</th><th>Working</th><th>Worked</th><th>Paid</th><th>LOP</th><th>Check</th></tr></thead>
                    <tbody>
                      {importState.preview.rows.map((row) => (
                        <tr key={row.row}>
                          <td>{row.row}</td>
                          <td>{row.employee_code || "—"}</td>
                          <td>{row.full_name || row.name_in_file || "—"}</td>
                          <td>{row.working_days ?? "—"}</td>
                          <td>{row.days_worked ?? "—"}</td>
                          <td>{row.paid_days ?? "—"}</td>
                          <td>{row.lop_days ?? "—"}</td>
                          <td>{row.errors.length ? <span style={{ color: "var(--color-danger, #c0392b)" }}>{row.errors.join(" ")}</span> : "OK"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </SmartTable>
                </div>
              </>
            )}
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8, marginTop: 12 }}>
              <button type="button" className="btn btn-outline" disabled={busy === "import"} onClick={() => setImportState(null)}>Close</button>
              <button type="button" className="btn btn-primary" disabled={!importState.preview?.valid || busy === "import"} onClick={confirmImport}>
                {busy === "import" ? "Saving…" : "Save imported days"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

import { useCallback, useEffect, useState } from "react";
import client from "../api/client";
import Badge from "./Badge";
import Loader from "./Loader";
import SmartTable from "./SmartTable";
import { formatDate } from "../utils/datetime";

const FILTERS = [["pending", "Pending"], ["approved", "Approved"], ["rejected", "Rejected"], ["withdrawn", "Withdrawn"], ["all", "All"]];

/** Contract users' end-of-engagement requests, for Managers (their own contract users),
 *  HR Operations and Super Admin. Approve keeps the account active (status: notice period);
 *  HR removes the account on the last working day as for any leaver. */
export default function ContractExitQueue() {
  const [status, setStatus] = useState("pending");
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [deciding, setDeciding] = useState(null); // { row, decision }
  const [comment, setComment] = useState("");
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const { data } = await client.get("/contract-exit/queue", { params: { status } });
      setRows(data);
    } catch (err) {
      setError(err?.response?.data?.message || "Could not load contract exit requests.");
    } finally {
      setLoading(false);
    }
  }, [status]);

  useEffect(() => { load(); }, [load]);

  const decide = async () => {
    if (!deciding) return;
    if (deciding.decision === "rejected" && !comment.trim()) {
      setError("Add a reason for rejecting.");
      return;
    }
    setSaving(true);
    setError("");
    try {
      await client.post(`/contract-exit/${deciding.row.id}/decision`, { decision: deciding.decision, comment: comment.trim() });
      setNotice(`${deciding.row.employee_name}'s request was ${deciding.decision}.`);
      setDeciding(null);
      setComment("");
      load();
    } catch (err) {
      setError(err?.response?.data?.message || "Could not save the decision.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="card">
      <div className="card-title-row">
        <div>
          <h3>Contract exits</h3>
          <p className="muted" style={{ fontSize: 12.5, margin: 0 }}>
            End-of-engagement requests from contract users. Approving moves them to notice period; their login stays
            active until HR removes it on the last working day.
          </p>
        </div>
        <div className="payslip-editor-actions" role="tablist" aria-label="Filter contract exits">
          {FILTERS.map(([key, label]) => (
            <button key={key} type="button" role="tab" aria-selected={status === key}
              className={`btn btn-sm ${status === key ? "btn-primary" : "btn-outline"}`} onClick={() => setStatus(key)}>
              {label}
            </button>
          ))}
        </div>
      </div>
      {error && <div className="login-error" role="alert">{error}</div>}
      {notice && <div className="callout note" role="status" style={{ marginBottom: 12 }}>{notice}</div>}
      {loading ? <Loader label="Loading contract exits..." /> : rows.length === 0 ? (
        <p className="muted">No {status === "all" ? "" : `${status} `}contract exit requests.</p>
      ) : (
        <div className="table-wrap">
          <SmartTable className="data-table" exportName="Contract_Exits" tableId="contract-exits">
            <thead>
              <tr>
                <th>Contract user</th><th>Company</th><th>Last working day</th><th>Reason</th>
                <th>Submitted</th><th>Status</th><th>Decision</th><th>Action</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id}>
                  <td>{row.employee_name}<small>{row.employee_code}</small></td>
                  <td>{row.company_name || "—"}</td>
                  <td>{formatDate(row.last_working_date)}</td>
                  <td className="resignation-table-reason">{row.reason}</td>
                  <td>{formatDate(row.created_at)}</td>
                  <td><Badge status={row.status} /></td>
                  <td>
                    {row.decided_by_name ? <>{row.decided_by_name}<small>{row.decision_comment || ""}</small></> : "—"}
                  </td>
                  <td>
                    {row.status === "pending" ? (
                      <div style={{ display: "flex", gap: 6 }}>
                        <button type="button" className="btn btn-primary btn-sm"
                          onClick={() => { setDeciding({ row, decision: "approved" }); setComment(""); setNotice(""); }}>Approve</button>
                        <button type="button" className="btn btn-outline btn-sm"
                          onClick={() => { setDeciding({ row, decision: "rejected" }); setComment(""); setNotice(""); }}>Reject</button>
                      </div>
                    ) : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </SmartTable>
        </div>
      )}

      {deciding && (
        <div className="modal-overlay" onClick={() => !saving && setDeciding(null)}>
          <div className="modal-box" style={{ width: 480 }} onClick={(e) => e.stopPropagation()}>
            <h3 style={{ marginBottom: 4 }}>
              {deciding.decision === "approved" ? "Approve" : "Reject"} {deciding.row.employee_name}'s request?
            </h3>
            <p className="muted" style={{ fontSize: 12.5, marginBottom: 14 }}>
              Last working day {formatDate(deciding.row.last_working_date)}
            </p>
            <div className="form-field">
              <label htmlFor="contract-exit-comment">
                {deciding.decision === "rejected" ? "Reason (required)" : "Comment (optional)"}
              </label>
              <textarea id="contract-exit-comment" rows={3} maxLength={500} value={comment}
                onChange={(e) => setComment(e.target.value)} />
            </div>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button type="button" className="btn btn-outline" disabled={saving} onClick={() => setDeciding(null)}>Cancel</button>
              <button type="button" className={`btn ${deciding.decision === "approved" ? "btn-primary" : "btn-danger"}`}
                disabled={saving} onClick={decide}>
                {saving ? "Saving…" : deciding.decision === "approved" ? "Approve" : "Reject"}
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}

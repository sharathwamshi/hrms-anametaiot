import { useCallback, useEffect, useState } from "react";
import client from "../api/client";
import AppLayout from "../components/AppLayout";
import Badge from "../components/Badge";
import Loader from "../components/Loader";
import SmartTable from "../components/SmartTable";
import { formatDate } from "../utils/datetime";

/** End of engagement for contract users: a short request (last working day + reason)
 *  decided by their Manager (or HR Operations when they have none). No notice-period
 *  buy-back or multi-stage clearance — those belong to the employee resignation flow. */
export default function ContractEngagement() {
  const [info, setInfo] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [form, setForm] = useState({ last_working_date: "", reason: "" });
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const { data } = await client.get("/contract-exit/mine");
      setInfo(data);
    } catch (err) {
      setError(err?.response?.data?.message || "Could not load your requests.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const open = info?.requests?.find((row) => row.status === "pending" || row.status === "approved");

  const submit = async (event) => {
    event.preventDefault();
    setError("");
    setNotice("");
    setSaving(true);
    try {
      await client.post("/contract-exit", form);
      setNotice("Your request was sent for approval.");
      setForm({ last_working_date: "", reason: "" });
      load();
    } catch (err) {
      setError(err?.response?.data?.message || "Could not submit your request.");
    } finally {
      setSaving(false);
    }
  };

  const withdraw = async (row) => {
    setError("");
    setNotice("");
    try {
      await client.post(`/contract-exit/${row.id}/withdraw`);
      setNotice("Your request was withdrawn.");
      load();
    } catch (err) {
      setError(err?.response?.data?.message || "Could not withdraw the request.");
    }
  };

  return (
    <AppLayout title="End of Engagement" subtitle="Tell us your last working day when your contract is ending.">
      {error && <div className="login-error" role="alert">{error}</div>}
      {notice && <div className="callout note" role="status" style={{ marginBottom: 12 }}>{notice}</div>}
      {loading ? <Loader label="Loading..." /> : (
        <>
          {open ? (
            <div className="card section-gap">
              <div className="card-title-row">
                <h3>Current request</h3>
                <Badge status={open.status} />
              </div>
              <p style={{ margin: "0 0 6px" }}>Last working day: <strong>{formatDate(open.last_working_date)}</strong></p>
              <p className="muted" style={{ margin: "0 0 6px", whiteSpace: "pre-wrap" }}>{open.reason}</p>
              <p className="muted" style={{ fontSize: 12.5, margin: 0 }}>
                {open.status === "pending"
                  ? `Waiting for ${open.approver_name || "HR Operations"} to review.`
                  : `Approved by ${open.decided_by_name || "your approver"}${open.decision_comment ? ` — ${open.decision_comment}` : ""}. HR will close your login after your last working day.`}
              </p>
              {open.status === "pending" && (
                <div style={{ marginTop: 12 }}>
                  <button type="button" className="btn btn-outline btn-sm" onClick={() => withdraw(open)}>Withdraw request</button>
                </div>
              )}
            </div>
          ) : (
            <form className="card section-gap" onSubmit={submit}>
              <div className="card-title-row"><h3>Request end of engagement</h3></div>
              <p className="muted" style={{ fontSize: 12.5, marginTop: 0 }}>
                {info?.manager_name
                  ? `${info.manager_name} will review this request.`
                  : "HR Operations will review this request."}
              </p>
              <div className="form-field">
                <label htmlFor="contract-lwd">Last working day</label>
                <input id="contract-lwd" type="date" required min={info?.today || undefined} value={form.last_working_date}
                  onChange={(e) => setForm({ ...form, last_working_date: e.target.value })} style={{ maxWidth: 220 }} />
              </div>
              <div className="form-field">
                <label htmlFor="contract-reason">Reason</label>
                <textarea id="contract-reason" rows={4} required minLength={3} maxLength={2000} value={form.reason}
                  placeholder="For example: the client project is ending."
                  onChange={(e) => setForm({ ...form, reason: e.target.value })} />
              </div>
              <button className="btn btn-primary" type="submit" disabled={saving}>
                {saving ? "Submitting…" : "Submit request"}
              </button>
            </form>
          )}

          <div className="card">
            <div className="card-title-row"><h3>History</h3></div>
            {!info?.requests?.length ? <p className="muted">No requests yet.</p> : (
              <div className="table-wrap">
                <SmartTable className="data-table" exportName="My_End_Of_Engagement_Requests" tableId="contract-exit-mine">
                  <thead><tr><th>Submitted</th><th>Last working day</th><th>Reason</th><th>Status</th><th>Decided by</th><th>Comment</th></tr></thead>
                  <tbody>
                    {info.requests.map((row) => (
                      <tr key={row.id}>
                        <td>{formatDate(row.created_at)}</td>
                        <td>{formatDate(row.last_working_date)}</td>
                        <td className="resignation-table-reason">{row.reason}</td>
                        <td><Badge status={row.status} /></td>
                        <td>{row.decided_by_name || "—"}</td>
                        <td>{row.decision_comment || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </SmartTable>
              </div>
            )}
          </div>
        </>
      )}
    </AppLayout>
  );
}

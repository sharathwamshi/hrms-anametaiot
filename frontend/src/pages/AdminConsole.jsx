import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import QRCode from "qrcode";
import AppLayout from "../components/AppLayout";
import Loader from "../components/Loader";
import SmartTable from "../components/SmartTable";
import ServerTable from "../components/ServerTable";
import client from "../api/client";
import { downloadFile } from "../utils/download";
import { useAuth } from "../context/AuthContext";
import { ALL_ROLES, ROLE_LABELS, ROLES } from "../config/roles";

const TABS = [
  ["overview", "Command Centre"],
  ["approvals", "Approvals Inbox"],
  ["users", "Users & Access"],
  ["roles", "Roles & Permissions"],
  ["audit", "Audit Log"],
  ["organisation", "Organisation & Policies"],
  ["security", "Settings & Security"],
  ["system", "System Health"],
];

const fmtDateTime = (iso) => (iso
  ? new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`).toLocaleString("en-IN", {
    day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
  })
  : "—");
const fmtNum = (n) => (typeof n === "number" ? n.toLocaleString("en-IN") : n ?? "—");
const errText = (err, fallback) => err?.response?.data?.message || fallback;

function Notice({ notice, onClose }) {
  if (!notice) return null;
  return (
    <div className={notice.kind === "error" ? "login-error" : "notice-success"} role={notice.kind === "error" ? "alert" : "status"}>
      {notice.text}
      <button type="button" className="ac-x" onClick={onClose} aria-label="Dismiss">×</button>
    </div>
  );
}

function Modal({ title, children, onClose, width = 520 }) {
  return (
    <div className="modal-overlay" style={{ zIndex: 1100 }} onClick={onClose}>
      <div className="modal-box" style={{ width }} onClick={(e) => e.stopPropagation()} role="dialog" aria-label={title}>
        <h3 style={{ marginTop: 0 }}>{title}</h3>
        {children}
      </div>
    </div>
  );
}

function Tile({ label, value, hint, to, tone = "blue" }) {
  const body = (
    <>
      <div className="ac-tile-label">{label}</div>
      <div className="ac-tile-value">{fmtNum(value)}</div>
      {hint && <div className="ac-tile-hint">{hint}</div>}
    </>
  );
  return to
    ? <Link to={to} className={`ac-tile tone-${tone}`}>{body}</Link>
    : <div className={`ac-tile tone-${tone}`}>{body}</div>;
}

// ---------------------------------------------------------------------------
// Command Centre
// ---------------------------------------------------------------------------
function Overview({ goTo }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    client.get("/admin/command-centre").then((r) => setData(r.data)).catch((e) => setError(errText(e, "Could not load the overview.")));
  }, []);
  if (error) return <div className="login-error">{error}</div>;
  if (!data) return <Loader />;
  const { people, pending, payroll, expiring, security, attendance, recruitment } = data;
  const payrollHint = Object.entries(payroll.by_status || {}).map(([k, v]) => `${v} ${k}`).join(" · ") || "none generated yet";
  return (
    <div className="ac-stack">
      <div className="ac-tiles">
        <Tile label="Active people" value={people.active} hint={`${people.contract} contract · ${people.inactive} inactive`} to="/employees" />
        <Tile label="Present today" value={attendance.present_today} hint={`${attendance.on_leave_today} on approved leave`} to="/attendance?tab=team" tone="green" />
        <Tile label="Waiting for a decision" value={pending.total} hint="Open the Approvals Inbox" tone="orange" />
        <Tile label={`Payslips ${payroll.month}/${payroll.year}`} value={payroll.total} hint={payrollHint} to="/payroll" tone="purple" />
        <Tile label="Open positions" value={recruitment.open_positions} hint={`${recruitment.active_candidates} candidates in pipeline`} to="/recruitment" />
        <Tile label="Joined this month" value={people.joined_this_month} hint={`${people.left_this_quarter} left this quarter`} tone="green" />
        <Tile label="Expiring in 30 days" value={expiring.vendor_agreements_30d + expiring.insurance_30d}
          hint={`${expiring.vendor_agreements_30d} vendor agreements · ${expiring.insurance_30d} insurance`} to="/vendors" tone="amber" />
        <Tile label="Super Admins" value={`${security.super_admins}/${security.super_admin_max}`}
          hint={`${security.locked_accounts} locked · ${security.two_factor_on} with 2FA`} tone="indigo" />
      </div>

      <div className="ac-grid-2">
        <div className="card">
          <div className="card-title-row"><h3>Waiting for a decision</h3>
            <button type="button" className="btn btn-sm btn-primary" onClick={() => goTo("approvals")}>Open inbox</button></div>
          <SmartTable className="data-table" plain exportName="Pending_Approvals_Summary">
            <thead><tr><th>Type</th><th>Pending</th></tr></thead>
            <tbody>
              {[
                ["Leave requests", pending.leave], ["Attendance regularisations", pending.regularization],
                ["Offers", pending.offers], ["Job posts", pending.job_posts],
                ["Vendor invoices", pending.vendor_invoices], ["Resignations in progress", pending.resignations],
              ].map(([label, count]) => <tr key={label}><td>{label}</td><td>{fmtNum(count)}</td></tr>)}
            </tbody>
          </SmartTable>
        </div>
        <div className="card">
          <div className="card-title-row"><h3>People by company</h3></div>
          <SmartTable className="data-table" plain exportName="People_by_Company">
            <thead><tr><th>Company</th><th>Active people</th></tr></thead>
            <tbody>
              {people.by_company.length === 0 && <tr className="empty-row"><td colSpan={2}>No people yet.</td></tr>}
              {people.by_company.map((row) => <tr key={row.company}><td>{row.company}</td><td>{fmtNum(row.count)}</td></tr>)}
            </tbody>
          </SmartTable>
        </div>
      </div>
      <div className="card">
        <div className="card-title-row"><h3>People by role</h3></div>
        <SmartTable className="data-table" exportName="People_by_Role">
          <thead><tr><th>Role</th><th>Active people</th></tr></thead>
          <tbody>
            {people.by_role.map((row) => <tr key={row.role}><td>{row.label}</td><td>{fmtNum(row.count)}</td></tr>)}
          </tbody>
        </SmartTable>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Approvals Inbox
// ---------------------------------------------------------------------------
function Approvals() {
  const [data, setData] = useState(null);
  const [type, setType] = useState("all");
  const [busy, setBusy] = useState("");
  const [notice, setNotice] = useState(null);
  const [classification, setClassification] = useState({});
  const [rejecting, setRejecting] = useState(null);
  const [comment, setComment] = useState("");

  const load = useCallback(() => {
    client.get("/admin/approvals").then((r) => setData(r.data)).catch((e) => setNotice({ kind: "error", text: errText(e, "Could not load approvals.") }));
  }, []);
  useEffect(() => { load(); }, [load]);

  const act = async (item, action, extra = {}) => {
    const spec = item[action];
    if (!spec) return;
    const body = { ...spec.body, ...extra };
    if (action === "approve" && item.needs_classification) {
      if (!classification[item.key]) {
        setNotice({ kind: "error", text: "Choose Paid or Casual before approving sick leave." });
        return;
      }
      body.final_classification = classification[item.key];
    }
    setBusy(`${item.key}:${action}`);
    try {
      await client[spec.method](spec.url, body);
      setNotice({ kind: "ok", text: `${item.type_label} ${action === "approve" ? "approved" : "rejected"}: ${item.person || ""} — ${item.title}` });
      load();
    } catch (e) {
      setNotice({ kind: "error", text: errText(e, "That action failed.") });
    } finally {
      setBusy("");
    }
  };

  if (!data) return <><Notice notice={notice} onClose={() => setNotice(null)} /><Loader /></>;
  const items = type === "all" ? data.items : data.items.filter((item) => item.type === type);
  const typeLabels = { leave: "Leave", regularization: "Regularisation", offer: "Offers", job_post: "Job posts", vendor_invoice: "Vendor invoices", resignation: "Resignations" };

  return (
    <div className="ac-stack">
      <Notice notice={notice} onClose={() => setNotice(null)} />
      <div className="tag-list" role="tablist" aria-label="Approval types">
        <button type="button" className={`btn btn-sm ${type === "all" ? "btn-primary" : "btn-outline"}`} onClick={() => setType("all")}>All ({data.total})</button>
        {Object.entries(typeLabels).map(([key, label]) => (
          <button key={key} type="button" className={`btn btn-sm ${type === key ? "btn-primary" : "btn-outline"}`} onClick={() => setType(key)}>
            {label} ({data.counts[key] || 0})
          </button>
        ))}
      </div>
      <div className="card">
        <p className="muted" style={{ marginTop: 0, fontSize: 12.5 }}>
          Everything waiting for a decision, across all modules. As Super Admin you can see and act on every record whether or not it is approved;
          approving here is optional. Resignations have dated, multi-stage decisions, so they open on the Resignation screen.
        </p>
        <SmartTable className="data-table" exportName="Approvals_Inbox" tableId="admin-approvals">
          <thead><tr><th>Type</th><th>Person</th><th>Request</th><th>Details</th><th>Submitted</th><th>Action</th></tr></thead>
          <tbody>
            {items.length === 0 && <tr className="empty-row"><td colSpan={6}>Nothing is waiting for a decision. 🎉</td></tr>}
            {items.map((item) => (
              <tr key={item.key}>
                <td><span className={`ac-pill type-${item.type}`}>{item.type_label}</span></td>
                <td>{item.person || "—"}</td>
                <td>{item.title}</td>
                <td>{item.detail || "—"}</td>
                <td>{fmtDateTime(item.submitted_at)}</td>
                <td><span className="ac-actions">
                  {item.needs_classification && (
                    <select value={classification[item.key] || ""} onChange={(e) => setClassification((c) => ({ ...c, [item.key]: e.target.value }))} aria-label="Approve sick leave as">
                      <option value="">Approve as…</option><option value="paid">Paid Leave</option><option value="casual">Casual Leave</option>
                    </select>
                  )}
                  {item.approve && (
                    <button type="button" className="btn btn-sm btn-primary" disabled={!!busy} onClick={() => act(item, "approve")}>
                      {busy === `${item.key}:approve` ? "…" : "Approve"}
                    </button>
                  )}
                  {item.reject && (
                    <button type="button" className="btn btn-sm btn-outline" disabled={!!busy} onClick={() => { setRejecting(item); setComment(""); }}>Reject</button>
                  )}
                  <Link className="btn btn-sm btn-outline" to={item.open_path}>Open</Link>
                </span></td>
              </tr>
            ))}
          </tbody>
        </SmartTable>
      </div>
      {rejecting && (
        <Modal title={`Reject ${rejecting.type_label.toLowerCase()}`} onClose={() => setRejecting(null)}>
          <p className="muted" style={{ fontSize: 13 }}>{rejecting.person} — {rejecting.title}</p>
          <div className="form-field">
            <label htmlFor="reject-comment">Reason{rejecting.reject?.comment_required ? " (required)" : ""}</label>
            <textarea id="reject-comment" rows={3} value={comment} onChange={(e) => setComment(e.target.value)} />
          </div>
          <div className="ac-modal-actions">
            <button type="button" className="btn btn-outline" onClick={() => setRejecting(null)}>Cancel</button>
            <button type="button" className="btn btn-primary" disabled={rejecting.reject?.comment_required && !comment.trim()}
              onClick={async () => { const item = rejecting; setRejecting(null); await act(item, "reject", { [item.reject.comment_key || "comment"]: comment }); }}>
              Reject
            </button>
          </div>
        </Modal>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Users & Access
// ---------------------------------------------------------------------------
function Users() {
  const { user: me, startViewAs } = useAuth();
  const [filters, setFilters] = useState({ status: "active", role: "", company: "", locked: "", two_factor: "" });
  const [selected, setSelected] = useState(new Set());
  const [reload, setReload] = useState(0);
  const [notice, setNotice] = useState(null);
  const [modal, setModal] = useState(null); // {kind, user}
  const [form, setForm] = useState({});
  const [catalogue, setCatalogue] = useState([]);
  const [companies, setCompanies] = useState([]);

  useEffect(() => {
    client.get("/admin/role-matrix").then((r) => setCatalogue(r.data.permission_catalogue)).catch(() => {});
    client.get("/payroll/companies").then((r) => setCompanies(Array.isArray(r.data) ? r.data : r.data.companies || [])).catch(() => {});
  }, []);

  const refresh = (text, kind = "ok") => { setNotice({ kind, text }); setReload((n) => n + 1); };
  const call = async (fn, okText) => {
    try {
      const { data } = await fn();
      refresh(okText || data.message);
      return data;
    } catch (e) {
      setNotice({ kind: "error", text: errText(e, "That action failed.") });
      return null;
    }
  };

  const open = (kind, row) => {
    setModal({ kind, user: row });
    setForm(kind === "role" ? { role: row.role, confirm_password: "" }
      : kind === "permissions" ? { permissions: new Set(row.permissions) }
        : kind === "bulk-deactivate" ? { reason: "", confirm_password: "" }
          : kind === "view-as" ? { reason: "" } : {});
  };

  const columns = [
    { key: "employee_code", label: "Code", sort: "code" },
    { key: "full_name", label: "Name", sort: "name", render: (r) => <><strong>{r.full_name}</strong><div className="muted" style={{ fontSize: 12 }}>{r.email}</div></> },
    { key: "role", label: "Role", sort: "role", render: (r) => <span className={`ac-pill ${r.role === ROLES.SUPER_ADMIN ? "type-super" : ""}`}>{r.role_label}</span> },
    { key: "company_name", label: "Company", sort: "company" },
    { key: "manager_name", label: "Manager" },
    { key: "last_login_at", label: "Last sign-in", sort: "last_login", render: (r) => fmtDateTime(r.last_login_at) },
    {
      key: "status", label: "Status", render: (r) => (
        <span className="ac-flags">
          <span className={`ac-pill ${r.is_active ? "ok" : "muted"}`}>{r.is_active ? "Active" : "Inactive"}</span>
          {r.locked && <span className="ac-pill danger">Locked</span>}
          {r.totp_enabled && <span className="ac-pill ok">2FA</span>}
          {r.permissions.length > 0 && <span className="ac-pill">{r.permissions.length} delegated</span>}
        </span>
      ),
    },
    {
      key: "actions", label: "", render: (r) => (
        <span className="ac-actions" onClick={(e) => e.stopPropagation()}>
          <select
            value=""
            aria-label={`Actions for ${r.full_name}`}
            onChange={(e) => {
              const action = e.target.value;
              e.target.value = "";
              if (action === "role" || action === "permissions" || action === "view-as" || action === "reset-password") open(action, r);
              if (action === "force-logout") call(() => client.post(`/admin/users/${r.id}/force-logout`));
              if (action === "unlock") call(() => client.post(`/admin/users/${r.id}/unlock`));
              if (action === "reset-2fa") call(() => client.post(`/admin/users/${r.id}/reset-2fa`));
            }}
          >
            <option value="">Actions…</option>
            <option value="role">Change role</option>
            <option value="permissions">Delegated permissions</option>
            <option value="reset-password">Reset password</option>
            <option value="force-logout">Sign out everywhere</option>
            {r.locked && <option value="unlock">Unlock account</option>}
            {r.totp_enabled && <option value="reset-2fa">Reset 2FA</option>}
            {r.id !== me.id && r.is_active && <option value="view-as">View as (read-only)</option>}
          </select>
        </span>
      ),
    },
  ];

  const bulk = async (action) => {
    if (!selected.size) return;
    if (action === "deactivate") { open("bulk-deactivate", null); return; }
    const data = await call(() => client.post("/admin/users/bulk", { action, ids: [...selected] }));
    if (data) setSelected(new Set());
  };

  const setFilter = (key) => (e) => setFilters((f) => ({ ...f, [key]: e.target.value }));
  const exportUsers = async () => {
    try {
      await downloadFile("/admin/users/export", `Users_and_Access_${new Date().toISOString().slice(0, 10)}.xlsx`, filters);
    } catch (e) {
      setNotice({ kind: "error", text: e.message });
    }
  };

  return (
    <div className="ac-stack">
      <Notice notice={notice} onClose={() => setNotice(null)} />
      <div className="card">
        <div className="ac-filters">
          <label>Status<select value={filters.status} onChange={setFilter("status")}><option value="active">Active</option><option value="inactive">Inactive</option><option value="all">All</option></select></label>
          <label>Role<select value={filters.role} onChange={setFilter("role")}><option value="">All roles</option>{ALL_ROLES.map((r) => <option key={r} value={r}>{ROLE_LABELS[r]}</option>)}</select></label>
          <label>Company<select value={filters.company} onChange={setFilter("company")}><option value="">All companies</option>{companies.map((c) => {
            const name = typeof c === "string" ? c : c.name || c.company_name; return <option key={name} value={name}>{name}</option>;
          })}</select></label>
          <label>Sign-in<select value={filters.locked} onChange={setFilter("locked")}><option value="">Any</option><option value="1">Locked only</option></select></label>
          <label>2FA<select value={filters.two_factor} onChange={setFilter("two_factor")}><option value="">Any</option><option value="on">On</option><option value="off">Off</option></select></label>
        </div>
        <ServerTable
          fetchPage={(params) => client.get("/admin/users", { params }).then((r) => r.data)}
          columns={columns}
          filters={filters}
          defaultSort="name"
          selectable
          selected={selected}
          onSelectedChange={setSelected}
          reloadToken={reload}
          searchPlaceholder="Search name, code, email, phone, designation…"
          toolbarExtra={(
            <>
              {selected.size > 0 && (
                <select value="" onChange={(e) => { const v = e.target.value; e.target.value = ""; if (v) bulk(v); }} aria-label="Bulk action">
                  <option value="">Bulk action ({selected.size})…</option>
                  <option value="force_logout">Sign out everywhere</option>
                  <option value="unlock">Unlock</option>
                  <option value="activate">Re-activate</option>
                  <option value="deactivate">Deactivate…</option>
                </select>
              )}
              <button type="button" className="btn btn-outline btn-sm" onClick={exportUsers}>⬇ Export view</button>
            </>
          )}
        />
      </div>

      {modal?.kind === "role" && (
        <Modal title={`Change role — ${modal.user.full_name}`} onClose={() => setModal(null)}>
          <div className="form-field">
            <label htmlFor="role-select">New role</label>
            <select id="role-select" value={form.role} onChange={(e) => setForm((f) => ({ ...f, role: e.target.value }))}>
              {ALL_ROLES.map((r) => <option key={r} value={r}>{ROLE_LABELS[r]}</option>)}
            </select>
          </div>
          {(form.role === ROLES.SUPER_ADMIN || modal.user.role === ROLES.SUPER_ADMIN) && (
            <div className="form-field">
              <label htmlFor="role-password">Your password (required to grant or remove Super Admin)</label>
              <input id="role-password" type="password" value={form.confirm_password} onChange={(e) => setForm((f) => ({ ...f, confirm_password: e.target.value }))} />
            </div>
          )}
          <p className="muted" style={{ fontSize: 12.5 }}>The new role applies immediately; {modal.user.full_name} is signed out of other sessions.</p>
          <div className="ac-modal-actions">
            <button type="button" className="btn btn-outline" onClick={() => setModal(null)}>Cancel</button>
            <button type="button" className="btn btn-primary" disabled={form.role === modal.user.role}
              onClick={async () => { const u = modal.user; setModal(null); await call(() => client.post(`/admin/users/${u.id}/role`, form)); }}>
              Save role
            </button>
          </div>
        </Modal>
      )}

      {modal?.kind === "permissions" && (
        <Modal title={`Delegated permissions — ${modal.user.full_name}`} onClose={() => setModal(null)}>
          <p className="muted" style={{ fontSize: 12.5 }}>Extra approval rights on top of their role ({modal.user.role_label}).</p>
          {catalogue.map((perm) => (
            <label key={perm.key} className="ac-check">
              <input type="checkbox" checked={form.permissions.has(perm.key)} onChange={() => setForm((f) => {
                const next = new Set(f.permissions); if (next.has(perm.key)) next.delete(perm.key); else next.add(perm.key); return { ...f, permissions: next };
              })} />
              {perm.label}
            </label>
          ))}
          <div className="ac-modal-actions">
            <button type="button" className="btn btn-outline" onClick={() => setModal(null)}>Cancel</button>
            <button type="button" className="btn btn-primary"
              onClick={async () => { const u = modal.user; const perms = [...form.permissions]; setModal(null); await call(() => client.post(`/admin/users/${u.id}/permissions`, { permissions: perms })); }}>
              Save permissions
            </button>
          </div>
        </Modal>
      )}

      {modal?.kind === "reset-password" && (
        <Modal title={`Reset password — ${modal.user.full_name}`} onClose={() => setModal(null)}>
          {form.temp ? (
            <>
              <p>Temporary password (shown once — share it securely):</p>
              <code className="ac-secret">{form.temp}</code>
              <div className="ac-modal-actions"><button type="button" className="btn btn-primary" onClick={() => setModal(null)}>Done</button></div>
            </>
          ) : (
            <>
              <div className="form-field">
                <label htmlFor="new-password">New password (leave blank to generate one)</label>
                <input id="new-password" type="text" value={form.new_password || ""} onChange={(e) => setForm((f) => ({ ...f, new_password: e.target.value }))} />
              </div>
              <div className="ac-modal-actions">
                <button type="button" className="btn btn-outline" onClick={() => setModal(null)}>Cancel</button>
                <button type="button" className="btn btn-primary" onClick={async () => {
                  const data = await call(() => client.post(`/admin/users/${modal.user.id}/reset-password`, { new_password: form.new_password || "" }));
                  if (data?.temporary_password) setForm({ temp: data.temporary_password }); else setModal(null);
                }}>Reset password</button>
              </div>
            </>
          )}
        </Modal>
      )}

      {modal?.kind === "view-as" && (
        <Modal title={`View as ${modal.user.full_name}`} onClose={() => setModal(null)}>
          <p className="muted" style={{ fontSize: 13 }}>
            You will see the app exactly as {modal.user.full_name} ({modal.user.role_label}) sees it. It is read-only — nothing can be changed — and the session is recorded in the audit log.
          </p>
          <div className="form-field">
            <label htmlFor="view-as-reason">Reason (optional)</label>
            <input id="view-as-reason" value={form.reason} onChange={(e) => setForm((f) => ({ ...f, reason: e.target.value }))} placeholder="e.g. support request about payslip visibility" />
          </div>
          <div className="ac-modal-actions">
            <button type="button" className="btn btn-outline" onClick={() => setModal(null)}>Cancel</button>
            <button type="button" className="btn btn-primary" onClick={async () => {
              try { await startViewAs(modal.user.id, form.reason); } catch (e) { setModal(null); setNotice({ kind: "error", text: errText(e, "Could not start view-as.") }); }
            }}>Start view-as</button>
          </div>
        </Modal>
      )}

      {modal?.kind === "bulk-deactivate" && (
        <Modal title={`Deactivate ${selected.size} people`} onClose={() => setModal(null)}>
          <p className="muted" style={{ fontSize: 12.5 }}>Records are kept (payslips, attendance, documents). You and the last Super Admin are skipped automatically.</p>
          <div className="form-field"><label htmlFor="bulk-reason">Reason</label>
            <input id="bulk-reason" value={form.reason} onChange={(e) => setForm((f) => ({ ...f, reason: e.target.value }))} /></div>
          <div className="form-field"><label htmlFor="bulk-password">Your password</label>
            <input id="bulk-password" type="password" value={form.confirm_password} onChange={(e) => setForm((f) => ({ ...f, confirm_password: e.target.value }))} /></div>
          <div className="ac-modal-actions">
            <button type="button" className="btn btn-outline" onClick={() => setModal(null)}>Cancel</button>
            <button type="button" className="btn btn-primary" disabled={form.reason.trim().length < 3 || !form.confirm_password}
              onClick={async () => {
                const body = { action: "deactivate", ids: [...selected], reason: form.reason, confirm_password: form.confirm_password };
                setModal(null);
                const data = await call(() => client.post("/admin/users/bulk", body));
                if (data) setSelected(new Set());
              }}>Deactivate</button>
          </div>
        </Modal>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Roles & permissions matrix
// ---------------------------------------------------------------------------
function RoleMatrix() {
  const [data, setData] = useState(null);
  useEffect(() => { client.get("/admin/role-matrix").then((r) => setData(r.data)).catch(() => setData({ roles: [], capabilities: [], permission_catalogue: [] })); }, []);
  if (!data) return <Loader />;
  return (
    <div className="ac-stack">
      <div className="card">
        <div className="card-title-row"><h3>What each role can do</h3></div>
        <p className="muted" style={{ marginTop: 0, fontSize: 12.5 }}>
          Read-only view generated from the platform's role rules. Super Admin passes every check. To give one person an extra approval right without changing their role, use Users &amp; Access → Delegated permissions.
        </p>
        <SmartTable className="data-table ac-matrix" exportName="Role_Capability_Matrix" paginate={false}>
          <thead><tr><th>Capability</th>{data.roles.map((r) => <th key={r.role}>{r.label}<div className="muted" style={{ fontWeight: 400, textTransform: "none" }}>{r.active_users} active</div></th>)}</tr></thead>
          <tbody>
            {data.capabilities.map((cap) => (
              <tr key={cap.label}>
                <td><strong>{cap.label}</strong></td>
                {data.roles.map((r) => <td key={r.role} className="ac-center">{cap.roles.includes(r.role) ? "✓" : ""}</td>)}
              </tr>
            ))}
          </tbody>
        </SmartTable>
      </div>
      <div className="card">
        <div className="card-title-row"><h3>Delegated permission catalogue</h3></div>
        <SmartTable className="data-table" plain exportName="Permission_Catalogue">
          <thead><tr><th>Key</th><th>What it allows</th></tr></thead>
          <tbody>{data.permission_catalogue.map((p) => <tr key={p.key}><td><code>{p.key}</code></td><td>{p.label}</td></tr>)}</tbody>
        </SmartTable>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Audit log
// ---------------------------------------------------------------------------
function AuditLog() {
  const [filters, setFilters] = useState({ module: "", method: "", outcome: "", from: "", to: "" });
  const [modules, setModules] = useState([]);
  const [notice, setNotice] = useState(null);
  const setFilter = (key) => (e) => setFilters((f) => ({ ...f, [key]: e.target.value }));
  const columns = [
    { key: "created_at", label: "When", sort: "time", render: (r) => fmtDateTime(r.created_at) },
    { key: "actor_name", label: "Who", sort: "actor", render: (r) => (
      <>{r.actor_name || "—"}{r.actor_code && <span className="muted"> · {r.actor_code}</span>}
        {r.impersonator_id && <div className="ac-pill danger" style={{ marginTop: 2 }}>view-as</div>}</>
    ) },
    { key: "action", label: "Action", sort: "action", render: (r) => <code className="ac-code">{r.action}</code> },
    { key: "entity_type", label: "Module", render: (r) => r.entity_type || "—" },
    { key: "entity_id", label: "Record", render: (r) => r.entity_id || "—" },
    { key: "status_code", label: "Result", sort: "status", render: (r) => (r.status_code
      ? <span className={`ac-pill ${r.status_code >= 400 ? "danger" : "ok"}`}>{r.status_code}</span> : "—") },
    { key: "ip", label: "IP" },
  ];
  const exportLogs = async () => {
    try {
      await downloadFile("/admin/audit-logs/export", `Audit_Log_${new Date().toISOString().slice(0, 10)}.xlsx`, filters);
    } catch (e) {
      setNotice({ kind: "error", text: e.message });
    }
  };
  return (
    <div className="card">
      <Notice notice={notice} onClose={() => setNotice(null)} />
      <div className="ac-filters">
        <label>Module<select value={filters.module} onChange={setFilter("module")}><option value="">All</option>{modules.map((m) => <option key={m} value={m}>{m}</option>)}</select></label>
        <label>Kind<select value={filters.method} onChange={setFilter("method")}><option value="">All</option><option value="GET">Views &amp; downloads</option><option value="POST">Create / actions</option><option value="PUT">Updates</option><option value="PATCH">Partial updates</option><option value="DELETE">Deletes</option></select></label>
        <label>Result<select value={filters.outcome} onChange={setFilter("outcome")}><option value="">All</option><option value="ok">Succeeded</option><option value="failed">Failed / refused</option></select></label>
        <label>From<input type="date" value={filters.from} onChange={setFilter("from")} /></label>
        <label>To<input type="date" value={filters.to} onChange={setFilter("to")} /></label>
      </div>
      <ServerTable
        fetchPage={(params) => client.get("/admin/audit-logs", { params }).then((r) => { setModules(r.data.modules || []); return r.data; })}
        columns={columns}
        filters={filters}
        defaultSort="-time"
        initialPageSize={50}
        searchPlaceholder="Search action, person, code, path, IP…"
        toolbarExtra={<button type="button" className="btn btn-outline btn-sm" onClick={exportLogs}>⬇ Export view</button>}
        renderExpanded={(r) => (
          <div className="ac-detail">
            <div><strong>Path:</strong> <code>{r.method} {r.path}</code></div>
            <div><strong>Device:</strong> {r.user_agent || "—"}</div>
            {r.detail && <pre>{JSON.stringify(r.detail, null, 2)}</pre>}
          </div>
        )}
        emptyText="No audit entries match."
      />
    </div>
  );
}

// ---------------------------------------------------------------------------
// Organisation & Policies hub
// ---------------------------------------------------------------------------
const ORG_LINKS = [
  ["Office geofences & work locations", "Where people can clock in from, and the work-location choices.", "/attendance?tab=work-locations"],
  ["Holiday calendar", "Company holidays shown to everyone and used by attendance.", "/attendance?tab=holidays"],
  ["Attendance policy & WFH reasons", "Shifts, buffers, regularisation reasons and work-from-home reasons.", "/attendance?tab=policy"],
  ["Leave entitlements", "Default leave quotas and per-team / per-person entitlements.", "/leave"],
  ["Departments, roles & managers", "People records, reporting lines and office restriction.", "/employees"],
  ["Payslip templates & salary structures", "Per-company payslip headers and reusable salary structures.", "/payroll"],
  ["Insurance types", "Which insurance types are offered across the organisation.", "/insurance"],
  ["Resignation policy & routing", "Notice periods, buy-back rules and who approves at each stage.", "/resignation"],
  ["Vendor company settings", "Your company details printed on vendor invoices.", "/vendors"],
  ["Announcements & polls", "Organisation-wide announcements and polls.", "/announcements"],
];

function Organisation() {
  return (
    <div className="ac-stack">
      <p className="muted" style={{ margin: 0, fontSize: 13 }}>
        Every organisation-wide setting in one place. Each card opens the screen where that setting is managed; as Super Admin you have full edit rights on all of them.
      </p>
      <div className="ac-link-grid">
        {ORG_LINKS.map(([title, text, to]) => (
          <Link key={title} to={to} className="ac-link-card">
            <strong>{title}</strong>
            <span>{text}</span>
            <span className="ac-link-go">Open →</span>
          </Link>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Settings & Security
// ---------------------------------------------------------------------------
const SETTING_META = {
  super_admin_max: ["Maximum Super Admins", "How many active Super Admins may exist at once (1–10)."],
  require_2fa_super_admin: ["Require 2FA for Super Admins", "Super Admins are asked to set up an authenticator app."],
  login_max_attempts: ["Failed sign-ins before lock", "The account locks after this many wrong passwords (3–20)."],
  lockout_minutes: ["Lock duration (minutes)", "How long a locked account stays locked (1–1440)."],
  view_as_minutes: ["View-as session length (minutes)", "Read-only view-as sessions end after this long (5–240)."],
};

function Security() {
  const { security, setSecurity } = useAuth();
  const [settings, setSettings] = useState(null);
  const [notice, setNotice] = useState(null);
  const [enrol, setEnrol] = useState(null); // {secret, uri, qr}
  const [otp, setOtp] = useState("");
  const [disableForm, setDisableForm] = useState(null);
  const [signOutAll, setSignOutAll] = useState(null);
  const [sessions, setSessions] = useState([]);

  useEffect(() => {
    client.get("/admin/settings").then((r) => setSettings(r.data.settings)).catch((e) => setNotice({ kind: "error", text: errText(e, "Could not load settings.") }));
    client.get("/admin/view-as/sessions").then((r) => setSessions(r.data)).catch(() => {});
  }, []);

  const save = async () => {
    try {
      const { data } = await client.put("/admin/settings", { settings });
      setSettings(data.settings);
      setNotice({ kind: "ok", text: data.message });
    } catch (e) {
      setNotice({ kind: "error", text: errText(e, "Could not save settings.") });
    }
  };

  const startEnrol = async () => {
    try {
      const { data } = await client.post("/auth/2fa/setup");
      const qr = await QRCode.toDataURL(data.otpauth_uri, { margin: 1, width: 200 });
      setEnrol({ secret: data.secret, uri: data.otpauth_uri, qr });
      setOtp("");
    } catch (e) {
      setNotice({ kind: "error", text: errText(e, "Could not start 2FA setup.") });
    }
  };
  const confirmEnrol = async () => {
    try {
      const { data } = await client.post("/auth/2fa/enable", { otp });
      setEnrol(null);
      setSecurity((s) => ({ ...s, totp_enabled: true, must_enroll_2fa: false }));
      setNotice({ kind: "ok", text: data.message });
    } catch (e) {
      setNotice({ kind: "error", text: errText(e, "That code did not work.") });
    }
  };

  if (!settings) return <><Notice notice={notice} onClose={() => setNotice(null)} /><Loader /></>;
  return (
    <div className="ac-stack">
      <Notice notice={notice} onClose={() => setNotice(null)} />
      <div className="ac-grid-2">
        <div className="card">
          <div className="card-title-row"><h3>Organisation security settings</h3></div>
          {Object.entries(SETTING_META).map(([key, [label, help]]) => (
            <div className="form-field" key={key}>
              {typeof settings[key] === "boolean" ? (
                <label className="ac-check"><input type="checkbox" checked={settings[key]} onChange={(e) => setSettings((s) => ({ ...s, [key]: e.target.checked }))} /> {label}</label>
              ) : (
                <>
                  <label htmlFor={`setting-${key}`}>{label}</label>
                  <input id={`setting-${key}`} type="number" value={settings[key]} onChange={(e) => setSettings((s) => ({ ...s, [key]: Number(e.target.value) }))} />
                </>
              )}
              <small className="muted">{help}</small>
            </div>
          ))}
          <button type="button" className="btn btn-primary" onClick={save}>Save settings</button>
        </div>

        <div className="card">
          <div className="card-title-row"><h3>My two-factor sign-in</h3>
            <span className={`ac-pill ${security.totp_enabled ? "ok" : "danger"}`}>{security.totp_enabled ? "On" : "Off"}</span></div>
          {!security.totp_enabled && !enrol && (
            <>
              <p className="muted" style={{ fontSize: 13 }}>Protect this Super Admin account with an authenticator app (Google Authenticator, Microsoft Authenticator, Authy).</p>
              <button type="button" className="btn btn-primary" onClick={startEnrol}>Set up 2FA</button>
            </>
          )}
          {enrol && (
            <div className="ac-enrol">
              <img src={enrol.qr} alt="Scan this QR code with your authenticator app" width={200} height={200} />
              <div>
                <p style={{ marginTop: 0, fontSize: 13 }}>1. Scan the QR code, or type this key: <code className="ac-secret">{enrol.secret}</code></p>
                <p style={{ fontSize: 13 }}>2. Enter the 6-digit code it shows:</p>
                <input inputMode="numeric" maxLength={6} value={otp} onChange={(e) => setOtp(e.target.value.replace(/\D/g, ""))} placeholder="123456" aria-label="Authenticator code" />
                <div className="ac-modal-actions" style={{ justifyContent: "flex-start" }}>
                  <button type="button" className="btn btn-primary" disabled={otp.length !== 6} onClick={confirmEnrol}>Turn on 2FA</button>
                  <button type="button" className="btn btn-outline" onClick={() => setEnrol(null)}>Cancel</button>
                </div>
              </div>
            </div>
          )}
          {security.totp_enabled && (
            <button type="button" className="btn btn-outline" onClick={() => setDisableForm({ password: "", otp: "" })}>Turn off 2FA…</button>
          )}

          <hr className="ac-hr" />
          <h4 style={{ margin: "0 0 6px" }}>Sign out everyone</h4>
          <p className="muted" style={{ fontSize: 12.5, marginTop: 0 }}>Ends every session in the organisation except yours (web and mobile). Use after a suspected password leak.</p>
          <button type="button" className="btn btn-outline" onClick={() => setSignOutAll({ confirm_password: "" })}>Sign out everyone…</button>
        </div>
      </div>

      <div className="card">
        <div className="card-title-row"><h3>View-as sessions</h3></div>
        <SmartTable className="data-table" exportName="View_As_Sessions">
          <thead><tr><th>Started</th><th>Super Admin</th><th>Viewed as</th><th>Role</th><th>Reason</th><th>Ended</th><th>IP</th></tr></thead>
          <tbody>
            {sessions.length === 0 && <tr className="empty-row"><td colSpan={7}>No view-as sessions yet.</td></tr>}
            {sessions.map((s) => (
              <tr key={s.id}>
                <td>{fmtDateTime(s.started_at)}</td><td>{s.super_admin_name}</td><td>{s.target_name}</td>
                <td>{ROLE_LABELS[s.target_role] || s.target_role}</td><td>{s.reason || "—"}</td>
                <td>{s.ended_at ? fmtDateTime(s.ended_at) : <span className="ac-pill danger">Open / expired</span>}</td><td>{s.ip || "—"}</td>
              </tr>
            ))}
          </tbody>
        </SmartTable>
      </div>

      {disableForm && (
        <Modal title="Turn off two-factor sign-in" onClose={() => setDisableForm(null)}>
          <div className="form-field"><label htmlFor="d-pass">Password</label><input id="d-pass" type="password" value={disableForm.password} onChange={(e) => setDisableForm((f) => ({ ...f, password: e.target.value }))} /></div>
          <div className="form-field"><label htmlFor="d-otp">Current authenticator code</label><input id="d-otp" inputMode="numeric" maxLength={6} value={disableForm.otp} onChange={(e) => setDisableForm((f) => ({ ...f, otp: e.target.value.replace(/\D/g, "") }))} /></div>
          <div className="ac-modal-actions">
            <button type="button" className="btn btn-outline" onClick={() => setDisableForm(null)}>Cancel</button>
            <button type="button" className="btn btn-primary" onClick={async () => {
              try {
                const { data } = await client.post("/auth/2fa/disable", disableForm);
                setSecurity((s) => ({ ...s, totp_enabled: false }));
                setNotice({ kind: "ok", text: data.message });
              } catch (e) {
                setNotice({ kind: "error", text: errText(e, "Could not turn off 2FA.") });
              }
              setDisableForm(null);
            }}>Turn off</button>
          </div>
        </Modal>
      )}
      {signOutAll && (
        <Modal title="Sign out everyone" onClose={() => setSignOutAll(null)}>
          <div className="form-field"><label htmlFor="soa-pass">Your password</label><input id="soa-pass" type="password" value={signOutAll.confirm_password} onChange={(e) => setSignOutAll({ confirm_password: e.target.value })} /></div>
          <div className="ac-modal-actions">
            <button type="button" className="btn btn-outline" onClick={() => setSignOutAll(null)}>Cancel</button>
            <button type="button" className="btn btn-primary" disabled={!signOutAll.confirm_password} onClick={async () => {
              try {
                const { data } = await client.post("/admin/sign-out-everyone", signOutAll);
                setNotice({ kind: "ok", text: data.message });
              } catch (e) {
                setNotice({ kind: "error", text: errText(e, "Could not sign everyone out.") });
              }
              setSignOutAll(null);
            }}>Sign everyone out</button>
          </div>
        </Modal>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// System health
// ---------------------------------------------------------------------------
function SystemHealth() {
  const [data, setData] = useState(null);
  const [open, setOpen] = useState(null);
  const [error, setError] = useState("");
  const load = () => client.get("/admin/system/health").then((r) => setData(r.data)).catch((e) => setError(errText(e, "Could not run the checks.")));
  useEffect(() => { load(); }, []);
  if (error) return <div className="login-error">{error}</div>;
  if (!data) return <Loader />;
  return (
    <div className="ac-stack">
      <div className="card">
        <div className="card-title-row"><h3>Data health checks</h3>
          <button type="button" className="btn btn-sm btn-outline" onClick={() => { setData(null); load(); }}>Run again</button></div>
        <SmartTable className="data-table" plain exportName="Data_Health_Checks">
          <thead><tr><th>Check</th><th>Result</th><th>People</th></tr></thead>
          <tbody>
            {data.checks.map((check) => (
              <tr key={check.key}>
                <td>{check.label}</td>
                <td><span className={`ac-pill ${check.status === "ok" ? "ok" : "warn"}`}>{check.status === "ok" ? "OK" : `${check.count} to fix`}</span></td>
                <td>
                  {check.count > 0 && (
                    <button type="button" className="btn btn-sm btn-outline" onClick={() => setOpen(open === check.key ? null : check.key)}>
                      {open === check.key ? "Hide" : "Show"}
                    </button>
                  )}
                  {open === check.key && (
                    <ul className="ac-people">
                      {check.people.map((p) => <li key={p.id}>{p.code} — {p.name} <span className="muted">({p.role})</span></li>)}
                      {check.count > check.people.length && <li className="muted">…and {check.count - check.people.length} more</li>}
                    </ul>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </SmartTable>
      </div>
      <div className="ac-grid-2">
        <div className="card">
          <div className="card-title-row"><h3>Records</h3></div>
          <SmartTable className="data-table" plain exportName="Record_Counts">
            <thead><tr><th>Table</th><th>Rows</th></tr></thead>
            <tbody>{Object.entries(data.tables).map(([name, count]) => <tr key={name}><td><code>{name}</code></td><td>{fmtNum(count)}</td></tr>)}</tbody>
          </SmartTable>
        </div>
        <div className="card">
          <div className="card-title-row"><h3>Platform</h3></div>
          <dl className="ac-dl">
            <dt>Database</dt><dd>{data.database}</dd>
            <dt>Server time (UTC)</dt><dd>{fmtDateTime(data.server_time_utc)}</dd>
            <dt>Open view-as sessions</dt><dd>{data.open_view_as_sessions}</dd>
            <dt>Max Super Admins</dt><dd>{data.settings.super_admin_max}</dd>
            <dt>2FA required for Super Admin</dt><dd>{data.settings.require_2fa_super_admin ? "Yes" : "No"}</dd>
            <dt>Lock after failed sign-ins</dt><dd>{data.settings.login_max_attempts} tries, {data.settings.lockout_minutes} min</dd>
          </dl>
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
export default function AdminConsole() {
  const [params, setParams] = useSearchParams();
  const tab = useMemo(() => {
    const requested = params.get("tab");
    return TABS.some(([key]) => key === requested) ? requested : "overview";
  }, [params]);
  const goTo = (key) => setParams(key === "overview" ? {} : { tab: key });

  return (
    <AppLayout title="Admin Console" subtitle="Organisation-wide control: approvals, people & access, audit trail, settings and system health.">
      <div className="ac-tabs" role="tablist" aria-label="Admin Console sections">
        {TABS.map(([key, label]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} className={`ac-tab${tab === key ? " active" : ""}`} onClick={() => goTo(key)}>
            {label}
          </button>
        ))}
      </div>
      {tab === "overview" && <Overview goTo={goTo} />}
      {tab === "approvals" && <Approvals />}
      {tab === "users" && <Users />}
      {tab === "roles" && <RoleMatrix />}
      {tab === "audit" && <AuditLog />}
      {tab === "organisation" && <Organisation />}
      {tab === "security" && <Security />}
      {tab === "system" && <SystemHealth />}
    </AppLayout>
  );
}

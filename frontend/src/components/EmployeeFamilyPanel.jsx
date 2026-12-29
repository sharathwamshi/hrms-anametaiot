import { useEffect, useState } from "react";
import client from "../api/client";
import { isValidFamilyPhone, sanitizeFamilyPhone } from "../utils/familyMemberPhone.js";

const PHONE_ERROR = "Phone number must contain exactly 10 digits (0-9).";

const EMPTY_MEMBER = {
  name: "",
  relationship: "",
  date_of_birth: "",
  phone: "",
  is_emergency_contact: false,
  notes: "",
};

function FamilyMembersIcon() {
  return (
    <svg className="my-profile-icon" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
      <path d="M16 20v-1.5a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4V20" />
      <circle cx="9" cy="7" r="3.5" />
      <path d="M16 4.2a3.5 3.5 0 0 1 0 6.7M18 14.5a4 4 0 0 1 4 4V20" />
    </svg>
  );
}

export default function EmployeeFamilyPanel({ employeeId, canEdit = true, profileView = false }) {
  const [members, setMembers] = useState([]);
  const [form, setForm] = useState(EMPTY_MEMBER);
  const [editingId, setEditingId] = useState(null);
  const [formOpen, setFormOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [removingId, setRemovingId] = useState(null);
  const [error, setError] = useState("");
  const [phoneError, setPhoneError] = useState("");

  const load = async () => {
    setLoading(true);
    try {
      const { data } = await client.get("/profile/family", {
        params: employeeId ? { user_id: employeeId } : undefined,
      });
      setMembers(data);
    } catch (err) {
      setError(err?.response?.data?.message || "Could not load family information.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, [employeeId]);

  const submit = async (event) => {
    event.preventDefault();
    if (profileView && busy) return;
    setError("");
    if (!isValidFamilyPhone(form.phone) || phoneError) {
      setPhoneError(PHONE_ERROR);
      return;
    }
    setPhoneError("");
    setBusy(true);
    try {
      const params = employeeId ? { user_id: employeeId } : undefined;
      if (editingId) {
        await client.put(`/profile/family/${editingId}`, form);
      } else {
        await client.post("/profile/family", form, { params });
      }
      setForm(EMPTY_MEMBER);
      setEditingId(null);
      setPhoneError("");
      setFormOpen(false);
      await load();
    } catch (err) {
      setError(err?.response?.data?.message || "Could not save this family member.");
    } finally {
      setBusy(false);
    }
  };

  const remove = async (memberId) => {
    if (!window.confirm("Remove this family member?")) return;
    if (profileView && removingId) return;
    setError("");
    setRemovingId(memberId);
    try {
      await client.delete(`/profile/family/${memberId}`);
      await load();
    } catch (err) {
      setError(err?.response?.data?.message || "Could not remove this family member.");
    } finally {
      setRemovingId(null);
    }
  };

  const edit = (member) => {
    setEditingId(member.id);
    setFormOpen(true);
    const digits = sanitizeFamilyPhone(member.phone || "");
    const phone = digits.slice(0, 10);
    setForm({
      name: member.name,
      relationship: member.relationship,
      date_of_birth: member.date_of_birth || "",
      phone,
      is_emergency_contact: member.is_emergency_contact,
      notes: member.notes || "",
    });
    setPhoneError(
      digits.length > 10 || !isValidFamilyPhone(phone) ? PHONE_ERROR : "",
    );
  };

  const addFamilyMember = () => {
    setEditingId(null);
    setForm(EMPTY_MEMBER);
    setPhoneError("");
    setFormOpen(true);
  };

  const cancelEdit = () => {
    setEditingId(null);
    setForm(EMPTY_MEMBER);
    setPhoneError("");
    setFormOpen(false);
  };

  const changePhone = (rawValue) => {
    const digits = sanitizeFamilyPhone(rawValue);
    setForm((current) => ({ ...current, phone: digits.slice(0, 10) }));
    setPhoneError(
      digits.length > 10 || (rawValue.length > 0 && !isValidFamilyPhone(digits))
        ? PHONE_ERROR
        : "",
    );
  };

  const pastePhone = (event) => {
    event.preventDefault();
    const pasted = event.clipboardData.getData("text");
    const digits = sanitizeFamilyPhone(pasted);
    if (digits.length > 10) {
      setPhoneError(PHONE_ERROR);
      return;
    }
    setForm((current) => ({ ...current, phone: digits }));
    setPhoneError(
      pasted.length > 0 && !isValidFamilyPhone(digits) ? PHONE_ERROR : "",
    );
  };

  return (
    <section className={`card${profileView ? " my-profile-family-card" : ""}`} aria-labelledby={`family-members-${employeeId || "me"}`}>
      <div className={`card-title-row${profileView ? " my-profile-panel-heading" : ""}`}>
        <div>
          <div className={profileView ? "my-profile-card-title" : ""}>
            {profileView && <FamilyMembersIcon />}
            <h3 id={`family-members-${employeeId || "me"}`}>Family Members</h3>
          </div>
          {profileView && <p className="muted my-profile-panel-description">Manage your family and emergency contact information.</p>}
        </div>
        {canEdit && !formOpen && (
          <button type="button" className={`btn btn-sm ${profileView ? "btn-primary" : "btn-outline"}`} onClick={addFamilyMember}>
            {profileView ? "Add Family Member" : "Add family member"}
          </button>
        )}
      </div>
      {error && <div className="login-error" role="alert">{error}</div>}
      {loading ? <p className="muted">Loading family information…</p> : members.length === 0 ? (
        <div className={profileView ? "my-profile-empty-state" : ""}>
          <p className="muted">No family members added.</p>
        </div>
      ) : profileView ? (
        <div className="table-wrap my-profile-table-wrap">
          <table className="data-table my-profile-table">
            <thead>
              <tr><th>#</th><th>Name</th><th>Relationship</th><th>Date of birth</th><th>Phone number</th>{canEdit && <th>Actions</th>}</tr>
            </thead>
            <tbody>
              {members.map((member, index) => (
                <tr key={member.id}>
                  <td>{index + 1}</td>
                  <td>
                    <strong>{member.name}</strong>
                    {member.is_emergency_contact && <span className="my-profile-emergency-tag">Emergency contact</span>}
                    {member.notes && <div className="muted my-profile-family-note">{member.notes}</div>}
                  </td>
                  <td><span className="my-profile-relationship-badge">{member.relationship || "Not provided"}</span></td>
                  <td>{member.date_of_birth || "Not provided"}</td>
                  <td>{member.phone || "Not provided"}</td>
                  {canEdit && (
                    <td>
                      <div className="my-profile-table-actions">
                        <button type="button" className="btn btn-sm btn-outline" onClick={() => edit(member)}>Edit</button>
                        <button type="button" className="btn btn-sm btn-outline" disabled={Boolean(removingId)} onClick={() => remove(member.id)}>
                          {removingId === member.id ? "Removing…" : "Delete"}
                        </button>
                      </div>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div style={{ display: "grid", gap: 8, marginBottom: canEdit ? 16 : 0 }}>
          {members.map((member) => (
            <div className="flex-between" key={member.id} style={{ borderTop: "1px solid var(--color-border)", paddingTop: 8, gap: 10 }}>
              <div>
                <strong>{member.name}</strong> · {member.relationship}
                <div className="muted" style={{ fontSize: 11.5 }}>
                  {member.date_of_birth || "Date of birth not provided"}
                  {member.phone ? ` · ${member.phone}` : ""}
                  {member.is_emergency_contact ? " · Emergency contact" : ""}
                </div>
                {member.notes && <div className="muted" style={{ fontSize: 11.5 }}>{member.notes}</div>}
              </div>
              {canEdit && (
                <div style={{ display: "flex", gap: 6 }}>
                  <button type="button" className="btn btn-sm btn-outline" onClick={() => edit(member)}>Edit</button>
                  <button type="button" className="btn btn-sm btn-outline" onClick={() => remove(member.id)}>Remove</button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
      {canEdit && formOpen && (
        <form onSubmit={submit}>
          <div className="form-grid">
            <div className="form-field">
              <label>Name</label>
              <input required maxLength={150} value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} />
            </div>
            <div className="form-field">
              <label>Relationship</label>
              <input required maxLength={100} value={form.relationship} onChange={(event) => setForm({ ...form, relationship: event.target.value })} />
            </div>
          </div>
          <div className="form-grid">
            <div className="form-field">
              <label>Date of birth (optional)</label>
              <input type="date" value={form.date_of_birth} onChange={(event) => setForm({ ...form, date_of_birth: event.target.value })} />
            </div>
            <div className="form-field">
              <label htmlFor={`family-phone-${employeeId || "me"}`}>Phone number (10 digits)</label>
              <input
                id={`family-phone-${employeeId || "me"}`}
                className="family-member-phone-input"
                type="tel"
                inputMode="numeric"
                autoComplete="tel-national"
                maxLength={10}
                value={form.phone}
                aria-invalid={Boolean(phoneError)}
                aria-describedby={phoneError ? `family-phone-error-${employeeId || "me"}` : undefined}
                onChange={(event) => changePhone(event.target.value)}
                onPaste={pastePhone}
              />
              {phoneError && (
                <small id={`family-phone-error-${employeeId || "me"}`} className="family-member-phone-error" role="alert">
                  {phoneError}
                </small>
              )}
            </div>
          </div>
          <div className="form-field">
            <label>Other relevant information</label>
            <textarea maxLength={500} value={form.notes} onChange={(event) => setForm({ ...form, notes: event.target.value })} />
          </div>
          <label style={{ display: "flex", gap: 8, alignItems: "center", marginBottom: 12 }}>
            <input type="checkbox" checked={form.is_emergency_contact} onChange={(event) => setForm({ ...form, is_emergency_contact: event.target.checked })} />
            Designated emergency contact
          </label>
          <div style={{ display: "flex", gap: 8 }}>
            <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>{busy ? "Saving…" : editingId ? "Save changes" : "Add family member"}</button>
            <button type="button" className="btn btn-outline btn-sm" disabled={busy} onClick={cancelEdit}>Cancel</button>
          </div>
        </form>
      )}
    </section>
  );
}

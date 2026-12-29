import { useEffect, useRef, useState } from "react";
import client from "../api/client";
import AppLayout from "../components/AppLayout";
import { useAuth } from "../context/AuthContext";
import EmployeeFamilyPanel from "../components/EmployeeFamilyPanel";
import EmployeeDocumentsPanel from "../components/EmployeeDocumentsPanel";
import EmployeeAvatar from "../components/EmployeeAvatar";

const PROFILE_TABS = [
  { id: "personal", label: "Personal Information", icon: "user" },
  { id: "family", label: "Family Members", icon: "users" },
  { id: "documents", label: "Documents", icon: "file" },
  { id: "security", label: "Security", icon: "shield" },
];

const EMPLOYMENT_STATUS = {
  active: "Active",
  resignation_pending: "Resignation pending manager review",
  notice_period: "Serving notice period",
  left: "Left the company",
};
const MAX_PROFILE_PHOTO_BYTES = 5 * 1024 * 1024;
const PROFILE_PHOTO_TYPES = new Set(["image/png", "image/jpeg", "image/webp"]);
const MARITAL_STATUS_OPTIONS = ["Single", "Married", "Separated", "Divorced", "Widowed"];

function ProfileIcon({ name }) {
  const paths = {
    user: <><circle cx="12" cy="8" r="3.5" /><path d="M5 20a7 7 0 0 1 14 0" /></>,
    users: <><path d="M16 20v-1.5a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4V20" /><circle cx="9" cy="7" r="3.5" /><path d="M16 4.2a3.5 3.5 0 0 1 0 6.7M18 14.5a4 4 0 0 1 4 4V20" /></>,
    file: <><path d="M6 2h8l5 5v15H6a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2Z" /><path d="M14 2v6h5M8 13h8M8 17h8" /></>,
    shield: <><path d="M12 22s8-4 8-11V5l-8-3-8 3v6c0 7 8 11 8 11Z" /><path d="m9 12 2 2 4-4" /></>,
    basic: <><circle cx="12" cy="8" r="3.5" /><path d="M5 20a7 7 0 0 1 14 0" /></>,
    contact: <><path d="M21 15v4a2 2 0 0 1-2.2 2A19.8 19.8 0 0 1 3 5.2 2 2 0 0 1 5 3h4l2 5-2.5 1.5a15 15 0 0 0 6 6L16 13Z" /></>,
    identity: <><rect x="3" y="5" width="18" height="14" rx="2" /><circle cx="9" cy="11" r="2" /><path d="M6 16a3 3 0 0 1 6 0M14 10h4M14 14h4" /></>,
    emergency: <><path d="M12 22s8-4 8-11V5l-8-3-8 3v6c0 7 8 11 8 11Z" /><path d="M12 8v8M8 12h8" /></>,
  };
  return (
    <svg className="my-profile-icon" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
      {paths[name]}
    </svg>
  );
}

function profileInitials(name = "") {
  return name.trim().split(/\s+/).slice(0, 2).map((part) => part[0] || "").join("").toUpperCase() || "?";
}

function ProfileValue({ label, value, editing, onChange, type = "text", maxLength, max, required = false, multiline = false, sensitive = false, revealed = false, horizontal = false, options }) {
  const shown = value || "";
  const displayValue = !shown ? "Not provided" : sensitive && !revealed
    ? `${"*".repeat(Math.max(4, shown.length - 4))}${shown.slice(-4)}`
    : shown;
  return (
    <div className={`my-profile-field${horizontal ? " my-profile-field-horizontal" : ""}${multiline ? " my-profile-field-multiline" : ""}`}>
      <div className="my-profile-field-label">{label}</div>
      {horizontal && <span className="my-profile-field-separator" aria-hidden="true">:</span>}
      {editing ? (
        options
          ? <select aria-label={label} value={shown} onChange={(event) => onChange(event.target.value)}>
            <option value="">Select marital status</option>
            {options.map((option) => <option key={option} value={option}>{option}</option>)}
          </select>
          : multiline
          ? <textarea rows={2} maxLength={maxLength} value={shown} onChange={(event) => onChange(event.target.value)} />
          : <input type={sensitive && !revealed ? "password" : type} maxLength={maxLength} max={max} required={required} value={shown} onChange={(event) => onChange(event.target.value)} />
      ) : (
        <div className="my-profile-field-value">{displayValue}</div>
      )}
    </div>
  );
}

function ProfileInfoCard({ icon, title, editing, onEdit, children, className = "" }) {
  return (
    <section className={`card my-profile-info-card${className ? ` ${className}` : ""}`}>
      <div className="my-profile-card-heading">
        <div className="my-profile-card-title">
          <ProfileIcon name={icon} />
          <h3>{title}</h3>
        </div>
        {!editing && onEdit && (
          <button type="button" className="btn btn-sm btn-outline" onClick={onEdit}>Edit</button>
        )}
      </div>
      <div className="my-profile-field-list">{children}</div>
    </section>
  );
}

export default function Profile() {
  const { user, setUser } = useAuth();
  const [form, setForm] = useState({ current_password: "", new_password: "" });
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [passwordBusy, setPasswordBusy] = useState(false);
  const [showPasswords, setShowPasswords] = useState(false);
  const [employmentError, setEmploymentError] = useState("");
  const [employmentBusy, setEmploymentBusy] = useState(false);
  const [today, setToday] = useState(new Date());
  const [profile, setProfile] = useState(null);
  const [savedProfile, setSavedProfile] = useState(null);
  const [editingProfile, setEditingProfile] = useState(false);
  const [profileBusy, setProfileBusy] = useState(false);
  const [profileError, setProfileError] = useState("");
  const [profileSuccess, setProfileSuccess] = useState("");
  const [activeTab, setActiveTab] = useState("personal");
  const [revealSensitive, setRevealSensitive] = useState(false);
  const [photoFile, setPhotoFile] = useState(null);
  const [photoPreviewUrl, setPhotoPreviewUrl] = useState("");
  const [photoBusy, setPhotoBusy] = useState(false);
  const [photoError, setPhotoError] = useState("");
  const [photoSuccess, setPhotoSuccess] = useState("");
  const photoInputRef = useRef(null);

  useEffect(() => {
    if (!photoFile) {
      setPhotoPreviewUrl("");
      return undefined;
    }
    const previewUrl = URL.createObjectURL(photoFile);
    setPhotoPreviewUrl(previewUrl);
    return () => URL.revokeObjectURL(previewUrl);
  }, [photoFile]);

  useEffect(() => {
    const timer = setInterval(() => setToday(new Date()), 60_000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    client.get(`/employees/${user.id}`)
      .then(({ data }) => setUser(data))
      .catch((err) => setEmploymentError(err?.response?.data?.message || "Could not load your employment status."));
  }, [setUser, user.id]);

  useEffect(() => {
    client.get("/profile/me")
      .then(({ data }) => {
        setProfile(data);
        setSavedProfile(data);
      })
      .catch((err) => setProfileError(err?.response?.data?.message || "Could not load your personal information."));
  }, []);

  const withdrawResignation = async () => {
    if (!window.confirm("Withdraw your resignation request and return your employment status to Active?")) return;
    setEmploymentBusy(true);
    setEmploymentError("");
    try {
      const { data } = await client.post("/employees/me/resignation/withdraw");
      setUser(data.user);
    } catch (err) {
      setEmploymentError(err?.response?.data?.message || "Could not withdraw your resignation.");
    } finally {
      setEmploymentBusy(false);
    }
  };

  const daysUntilLastWorkingDay = (lastWorkingDay) => {
    if (!lastWorkingDay) return null;
    const [year, month, day] = lastWorkingDay.split("-").map(Number);
    const end = Date.UTC(year, month - 1, day);
    const current = Date.UTC(today.getFullYear(), today.getMonth(), today.getDate());
    return Math.max(0, Math.ceil((end - current) / 86_400_000));
  };
  const noticeDaysRemaining = user.last_working_day
    ? daysUntilLastWorkingDay(user.last_working_day)
    : null;

  const submit = async (event) => {
    event.preventDefault();
    setError("");
    setMessage("");
    setPasswordBusy(true);
    try {
      await client.post("/auth/change-password", form);
      setMessage("Password updated successfully.");
      setForm({ current_password: "", new_password: "" });
    } catch (err) {
      setError(err?.response?.data?.message || "Could not update password.");
    } finally {
      setPasswordBusy(false);
    }
  };

  const saveProfile = async (event) => {
    event.preventDefault();
    if (profileBusy) return;
    setProfileBusy(true);
    setProfileError("");
    setProfileSuccess("");
    try {
      const editableFields = [
        "email", "phone", "date_of_birth", "gender",
        "blood_group", "marital_status", "residential_address", "permanent_address", "emergency_contact_name",
        "emergency_contact_relationship", "emergency_contact_phone",
        "location", "pan", "bank_account_name", "bank_account_number", "ifsc_code",
      ];
      const payload = Object.fromEntries(editableFields.map((field) => [field, profile[field]]));
      const { data } = await client.patch("/profile/me", payload);
      setProfile(data.profile);
      setSavedProfile(data.profile);
      setUser(data.user);
      setEditingProfile(false);
      setRevealSensitive(false);
      setProfileSuccess(data.message || "Profile updated successfully.");
    } catch (err) {
      setProfileError(err?.response?.data?.message || "Could not save your profile.");
    } finally {
      setProfileBusy(false);
    }
  };

  const startEditing = () => {
    setProfile(savedProfile);
    setEditingProfile(true);
    setRevealSensitive(false);
    setProfileError("");
    setProfileSuccess("");
  };
  const updateProfileField = (field, value) => setProfile((current) => ({ ...current, [field]: value }));
  const cancelEditing = () => {
    setProfile(savedProfile);
    setEditingProfile(false);
    setRevealSensitive(false);
    setProfileError("");
    setProfileSuccess("");
  };

  const selectTab = (tabId) => {
    setActiveTab(tabId);
    if (tabId !== "personal") setRevealSensitive(false);
  };

  const chooseProfilePhoto = (event) => {
    const selectedFile = event.target.files?.[0];
    if (!selectedFile) return;
    setPhotoError("");
    setPhotoSuccess("");
    if (!PROFILE_PHOTO_TYPES.has(selectedFile.type)) {
      setPhotoFile(null);
      setPhotoError("Choose a PNG, JPG, JPEG, or WEBP image.");
      event.target.value = "";
      return;
    }
    if (!selectedFile.size || selectedFile.size > MAX_PROFILE_PHOTO_BYTES) {
      setPhotoFile(null);
      setPhotoError("Profile photos must be between 1 byte and 5 MB.");
      event.target.value = "";
      return;
    }
    setPhotoFile(selectedFile);
  };

  const cancelProfilePhoto = () => {
    setPhotoFile(null);
    setPhotoPreviewUrl("");
    setPhotoError("");
    setPhotoSuccess("");
    if (photoInputRef.current) photoInputRef.current.value = "";
  };

  const saveProfilePhoto = async () => {
    if (!photoFile || photoBusy) return;
    setPhotoBusy(true);
    setPhotoError("");
    setPhotoSuccess("");
    const upload = new FormData();
    upload.append("photo", photoFile);
    try {
      const { data } = await client.post("/profile/me/photo", upload);
      setUser(data.user);
      setPhotoFile(null);
      setPhotoPreviewUrl("");
      if (photoInputRef.current) photoInputRef.current.value = "";
      setPhotoSuccess(data.message || "Profile photo updated successfully.");
    } catch (err) {
      setPhotoError(err?.response?.data?.message || "Could not update your profile photo.");
    } finally {
      setPhotoBusy(false);
    }
  };

  const initials = profileInitials(user.full_name);
  const employmentStatus = user.employment_status || "active";
  return (
    <AppLayout title="My Profile" subtitle="Manage your personal information and account settings.">
      <div className="my-profile-page">
        <section className="card my-profile-summary" aria-label="Profile summary">
          <div className="my-profile-avatar-area">
            <div className="my-profile-avatar">
              <EmployeeAvatar
                src={photoPreviewUrl || user.avatar_url}
                alt=""
                fallback={<span aria-hidden="true">{initials}</span>}
              />
              <button
                type="button"
                className="my-profile-avatar-camera"
                aria-label="Choose profile photo"
                title="Choose profile photo"
                disabled={photoBusy}
                onClick={() => photoInputRef.current?.click()}
              >
                <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M4 8h3l1.5-2h7L17 8h3v11H4z" />
                  <circle cx="12" cy="13" r="3.5" />
                </svg>
              </button>
            </div>
            <input
              ref={photoInputRef}
              className="my-profile-photo-input"
              type="file"
              accept="image/png,image/jpeg,image/webp"
              aria-label="Select a profile photo"
              onChange={chooseProfilePhoto}
            />
            {photoFile && (
              <div className="my-profile-photo-actions">
                <button type="button" className="btn btn-primary btn-sm" disabled={photoBusy} onClick={saveProfilePhoto}>
                  {photoBusy ? "Saving…" : "Save"}
                </button>
                <button type="button" className="btn btn-outline btn-sm" disabled={photoBusy} onClick={cancelProfilePhoto}>Cancel</button>
              </div>
            )}
            {photoError && <div className="my-profile-photo-message error" role="alert">{photoError}</div>}
            {photoSuccess && <div className="my-profile-photo-message success" role="status">{photoSuccess}</div>}
          </div>
          <div className="my-profile-summary-main">
            <div className="my-profile-name-row">
              <h2>{user.full_name}</h2>
              <span className={`my-profile-status ${employmentStatus === "active" ? "active" : ""}`}>
                {EMPLOYMENT_STATUS[employmentStatus] || "Active"}
              </span>
            </div>
            <div className="my-profile-summary-meta">
              <span>{user.designation || "Designation not provided"}</span>
              <span>Employee ID: {user.employee_code || "Not provided"}</span>
              <span>{user.department || "Department not provided"}</span>
              <span>Manager: {user.manager_name || "Not provided"}</span>
              <span>Joined: {user.date_of_joining || "Not provided"}</span>
            </div>
            {user.employment_status === "notice_period" && user.last_working_day && (
              <div className="muted my-profile-employment-note">
                Last working day: {user.last_working_day} · {noticeDaysRemaining} {noticeDaysRemaining === 1 ? "day" : "days"} remaining
              </div>
            )}
            {user.employment_status === "resignation_pending" && (
              <div className="muted my-profile-employment-note">
                Your manager or HR will review your request and confirm the notice period if accepted.
              </div>
            )}
            {employmentError && <div className="login-error my-profile-inline-error" role="alert">{employmentError}</div>}
            {["resignation_pending", "notice_period"].includes(employmentStatus) && (
              <button type="button" className="btn btn-outline btn-sm my-profile-resign-button" disabled={employmentBusy} onClick={withdrawResignation}>
                {employmentBusy ? "Please wait…" : "Withdraw resignation"}
              </button>
            )}
          </div>
        </section>

        <nav className="my-profile-tabs" role="tablist" aria-label="Profile sections">
          {PROFILE_TABS.map((tab) => (
            <button
              key={tab.id}
              type="button"
              id={`my-profile-tab-${tab.id}`}
              role="tab"
              className={`my-profile-tab${activeTab === tab.id ? " active" : ""}`}
              aria-selected={activeTab === tab.id}
              aria-controls={`my-profile-panel-${tab.id}`}
              tabIndex={activeTab === tab.id ? 0 : -1}
              onClick={() => selectTab(tab.id)}
              onKeyDown={(event) => {
                if (!["ArrowRight", "ArrowLeft"].includes(event.key)) return;
                event.preventDefault();
                const direction = event.key === "ArrowRight" ? 1 : -1;
                const currentIndex = PROFILE_TABS.findIndex((item) => item.id === activeTab);
                const nextTab = PROFILE_TABS[(currentIndex + direction + PROFILE_TABS.length) % PROFILE_TABS.length];
                selectTab(nextTab.id);
                window.requestAnimationFrame(() => document.getElementById(`my-profile-tab-${nextTab.id}`)?.focus());
              }}
            >
              <ProfileIcon name={tab.icon} />
              <span>{tab.label}</span>
            </button>
          ))}
        </nav>

        {activeTab === "personal" && (
          <div id="my-profile-panel-personal" className="my-profile-tab-content" role="tabpanel" aria-labelledby="my-profile-tab-personal" tabIndex={0}>
            {profileError && <div className="login-error" role="alert">{profileError}</div>}
            {profileSuccess && <p className="my-profile-success" role="status">{profileSuccess}</p>}
            {profile ? (
              <form onSubmit={saveProfile}>
                {editingProfile && (
                  <div className="my-profile-sensitive-control">
                    <span className="muted">Sensitive values are masked until you reveal them.</span>
                    <button type="button" className="btn btn-sm btn-outline" onClick={() => setRevealSensitive((value) => !value)}>
                      {revealSensitive ? "Mask sensitive details" : "Show sensitive details"}
                    </button>
                  </div>
                )}
                <div className="my-profile-info-grid">
                  <ProfileInfoCard icon="basic" title="Basic Information" editing={editingProfile} onEdit={startEditing} className="my-profile-basic-info">
                    <ProfileValue label="Full Name" value={profile.full_name || user.full_name} horizontal />
                    <ProfileValue label="Date of Birth" value={profile.date_of_birth} editing={editingProfile} onChange={(value) => updateProfileField("date_of_birth", value)} type="date" max={new Date().toISOString().slice(0, 10)} horizontal />
                    <ProfileValue label="Gender" value={profile.gender} editing={editingProfile} onChange={(value) => updateProfileField("gender", value)} maxLength={30} horizontal />
                    <ProfileValue label="Blood Group" value={profile.blood_group} editing={editingProfile} onChange={(value) => updateProfileField("blood_group", value)} maxLength={10} horizontal />
                    <ProfileValue label="Marital Status" value={profile.marital_status} editing={editingProfile} onChange={(value) => updateProfileField("marital_status", value)} horizontal options={MARITAL_STATUS_OPTIONS} />
                  </ProfileInfoCard>

                  <ProfileInfoCard icon="contact" title="Contact & Address" editing={editingProfile} onEdit={startEditing}>
                    <ProfileValue label="Mobile Number" value={profile.phone} editing={editingProfile} onChange={(value) => updateProfileField("phone", value)} type="tel" maxLength={20} horizontal />
                    <ProfileValue label="Email Address" value={profile.email} editing={editingProfile} onChange={(value) => updateProfileField("email", value)} type="email" maxLength={150} required horizontal />
                    <ProfileValue label="Residential Address" value={profile.residential_address} editing={editingProfile} onChange={(value) => updateProfileField("residential_address", value)} multiline maxLength={2000} horizontal />
                    <ProfileValue label="Permanent Address" value={profile.permanent_address} editing={editingProfile} onChange={(value) => updateProfileField("permanent_address", value)} multiline maxLength={2000} horizontal />
                  </ProfileInfoCard>

                  <ProfileInfoCard icon="identity" title="Identity, Location & Bank Details" editing={editingProfile} onEdit={startEditing}>
                    <ProfileValue label="PAN Number" value={profile.pan} editing={editingProfile} onChange={(value) => updateProfileField("pan", value.toUpperCase())} maxLength={10} sensitive revealed={revealSensitive} horizontal />
                    <ProfileValue label="Bank Account Name" value={profile.bank_account_name} editing={editingProfile} onChange={(value) => updateProfileField("bank_account_name", value)} maxLength={150} horizontal />
                    <ProfileValue label="Bank Account Number" value={profile.bank_account_number} editing={editingProfile} onChange={(value) => updateProfileField("bank_account_number", value)} maxLength={40} sensitive revealed={revealSensitive} horizontal />
                    <ProfileValue label="IFSC Code" value={profile.ifsc_code} editing={editingProfile} onChange={(value) => updateProfileField("ifsc_code", value.toUpperCase())} maxLength={11} horizontal />
                    <ProfileValue label="Location" value={profile.location} editing={editingProfile} onChange={(value) => updateProfileField("location", value)} maxLength={120} horizontal />
                  </ProfileInfoCard>

                  <ProfileInfoCard icon="emergency" title="Emergency Contact" editing={editingProfile} onEdit={startEditing}>
                    <ProfileValue label="Contact Name" value={profile.emergency_contact_name} editing={editingProfile} onChange={(value) => updateProfileField("emergency_contact_name", value)} maxLength={150} horizontal />
                    <ProfileValue label="Relationship" value={profile.emergency_contact_relationship} editing={editingProfile} onChange={(value) => updateProfileField("emergency_contact_relationship", value)} maxLength={100} horizontal />
                    <ProfileValue label="Emergency Contact Phone" value={profile.emergency_contact_phone} editing={editingProfile} onChange={(value) => updateProfileField("emergency_contact_phone", value)} type="tel" maxLength={30} horizontal />
                  </ProfileInfoCard>
                </div>
                {editingProfile && (
                  <div className="my-profile-form-actions">
                    <button type="button" className="btn btn-outline" disabled={profileBusy} onClick={cancelEditing}>Cancel</button>
                    <button type="submit" className="btn btn-primary" disabled={profileBusy}>
                      {profileBusy ? "Saving…" : "Save changes"}
                    </button>
                  </div>
                )}
                {!editingProfile && (
                  <div className="my-profile-managed-note">
                    Employee name, role, designation, department, manager and compensation are maintained by HR.
                  </div>
                )}
              </form>
            ) : !profileError ? <p className="muted">Loading personal information…</p> : null}
          </div>
        )}

        {activeTab === "family" && (
          <div id="my-profile-panel-family" className="my-profile-tab-content" role="tabpanel" aria-labelledby="my-profile-tab-family" tabIndex={0}>
            <EmployeeFamilyPanel profileView />
          </div>
        )}
        {activeTab === "documents" && (
          <div id="my-profile-panel-documents" className="my-profile-tab-content" role="tabpanel" aria-labelledby="my-profile-tab-documents" tabIndex={0}>
            <EmployeeDocumentsPanel profileView />
          </div>
        )}
        {activeTab === "security" && (
          <section id="my-profile-panel-security" className="card my-profile-security-card" role="tabpanel" aria-labelledby="my-profile-tab-security" tabIndex={0}>
            <div className="my-profile-card-heading">
              <div className="my-profile-card-title">
                <ProfileIcon name="shield" />
                <h3>Change Password</h3>
              </div>
            </div>
            <p className="muted my-profile-security-description">Choose a strong password with at least 8 characters.</p>
            {message && <div className="my-profile-success" role="status">{message}</div>}
            {error && <div className="login-error" role="alert">{error}</div>}
            <form className="my-profile-password-form" onSubmit={submit}>
              <label className="form-field">
                <span>Current Password</span>
                <input type={showPasswords ? "text" : "password"} required autoComplete="current-password" value={form.current_password} onChange={(event) => setForm({ ...form, current_password: event.target.value })} />
              </label>
              <label className="form-field">
                <span>New Password</span>
                <input type={showPasswords ? "text" : "password"} required minLength={8} autoComplete="new-password" value={form.new_password} onChange={(event) => setForm({ ...form, new_password: event.target.value })} />
              </label>
              <label className="my-profile-password-toggle">
                <input type="checkbox" checked={showPasswords} onChange={(event) => setShowPasswords(event.target.checked)} />
                Show passwords
              </label>
              <button type="submit" className="btn btn-primary" disabled={passwordBusy || !form.current_password || !form.new_password}>
                {passwordBusy ? "Updating…" : "Update Password"}
              </button>
            </form>
          </section>
        )}
      </div>
    </AppLayout>
  );
}

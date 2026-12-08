import { createContext, useContext, useEffect, useState, useCallback } from "react";
import client from "../api/client";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [roleLabel, setRoleLabel] = useState("");
  const [hasClockInOut, setHasClockInOut] = useState(true);
  const [loading, setLoading] = useState(true);
  const [insuranceExpiryNoticeShown, setInsuranceExpiryNoticeShown] = useState(false);
  const [viewAs, setViewAs] = useState(false);
  const [security, setSecurity] = useState({ totp_enabled: false, must_enroll_2fa: false });

  const applySession = (data) => {
    setUser(data.user);
    setInsuranceExpiryNoticeShown(false);
    setRoleLabel(data.role_label);
    setHasClockInOut(data.has_clock_in_out);
    setViewAs(Boolean(data.view_as));
    setSecurity({ totp_enabled: Boolean(data.totp_enabled), must_enroll_2fa: Boolean(data.must_enroll_2fa) });
  };

  const hydrate = useCallback(async () => {
    const token = localStorage.getItem("hrms_token");
    if (!token) {
      setLoading(false);
      return;
    }
    try {
      const { data } = await client.get("/auth/me");
      applySession(data);
    } catch (e) {
      localStorage.removeItem("hrms_token");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    hydrate();
  }, [hydrate]);

  /** Throws the axios error; `error.response.data.totp_required` means "ask for the 2FA code". */
  const login = async (email, password, otp) => {
    const { data } = await client.post("/auth/login", { email, password, ...(otp ? { otp } : {}) });
    localStorage.setItem("hrms_token", data.access_token);
    localStorage.removeItem("hrms_admin_token");
    applySession(data);
    return data;
  };

  const logout = () => {
    localStorage.removeItem("hrms_token");
    localStorage.removeItem("hrms_admin_token");
    setUser(null);
    setViewAs(false);
    setInsuranceExpiryNoticeShown(false);
  };

  /** Super Admin: open the app as another person, read-only. */
  const startViewAs = async (userId, reason) => {
    const { data } = await client.post(`/admin/view-as/${userId}`, { reason });
    localStorage.setItem("hrms_admin_token", localStorage.getItem("hrms_token"));
    localStorage.setItem("hrms_token", data.access_token);
    window.location.href = "/";
  };

  const endViewAs = async () => {
    try {
      await client.post("/admin/view-as/end");
    } catch {
      /* the session may already have expired — restoring the admin session is what matters */
    }
    const adminToken = localStorage.getItem("hrms_admin_token");
    if (adminToken) localStorage.setItem("hrms_token", adminToken);
    localStorage.removeItem("hrms_admin_token");
    window.location.href = "/admin";
  };

  return (
    <AuthContext.Provider value={{
      user, roleLabel, hasClockInOut, loading, login, logout, setUser,
      insuranceExpiryNoticeShown,
      markInsuranceExpiryNoticeShown: () => setInsuranceExpiryNoticeShown(true),
      viewAs, startViewAs, endViewAs,
      security, setSecurity, refreshSession: hydrate,
    }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}

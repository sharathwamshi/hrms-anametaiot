import axios from "axios";

const client = axios.create({
  baseURL: import.meta.env.VITE_API_URL || "/api",
});

client.interceptors.request.use((config) => {
  const token = localStorage.getItem("hrms_token");
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

client.interceptors.response.use(
  (response) => response,
  (error) => {
    const url = error.config?.url || "";
    // A failed sign-in (wrong password, 2FA code needed) is shown on the login form.
    if (error.response && error.response.status === 401 && !url.includes("/auth/login")) {
      const adminToken = localStorage.getItem("hrms_admin_token");
      if (adminToken) {
        // A read-only "view as" session expired: go back to the Super Admin's own session.
        localStorage.setItem("hrms_token", adminToken);
        localStorage.removeItem("hrms_admin_token");
        window.location.href = "/admin";
      } else {
        localStorage.removeItem("hrms_token");
        localStorage.removeItem("hrms_user");
        window.location.href = "/login";
      }
    }
    return Promise.reject(error);
  }
);

export default client;

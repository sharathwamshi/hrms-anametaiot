import { useEffect } from "react";
import { Routes, Route, Navigate } from "react-router-dom";
import { useAuth } from "./context/AuthContext";
import ProtectedRoute from "./components/ProtectedRoute";
import Loader from "./components/Loader";
import FloatingAttendanceWidget from "./components/FloatingAttendanceWidget";

import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import Attendance from "./pages/Attendance";
import Leave from "./pages/Leave";
import Employees from "./pages/Employees";
import Payroll from "./pages/Payroll";
import Recruitment from "./pages/Recruitment";
import AllCandidates from "./pages/AllCandidates";
import AllPlacements from "./pages/AllPlacements";
import Recruiters from "./pages/Recruiters";
import Vendors from "./pages/Vendors";
import VendorCreatePage from "./pages/VendorCreatePage";
import MockTestTake from "./pages/MockTestTake";
import Announcements from "./pages/Announcements";
import Assets from "./pages/Assets";
import Profile from "./pages/Profile";
import Insurance from "./pages/Insurance";

import { ALL_ROLES, PAYROLL_MANAGEMENT_ROLES, ROLES } from "./config/roles";
import Resignation from "./pages/Resignation";
import AdminConsole from "./pages/AdminConsole";
import ContractEngagement from "./pages/ContractEngagement";

// Contract users get the short End of Engagement page; everyone else keeps the full Resignation workflow.
function ResignationRoute() {
  const { user } = useAuth();
  return user?.role === ROLES.CONTRACT_EMPLOYEE ? <ContractEngagement /> : <Resignation />;
}

export default function App() {
  const { loading } = useAuth();

  useEffect(() => {
    const handleKeyDown = (event) => {
      if (event.key !== "Escape") return;

      const overlays = Array.from(document.querySelectorAll(".modal-overlay"))
        .filter((overlay) => overlay.getClientRects().length > 0);
      const topmostOverlay = overlays[overlays.length - 1];
      if (!topmostOverlay) return;

      event.preventDefault();
      topmostOverlay.click();
    };

    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, []);

  if (loading) return <Loader label="Loading AnametaIOT HRMS..." />;

  return (
    <>
      <Routes>
        <Route path="/login" element={<Login />} />

      <Route path="/" element={<ProtectedRoute><Dashboard /></ProtectedRoute>} />

      <Route
        path="/attendance"
        element={
          <ProtectedRoute allow={[ROLES.MANAGER, ROLES.HR_OPERATIONS, ROLES.FINANCE_ACCOUNTS, ROLES.OPERATIONS, ROLES.HR_RECRUITER, ROLES.EMPLOYEE, ROLES.SUPER_ADMIN]}>
            <Attendance />
          </ProtectedRoute>
        }
      />

      <Route
        path="/leave"
        element={
          <ProtectedRoute>
            <Leave />
          </ProtectedRoute>
        }
      />

      <Route
        path="/resignation"
        element={
          <ProtectedRoute allow={ALL_ROLES}>
            <ResignationRoute />
          </ProtectedRoute>
        }
      />

      <Route
        path="/employees"
        element={
          <ProtectedRoute allow={[ROLES.HR_OPERATIONS, ROLES.MANAGER, ROLES.FINANCE_ACCOUNTS, ROLES.OPERATIONS, ROLES.SUPER_ADMIN]}>
            <Employees />
          </ProtectedRoute>
        }
      />

      <Route
        path="/payroll"
        element={
          <ProtectedRoute allow={[
            ROLES.FINANCE_ACCOUNTS, ROLES.HR_OPERATIONS, ROLES.MANAGER,
            ROLES.CONTRACT_EMPLOYEE, ROLES.OPERATIONS, ROLES.HR_RECRUITER, ROLES.EMPLOYEE,
          ]}>
            <Payroll />
          </ProtectedRoute>
        }
      />
      <Route
        path="/payroll/manage"
        element={
          <ProtectedRoute allow={PAYROLL_MANAGEMENT_ROLES}>
            <Payroll />
          </ProtectedRoute>
        }
      />
      <Route
        path="/payroll/manage/create"
        element={
          <ProtectedRoute allow={PAYROLL_MANAGEMENT_ROLES}>
            <Payroll />
          </ProtectedRoute>
        }
      />
      <Route
        path="/payroll/manage/:payslipId/edit"
        element={
          <ProtectedRoute allow={PAYROLL_MANAGEMENT_ROLES}>
            <Payroll />
          </ProtectedRoute>
        }
      />

      <Route
        path="/recruitment"
        element={
          <ProtectedRoute allow={[ROLES.HR_RECRUITER, ROLES.HR_OPERATIONS, ROLES.MANAGER]}>
            <Recruitment />
          </ProtectedRoute>
        }
      />

      <Route
        path="/all-candidates"
        element={
          <ProtectedRoute allow={[ROLES.HR_RECRUITER, ROLES.HR_OPERATIONS, ROLES.MANAGER, ROLES.FINANCE_ACCOUNTS]}>
            <AllCandidates />
          </ProtectedRoute>
        }
      />

      <Route
        path="/recruiters"
        element={
          <ProtectedRoute allow={[ROLES.FINANCE_ACCOUNTS, ROLES.HR_OPERATIONS, ROLES.MANAGER]}>
            <Recruiters />
          </ProtectedRoute>
        }
      />

      <Route
        path="/vendors"
        element={
          <ProtectedRoute allow={[ROLES.FINANCE_ACCOUNTS, ROLES.HR_OPERATIONS, ROLES.MANAGER, ROLES.OPERATIONS]}>
            <Vendors />
          </ProtectedRoute>
        }
      />
      <Route
        path="/vendors/new"
        element={
          <ProtectedRoute allow={[ROLES.FINANCE_ACCOUNTS, ROLES.HR_OPERATIONS, ROLES.OPERATIONS]}>
            <VendorCreatePage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/all-placements"
        element={
          <ProtectedRoute allow={[ROLES.FINANCE_ACCOUNTS, ROLES.HR_OPERATIONS, ROLES.MANAGER]}>
            <AllPlacements />
          </ProtectedRoute>
        }
      />

      <Route path="/test/:token" element={<MockTestTake />} />

      <Route
        path="/announcements"
        element={
          <ProtectedRoute>
            <Announcements />
          </ProtectedRoute>
        }
      />

      <Route
        path="/assets"
        element={
          <ProtectedRoute allow={[ROLES.HR_OPERATIONS, ROLES.OPERATIONS, ROLES.SUPER_ADMIN]}>
            <Assets />
          </ProtectedRoute>
        }
      />

      <Route
        path="/admin"
        element={(
          <ProtectedRoute allow={[ROLES.SUPER_ADMIN]}>
            <AdminConsole />
          </ProtectedRoute>
        )}
      />
      <Route path="/profile" element={<ProtectedRoute><Profile /></ProtectedRoute>} />
      <Route path="/insurance" element={<ProtectedRoute><Insurance /></ProtectedRoute>} />
        <Route path="/documents" element={<ProtectedRoute><Navigate to="/profile#documents" replace /></ProtectedRoute>} />
      </Routes>
      <FloatingAttendanceWidget />
    </>
  );
}

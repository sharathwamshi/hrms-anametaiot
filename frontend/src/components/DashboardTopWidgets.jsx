import ClockWidget from "./ClockWidget";
import DashboardAnnouncementSection from "./DashboardAnnouncementSection";

export default function DashboardTopWidgets({ summary, loading, error, userId, pendingRequests }) {
  return (
    <>
      <ClockWidget presentation="dashboard" />
      {pendingRequests}
      <DashboardAnnouncementSection
        announcements={summary?.recent_announcements}
        loading={loading}
        error={error}
        userId={userId}
      />
    </>
  );
}

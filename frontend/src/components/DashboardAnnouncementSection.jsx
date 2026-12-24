import { Link } from "react-router-dom";
import AnnouncementFeedCard from "./AnnouncementFeedCard";
import AnnouncementNotifications from "./AnnouncementNotifications";
import DashboardAccordion, { DashboardSectionIcon } from "./DashboardAccordion";

export default function DashboardAnnouncementSection({
  id = "dashboard-announcements",
  announcements,
  loading,
  error,
  userId,
  showAll = false,
  showAllPriorities = false,
  onOpen,
}) {
  const items = announcements || [];

  return (
    <DashboardAccordion
      id={id}
      title="Announcements"
      icon={<DashboardSectionIcon type="announcements" />}
      actions={(expanded) => (
        <>
          <AnnouncementNotifications
            announcements={items}
            loading={loading}
            error={error}
            userId={userId}
            onOpen={onOpen}
          />
          {expanded && <Link to="/announcements" className="btn btn-outline btn-sm">View All</Link>}
        </>
      )}
    >
      <AnnouncementFeedCard
        announcements={items}
        loading={loading}
        error={error}
        embedded
        showAll={showAll}
        showAllPriorities={showAllPriorities}
      />
    </DashboardAccordion>
  );
}

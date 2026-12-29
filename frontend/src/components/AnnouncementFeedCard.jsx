import { Link } from "react-router-dom";
import { parseUtc } from "../utils/datetime";
import { selectDashboardAnnouncements } from "../utils/officialAnnouncements.js";
import EmployeeAvatar from "./EmployeeAvatar";
import AnnouncementLinks from "./AnnouncementLinks";
import AnnouncementImageViewer from "./AnnouncementImageViewer";

function localTime(value) {
  const parsed = parseUtc(value);
  return parsed
    ? parsed.toLocaleString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" })
    : "";
}

export default function AnnouncementFeedCard({
  announcements,
  loading,
  error,
  embedded = false,
  showAll = false,
  showAllPriorities = false,
}) {
  const latestAnnouncements = showAll
    ? (announcements || [])
    : selectDashboardAnnouncements(announcements || []);

  return (
    <div className={embedded ? "announcement-feed-embedded" : "card announcement-feed-card"}>
      {!embedded && (
        <div className="card-title-row">
          <h3>Announcements</h3>
          <Link to="/announcements" className="btn btn-outline btn-sm">View All</Link>
        </div>
      )}
      {loading ? (
        <div className="muted" role="status">Loading announcements…</div>
      ) : error ? (
        <div className="muted" role="status">Announcements could not be loaded.</div>
      ) : latestAnnouncements.length ? (
        <div className="announcement-feed-list">
          {latestAnnouncements.map((announcement) => (
            <article
              className={`announcement-feed-item${announcement.priority === "urgent" ? " urgent" : ""}${announcement.priority === "important" ? " important" : ""}`}
              key={`${announcement.kind}-${announcement.id}`}
            >
              <div className="announcement-feed-heading">
                <div className="announcement-feed-title">
                  {announcement.kind === "birthday" && <span aria-label="Birthday" title="Birthday">🎂</span>}
                  <strong>{announcement.title}</strong>
                </div>
                {announcement.kind === "poll" && <span className="poll-feed-badge">POLL</span>}
                {announcement.kind !== "birthday" && (showAllPriorities || announcement.priority !== "normal") && (
                  <span className={`announcement-priority-badge ${announcement.priority || "normal"}`}>
                    {announcement.priority || "normal"}
                  </span>
                )}
              </div>
              {announcement.kind === "official" && (
                <div className="announcement-published-time">
                  Published: {localTime(announcement.publish_at)}
                </div>
              )}
              {announcement.kind === "birthday" && (
                <div className="announcement-birthday-people">
                  {announcement.employees.map((employee) => (
                    <div className="announcement-birthday-person" key={employee.id}>
                      <EmployeeAvatar
                        src={employee.avatar_url}
                        alt=""
                        fallback={
                          <span className="announcement-avatar-fallback" aria-hidden="true">
                            {employee.name.split(/\s+/).slice(0, 2).map((part) => part[0]).join("").toUpperCase()}
                          </span>
                        }
                      />
                      <span>
                        <strong>{employee.name}</strong>
                        {employee.designation && <small>{employee.designation}</small>}
                      </span>
                    </div>
                  ))}
                </div>
              )}
              {announcement.message?.trim() && <p>{announcement.message}</p>}
              {announcement.kind === "official" && (
                <AnnouncementImageViewer
                  images={announcement.images}
                  imageUrl={announcement.image_url}
                />
              )}
              {announcement.kind === "official" && <AnnouncementLinks links={announcement.links} />}
              <div className="announcement-feed-meta">
                {announcement.kind === "poll" ? (
                  <>Closes: {localTime(announcement.end_at || announcement.expires_at)}</>
                ) : announcement.kind === "birthday" ? "Automatic birthday announcement" : (
                  <>From: {announcement.author_name}
                    {announcement.author_designation
                      ? ` — ${announcement.author_designation}`
                      : announcement.author_role_label
                        ? ` — ${announcement.author_role_label}`
                        : ""}
                  </>
                )}
                {announcement.kind !== "official" && announcement.publish_at && (
                  <> · {localTime(announcement.publish_at)}</>
                )}
              </div>
              {announcement.kind === "official" && (
                <span className="announcement-category-chip">
                  {announcement.category === "hr"
                    ? "HR"
                    : (announcement.category || "general").replace(/^./, (letter) => letter.toUpperCase())}
                </span>
              )}
              {announcement.kind === "poll" && (
                <Link to="/announcements?tab=polls" className="btn btn-outline btn-sm">View Poll</Link>
              )}
            </article>
          ))}
        </div>
      ) : (
        <div className="muted">No announcements or birthdays to show.</div>
      )}
    </div>
  );
}

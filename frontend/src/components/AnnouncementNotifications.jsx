import { useEffect, useRef, useState } from "react";
import {
  announcementReadKey,
  markAnnouncementsRead,
  setAnnouncementRead,
  unreadAnnouncements,
} from "../utils/announcementReadState";

function storedAnnouncementReads(userId) {
  try {
    const stored = JSON.parse(localStorage.getItem(`hrms_announcement_reads_${userId}`) || "[]");
    return new Set(Array.isArray(stored) ? stored.filter((key) => typeof key === "string") : []);
  } catch (error) {
    console.warn("Could not load announcement read state.", error);
    return new Set();
  }
}

function announcementDateLabel(announcement) {
  const value = announcement.publish_at || announcement.created_at;
  const date = value ? new Date(value) : null;
  return date && !Number.isNaN(date.getTime())
    ? date.toLocaleDateString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium" })
    : "Date unavailable";
}

function BellIcon() {
  return (
    <svg aria-hidden="true" viewBox="0 0 20 20" width="19" height="19" fill="none">
      <path d="M15 7a5 5 0 0 0-10 0c0 6-2 6-2 8h14c0-2-2-2-2-8ZM8 18h4" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export default function AnnouncementNotifications({ announcements, loading, error, userId, onOpen }) {
  const [open, setOpen] = useState(false);
  const [readKeys, setReadKeys] = useState(() => storedAnnouncementReads(userId));
  const menuRef = useRef(null);
  const unread = unreadAnnouncements(announcements, readKeys);
  const unreadKeys = new Set(unread.map(announcementReadKey));

  useEffect(() => {
    setReadKeys(storedAnnouncementReads(userId));
    setOpen(false);
  }, [userId]);

  useEffect(() => {
    if (!open || loading || error) return;
    setReadKeys((current) => markAnnouncementsRead(current, announcements));
  }, [open, loading, error, announcements]);

  useEffect(() => {
    try {
      localStorage.setItem(`hrms_announcement_reads_${userId}`, JSON.stringify([...readKeys]));
    } catch (storageError) {
      console.warn("Could not save announcement read state.", storageError);
    }
  }, [readKeys, userId]);

  useEffect(() => {
    if (!open) return undefined;
    const closeOnOutsideClick = (event) => {
      if (menuRef.current && !menuRef.current.contains(event.target)) setOpen(false);
    };
    const closeOnEscape = (event) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("pointerdown", closeOnOutsideClick);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("pointerdown", closeOnOutsideClick);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [open]);

  const toggleRead = (announcement) => {
    const key = announcementReadKey(announcement);
    setReadKeys((current) => setAnnouncementRead(current, key, unreadKeys.has(key)));
  };

  const markAllRead = () => setReadKeys((current) => markAnnouncementsRead(current, announcements));

  return (
    <div className="dashboard-notifications" ref={menuRef}>
      <button
        type="button"
        className="dashboard-notification-button"
        aria-label={unread.length ? `Announcement history, ${unread.length} unread` : "Announcement history"}
        title="Announcement history"
        aria-expanded={open}
        aria-controls={`announcement-notifications-${userId}`}
        onClick={() => {
          const willOpen = !open;
          setOpen(willOpen);
          if (willOpen) onOpen?.();
        }}
      >
        <BellIcon />
        {unread.length > 0 && <span className="dashboard-notification-dot" aria-hidden="true" />}
      </button>
      {open && (
        <div id={`announcement-notifications-${userId}`} className="dashboard-notification-menu">
          <div className="dashboard-notification-menu-header">
            <strong>Announcement history</strong>
            {unread.length > 0 && (
              <button type="button" className="dashboard-mark-all-read" onClick={markAllRead}>
                Mark all as read
              </button>
            )}
          </div>
          {loading ? (
            <p className="muted dashboard-notification-empty" role="status">Loading announcement history…</p>
          ) : error ? (
            <p className="muted dashboard-notification-empty" role="alert">Announcement history could not be loaded.</p>
          ) : announcements.length ? (
            <div className="dashboard-notification-list">
              {announcements.map((announcement) => {
                const key = announcementReadKey(announcement);
                const isUnread = unreadKeys.has(key);
                return (
                  <article className={`dashboard-notification-item${isUnread ? " unread" : ""}`} key={key}>
                    <div className="dashboard-notification-item-heading">
                      <strong>{announcement.title}</strong>
                      {announcement.kind !== "birthday" && (
                        <span className={`announcement-priority-badge ${announcement.priority || "normal"}`}>
                          {announcement.priority || "normal"}
                        </span>
                      )}
                    </div>
                    <p>{announcement.message || "No description provided."}</p>
                    <div className="dashboard-notification-item-footer">
                      <span>{announcementDateLabel(announcement)}</span>
                      <button type="button" onClick={() => toggleRead(announcement)}>
                        Mark as {isUnread ? "read" : "unread"}
                      </button>
                    </div>
                  </article>
                );
              })}
            </div>
          ) : (
            <p className="muted dashboard-notification-empty">No announcements available.</p>
          )}
        </div>
      )}
    </div>
  );
}

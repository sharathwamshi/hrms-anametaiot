import { useEffect, useRef, useState } from "react";
import client from "../api/client";
import { sortAnnouncementsByPublication } from "../utils/officialAnnouncements";
import {
  announcementReadKey,
  markAnnouncementsRead,
  setAnnouncementRead,
  unreadAnnouncementBadgeLabel,
  unreadAnnouncements,
} from "../utils/announcementReadState";

function mergeAnnouncementItems(...groups) {
  const items = new Map();
  for (const group of groups) {
    for (const announcement of group || []) {
      const key = announcementReadKey(announcement);
      if (key) items.set(key, announcement);
    }
  }
  return sortAnnouncementsByPublication([...items.values()]);
}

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
  const [readState, setReadState] = useState(() => ({ userId, keys: storedAnnouncementReads(userId) }));
  const [refreshedState, setRefreshedState] = useState(() => ({ userId, announcements: null }));
  const [refreshError, setRefreshError] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const menuRef = useRef(null);
  const refreshNotificationsRef = useRef(null);
  const readKeys = readState.userId === userId ? readState.keys : storedAnnouncementReads(userId);
  const refreshedAnnouncements = refreshedState.userId === userId ? refreshedState.announcements : null;
  const items = mergeAnnouncementItems(announcements, refreshedAnnouncements);
  const unread = unreadAnnouncements(items, readKeys);
  const unreadKeys = new Set(unread.map(announcementReadKey));
  const unreadBadgeLabel = unreadAnnouncementBadgeLabel(unread.length);

  useEffect(() => {
    setReadState({ userId, keys: storedAnnouncementReads(userId) });
    setOpen(false);
  }, [userId]);

  useEffect(() => {
    let active = true;
    let requestId = 0;
    setRefreshedState({ userId, announcements: null });

    const refreshNotifications = async () => {
      const currentRequestId = ++requestId;
      setRefreshing(true);
      setRefreshError("");
      try {
        const [announcementResponse, pollResponse] = await Promise.all([
          client.get("/announcements", { params: { scope: "visible" } }),
          client.get("/polls", { params: { scope: "visible" } }),
        ]);
        if (!active || currentRequestId !== requestId) return;

        const polls = (Array.isArray(pollResponse.data) ? pollResponse.data : [])
          .filter((poll) => poll.status === "active")
          .map((poll) => ({
            ...poll,
            kind: "poll",
            message: poll.description?.trim() || "Share your response in the company poll.",
            priority: "normal",
            publish_at: poll.published_at || poll.created_at,
            expires_at: poll.end_at,
          }));
        setRefreshedState({
          userId,
          announcements: mergeAnnouncementItems(
            Array.isArray(announcementResponse.data) ? announcementResponse.data : [],
            polls,
          ),
        });
      } catch (refreshFailure) {
        if (active && currentRequestId === requestId) {
          setRefreshError(refreshFailure?.response?.data?.message || "Could not refresh announcement notifications.");
        }
      } finally {
        if (active && currentRequestId === requestId) setRefreshing(false);
      }
    };

    refreshNotificationsRef.current = refreshNotifications;
    refreshNotifications();
    const refreshWhenVisible = () => {
      if (document.visibilityState === "visible") refreshNotifications();
    };
    const interval = window.setInterval(refreshWhenVisible, 60_000);
    document.addEventListener("visibilitychange", refreshWhenVisible);
    return () => {
      active = false;
      requestId += 1;
      refreshNotificationsRef.current = null;
      window.clearInterval(interval);
      document.removeEventListener("visibilitychange", refreshWhenVisible);
    };
  }, [userId]);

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
    setReadState((current) => ({
      userId,
      keys: setAnnouncementRead(
        current.userId === userId ? current.keys : storedAnnouncementReads(userId),
        key,
        unreadKeys.has(key),
      ),
    }));
  };

  const markAllRead = () => setReadState((current) => ({
    userId,
    keys: markAnnouncementsRead(
      current.userId === userId ? current.keys : storedAnnouncementReads(userId),
      items,
    ),
  }));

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
          if (willOpen) {
            if (onOpen) onOpen();
            else refreshNotificationsRef.current?.();
          }
        }}
      >
        <BellIcon />
        {unreadBadgeLabel && (
          <span className="dashboard-notification-count" aria-hidden="true">{unreadBadgeLabel}</span>
        )}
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
          {loading || (refreshing && refreshedAnnouncements === null && items.length === 0) ? (
            <p className="muted dashboard-notification-empty" role="status">Loading announcement history…</p>
          ) : error ? (
            <p className="muted dashboard-notification-empty" role="alert">Announcement history could not be loaded.</p>
          ) : (
            <>
              {refreshError && (
                <p className="muted dashboard-notification-empty" role="alert">{refreshError}</p>
              )}
              {items.length ? (
                <div className="dashboard-notification-list">
                  {items.map((announcement) => {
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
            </>
          )}
        </div>
      )}
    </div>
  );
}

export function announcementReadKey(announcement) {
  if (!announcement || typeof announcement !== "object") return "";
  const identifier = announcement.id ?? announcement.publish_at ?? announcement.created_at ?? announcement.title;
  return identifier === undefined || identifier === null || identifier === ""
    ? ""
    : `${announcement.kind || "announcement"}:${identifier}`;
}

export function unreadAnnouncements(announcements, readKeys) {
  return (announcements || []).filter((announcement) => {
    const key = announcementReadKey(announcement);
    return key && !readKeys.has(key);
  });
}

export function unreadAnnouncementBadgeLabel(count) {
  if (!Number.isFinite(count) || count <= 0) return "";
  return count > 99 ? "99+" : String(Math.floor(count));
}

export function setAnnouncementRead(readKeys, key, isRead) {
  if (!key) return readKeys;
  const next = new Set(readKeys);
  if (isRead) next.add(key);
  else next.delete(key);
  return next;
}

export function markAnnouncementsRead(readKeys, announcements) {
  let next = readKeys;
  for (const announcement of announcements || []) {
    const key = announcementReadKey(announcement);
    if (key && !next.has(key)) {
      if (next === readKeys) next = new Set(readKeys);
      next.add(key);
    }
  }
  return next;
}

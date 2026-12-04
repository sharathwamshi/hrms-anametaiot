import { safeAnnouncementLinkUrl } from "../utils/officialAnnouncements.js";

export default function AnnouncementLinks({ links }) {
  if (!Array.isArray(links)) return null;
  const safeLinks = links
    .map((link, index) => ({
      ...link,
      index,
      href: safeAnnouncementLinkUrl(link?.url),
    }))
    .filter((link) => link.href && typeof link.text === "string" && link.text.trim());
  if (!safeLinks.length) return null;

  return (
    <ol className="announcement-links" aria-label="Announcement links">
      {safeLinks.map((link) => (
        <li key={`${link.index}-${link.text}`}>
          <a href={link.href} target="_blank" rel="noopener noreferrer">
            {link.text}
            <svg aria-hidden="true" focusable="false" viewBox="0 0 16 16">
              <path d="M9 3h4v4M13 3 7 9" />
              <path d="M11 8v5H3V5h5" />
            </svg>
          </a>
        </li>
      ))}
    </ol>
  );
}

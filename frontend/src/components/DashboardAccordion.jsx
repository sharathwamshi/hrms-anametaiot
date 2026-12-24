import { useState } from "react";

function ChevronIcon({ expanded }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 20 20" width="18" height="18" fill="none">
      <path d={expanded ? "m5 12 5-5 5 5" : "m5 8 5 5 5-5"} stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function DashboardSectionIcon({ type }) {
  const icon = type === "announcements" ? (
    <>
      <path d="M3 10v4h3l7 4V6l-7 4H3Z" />
      <path d="m6 14 1.5 4M16 9a3 3 0 0 1 0 6M18 6a7 7 0 0 1 0 12" />
    </>
  ) : type === "stats" ? (
    <>
      <path d="M4 18V10M10 18V5M16 18v-7" />
      <path d="M2 18h16" />
    </>
  ) : (
    <>
      <rect x="3" y="4" width="14" height="14" rx="2" />
      <path d="M7 2v4M13 2v4M3 8h14M7 11h2M11 11h2M7 14h2" />
    </>
  );

  return (
    <svg aria-hidden="true" className="dashboard-accordion-icon" viewBox="0 0 20 20" fill="none">
      {icon}
    </svg>
  );
}

export default function DashboardAccordion({
  id,
  title,
  icon,
  actions,
  defaultExpanded = false,
  contentClassName = "",
  onExpandedChange,
  children,
}) {
  const [expanded, setExpanded] = useState(defaultExpanded);
  const triggerId = `${id}-trigger`;
  const toggleExpanded = () => {
    const nextExpanded = !expanded;
    setExpanded(nextExpanded);
    onExpandedChange?.(nextExpanded);
  };

  return (
    <section className={`card dashboard-accordion${expanded ? " expanded" : ""}`}>
      <div className="dashboard-accordion-header">
        <h3 className="dashboard-accordion-heading">
          <button
            id={triggerId}
            type="button"
            className="dashboard-accordion-trigger"
            aria-expanded={expanded}
            aria-controls={id}
            onClick={toggleExpanded}
          >
            {icon}
            <span>{title}</span>
            <ChevronIcon expanded={expanded} />
          </button>
        </h3>
        {actions && <div className="dashboard-accordion-actions">{typeof actions === "function" ? actions(expanded, toggleExpanded) : actions}</div>}
      </div>
      <div
        id={id}
        className="dashboard-accordion-panel"
        role="region"
        aria-labelledby={triggerId}
        aria-hidden={!expanded}
        inert={!expanded}
      >
        <div className={`dashboard-accordion-panel-inner ${contentClassName}`.trim()}>
          {children}
        </div>
      </div>
    </section>
  );
}

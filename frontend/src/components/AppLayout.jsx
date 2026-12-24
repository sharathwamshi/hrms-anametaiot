import Sidebar from "./Sidebar";
import Topbar from "./Topbar";
import VersionLabel from "./VersionLabel";
import InsuranceExpiryNotice from "./InsuranceExpiryNotice";

export default function AppLayout({ title, subtitle, children, hideTopbar = false, contentClassName = "" }) {
  return (
    <div className="app-shell">
      <Sidebar />
      <div className="main-column">
        {!hideTopbar && <Topbar title={title} subtitle={subtitle} />}
        <InsuranceExpiryNotice />
        <div className={`page-content${contentClassName ? ` ${contentClassName}` : ""}`}>{children}</div>
        <footer className="main-content-footer">
          <VersionLabel />
        </footer>
      </div>
    </div>
  );
}

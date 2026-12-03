import { useEffect, useRef, useState } from "react";
import client from "../api/client";

const MONTH_NAMES = ["January","February","March","April","May","June","July","August","September","October","November","December"];

export default function PayslipDetailModal({ payslip, onClose, onDownload }) {
  const [pdfUrl, setPdfUrl] = useState("");
  const [loading, setLoading] = useState(Boolean(payslip.id));
  const [error, setError] = useState("");
  const employee = payslip.employee_info || {};
  const pdfFrame = useRef(null);

  useEffect(() => {
    let cancelled = false;
    let objectUrl;

    setPdfUrl("");
    setError("");
    if (!payslip.id) {
      setLoading(false);
      return undefined;
    }

    setLoading(true);
    client.get(`/payroll/payslips/${payslip.id}/pdf?inline=1`, { responseType: "blob" })
      .then(({ data }) => {
        objectUrl = URL.createObjectURL(data);
        if (cancelled) URL.revokeObjectURL(objectUrl);
        else setPdfUrl(objectUrl);
      })
      .catch(() => {
        if (!cancelled) setError("Could not load the payslip PDF preview.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [payslip.id]);

  const downloadPdf = async () => {
    if (onDownload) {
      onDownload();
      return;
    }
    if (!payslip.id) return;
    setError("");
    try {
      const { data } = await client.get(`/payroll/payslips/${payslip.id}/pdf`, { responseType: "blob" });
      const url = URL.createObjectURL(data);
      const link = document.createElement("a");
      link.href = url;
      link.download = `${employee.employee_code || payslip.user_id}_${payslip.year}_${String(payslip.month).padStart(2, "0")}.pdf`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (err) {
      setError(err?.response?.data?.message || "Could not download the payslip PDF.");
    }
  };

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div
        className="modal-box"
        style={{ width: "min(900px, 96vw)", maxHeight: "92vh", overflowY: "auto" }}
        onClick={(event) => event.stopPropagation()}
      >
        <header className="card-title-row" style={{ marginBottom: 12 }}>
          <div>
            <h2>{payslip.company_name || "Payslip"}</h2>
            <p className="muted">
              {MONTH_NAMES[Number(payslip.month) - 1]} {payslip.year}
              {employee.employee_code ? ` · ${employee.employee_code}` : ""}
            </p>
            <p className="muted">{payslip.status}</p>
          </div>
          <button className="btn btn-outline" onClick={onClose}>Close</button>
        </header>

        {loading && <p role="status">Loading payslip PDF…</p>}
        {error && <div className="login-error" role="alert">{error}</div>}
        {pdfUrl && (
          <iframe
            ref={pdfFrame}
            src={pdfUrl}
            title="Payslip PDF preview"
            style={{ display: "block", width: "100%", height: "72vh", minHeight: 420, border: "1px solid var(--color-border)" }}
          />
        )}
        {!payslip.id && <p className="muted">PDF preview is available after the payslip has been saved.</p>}

        <div className="no-print" style={{ display: "flex", justifyContent: "flex-end", gap: 8, marginTop: 16 }}>
          {pdfUrl && (
            <button className="btn btn-outline" onClick={() => pdfFrame.current?.contentWindow?.print()}>
              Print Payslip
            </button>
          )}
          {payslip.id && <button className="btn btn-outline" onClick={downloadPdf}>Download PDF</button>}
        </div>
      </div>
    </div>
  );
}

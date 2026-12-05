import { useEffect, useMemo, useState } from "react";
import client from "../api/client";
import Loader from "./Loader";
import SmartTable from "./SmartTable";

const formatCtc = (value) => (
  value == null
    ? "Not set"
    : `₹${Number(value).toLocaleString("en-IN", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    })}`
);

export default function PayrollCtcModal({ onClose, managerScope = false }) {
  const [people, setPeople] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [search, setSearch] = useState("");
  const [editingId, setEditingId] = useState(null);
  const [ctcValue, setCtcValue] = useState("");
  const [savingId, setSavingId] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let active = true;
    client.get("/payroll/people/ctc")
      .then(({ data }) => {
        if (active) setPeople(data);
      })
      .catch((requestError) => {
        if (active) {
          setLoadError(requestError?.response?.data?.message || "Could not load employee CTC.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const filteredPeople = useMemo(() => {
    const query = search.trim().toLowerCase();
    if (!query) return people;
    return people.filter((person) => (
      `${person.full_name} ${person.employee_code || ""}`.toLowerCase().includes(query)
    ));
  }, [people, search]);

  const beginEditing = (person) => {
    setEditingId(person.id);
    setCtcValue(person.annual_ctc == null ? "" : String(person.annual_ctc));
    setError("");
    setNotice("");
  };

  const saveCtc = async (person) => {
    setError("");
    setNotice("");
    if (ctcValue.trim() === "" || !Number.isFinite(Number(ctcValue)) || Number(ctcValue) < 0) {
      setError("Enter a valid non-negative Annual CTC.");
      return;
    }

    setSavingId(person.id);
    try {
      const { data } = await client.patch(`/payroll/people/${person.id}/ctc`, {
        annual_ctc: Number(ctcValue),
      });
      setPeople((current) => current.map((item) => (
        item.id === person.id ? { ...item, annual_ctc: data.annual_ctc } : item
      )));
      setEditingId(null);
      setNotice(`Annual CTC updated for ${person.full_name}.`);
    } catch (requestError) {
      setError(requestError?.response?.data?.message || "Could not update Annual CTC.");
    } finally {
      setSavingId(null);
    }
  };

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box" style={{ width: "min(760px, 96vw)", maxHeight: "92vh", overflowY: "auto" }} onClick={(event) => event.stopPropagation()}>
        <div className="card-title-row">
          <div>
            <h2>Manage Employee CTC</h2>
            <p className="muted">
              {managerScope
                ? "You can update Annual CTC for your active direct reports."
                : "Update Annual CTC for active employees."}
            </p>
          </div>
          <button type="button" className="btn btn-outline" onClick={onClose}>Close</button>
        </div>

        {error && <div className="login-error section-gap" role="alert">{error}</div>}
        {notice && <div className="callout note section-gap" role="status">{notice}</div>}

        <div className="form-field section-gap">
          <label htmlFor="payroll-ctc-search">Search employees</label>
          <input
            id="payroll-ctc-search"
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search by name or employee ID"
          />
        </div>

        {loadError ? (
          <div className="login-error" role="alert">{loadError}</div>
        ) : loading ? (
          <Loader />
        ) : filteredPeople.length === 0 ? (
          <p className="muted">{people.length ? "No employees match your search." : "No active employees found."}</p>
        ) : (
          <div className="table-wrap">
            <SmartTable className="data-table" plain>
              <thead>
                <tr><th>Employee</th><th>Annual CTC</th><th>Actions</th></tr>
              </thead>
              <tbody>
                {filteredPeople.map((person) => (
                  <tr key={person.id}>
                    <td>
                      <strong>{person.full_name}</strong>
                      <div className="muted">{person.employee_code || "No employee ID"}</div>
                    </td>
                    <td>
                      {editingId === person.id ? (
                        <input
                          aria-label={`Annual CTC for ${person.full_name}`}
                          type="number"
                          min="0"
                          step="0.01"
                          value={ctcValue}
                          onChange={(event) => setCtcValue(event.target.value)}
                          disabled={savingId === person.id}
                          style={{ maxWidth: 180 }}
                        />
                      ) : formatCtc(person.annual_ctc)}
                    </td>
                    <td>
                      {editingId === person.id ? (
                        <div style={{ display: "flex", gap: 6 }}>
                          <button
                            type="button"
                            className="btn btn-sm btn-primary"
                            onClick={() => saveCtc(person)}
                            disabled={savingId === person.id}
                          >
                            {savingId === person.id ? "Saving..." : "Save"}
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm btn-outline"
                            onClick={() => {
                              setEditingId(null);
                              setError("");
                            }}
                            disabled={savingId === person.id}
                          >
                            Cancel
                          </button>
                        </div>
                      ) : (
                        <button
                          type="button"
                          className="btn btn-sm btn-outline"
                          onClick={() => beginEditing(person)}
                          disabled={savingId !== null}
                        >
                          Edit CTC
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </SmartTable>
          </div>
        )}
      </div>
    </div>
  );
}

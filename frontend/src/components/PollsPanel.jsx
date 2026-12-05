import { useCallback, useEffect, useState } from "react";
import {
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
} from "recharts";
import client from "../api/client";
import Loader from "./Loader";
import { isoToIstInput, istInputToIso } from "../utils/officialAnnouncements.js";
import SmartTable from "./SmartTable";

const CHART_COLORS = ["#ff7a00", "#14b87a", "#8b5cf6", "#1683d8", "#e5484d"];

function freshPollForm() {
  return {
    title: "",
    description: "",
    options: ["", ""],
    start_at: "",
    end_at: "",
    no_expiry: false,
    publish_mode: "now",
    scheduled_publish_at: "",
  };
}

function displayTime(value) {
  if (!value) return "—";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime())
    ? "—"
    : parsed.toLocaleString("en-IN", {
      timeZone: "Asia/Kolkata",
      dateStyle: "medium",
      timeStyle: "short",
    });
}

function statusLabel(status) {
  return status.charAt(0).toUpperCase() + status.slice(1);
}

function closingLabel(value) {
  return value ? displayTime(value) : "No Expiry";
}

export default function PollsPanel({ mode }) {
  const management = mode === "manage";
  const [polls, setPolls] = useState([]);
  const [pageData, setPageData] = useState({
    total: 0,
    page: 1,
    page_size: 10,
    total_pages: 1,
    status_totals: {},
  });
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [form, setForm] = useState(freshPollForm);
  const [editingId, setEditingId] = useState(null);
  const [editingClosed, setEditingClosed] = useState(false);
  const [showForm, setShowForm] = useState(false);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState("");
  const [selectedOptions, setSelectedOptions] = useState({});
  const [comments, setComments] = useState({});
  const [submittingPoll, setSubmittingPoll] = useState(null);
  const [deletingPoll, setDeletingPoll] = useState(null);
  const [editingResponsePoll, setEditingResponsePoll] = useState(null);
  const [success, setSuccess] = useState("");
  const [results, setResults] = useState(null);
  const [responses, setResponses] = useState([]);
  const [showResponses, setShowResponses] = useState(false);
  const [responseSearch, setResponseSearch] = useState("");
  const [responseOption, setResponseOption] = useState("");
  const [exporting, setExporting] = useState(false);

  const loadPolls = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const { data } = await client.get("/polls", {
        params: management
          ? { scope: "manage", page, page_size: pageSize, search, status: statusFilter }
          : { scope: "visible" },
      });
      if (management) {
        setPolls(data.items);
        setPageData(data);
      } else {
        setPolls(data);
      }
    } catch (requestError) {
      setError(requestError?.response?.data?.message || "Could not load polls.");
    } finally {
      setLoading(false);
    }
  }, [management, page, pageSize, search, statusFilter]);

  useEffect(() => {
    loadPolls();
  }, [loadPolls]);

  const openCreate = () => {
    setEditingId(null);
    setEditingClosed(false);
    setForm(freshPollForm());
    setFormError("");
    setShowForm(true);
  };

  const openEdit = (poll) => {
    setEditingId(poll.id);
    setEditingClosed(poll.status === "closed");
    setForm({
      title: poll.title,
      description: poll.description || "",
      options: poll.options.map((option) => ({ id: option.id, label: option.label })),
      start_at: isoToIstInput(poll.start_at),
      end_at: isoToIstInput(poll.end_at),
      no_expiry: !poll.end_at,
      publish_mode: poll.status === "scheduled" ? "scheduled" : "now",
      scheduled_publish_at: isoToIstInput(poll.scheduled_publish_at),
    });
    setFormError("");
    setShowForm(true);
  };

  const savePoll = async (event, action) => {
    event.preventDefault();
    setFormError("");
    if (action !== "draft" && !form.start_at) {
      setFormError("A start date and time are required before publishing.");
      return;
    }
    if (!form.no_expiry && !form.end_at) {
      setFormError("An end date and time are required unless No Expiry Date is selected.");
      return;
    }
    if (action === "scheduled" && !form.scheduled_publish_at) {
      setFormError("Choose a schedule date and time.");
      return;
    }
    setSaving(true);
    try {
      const payload = {
        title: form.title,
        description: form.description,
        options: form.options.map((option) => (
          typeof option === "string" ? { label: option } : option
        )),
        start_at: form.start_at ? istInputToIso(form.start_at) : null,
        end_at: form.no_expiry || !form.end_at ? null : istInputToIso(form.end_at),
        no_expiry: form.no_expiry,
        publish: action === "now",
        scheduled_publish_at: action === "scheduled"
          ? istInputToIso(form.scheduled_publish_at)
          : null,
      };
      if (editingId) {
        await client.put(`/polls/${editingId}`, payload);
      } else {
        await client.post("/polls", payload);
      }
      setSuccess(editingClosed
        ? action === "scheduled" ? "Closed poll scheduled for a new round." : "Closed poll republished."
        : "");
      setShowForm(false);
      await loadPolls();
    } catch (requestError) {
      setFormError(requestError?.response?.data?.message || "Could not save this poll.");
    } finally {
      setSaving(false);
    }
  };

  const submitVote = async (poll) => {
    setError("");
    setSuccess("");
    setSubmittingPoll(poll.id);
    try {
      const payload = {
        option_id: selectedOptions[poll.id],
        comment: comments[poll.id] || "",
      };
      const editing = editingResponsePoll === poll.id;
      if (editing) {
        await client.put(`/polls/${poll.id}/votes`, payload);
        setEditingResponsePoll(null);
        setSuccess("Your poll response was updated.");
      } else {
        await client.post(`/polls/${poll.id}/votes`, payload);
        setSuccess("Your vote was submitted.");
      }
      await loadPolls();
    } catch (requestError) {
      setError(requestError?.response?.data?.message || "Could not submit your vote.");
    } finally {
      setSubmittingPoll(null);
    }
  };

  const editResponse = (poll) => {
    setSelectedOptions((current) => ({ ...current, [poll.id]: poll.selected_option_id }));
    setComments((current) => ({ ...current, [poll.id]: poll.comment || "" }));
    setEditingResponsePoll(poll.id);
    setError("");
    setSuccess("");
  };

  const deleteResponse = async (poll) => {
    if (!window.confirm("Are you sure you want to delete your poll response?")) return;
    setError("");
    setSuccess("");
    setSubmittingPoll(poll.id);
    setDeletingPoll(poll.id);
    try {
      await client.delete(`/polls/${poll.id}/votes`);
      setEditingResponsePoll(null);
      setSelectedOptions((current) => ({ ...current, [poll.id]: null }));
      setComments((current) => ({ ...current, [poll.id]: "" }));
      setSuccess("Your poll response was deleted.");
      await loadPolls();
    } catch (requestError) {
      setError(requestError?.response?.data?.message || "Could not delete your poll response.");
    } finally {
      setSubmittingPoll(null);
      setDeletingPoll(null);
    }
  };

  const closePoll = async (poll) => {
    setError("");
    try {
      await client.post(`/polls/${poll.id}/close`);
      await loadPolls();
    } catch (requestError) {
      setError(requestError?.response?.data?.message || "Could not close this poll.");
    }
  };

  const cancelSchedule = async (poll) => {
    setError("");
    try {
      await client.post(`/polls/${poll.id}/cancel-schedule`);
      setSuccess("Scheduled publication was cancelled.");
      await loadPolls();
    } catch (requestError) {
      setError(requestError?.response?.data?.message || "Could not cancel scheduled publication.");
    }
  };

  const openResults = async (poll) => {
    setError("");
    setShowResponses(false);
    try {
      const { data } = await client.get(`/polls/${poll.id}/results`, {
        params: { round: poll.current_round || 1 },
      });
      setResults(data);
    } catch (requestError) {
      setError(requestError?.response?.data?.message || "Could not load poll results.");
    }
  };

  const loadResponses = async () => {
    if (!results) return;
    setError("");
    try {
      const { data } = await client.get(`/polls/${results.poll.id}/responses`, {
        params: {
          search: responseSearch,
          option_id: responseOption || undefined,
          round: results.round_number,
        },
      });
      setResponses(data);
      setShowResponses(true);
    } catch (requestError) {
      setError(requestError?.response?.data?.message || "Could not load individual responses.");
    }
  };

  const exportResults = async () => {
    if (!results) return;
    setError("");
    setExporting(true);
    try {
      const { data } = await client.get(`/polls/${results.poll.id}/export.pdf`, {
        responseType: "blob",
        params: { round: results.round_number },
      });
      const url = URL.createObjectURL(data);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `poll-${results.poll.id}-round-${results.round_number}-results.pdf`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (requestError) {
      setError(requestError?.response?.data?.message || "Could not export poll results.");
    } finally {
      setExporting(false);
    }
  };

  const selectResultsRound = async (event) => {
    if (!results) return;
    const round = Number(event.target.value);
    setError("");
    setShowResponses(false);
    setResponses([]);
    try {
      const { data } = await client.get(`/polls/${results.poll.id}/results`, {
        params: { round },
      });
      setResults(data);
    } catch (requestError) {
      setError(requestError?.response?.data?.message || "Could not load poll round results.");
    }
  };

  return (
    <div className="polls-panel">
      <header className="polls-panel-header">
        <div>
          <h3>{management ? "Poll Management" : "Polls"}</h3>
          <p className="muted">
            {management ? "Create, manage and view poll results." : "Participate in company polls."}
          </p>
        </div>
        {management && !results && (
          <button type="button" className="btn btn-primary btn-sm" onClick={openCreate}>
            + Create Poll
          </button>
        )}
        {results && (
          <button type="button" className="btn btn-outline btn-sm" onClick={() => setResults(null)}>
            Back to Poll Management
          </button>
        )}
      </header>
      {error && <div className="login-error" role="alert">{error}</div>}
      {success && <div className="notice-success" role="status">{success}</div>}
      {loading ? <Loader /> : management && !results ? (
        <>
          <div className="poll-summary-cards">
            {[
              ["Total Polls", pageData.total],
              ["Active", pageData.status_totals.active || 0],
              ["Upcoming", pageData.status_totals.upcoming || 0],
              ["Closed", pageData.status_totals.closed || 0],
            ].map(([label, count]) => (
              <div className="poll-summary-card" key={label}>
                <strong>{count}</strong><span>{label}</span>
              </div>
            ))}
          </div>
          <div className="poll-management-filters">
            <input
              type="search"
              placeholder="Search poll title"
              value={search}
              onChange={(event) => {
                setSearch(event.target.value);
                setPage(1);
              }}
            />
            <select
              value={statusFilter}
              onChange={(event) => {
                setStatusFilter(event.target.value);
                setPage(1);
              }}
              aria-label="Filter polls by status"
            >
              <option value="all">All statuses</option>
              <option value="draft">Draft</option>
              <option value="scheduled">Scheduled</option>
              <option value="upcoming">Upcoming</option>
              <option value="active">Active</option>
              <option value="closed">Closed</option>
            </select>
          </div>
          <div className="poll-table-wrap">
            <SmartTable className="poll-table" paginate={false} searchable={false} exportName="Polls">
              <thead><tr><th>Title</th><th>Status</th><th>Start Date</th><th>End Date</th><th>Actions</th></tr></thead>
              <tbody>
                {polls.map((poll) => (
                  <tr key={poll.id}>
                    <td>{poll.title}</td>
                    <td><span className={`poll-status ${poll.status}`}>{statusLabel(poll.status)}</span></td>
                    <td>{displayTime(poll.start_at)}</td>
                    <td>{closingLabel(poll.end_at)}</td>
                    <td className="poll-actions">
                      <button type="button" className="btn btn-outline btn-sm" onClick={() => openResults(poll)}>Results</button>
                      <button type="button" className="btn btn-outline btn-sm" onClick={() => openEdit(poll)}>Edit</button>
                      {poll.status === "scheduled" && (
                        <button type="button" className="btn btn-outline btn-sm" onClick={() => cancelSchedule(poll)}>Cancel Schedule</button>
                      )}
                      {poll.status !== "closed" && poll.is_published && (
                        <button type="button" className="btn btn-outline btn-sm" onClick={() => closePoll(poll)}>Close</button>
                      )}
                    </td>
                  </tr>
                ))}
                {!polls.length && <tr><td colSpan="5" className="muted">No polls match these filters.</td></tr>}
              </tbody>
            </SmartTable>
          </div>
          <div className="poll-pagination">
            <span>{pageData.total} poll records</span>
            <label>
              Per page
              <select
                value={pageSize}
                onChange={(event) => {
                  setPageSize(Number(event.target.value));
                  setPage(1);
                }}
              >
                {[10, 20, 50].map((size) => <option value={size} key={size}>{size}</option>)}
              </select>
            </label>
            <span>Page {pageData.page} of {pageData.total_pages}</span>
            <button type="button" className="btn btn-outline btn-sm" disabled={pageData.page <= 1} onClick={() => setPage((value) => value - 1)}>Previous</button>
            <button type="button" className="btn btn-outline btn-sm" disabled={pageData.page >= pageData.total_pages} onClick={() => setPage((value) => value + 1)}>Next</button>
          </div>
        </>
      ) : management && results ? (
        <section className="poll-results">
          <div className="poll-results-title">
            <div>
              <h4>{results.poll.title}</h4>
              {results.poll.description && <p className="muted">{results.poll.description}</p>}
              <p className="muted">Closes: {closingLabel(results.poll.end_at)}</p>
              {results.rounds.length > 1 && (
                <label className="poll-round-select">
                  Results round
                  <select value={results.round_number} onChange={selectResultsRound}>
                    {results.rounds.map((round) => (
                      <option value={round.round_number} key={round.round_number}>
                        Round {round.round_number}{round.is_current ? " (Current)" : " (Historical)"}
                      </option>
                    ))}
                  </select>
                </label>
              )}
            </div>
            <div className="poll-results-actions">
              <button type="button" className="btn btn-outline btn-sm" onClick={loadResponses}>View Individual Responses</button>
              <button type="button" className="btn btn-primary btn-sm" onClick={exportResults} disabled={exporting}>
                {exporting ? "Exporting…" : "Export PDF"}
              </button>
            </div>
          </div>
          <div className="poll-summary-cards">
            <div className="poll-summary-card"><strong>{results.eligible_employees}</strong><span>Total Eligible</span></div>
            <div className="poll-summary-card"><strong>{results.total_votes}</strong><span>Total Votes</span></div>
            <div className="poll-summary-card"><strong>{results.not_voted}</strong><span>Not Voted</span></div>
            <div className="poll-summary-card"><strong>{results.participation_percentage}%</strong><span>Participation</span></div>
          </div>
          <div className="poll-results-grid">
            <section className="poll-option-results">
              <h4>Option-wise Results</h4>
              {results.options.map((option) => (
                <div className="poll-result-option" key={option.option_id}>
                  <div><strong>{option.label}</strong><span>{option.percentage}% ({option.votes} votes)</span></div>
                  <div className="poll-progress-track"><span style={{ width: `${option.percentage}%` }} /></div>
                </div>
              ))}
            </section>
            <div className="poll-chart" role="img" aria-label="Poll votes by option">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie data={results.options} dataKey="votes" nameKey="label" innerRadius="52%" outerRadius="82%">
                    {results.options.map((entry, index) => (
                      <Cell key={entry.option_id} fill={CHART_COLORS[index % CHART_COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip />
                </PieChart>
              </ResponsiveContainer>
            </div>
          </div>
          {showResponses && (
            <section className="poll-responses">
              <h4>Individual Responses</h4>
              <div className="poll-response-filters">
                <input
                  type="search"
                  placeholder="Search employee name"
                  value={responseSearch}
                  onChange={(event) => setResponseSearch(event.target.value)}
                />
                <select value={responseOption} onChange={(event) => setResponseOption(event.target.value)} aria-label="Filter by selected option">
                  <option value="">All options</option>
                  {results.options.map((option) => <option value={option.option_id} key={option.option_id}>{option.label}</option>)}
                </select>
                <button type="button" className="btn btn-outline btn-sm" onClick={loadResponses}>Filter</button>
              </div>
              <div className="poll-table-wrap">
                <SmartTable className="poll-table" paginate={false} searchable={false} exportName="Poll_Responses">
                  <thead><tr><th>Employee ID</th><th>Employee Name</th><th>Department</th><th>Selected Option</th><th>Comment</th><th>Voting Date and Time</th></tr></thead>
                  <tbody>
                    {responses.map((response, index) => (
                      <tr key={`${response.employee_id}-${index}`}>
                        <td>{response.employee_id}</td><td>{response.employee_name}</td><td>{response.department || "—"}</td>
                        <td>{response.selected_option}</td><td>{response.comment || "—"}</td><td>{displayTime(response.voted_at)}</td>
                      </tr>
                    ))}
                    {!responses.length && <tr><td colSpan="6" className="muted">No responses match these filters.</td></tr>}
                  </tbody>
                </SmartTable>
              </div>
            </section>
          )}
        </section>
      ) : (
        <div className="poll-card-list">
          {polls.map((poll) => (
            <article className="poll-card" key={poll.id}>
              <header>
                <div><h4>{poll.title}</h4>{poll.description && <p>{poll.description}</p>}</div>
                <span className={`poll-status ${poll.status}`}>{statusLabel(poll.status)}</span>
              </header>
              <div className="poll-card-closing">Closes: {closingLabel(poll.end_at)}</div>
              {poll.has_voted && (
                <>
                  <div className="poll-voted-notice">
                    <strong>Voted</strong>
                    <span>Your selection: {poll.options.find((option) => option.id === poll.selected_option_id)?.label || "Unavailable option"}</span>
                  </div>
                  {poll.status === "active" && (
                    <div className="poll-response-actions">
                      <button
                        type="button"
                        className="btn btn-sm poll-edit-response"
                        disabled={submittingPoll === poll.id}
                        onClick={() => editingResponsePoll === poll.id
                          ? setEditingResponsePoll(null)
                          : editResponse(poll)}
                      >
                        {editingResponsePoll === poll.id ? "Cancel Edit" : "Edit Response"}
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm btn-danger"
                        disabled={submittingPoll === poll.id}
                        onClick={() => deleteResponse(poll)}
                      >
                        {deletingPoll === poll.id ? "Deleting…" : "Delete Response"}
                      </button>
                    </div>
                  )}
                </>
              )}
              {poll.status === "active" && (!poll.has_voted || editingResponsePoll === poll.id) ? (
                <>
                  <fieldset className="poll-vote-options">
                    <legend className="sr-only">Choose an option for {poll.title}</legend>
                    {poll.options.map((option) => (
                      <label key={option.id}>
                        <input
                          type="radio"
                          name={`poll-${poll.id}`}
                          checked={Number(selectedOptions[poll.id]) === option.id}
                          onChange={() => setSelectedOptions((current) => ({ ...current, [poll.id]: option.id }))}
                        />
                        <span>{option.label}</span>
                      </label>
                    ))}
                  </fieldset>
                  <textarea
                    className="poll-comment"
                    rows={2}
                    maxLength={1000}
                    placeholder="Add your comment (optional)"
                    value={comments[poll.id] || ""}
                    onChange={(event) => setComments((current) => ({ ...current, [poll.id]: event.target.value }))}
                  />
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    disabled={!selectedOptions[poll.id] || submittingPoll === poll.id}
                    onClick={() => submitVote(poll)}
                  >
                    {submittingPoll === poll.id
                      ? editingResponsePoll === poll.id ? "Updating…" : "Submitting…"
                      : editingResponsePoll === poll.id ? "Update Response" : "Submit Vote"}
                  </button>
                </>
              ) : !poll.has_voted && (
                <p className="muted">{poll.status === "upcoming" ? "Voting opens at the start date." : "Voting is closed."}</p>
              )}
            </article>
          ))}
          {!polls.length && <div className="muted">No published polls to show.</div>}
        </div>
      )}

      {showForm && (
        <div className="modal-overlay" onClick={() => !saving && setShowForm(false)}>
          <div className="modal-box poll-form-modal" role="dialog" aria-modal="true" aria-labelledby="poll-form-title" onClick={(event) => event.stopPropagation()}>
            <header className="announcement-modal-header">
              <h3 id="poll-form-title">{editingId ? "Edit Poll" : "Create Poll"}</h3>
              <button type="button" className="announcement-modal-close" onClick={() => setShowForm(false)} disabled={saving} aria-label="Close form">×</button>
            </header>
            {formError && <div className="login-error" role="alert">{formError}</div>}
            <form className="announcement-form" onSubmit={(event) => savePoll(event, "draft")}>
              <div className="form-field">
                <label htmlFor="poll-title">Poll Title</label>
                <input id="poll-title" required maxLength={200} value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} />
              </div>
              <div className="form-field">
                <label htmlFor="poll-description">Description (optional)</label>
                <textarea id="poll-description" rows={3} maxLength={20000} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} />
              </div>
              <fieldset className="poll-options-editor">
                <legend>Options (minimum two)</legend>
                {form.options.map((option, index) => (
                  <div className="poll-option-edit-row" key={option.id || index}>
                    <input
                      aria-label={`Poll option ${index + 1}`}
                      required
                      maxLength={300}
                      value={typeof option === "string" ? option : option.label}
                      onChange={(event) => setForm((current) => ({
                        ...current,
                        options: current.options.map((item, itemIndex) => (
                          itemIndex === index
                            ? (typeof item === "string" ? event.target.value : { ...item, label: event.target.value })
                            : item
                        )),
                      }))}
                    />
                    <button
                      type="button"
                      className="btn btn-outline btn-sm"
                      disabled={form.options.length <= 2 || (typeof option === "object" && option.votes > 0)}
                      onClick={() => setForm((current) => ({ ...current, options: current.options.filter((_, itemIndex) => itemIndex !== index) }))}
                    >
                      Remove
                    </button>
                  </div>
                ))}
                <button type="button" className="btn btn-outline btn-sm" onClick={() => setForm((current) => ({ ...current, options: [...current.options, ""] }))}>+ Add Option</button>
              </fieldset>
              <div className="form-grid">
                <div className="form-field">
                  <label htmlFor="poll-start">Start Date and Time (Asia/Kolkata)</label>
                  <input id="poll-start" type="datetime-local" value={form.start_at} onChange={(event) => setForm({ ...form, start_at: event.target.value })} />
                </div>
                <div className="form-field">
                  <label htmlFor="poll-end">End Date and Time (Asia/Kolkata)</label>
                  <input id="poll-end" type="datetime-local" disabled={form.no_expiry} value={form.end_at} onChange={(event) => setForm({ ...form, end_at: event.target.value })} />
                </div>
              </div>
              <label className="poll-checkbox-field">
                <input
                  type="checkbox"
                  checked={form.no_expiry}
                  onChange={(event) => setForm({
                    ...form,
                    no_expiry: event.target.checked,
                    end_at: event.target.checked ? "" : form.end_at,
                  })}
                />
                <span>No Expiry Date</span>
              </label>
              <div className="form-field">
                <label htmlFor="poll-publish-mode">Publishing</label>
                <select
                  id="poll-publish-mode"
                  value={form.publish_mode}
                  onChange={(event) => setForm({ ...form, publish_mode: event.target.value })}
                >
                  <option value="now">Publish Now</option>
                  <option value="scheduled">Schedule for Later</option>
                </select>
              </div>
              {form.publish_mode === "scheduled" && (
                <div className="form-field">
                  <label htmlFor="poll-scheduled-at">Schedule Date and Time (Asia/Kolkata)</label>
                  <input
                    id="poll-scheduled-at"
                    type="datetime-local"
                    value={form.scheduled_publish_at}
                    onChange={(event) => setForm({ ...form, scheduled_publish_at: event.target.value })}
                  />
                </div>
              )}
              <div className="announcement-modal-footer">
                <button type="button" className="btn btn-outline" onClick={() => setShowForm(false)} disabled={saving}>Cancel</button>
                {!editingClosed && (
                  <button type="submit" className="btn btn-outline" disabled={saving}>{saving ? "Saving…" : "Save Draft"}</button>
                )}
                <button type="button" className="btn btn-primary" disabled={saving} onClick={(event) => {
                  const formElement = event.currentTarget.closest("form");
                  if (formElement?.reportValidity()) {
                    savePoll({ preventDefault: () => {} }, form.publish_mode);
                  }
                }}>
                  {saving ? "Saving…" : form.publish_mode === "scheduled" ? "Schedule Poll" : "Publish Poll"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}

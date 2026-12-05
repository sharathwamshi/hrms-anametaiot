import { useCallback, useEffect, useRef, useState } from "react";

/**
 * ServerTable — a table whose search, sort and pagination run on the server
 * (for lists that can grow large: users, audit log). The API answers
 * { items, total, page, pages } for ?q=&sort=&page=&page_size=&<filters>.
 *
 * columns: [{ key, label, sort?: "server_sort_key", render?: (row) => node, className? }]
 */
export default function ServerTable({
  fetchPage, columns, filters = {}, rowKey = "id", defaultSort = "", pageSizes = [10, 25, 50, 100],
  initialPageSize = 25, selectable = false, selected, onSelectedChange, toolbarExtra = null,
  searchPlaceholder = "Search…", reloadToken = 0, renderExpanded, emptyText = "Nothing to show.",
}) {
  const [q, setQ] = useState("");
  const [debouncedQ, setDebouncedQ] = useState("");
  const [sort, setSort] = useState(defaultSort);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(initialPageSize);
  const [data, setData] = useState({ items: [], total: 0, page: 1, pages: 1 });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [expanded, setExpanded] = useState(null);
  const timer = useRef(null);
  const filterKey = JSON.stringify(filters);

  useEffect(() => {
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setDebouncedQ(q), 300);
    return () => clearTimeout(timer.current);
  }, [q]);

  useEffect(() => { setPage(1); }, [debouncedQ, filterKey, pageSize, sort]);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params = { q: debouncedQ || undefined, sort: sort || undefined, page, page_size: pageSize, ...filters };
      Object.keys(params).forEach((key) => (params[key] === "" || params[key] === undefined) && delete params[key]);
      setData(await fetchPage(params));
    } catch (err) {
      setError(err?.response?.data?.message || "Could not load this list.");
    } finally {
      setLoading(false);
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debouncedQ, sort, page, pageSize, filterKey, reloadToken]);

  useEffect(() => { load(); }, [load]);

  const toggleSort = (key) => {
    if (!key) return;
    setSort((current) => (current === key ? `-${key}` : current === `-${key}` ? "" : key));
  };
  const arrow = (key) => (sort === key ? "▲" : sort === `-${key}` ? "▼" : "↕");

  const ids = data.items.map((row) => row[rowKey]);
  const allOnPage = selectable && ids.length > 0 && ids.every((id) => selected?.has(id));
  const toggleAll = () => {
    const next = new Set(selected);
    if (allOnPage) ids.forEach((id) => next.delete(id)); else ids.forEach((id) => next.add(id));
    onSelectedChange(next);
  };
  const toggleOne = (id) => {
    const next = new Set(selected);
    if (next.has(id)) next.delete(id); else next.add(id);
    onSelectedChange(next);
  };
  const start = data.total ? (data.page - 1) * data.page_size + 1 : 0;
  const end = Math.min(data.page * (data.page_size || pageSize), data.total);
  const colCount = columns.length + (selectable ? 1 : 0);

  return (
    <div className="st-root">
      <div className="st-toolbar">
        <div className="st-search">
          <span aria-hidden="true">⌕</span>
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={searchPlaceholder} aria-label={searchPlaceholder} />
          {q && <button type="button" className="st-clear" onClick={() => setQ("")} aria-label="Clear search">×</button>}
        </div>
        <span className="st-count">{loading ? "Loading…" : `${data.total.toLocaleString("en-IN")} ${data.total === 1 ? "row" : "rows"}`}</span>
        {selectable && selected?.size > 0 && <span className="chip blue">{selected.size} selected</span>}
        <span className="st-spacer" />
        {toolbarExtra}
      </div>
      {error && <div className="login-error" role="alert">{error}</div>}
      <div className="st-scroll">
        <table className="data-table st-table">
          <thead>
            <tr>
              {selectable && (
                <th style={{ width: 36 }}><input type="checkbox" checked={allOnPage} onChange={toggleAll} aria-label="Select all on this page" /></th>
              )}
              {columns.map((col) => (
                <th
                  key={col.key}
                  className={col.sort ? `st-sortable${sort.replace("-", "") === col.sort ? " st-sorted" : ""}` : ""}
                  onClick={() => toggleSort(col.sort)}
                  aria-sort={col.sort && sort.replace("-", "") === col.sort ? (sort.startsWith("-") ? "descending" : "ascending") : undefined}
                >
                  {col.sort ? <span className="st-th"><span>{col.label}</span><span className="st-arrow">{arrow(col.sort)}</span></span> : col.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {!loading && data.items.length === 0 && (
              <tr className="empty-row"><td colSpan={colCount}>{emptyText}</td></tr>
            )}
            {data.items.map((row) => (
              [
                <tr
                  key={row[rowKey]}
                  onClick={renderExpanded ? () => setExpanded((cur) => (cur === row[rowKey] ? null : row[rowKey])) : undefined}
                  style={renderExpanded ? { cursor: "pointer" } : undefined}
                >
                  {selectable && (
                    <td onClick={(e) => e.stopPropagation()}>
                      <input type="checkbox" checked={selected?.has(row[rowKey]) || false} onChange={() => toggleOne(row[rowKey])} aria-label="Select row" />
                    </td>
                  )}
                  {columns.map((col) => (
                    <td key={col.key} data-label={col.label} className={col.className}>
                      {col.render ? col.render(row) : (row[col.key] ?? "—")}
                    </td>
                  ))}
                </tr>,
                renderExpanded && expanded === row[rowKey] ? (
                  <tr key={`${row[rowKey]}-x`} className="st-expanded"><td colSpan={colCount}>{renderExpanded(row)}</td></tr>
                ) : null,
              ]
            ))}
          </tbody>
        </table>
      </div>
      <div className="st-pager">
        <span>{data.total ? `Showing ${start.toLocaleString("en-IN")}–${end.toLocaleString("en-IN")} of ${data.total.toLocaleString("en-IN")}` : "No rows"}</span>
        <label>Rows per page
          <select value={pageSize} onChange={(e) => setPageSize(Number(e.target.value))}>
            {pageSizes.map((size) => <option key={size} value={size}>{size}</option>)}
          </select>
        </label>
        {data.pages > 1 && (
          <span className="st-pages">
            <button type="button" className="btn btn-sm btn-outline" disabled={data.page <= 1} onClick={() => setPage(1)} aria-label="First page">«</button>
            <button type="button" className="btn btn-sm btn-outline" disabled={data.page <= 1} onClick={() => setPage(data.page - 1)}>Previous</button>
            <span>Page
              <input type="number" min={1} max={data.pages} value={data.page}
                onChange={(e) => { const v = Number(e.target.value); if (v >= 1 && v <= data.pages) setPage(v); }} aria-label="Go to page" />
              of {data.pages}
            </span>
            <button type="button" className="btn btn-sm btn-outline" disabled={data.page >= data.pages} onClick={() => setPage(data.page + 1)}>Next</button>
            <button type="button" className="btn btn-sm btn-outline" disabled={data.page >= data.pages} onClick={() => setPage(data.pages)} aria-label="Last page">»</button>
          </span>
        )}
      </div>
    </div>
  );
}

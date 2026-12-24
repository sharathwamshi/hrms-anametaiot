import { Fragment, cloneElement, isValidElement, useEffect, useMemo, useRef, useState } from "react";
import { downloadFilePost } from "../utils/download";
import { cleanText, compareText, flatten, hasInteractive, textOf } from "../utils/tableText";

export { textOf };

/**
 * SmartTable — drop-in replacement for <table>. Keeps the existing <thead>/<tbody>
 * markup and adds, consistently on every list in the app:
 *   • search across every column (all rows, not just the current page)
 *   • click-to-sort on any column header (shift-click adds a 2nd sort), with
 *     number / ₹ amount / date aware ordering
 *   • pagination (10 / 25 / 50 / 100 / All) with "Showing 26–50 of 1,230"
 *   • proper text wrapping, sticky header, horizontal scroll inside the table box
 *   • column picker (show / hide) + compact rows, remembered per table
 *   • Export view (current search + sort, all pages) and Export all, as .xlsx
 *   • mobile: rows become stacked cards with labels
 *
 * Props (all optional):
 *   plain        — wrapping + export only, no search/sort/paging (editor tables with inputs)
 *   searchable   — default true      sortable — default true
 *   searchAlways — show search even for five or fewer rows (default false)
 *   paginate     — default true      pageSize — default 25
 *   exportable   — default true      exportName — file name for downloads
 *   tableId      — key used to remember column choices
 *   toolbarExtra — extra nodes rendered at the right of the toolbar
 * Any other prop (className, style, …) is passed to the <table>.
 */

const PAGE_SIZES = [10, 25, 50, 100, 0];
const STORAGE_PREFIX = "hrms_table_";

function rowCells(row) {
  if (!isValidElement(row)) return [];
  if (row.type === "tr") return flatten(row.props.children).filter(isValidElement);
  if (row.type === Fragment) {
    const first = flatten(row.props.children).find((child) => isValidElement(child) && child.type === "tr");
    return first ? rowCells(first) : [];
  }
  return [];
}

function isEmptyRow(row) {
  if (!isValidElement(row)) return false;
  const className = row.props?.className || "";
  if (typeof className === "string" && className.includes("empty-row")) return true;
  const cells = rowCells(row);
  return cells.length === 1 && Number(cells[0].props?.colSpan || 0) > 1;
}

function readStored(key) {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_PREFIX + key) || "null");
  } catch {
    return null;
  }
}

function writeStored(key, value) {
  try {
    localStorage.setItem(STORAGE_PREFIX + key, JSON.stringify(value));
  } catch {
    /* storage can be unavailable (private mode) — choices just won't persist */
  }
}

export default function SmartTable({
  children,
  plain = false,
  searchable = true,
  searchAlways = false,
  sortable = true,
  paginate = true,
  pageSize: initialPageSize = 25,
  exportable = true,
  exportName,
  tableId,
  toolbarExtra = null,
  className = "",
  ...tableProps
}) {
  const parts = flatten(children);
  const thead = parts.find((part) => isValidElement(part) && part.type === "thead");
  const tbody = parts.find((part) => isValidElement(part) && part.type === "tbody");
  const others = parts.filter((part) => part !== thead && part !== tbody);

  const headerRows = thead ? flatten(thead.props.children).filter((row) => isValidElement(row) && row.type === "tr") : [];
  const headerRow = headerRows[headerRows.length - 1];
  const headerCells = headerRow ? flatten(headerRow.props.children).filter(isValidElement) : [];
  const headers = headerCells.map((cell) => cleanText(textOf(cell.props.children)));
  const storageKey = tableId || (headers.length ? headers.join("|").slice(0, 120) : null);

  const allRows = tbody ? flatten(tbody.props.children) : [];
  const emptyRows = allRows.filter(isEmptyRow);
  const dataRows = allRows.filter((row) => !isEmptyRow(row));

  const stored = storageKey ? readStored(storageKey) : null;
  const [query, setQuery] = useState("");
  const [sorts, setSorts] = useState([]); // [{ index, dir: 1 | -1 }]
  const [pageSize, setPageSize] = useState(stored?.pageSize ?? initialPageSize);
  const [page, setPage] = useState(1);
  const [hidden, setHidden] = useState(() => new Set(stored?.hidden || []));
  const [compact, setCompact] = useState(Boolean(stored?.compact));
  const [showColumns, setShowColumns] = useState(false);
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");
  const tableRef = useRef(null);
  const columnsRef = useRef(null);

  const doSearch = searchable && !plain;
  // Headers that already carry their own sort buttons keep them; SmartTable stays out of the way.
  const headerHasOwnControls = headerCells.some((cell) => cell.props.onClick || hasInteractive(cell.props.children));
  const doSort = sortable && !plain && !headerHasOwnControls;
  const doPaginate = paginate && !plain;

  useEffect(() => {
    if (storageKey) writeStored(storageKey, { pageSize, hidden: [...hidden], compact });
  }, [storageKey, pageSize, hidden, compact]);

  useEffect(() => { setPage(1); }, [query, pageSize, dataRows.length]);

  useEffect(() => {
    if (!showColumns) return undefined;
    const close = (event) => { if (columnsRef.current && !columnsRef.current.contains(event.target)) setShowColumns(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [showColumns]);

  // Text of every row, computed once per render of the data.
  const indexed = useMemo(() => dataRows.map((row) => {
    const cells = rowCells(row);
    const cellText = cells.map((cell) => cleanText(textOf(cell.props.children)));
    const fullText = cells.length ? cellText.join(" ") : cleanText(textOf(row));
    return { row, cellText, search: fullText.toLowerCase() };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }), [tbody]);

  const filtered = useMemo(() => {
    const terms = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    if (!terms.length) return indexed;
    return indexed.filter((item) => terms.every((term) => item.search.includes(term)));
  }, [indexed, query]);

  const ordered = useMemo(() => {
    if (!sorts.length) return filtered;
    return filtered
      .map((item, position) => ({ item, position }))
      .sort((a, b) => {
        for (const { index, dir } of sorts) {
          const result = compareText(a.item.cellText[index] || "", b.item.cellText[index] || "");
          if (result !== 0) {
            const blankA = !(a.item.cellText[index] || "").trim();
            const blankB = !(b.item.cellText[index] || "").trim();
            return blankA !== blankB ? result : result * dir;
          }
        }
        return a.position - b.position;
      })
      .map(({ item }) => item);
  }, [filtered, sorts]);

  const total = ordered.length;
  const effectiveSize = doPaginate && pageSize > 0 ? pageSize : total || 1;
  const pageCount = Math.max(1, Math.ceil(total / effectiveSize));
  const currentPage = Math.min(page, pageCount);
  const start = (currentPage - 1) * effectiveSize;
  const visible = doPaginate && pageSize > 0 ? ordered.slice(start, start + effectiveSize) : ordered;

  const toggleSort = (index, event) => {
    if (!doSort || !headers[index]) return;
    setSorts((current) => {
      const existing = current.find((entry) => entry.index === index);
      const next = existing
        ? (existing.dir === 1 ? { index, dir: -1 } : null)
        : { index, dir: 1 };
      const others = current.filter((entry) => entry.index !== index);
      if (event?.shiftKey) return next ? [...others, next].slice(-3) : others;
      return next ? [next] : [];
    });
  };

  const isHidden = (index) => hidden.has(index) && headers[index];
  const keepColumn = (index) => !isHidden(index);

  // ----- header -----
  const renderedHeaderRows = headerRows.map((row, rowIndex) => {
    if (row !== headerRow) return row;
    const cells = headerCells.map((cell, index) => {
      if (!keepColumn(index)) return null;
      const label = headers[index];
      const sortEntry = sorts.find((entry) => entry.index === index);
      const sortRank = sorts.length > 1 && sortEntry ? sorts.indexOf(sortEntry) + 1 : null;
      const columnHasText = indexed.some((item) => (item.cellText[index] || "").trim());
      if (!doSort || !label || !columnHasText || cell.props["data-nosort"] || cell.props.onClick) {
        return cloneElement(cell, { key: cell.key ?? `h${index}` });
      }
      return cloneElement(cell, {
        key: cell.key ?? `h${index}`,
        onClick: (event) => toggleSort(index, event),
        className: `${cell.props.className || ""} st-sortable${sortEntry ? " st-sorted" : ""}`.trim(),
        "aria-sort": sortEntry ? (sortEntry.dir === 1 ? "ascending" : "descending") : "none",
        title: "Sort (Shift-click to add a second sort)",
        children: (
          <span className="st-th">
            <span>{cell.props.children}</span>
            <span className="st-arrow" aria-hidden="true">
              {sortEntry ? (sortEntry.dir === 1 ? "▲" : "▼") : "↕"}
              {sortRank && <sup>{sortRank}</sup>}
            </span>
          </span>
        ),
      });
    });
    return cloneElement(row, { key: row.key ?? `hr${rowIndex}` }, cells);
  });

  // ----- body -----
  const decorateRow = (row) => {
    const label = (cell, index) => headers[index] || "";
    const decorateTr = (tr) => {
      const cells = flatten(tr.props.children);
      let index = -1;
      const next = cells.map((cell) => {
        if (!isValidElement(cell)) return cell;
        index += 1;
        const span = Number(cell.props.colSpan || 1);
        const current = index;
        index += span - 1;
        if (span === 1 && !keepColumn(current)) return null;
        return cloneElement(cell, { key: cell.key ?? `c${current}`, "data-label": label(cell, current) });
      });
      return cloneElement(tr, {}, next);
    };
    if (isValidElement(row) && row.type === "tr") return decorateTr(row);
    if (isValidElement(row) && row.type === Fragment) {
      return cloneElement(row, {}, flatten(row.props.children).map((child, i) => (
        isValidElement(child) && child.type === "tr" && i === 0 ? decorateTr(child) : child
      )));
    }
    return row;
  };

  const bodyRows = total === 0
    ? (dataRows.length === 0 ? emptyRows : [(
      <tr key="st-no-match" className="empty-row"><td colSpan={Math.max(1, headers.length)}>No rows match “{query}”.</td></tr>
    )])
    : visible.map((item) => decorateRow(item.row));

  // ----- export -----
  const exportColumns = headers.map((h, i) => ({ h, i })).filter(({ h, i }) => h && keepColumn(i));
  const buildExport = (items) => ({
    headers: exportColumns.map(({ h }) => h),
    rows: items.map((item) => exportColumns.map(({ i }) => item.cellText[i] ?? "")),
  });

  // Lets the older <ExportButton> (table mode) export every filtered row, not just this page.
  useEffect(() => {
    if (tableRef.current) tableRef.current.__smartExport = () => buildExport(ordered);
  });

  const runExport = async (which) => {
    const items = which === "all" ? indexed : ordered;
    if (!items.length) {
      setMessage("There is nothing to export yet.");
      setTimeout(() => setMessage(""), 4000);
      return;
    }
    const base = (exportName || headers[0] || "Table").replace(/[^A-Za-z0-9_ -]+/g, "").trim().replace(/\s+/g, "_") || "Table";
    const name = `${base}${which === "all" ? "_All" : ""}_${new Date().toISOString().slice(0, 10)}.xlsx`;
    setBusy(which);
    try {
      const data = buildExport(items);
      await downloadFilePost("/export/table", { filename: name, sheet: base.slice(0, 31), title: exportName || base, ...data }, name);
    } catch (error) {
      setMessage(error.message || "The download failed.");
      setTimeout(() => setMessage(""), 6000);
    } finally {
      setBusy("");
    }
  };

  const showToolbar = !plain || exportable;
  const showSearch = doSearch && (searchAlways || dataRows.length > 5);
  const showPager = doPaginate && dataRows.length > 10;
  const hideableColumns = headers.map((h, i) => ({ h, i })).filter(({ h }) => h);
  const filteredNote = query && total !== dataRows.length ? ` (filtered from ${dataRows.length.toLocaleString("en-IN")})` : "";

  return (
    <div className={`st-root${compact ? " st-compact" : ""}`}>
      {showToolbar && dataRows.length > 0 && (
        <div className="st-toolbar">
          {showSearch && (
            <div className="st-search">
              <span aria-hidden="true">⌕</span>
              <input
                type="search"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Search in this table…"
                aria-label="Search in this table"
              />
              {query && <button type="button" className="st-clear" onClick={() => setQuery("")} aria-label="Clear search">×</button>}
            </div>
          )}
          <span className="st-count">
            {total.toLocaleString("en-IN")} {total === 1 ? "row" : "rows"}{filteredNote}
          </span>
          <span className="st-spacer" />
          {toolbarExtra}
          {!plain && hideableColumns.length > 2 && (
            <div className="st-columns" ref={columnsRef}>
              <button type="button" className="btn btn-outline btn-sm" onClick={() => setShowColumns((v) => !v)} aria-expanded={showColumns}>
                Columns{hidden.size ? ` (${hideableColumns.length - [...hidden].filter((i) => headers[i]).length}/${hideableColumns.length})` : ""}
              </button>
              {showColumns && (
                <div className="st-columns-menu" role="menu">
                  {hideableColumns.map(({ h, i }) => (
                    <label key={i}>
                      <input
                        type="checkbox"
                        checked={!hidden.has(i)}
                        onChange={() => setHidden((current) => {
                          const next = new Set(current);
                          if (next.has(i)) next.delete(i); else next.add(i);
                          return next;
                        })}
                      />
                      {h}
                    </label>
                  ))}
                  <div className="st-columns-actions">
                    <button type="button" className="btn btn-sm btn-outline" onClick={() => setHidden(new Set())}>Show all</button>
                    <label><input type="checkbox" checked={compact} onChange={() => setCompact((v) => !v)} /> Compact rows</label>
                  </div>
                </div>
              )}
            </div>
          )}
          {exportable && (
            <>
              <button type="button" className="btn btn-outline btn-sm" onClick={() => runExport("view")} disabled={!!busy}
                title="Download the rows that match the current search and sort, across all pages">
                {busy === "view" ? "Preparing…" : "⬇ Export view"}
              </button>
              {(query || hidden.size > 0) && (
                <button type="button" className="btn btn-outline btn-sm" onClick={() => runExport("all")} disabled={!!busy}
                  title="Download every row, ignoring the search">
                  {busy === "all" ? "Preparing…" : "⬇ Export all"}
                </button>
              )}
            </>
          )}
          {message && <span className="st-message" role="status">{message}</span>}
        </div>
      )}

      <div className="st-scroll">
        <table ref={tableRef} className={`${className} st-table`.trim()} {...tableProps}>
          {others}
          {thead && cloneElement(thead, {}, renderedHeaderRows)}
          {tbody && cloneElement(tbody, {}, bodyRows)}
        </table>
      </div>

      {showPager && (
        <div className="st-pager">
          <span>
            {total
              ? `Showing ${(start + 1).toLocaleString("en-IN")}–${Math.min(start + effectiveSize, total).toLocaleString("en-IN")} of ${total.toLocaleString("en-IN")}`
              : "No rows"}
          </span>
          <label>
            Rows per page
            <select value={pageSize} onChange={(event) => setPageSize(Number(event.target.value))}>
              {PAGE_SIZES.map((size) => <option key={size} value={size}>{size === 0 ? "All" : size}</option>)}
            </select>
          </label>
          {pageSize > 0 && pageCount > 1 && (
            <span className="st-pages">
              <button type="button" className="btn btn-sm btn-outline" disabled={currentPage <= 1} onClick={() => setPage(1)} aria-label="First page">«</button>
              <button type="button" className="btn btn-sm btn-outline" disabled={currentPage <= 1} onClick={() => setPage(currentPage - 1)}>Previous</button>
              <span>
                Page
                <input
                  type="number"
                  min={1}
                  max={pageCount}
                  value={currentPage}
                  onChange={(event) => {
                    const value = Number(event.target.value);
                    if (value >= 1 && value <= pageCount) setPage(value);
                  }}
                  aria-label="Go to page"
                />
                of {pageCount}
              </span>
              <button type="button" className="btn btn-sm btn-outline" disabled={currentPage >= pageCount} onClick={() => setPage(currentPage + 1)}>Next</button>
              <button type="button" className="btn btn-sm btn-outline" disabled={currentPage >= pageCount} onClick={() => setPage(pageCount)} aria-label="Last page">»</button>
            </span>
          )}
        </div>
      )}
    </div>
  );
}

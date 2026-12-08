import { Children, Fragment, isValidElement } from "react";

// Plain-JS helpers behind SmartTable (kept JSX-free so they can be unit tested with node --test).

export function flatten(children) {
  const out = [];
  Children.forEach(children, (child) => {
    if (child === null || child === undefined || child === false || child === true) return;
    if (isValidElement(child) && child.type === Fragment) {
      out.push(...flatten(child.props.children));
    } else {
      out.push(child);
    }
  });
  return out;
}

const TEXT_PROPS = ["label", "status", "value", "text", "title", "name", "children"];

export function textOf(node, depth = 0) {
  if (node === null || node === undefined || node === false || node === true) return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map((child) => textOf(child, depth)).join(" ");
  if (!isValidElement(node) || depth > 12) return "";
  const { props } = node;
  if (typeof node.type === "string") {
    if (node.type === "input" || node.type === "textarea") {
      if (props.type === "checkbox" || props.type === "radio") return "";
      return props.value !== undefined ? String(props.value) : "";
    }
    if (node.type === "select") {
      const options = flatten(props.children);
      const chosen = options.find((option) => isValidElement(option) && String(option.props.value) === String(props.value));
      return chosen ? textOf(chosen.props.children, depth + 1) : "";
    }
    if (node.type === "button") return "";
    return textOf(props.children, depth + 1);
  }
  // A React component: use its children plus readable primitive props (Badge status=…, etc.)
  return TEXT_PROPS.map((key) => {
    const value = props[key];
    if (key === "children") return textOf(value, depth + 1);
    return typeof value === "string" || typeof value === "number" ? String(value) : "";
  }).filter(Boolean).join(" ");
}

export function hasInteractive(node, depth = 0) {
  if (!node || depth > 8) return false;
  if (Array.isArray(node)) return node.some((child) => hasInteractive(child, depth));
  if (!isValidElement(node)) return false;
  if (node.type === "button" || node.type === "input" || node.type === "select" || node.props.onClick) return true;
  if (typeof node.type !== "string") return true; // a component in a header = its own control
  return hasInteractive(node.props.children, depth + 1);
}

export function cleanText(value) {
  return value.replace(/\s+/g, " ").trim();
}

const MONTHS = { jan: 0, feb: 1, mar: 2, apr: 3, may: 4, jun: 5, jul: 6, aug: 7, sep: 8, oct: 9, nov: 10, dec: 11 };

export function sortValue(text) {
  const raw = text.trim();
  if (!raw || raw === "—" || raw === "-") return { kind: "empty" };
  const numeric = raw.replace(/[₹,%\s]|rs\.?|inr/gi, "");
  if (/^-?\d+(\.\d+)?$/.test(numeric)) return { kind: "number", value: parseFloat(numeric) };
  const iso = raw.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (iso) return { kind: "number", value: Date.UTC(+iso[1], +iso[2] - 1, +iso[3]) };
  const dmy = raw.match(/^(\d{1,2})[\s-]([A-Za-z]{3})[a-z]*[\s-,]*(\d{4})/);
  if (dmy && MONTHS[dmy[2].toLowerCase()] !== undefined) {
    return { kind: "number", value: Date.UTC(+dmy[3], MONTHS[dmy[2].toLowerCase()], +dmy[1]) };
  }
  const mdy = raw.match(/^([A-Za-z]{3})[a-z]*\s+(\d{1,2}),?\s+(\d{4})/);
  if (mdy && MONTHS[mdy[1].toLowerCase()] !== undefined) {
    return { kind: "number", value: Date.UTC(+mdy[3], MONTHS[mdy[1].toLowerCase()], +mdy[2]) };
  }
  return { kind: "text", value: raw.toLowerCase() };
}

export function compareText(a, b) {
  const left = sortValue(a);
  const right = sortValue(b);
  if (left.kind === "empty" || right.kind === "empty") {
    if (left.kind === right.kind) return 0;
    return left.kind === "empty" ? 1 : -1; // blanks always last
  }
  if (left.kind === "number" && right.kind === "number") return left.value - right.value;
  return String(left.value).localeCompare(String(right.value), undefined, { numeric: true, sensitivity: "base" });
}


export function sanitizeFamilyPhone(value) {
  return String(value ?? "").replace(/[^0-9]/g, "");
}

export function isValidFamilyPhone(value) {
  return typeof value === "string" && /^[0-9]{10}$/.test(value);
}

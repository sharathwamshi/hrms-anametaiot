// Leave types belong to one of two fixed categories, sent by the API as
// `category` (leave types) or `leave_category` (balances and requests):
//   "sick"   — Sick Leave: balance-based, no salary deduction, after 3 months of service
//   "casual" — Casual Leave: no limit, counts as absence (salary deduction)
// Screens decide behaviour from the category, never from the display name.
export const LEAVE_CATEGORY = { SICK: "sick", CASUAL: "casual" };

export function leaveCategory(item) {
  if (!item) return null;
  const category = item.leave_category || item.category;
  if (category) return category;
  // Fallback for data from an API that does not send the category yet.
  const name = String(item.leave_type || item.name || "");
  return /casual/i.test(name) ? LEAVE_CATEGORY.CASUAL : LEAVE_CATEGORY.SICK;
}

export const isSickLeave = (item) => leaveCategory(item) === LEAVE_CATEGORY.SICK;
export const isCasualLeave = (item) => leaveCategory(item) === LEAVE_CATEGORY.CASUAL;

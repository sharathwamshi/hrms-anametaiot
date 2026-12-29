import test from "node:test";
import assert from "node:assert/strict";
import {
  formatShiftTime,
  formatTotalWorkedDuration,
  getArrivalSummary,
} from "../src/utils/attendanceSummary.js";

const policy = { company_timezone: "Asia/Kolkata", official_check_in: "09:30" };

function recordAt(iso, checkInStatus) {
  return {
    clock_in: iso,
    check_in_status: checkInStatus,
    sessions: [{ clock_in: iso }],
  };
}

test("arrival summary reports late duration from the assigned shift start", () => {
  const summary = getArrivalSummary(
    recordAt("2026-12-28T06:00:00Z", "late"),
    "09:30-18:30",
    policy,
  );
  assert.equal(summary.type, "late");
  assert.equal(summary.duration, "02:00");
  assert.equal(summary.shiftStart, "09:30");
});

test("arrival summary reports early duration and honors custom shift start", () => {
  const summary = getArrivalSummary(
    recordAt("2026-12-28T02:00:00Z", "in_time"),
    "08:00-17:00",
    policy,
  );
  assert.equal(summary.type, "early");
  assert.equal(summary.duration, "00:30");
});

test("arrival within the existing grace period is on time, not late", () => {
  const summary = getArrivalSummary(
    recordAt("2026-12-28T04:05:00Z", "in_time"),
    "09:30-18:30",
    policy,
  );
  assert.equal(summary.type, "on-time");
  assert.equal(summary.duration, "00:00");
});

test("arrival summary uses the attendance policy shift when no employee shift is assigned", () => {
  const summary = getArrivalSummary(
    recordAt("2026-12-28T04:05:00Z", "in_time"),
    null,
    policy,
  );
  assert.equal(summary.type, "on-time");
  assert.equal(summary.shiftStart, "09:30");
});

test("missing clock-in or usable shift information does not invent an arrival status", () => {
  assert.equal(getArrivalSummary(null, "09:30-18:30", policy), null);
  assert.equal(getArrivalSummary({ clock_in: null }, "09:30-18:30", policy), null);
  assert.equal(getArrivalSummary(recordAt("2026-12-28T04:00:00Z", "in_time"), "", {}), null);
});

test("shift start is formatted in a compact 12-hour display", () => {
  assert.equal(formatShiftTime("09:30"), "9:30 AM");
  assert.equal(formatShiftTime("18:00"), "6:00 PM");
});

test("worked duration sums closed sessions without counting the time between them", () => {
  assert.equal(formatTotalWorkedDuration([
    { clock_in: "2026-12-29T04:30:00Z", clock_out: "2026-12-29T05:03:00Z" },
    { clock_in: "2026-12-29T05:33:00Z", clock_out: "2026-12-29T06:03:00Z" },
  ], new Date("2026-12-29T07:00:00Z")), "01:03 hrs");
});

test("worked duration includes an open session through the supplied current time", () => {
  assert.equal(formatTotalWorkedDuration([
    { clock_in: "2026-12-29T04:30:00Z", clock_out: "2026-12-29T05:03:00Z" },
    { clock_in: "2026-12-29T05:33:00Z", clock_out: null },
  ], new Date("2026-12-29T06:03:00Z")), "01:03 hrs");
});

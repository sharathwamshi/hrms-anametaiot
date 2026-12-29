import { parseUtc } from "./datetime.js";

function parseClockTime(value) {
  const match = /^([01]?\d|2[0-3]):([0-5]\d)$/.exec(value || "");
  if (!match) return null;
  return Number(match[1]) * 60 + Number(match[2]);
}

function formatDifference(minutes) {
  const hours = String(Math.floor(minutes / 60)).padStart(2, "0");
  const remainingMinutes = String(minutes % 60).padStart(2, "0");
  return `${hours}:${remainingMinutes}`;
}

export function getArrivalSummary(record, workShift, policy) {
  const clockIn = record?.sessions?.[0]?.clock_in || record?.clock_in;
  if (!clockIn) return null;

  const assignedShiftStart = /^((?:[01]?\d|2[0-3]):[0-5]\d)(?:-|$)/.exec(workShift || "")?.[1];
  const shiftStart = assignedShiftStart || policy?.official_check_in;
  const shiftStartMinutes = parseClockTime(shiftStart);
  const clockInDate = parseUtc(clockIn);
  if (shiftStartMinutes === null || !clockInDate || Number.isNaN(clockInDate.getTime())) return null;

  const timeZone = policy?.company_timezone || "Asia/Kolkata";
  const clockInParts = new Intl.DateTimeFormat("en-GB", {
    timeZone,
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(clockInDate);
  const localHour = Number(clockInParts.find((part) => part.type === "hour")?.value);
  const localMinute = Number(clockInParts.find((part) => part.type === "minute")?.value);
  if (!Number.isInteger(localHour) || !Number.isInteger(localMinute)) return null;

  const difference = localHour * 60 + localMinute - shiftStartMinutes;
  if (difference < 0) {
    const minutes = Math.abs(difference);
    return { type: "early", minutes, duration: formatDifference(minutes), clockIn, shiftStart };
  }
  if (record.check_in_status === "late") {
    return { type: "late", minutes: difference, duration: formatDifference(difference), clockIn, shiftStart };
  }
  if (record.check_in_status === "in_time") {
    return { type: "on-time", minutes: 0, duration: "00:00", clockIn, shiftStart };
  }
  return null;
}

export function formatShiftTime(value) {
  const minutes = parseClockTime(value);
  if (minutes === null) return "—";
  const hour = Math.floor(minutes / 60);
  const minute = minutes % 60;
  return `${hour % 12 || 12}:${String(minute).padStart(2, "0")} ${hour < 12 ? "AM" : "PM"}`;
}

export function formatTotalWorkedDuration(sessions = [], now = new Date()) {
  const totalSeconds = sessions.reduce((total, session) => {
    const clockIn = parseUtc(session?.clock_in);
    const clockOut = session?.clock_out ? parseUtc(session.clock_out) : now;
    if (!clockIn || !clockOut || Number.isNaN(clockIn.getTime()) || Number.isNaN(clockOut.getTime())) {
      return total;
    }
    return total + Math.max(0, Math.floor((clockOut.getTime() - clockIn.getTime()) / 1000));
  }, 0);
  const totalMinutes = Math.floor(totalSeconds / 60);
  const hours = String(Math.floor(totalMinutes / 60)).padStart(2, "0");
  const minutes = String(totalMinutes % 60).padStart(2, "0");
  return `${hours}:${minutes} hrs`;
}

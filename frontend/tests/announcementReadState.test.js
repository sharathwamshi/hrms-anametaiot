import test from "node:test";
import assert from "node:assert/strict";
import {
  announcementReadKey,
  markAnnouncementsRead,
  setAnnouncementRead,
  unreadAnnouncementBadgeLabel,
  unreadAnnouncements,
} from "../src/utils/announcementReadState.js";

test("announcement read state is scoped by kind and announcement id", () => {
  assert.equal(announcementReadKey({ kind: "official", id: 12 }), "official:12");
  assert.equal(announcementReadKey({ kind: "poll", id: 12 }), "poll:12");
});

test("marking announcements read and unread updates unread results", () => {
  const announcements = [
    { kind: "official", id: 12 },
    { kind: "official", id: 13 },
  ];
  const initial = new Set();
  const readOne = setAnnouncementRead(initial, "official:12", true);
  assert.deepEqual(unreadAnnouncements(announcements, readOne), [announcements[1]]);

  const unreadAgain = setAnnouncementRead(readOne, "official:12", false);
  assert.deepEqual(unreadAnnouncements(announcements, unreadAgain), announcements);
  assert.equal(initial.size, 0);
});

test("new authorized announcements increase unread count until individually marked read", () => {
  const announcements = [{ kind: "official", id: 12 }];
  const initial = new Set();
  assert.equal(unreadAnnouncements(announcements, initial).length, 1);
  assert.equal(unreadAnnouncements([...announcements, { kind: "official", id: 13 }], initial).length, 2);
  assert.equal(unreadAnnouncements(announcements, setAnnouncementRead(initial, "official:12", true)).length, 0);
});

test("unread count badge caps display at 99+", () => {
  assert.equal(unreadAnnouncementBadgeLabel(0), "");
  assert.equal(unreadAnnouncementBadgeLabel(1), "1");
  assert.equal(unreadAnnouncementBadgeLabel(99), "99");
  assert.equal(unreadAnnouncementBadgeLabel(100), "99+");
});

test("explicit mark all action marks announcements read without mutating prior state", () => {
  const announcements = [
    { kind: "official", id: 12 },
    { kind: "poll", id: 13 },
  ];
  const initial = new Set(["official:12"]);
  const read = markAnnouncementsRead(initial, announcements);

  assert.deepEqual(unreadAnnouncements(announcements, read), []);
  assert.deepEqual([...initial], ["official:12"]);
});

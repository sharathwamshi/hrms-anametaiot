import test from "node:test";
import assert from "node:assert/strict";
import {
  announcementReadKey,
  markAnnouncementsRead,
  setAnnouncementRead,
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

test("viewing announcement history marks its announcements as read", () => {
  const announcements = [
    { kind: "official", id: 12 },
    { kind: "poll", id: 13 },
  ];
  const initial = new Set(["official:12"]);
  const read = markAnnouncementsRead(initial, announcements);

  assert.deepEqual(unreadAnnouncements(announcements, read), []);
  assert.deepEqual([...initial], ["official:12"]);
});

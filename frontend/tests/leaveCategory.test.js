import test from "node:test";
import assert from "node:assert/strict";
import { isCasualLeave, isSickLeave, leaveCategory } from "../src/utils/leaveCategory.js";

test("leave category comes from the API field, not the name", () => {
  assert.equal(leaveCategory({ leave_type: "Anything", leave_category: "casual" }), "casual");
  assert.equal(leaveCategory({ name: "Renamed by HR", category: "sick" }), "sick");
});

test("without a category field, only names containing 'casual' are Casual Leave", () => {
  assert.ok(isCasualLeave({ leave_type: "Casual Leave" }));
  assert.ok(isSickLeave({ leave_type: "Sick Leave" }));
  assert.equal(leaveCategory(null), null);
});

import assert from "node:assert/strict";
import test from "node:test";
import { ALL_USERS, chooseUsers, matches, nextAlert } from "../src/order.js";

test("goes down the list and starts again after the last", () => {
  assert.equal(nextAlert(5, [9, 5, 7], [9, 5, 7]), 7);
  assert.equal(nextAlert(7, [9, 5, 7], [9, 5, 7]), 9);
});

test("an answered alert keeps its place", () => {
  assert.equal(nextAlert(5, [9, 5, 7], [9, 7]), 7);
});

test("skips alerts that were answered elsewhere, and finds new ones", () => {
  assert.equal(nextAlert(5, [9, 5, 7, 3], [9, 3]), 3);
  assert.equal(nextAlert(5, [5, 7], [12]), 12);
});

test("an alert outside the list leads to the first one", () => {
  assert.equal(nextAlert(1, [9, 5], [9, 5]), 9);
});

test("nothing is left", () => {
  assert.equal(nextAlert(5, [5], [5]), null);
  assert.equal(nextAlert(5, [5], []), null);
  assert.equal(nextAlert(5, [], []), null);
});

test("search needs every word, and # finds one alert", () => {
  const alert = { id: 9, user: "EMP002", department: "Finance", rules: ["New USB device"] };
  for (const text of ["", " ", "usb", "finance USB", "emp002", "#9"]) assert.ok(matches(alert, text), text);
  for (const text of ["hr usb", "#99", "#", "EMP0021"]) assert.ok(!matches(alert, text), text);
  assert.ok(!matches({ ...alert, department: null }, "null"));
});

const user = (name, department, now, trend, open_alerts, highest, last_active) => ({ user: name, department, risk: { now, trend }, open_alerts, highest, last_active });
const USERS = [
  user("EMP010", "Finance", 20, "falling", 1, "High", "2026-12-20T09:00:00+05:30"),
  user("EMP002", "HR", 50, "rising", 4, "Medium", "2026-12-27T15:00:00+05:30"),
  user("EMP001", null, 0, "none", 0, null, "2026-12-27T16:00:00+05:30"),
  user("EMP003", "Finance", 20, "rising", 1, "Low", "2026-12-26T09:00:00+05:30"),
];
const chosen = (choices) => chooseUsers(USERS, { ...ALL_USERS, ...choices }).map((u) => u.user.slice(-2)).join(" ");

test("users are sorted, and equal ones go by ID", () => {
  assert.equal(chosen({}), "02 03 10 01");
  assert.equal(chosen({ sort: "alerts" }), "02 03 10 01");
  assert.equal(chosen({ sort: "active" }), "01 02 03 10");
  assert.equal(chosen({ sort: "name" }), "01 02 03 10");
  assert.equal(USERS[0].user, "EMP010");   // The list itself stays as it was
});

test("user filters work alone and together", () => {
  assert.equal(chosen({ department: "Finance" }), "03 10");
  assert.equal(chosen({ department: "Unknown" }), "01");
  assert.equal(chosen({ level: "High" }), "10");
  assert.equal(chosen({ level: "none" }), "01");
  assert.equal(chosen({ trend: "rising" }), "02 03");
  assert.equal(chosen({ trend: "rising", department: "Finance" }), "03");
  assert.equal(chosen({ trend: "rising", level: "High" }), "");
});

test("user search needs every word", () => {
  assert.equal(chosen({ text: " fin emp003 " }), "03");
  assert.equal(chosen({ text: "emp00" }), "02 03 01");
  assert.equal(chosen({ text: "null" }), "");
});

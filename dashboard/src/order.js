/** Every word must appear in the employee, department or signs. "#9" finds only alert 9. */
export const matches = (alert, text) => {
  const all = [alert.user, alert.department, ...alert.rules].join(" ").toLowerCase();
  return text.trim().toLowerCase().split(/\s+/).every((word) => (/^#\d+$/.test(word) ? word === `#${alert.id}` : all.includes(word)));
};

/** The alert after this one, starting again at the top after the last.
 * `order` is the list from when this alert was still in it: an answered alert leaves the list, but keeps its place.
 * `now` is the list as it is now, so an alert that was answered elsewhere is skipped. */
export const nextAlert = (id, order, now) => {
  const place = order.indexOf(id);
  const following = place < 0 ? now : [...order.slice(place + 1), ...order.slice(0, place), ...now];
  return following.find((other) => other !== id && now.includes(other)) ?? null;
};

/** How the user list is filtered and sorted at first. */
export const ALL_USERS = { text: "", department: "all", level: "all", trend: "all", sort: "risk" };

export const departmentOf = (user) => user.department || "Unknown";

const byName = (a, b) => a.user.localeCompare(b.user, undefined, { numeric: true });
const ORDERS = {
  risk: (a, b) => b.risk.now - a.risk.now,
  alerts: (a, b) => b.open_alerts - a.open_alerts || b.risk.now - a.risk.now,
  active: (a, b) => new Date(b.last_active) - new Date(a.last_active),
  name: () => 0,
};

/** The users that fit every choice, sorted. Equal ones are in order of their ID. */
export const chooseUsers = (users, { text, department, level, trend, sort }) => {
  const words = text.trim().toLowerCase().split(/\s+/);
  return users.filter((u) => words.every((word) => `${u.user} ${departmentOf(u)}`.toLowerCase().includes(word))
    && (department === "all" || departmentOf(u) === department)
    && (level === "all" || (level === "none" ? !u.highest : u.highest === level))
    && (trend === "all" || u.risk.trend === trend))
    .sort((a, b) => ORDERS[sort](a, b) || byName(a, b));
};

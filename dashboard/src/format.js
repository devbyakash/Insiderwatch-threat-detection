// The server sends office time, so the text is used as it is and never converted.
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export const day = (text) => `${Number(text.slice(8, 10))} ${MONTHS[Number(text.slice(5, 7)) - 1]}`;
export const clock = (text) => text.slice(11, 16);
export const moment = (text) => (text ? `${day(text)}, ${clock(text)}` : "Never");
export const number = (value) => Math.round(value).toLocaleString("en");
export const weekday = (text) => ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][new Date(`${text}T00:00Z`).getUTCDay()];
export const count = (n, one, many = `${one}s`) => `${number(n)} ${n === 1 ? one : many}`;
export const size = (bytes) =>
  bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : bytes >= 1e6 ? `${Math.round(bytes / 1e6)} MB` : `${Math.round(bytes / 1e3)} KB`;
export const personLink = (user, date) => `#/people/${encodeURIComponent(user)}${date ? `/${date}` : ""}`;
export const EVERYONE = "All computers";

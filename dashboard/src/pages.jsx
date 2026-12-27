import { useCallback, useEffect, useRef, useState } from "react";
import { call, useData } from "./api.js";
import { clock, count, day, EVERYONE, moment, number, personLink, size, weekday } from "./format.js";
import { Avatar, Icon } from "./icons.jsx";
import { ALL_USERS, chooseUsers, departmentOf, matches, nextAlert } from "./order.js";
import { AlertTable, answer, Box, Chain, DayChart, Heading, Level, LEVELS, Person, Points, Risk, Status, Timeline } from "./parts.jsx";

const LEVEL_SERIES = [...LEVELS].reverse().map((l) => ({ key: l, name: l, className: l }));

/** How the alert list is filtered. The app keeps it, so it's still there after looking at an alert. */
export const ALL_WAITING = { level: "important", state: "open", sort: "serious", text: "" };

const Stat = ({ title, value, note, href, bad, onClick }) => (
  <section className="card stat">
    <h2>{title}</h2>
    <p>{href ? <a className={bad ? "big bad" : "big"} href={href} aria-label={`${title}: ${number(value)} ${note}`} onClick={onClick}>{number(value)}</a> : <strong className="big">{number(value)}</strong>}{note}</p>
  </section>
);

const DAYS = 30;

/** Alerts started on each of the last days, split by level. */
const perDay = (alerts, today) => {
  const last = Date.parse(`${today}T00:00Z`);
  const days = Array.from({ length: DAYS }, (_, i) => ({ day: new Date(last - (DAYS - 1 - i) * 864e5).toISOString().slice(0, 10), High: 0, Medium: 0, Low: 0 }));
  const byDay = Object.fromEntries(days.map((d) => [d.day, d]));
  for (const a of alerts) if (byDay[a.start.slice(0, 10)]) byDay[a.start.slice(0, 10)][a.level]++;
  return days;
};

const WEEK = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** On which weekday and at what hour alerts start. Darker or brighter means more. */
function Hours({ alerts }) {
  const cells = Object.fromEntries(WEEK.map((w) => [w, Array(24).fill(0)]));
  for (const a of alerts) cells[weekday(a.start.slice(0, 10))][Number(a.start.slice(11, 13))]++;
  const most = Math.max(1, ...Object.values(cells).flat());
  return (
    <Box title="When alerts start" extra={<span className="soft">All {count(alerts.length, "alert")}, by weekday and hour</span>} className="hours-box">
      <div className="hours-map">
        {WEEK.map((w) => (
          <div key={w} role="img" aria-label={`${w}: ${cells[w].map((n, h) => n && `${n} at ${h}:00`).filter(Boolean).join(", ") || "none"}`}>
            <span>{w}</span>
            {cells[w].map((n, h) => <i key={h} style={n ? { "--much": `${25 + (n / most) * 75}%` } : undefined} className={n ? "some" : undefined}><span className="pop">{w} {String(h).padStart(2, "0")}:00: {count(n, "alert")}</span></i>)}
          </div>
        ))}
        <div aria-hidden="true"><span />{Array.from({ length: 24 }, (_, h) => <small key={h}>{h % 3 ? "" : String(h).padStart(2, "0")}</small>)}</div>
      </div>
    </Box>
  );
}

const ROUND = 2 * Math.PI * 42;

/** How the alerts that need a look split, and how many are answered. */
function Severity({ open, answered, total, onChoose }) {
  const all = LEVELS.reduce((sum, l) => sum + open[l], 0);
  let start = 0;
  return (
    <Box title="Alerts by level" extra={<span className="soft">Need a look</span>} className="severity">
      <div>
        <div className="ring">
          <svg viewBox="0 0 100 100" aria-hidden="true">
            <circle cx="50" cy="50" r="42" />
            {LEVELS.filter((l) => open[l]).map((l) => {
              const long = (open[l] / all) * ROUND, at = start;
              start += long;
              return <circle key={l} className={l} cx="50" cy="50" r="42" strokeDasharray={`${Math.max(long - (long < ROUND ? 2 : 0), 1)} ${ROUND}`} strokeDashoffset={-at} />;
            })}
          </svg>
          <p><strong>{number(all)}</strong>in total</p>
        </div>
        <ul>{LEVELS.map((l) => (
          <li key={l}><a href="#/alerts" aria-label={`${number(open[l])} ${l}, open the ${l} alerts`} onClick={() => onChoose(l)}><i className={l} />{l}<b>{number(open[l])}</b></a></li>
        ))}</ul>
      </div>
      <footer>
        <p><span>High and Medium answered</span><b>{number(answered)} of {number(total)}</b></p>
        <div className="meter" aria-hidden="true"><i style={{ width: `${total ? (answered / total) * 100 : 100}%` }} /></div>
      </footer>
    </Box>
  );
}

function RiskiestPeople({ people }) {
  const most = Math.max(1, ...people.map((p) => p.risk.now));
  return (
    <Box title="Highest risk users" extra={<a href="#/people">All users</a>}>
      <ol className="ranking">{people.map((p) => (
        <li key={p.user}><a href={personLink(p.user)}>
          <span><strong>{p.user}</strong> {p.department && <small>{p.department}</small>}</span><Risk risk={p.risk} />
          <div className="meter" aria-hidden="true"><i style={{ width: `${(p.risk.now / most) * 100}%` }} /></div>
        </a></li>
      ))}</ol>
    </Box>
  );
}

/** The newest alerts as a running log. */
const Log = ({ alerts, onOpen }) => (
  <Box title="Newest alerts" extra={<a href="#/alerts" onClick={onOpen}>Open list</a>}>
    <ol className="log">{alerts.map((a) => (
      <li key={a.id}><a href={`#/alerts/${a.id}`} onClick={onOpen}>
        <time>{day(a.start)}<br />{clock(a.start)}</time><span><strong>{a.user}</strong><small>{a.rules.join(", ")}</small></span><Level level={a.level} />
      </a></li>
    ))}</ol>
  </Box>
);

const Waiting = ({ person }) =>
  person.open_alerts ? <>{person.open_alerts}, highest <Level level={person.highest} /></> : "None";

const QUEUE = 7;

export function Overview({ setFilters }) {
  const { data, error } = useData("/overview");
  const every = useData("/alerts?level=all&state=all&sort=newest", 10);
  if (!data || !every.data) return <><Heading title="Overview" /><Status error={error || every.error} loading /></>;
  const { reporting, silent, unused } = data.computers;
  const important = every.data.filter((a) => a.level !== "Low");
  const waiting = important.filter((a) => a.open).sort((a, b) => b.score - a.score);   // Equal points: newest first
  const only = (level) => () => setFilters({ ...ALL_WAITING, level });
  return (
    <>
      <Heading title="Security overview"><span className="soft">{weekday(data.today)}, {day(data.today)}</span></Heading>
      <Status error={error || every.error} />
      <div className="card stats">
        <Stat title="High alerts" value={data.open.High} note="need a look" bad={data.open.High > 0} href="#/alerts" onClick={only("High")} />
        <Stat title="Medium alerts" value={data.open.Medium} note="need a look" href="#/alerts" onClick={only("Medium")} />
        <Stat title="Events today" value={data.events_today} note="received" />
        <Stat title="Computers" value={reporting} note="reporting now" href="#/computers" />
        <Stat title="Gone silent" value={silent} note="while logged in" bad={silent > 0} href="#/computers" />
      </div>
      {reporting === 0 && unused > 0 && <p className="soft">No computer is reporting right now. That's normal when nobody is at work or the simulator is stopped.</p>}
      <div className="home">
        <Box title="Check these first" extra={<a href="#/alerts" onClick={() => setFilters(ALL_WAITING)}>All {number(waiting.length)} in the queue</a>}>
          {waiting.length ? <AlertTable brief alerts={waiting.slice(0, QUEUE)} onOpen={() => setFilters(ALL_WAITING)} /> : <p className="soft">Nothing is waiting for you.</p>}
        </Box>
        <Severity open={data.open} answered={important.length - waiting.length} total={important.length} onChoose={(l) => only(l)()} />
        <DayChart title={`Alerts started, last ${DAYS} days`} days={perDay(every.data, data.today)} series={LEVEL_SERIES} format={number} />
        {data.people.length > 0 && <RiskiestPeople people={data.people} />}
        <Hours alerts={every.data} />
        {data.newest.length > 0 && <Log alerts={data.newest.slice(0, 5)} onOpen={() => setFilters({ ...ALL_WAITING, sort: "newest" })} />}
      </div>
    </>
  );
}

const Choice = ({ icon, label, value, options, onChange }) => (
  <label className={icon && "with-icon"}>{icon && <Icon name={icon} />}
    <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>{Object.entries(options).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
  </label>
);

const listPath = ({ level, state, sort }) => `/alerts?level=${level}&state=${state}&sort=${sort}`;

export function Alerts({ filters, setFilters }) {
  const { level, state, sort, text } = filters;
  const choose = (key) => (value) => setFilters((old) => ({ ...old, [key]: value }));
  const { data, error } = useData(listPath(filters));
  const shown = data?.filter((a) => matches(a, text));
  const every = useData(listPath({ level: "all", state, sort: "newest" }), 10).data;
  return (
    <>
      <Heading title="Alerts" />
      <div className="tiles" role="group" aria-label="Level">
        {["all", ...LEVELS].map((l) => (
          <button key={l} className={l} aria-pressed={level === l} onClick={() => choose("level")(l)}>
            {l === "all" ? "All levels" : l}<strong>{every ? number(l === "all" ? every.length : every.filter((a) => a.level === l).length) : "–"}</strong>
          </button>
        ))}
      </div>
      <div className="card list">
      <div className="filters">
        <label className="search"><Icon name="search" />
          <input type="search" aria-label="Search" autoComplete="off" maxLength={100} placeholder="EMP005, Finance, USB or #42" value={text} onChange={(e) => choose("text")(e.target.value)} />
        </label>
        <Choice icon="filter" label="Level" value={level} onChange={choose("level")} options={{ important: "High and Medium", High: "High", Medium: "Medium", Low: "Low", all: "All levels" }} />
        <Choice label="Show" value={state} onChange={choose("state")} options={{ open: "Needs a look", reviewed: "Already answered", all: "Everything" }} />
        <Choice label="Order" value={sort} onChange={choose("sort")} options={{ serious: "Most serious first", newest: "Newest first", oldest: "Oldest first" }} />
        {shown && <span role="status">{shown.length < data.length ? `${number(shown.length)} of ${count(data.length, "alert")}` : count(data.length, "alert")}</span>}
        {JSON.stringify(filters) !== JSON.stringify(ALL_WAITING) && <button className="plain" onClick={() => setFilters(ALL_WAITING)}>Reset</button>}
      </div>
      <Status error={error} loading={!data} />
      {shown && (shown.length ? <AlertTable alerts={shown} /> : <p className="soft">No alerts match these choices.</p>)}
      </div>
    </>
  );
}

const WRITTEN_BY = {
  model: "Written by the AI on this PC from the reasons below. Its numbers were checked, but the reasons are what counts.",
  writing: "Made from the reasons below. The AI on this PC is writing a smoother version.",
  refused: "Made from the reasons below. The AI's version didn't pass the checks, so it isn't shown.",
  unavailable: "Made from the reasons below. The AI on this PC isn't available right now.",
  template: "Made from the reasons below.",
};

const Back = ({ to, children }) => <a className="button plain" href={`#/${to}`}><Icon name="left" small />{children}</a>;

/** Leads through the list chosen on the Alerts page, in the same order. */
function NextAlert({ id, filters }) {
  const { data } = useData(listPath(filters));
  const order = useRef(null);
  if (!data) return null;
  const now = data.filter((a) => matches(a, filters.text)).map((a) => a.id);
  if (!order.current || now.includes(id)) order.current = now;
  const next = nextAlert(id, order.current, now);
  const others = now.filter((other) => other !== id).length;
  return next === null ? <span className="soft">No other alerts in your list</span>
    : <><span className="soft">{number(others)} more in your list</span><a className="button" href={`#/alerts/${next}`}>Next alert</a></>;
}

export function AlertDetail({ id, filters }) {
  const { data, error, reload } = useData(`/alerts/${id}`);
  const [problem, setProblem] = useState(null);
  const [saving, setSaving] = useState(false);
  if (!data) return <><Heading title="Alert"><Back to="alerts">All alerts</Back></Heading><Status error={error} loading /></>;
  const review = async (verdict) => {
    setSaving(true);
    try {
      await call(`/alerts/${id}/review`, { verdict });
      setProblem(null);
      await reload();
    } catch (e) {
      setProblem(e.message);
    }
    setSaving(false);
  };
  return (
    <>
      <Heading title={`Alert #${data.id}`}><NextAlert id={data.id} filters={filters} /><Back to="alerts">All alerts</Back></Heading>
      <Status error={error || problem} />
      <div className="case">
        <div>
          <section className={`card banner ${data.level}`} aria-label="Explanation">
            <span className="stamp"><Icon name="alerts" /></span>
            <div>
              <h2>What happened</h2>
              <p>{data.explanation.text}</p>
              <small>{WRITTEN_BY[data.explanation.state]}</small>
            </div>
          </section>
          <Box title="Why this alert was raised" extra={<span className="soft">{count(data.findings.length, "sign")}</span>}>
            <ul className="reasons">
              {data.findings.map((f) => (
                <li key={f.title + f.time}><b>+{f.points}</b><div><strong>{f.title}</strong><p>{f.reason}</p></div><time>{moment(f.time)}</time></li>
              ))}
            </ul>
            <p className="soft">Points within 24 hours are added up, and each sign counts once. 30 is Medium and 60 is High.</p>
          </Box>
          {data.chain && <Chain chain={data.chain} />}
          {data.user !== EVERYONE && <Box title="Activity behind it" extra={<a href={`${personLink(data.user, data.start.slice(0, 10))}/activity`}>See everything {data.user} did that day</a>}>
            <Timeline activity={data.activity} />
          </Box>}
        </div>
        <aside>
          <Box title="Case" extra={<Level level={data.level} />}>
            <p className="score"><Points score={data.score} level={data.level} /><span className="soft">points</span></p>
            <dl className="facts">
              <div><dt>User</dt><dd><Person user={data.user} date={data.start.slice(0, 10)} /></dd></div>
              <div><dt>Department</dt><dd>{data.department || "Unknown"}</dd></div>
              <div><dt>Started</dt><dd>{moment(data.start)}</dd></div>
              <div><dt>Ended</dt><dd>{moment(data.end)}</dd></div>
            </dl>
          </Box>
          <Box title="Your answer" className="review">
            <p><b>{answer(data)}</b>{data.verdict && <span className="soft"> (answered {moment(data.reviewed_at)})</span>}</p>
            <div>
              <button className="plain real" disabled={saving} aria-pressed={data.verdict === "real"} onClick={() => review("real")}>It's real</button>
              <button className="plain" disabled={saving} aria-pressed={data.verdict === "false"} onClick={() => review("false")}>False alarm</button>
              {data.verdict && <button className="plain" disabled={saving} onClick={() => review(null)}>Clear answer</button>}
            </div>
          </Box>
        </aside>
      </div>
    </>
  );
}

/** The whole card is one link to the user's page. */
const UserCard = ({ user: u }) => (
  <li><a className="card user" href={personLink(u.user)}>
    <span className="who-line"><Avatar /><span><strong>{u.user}</strong>{u.department || "Unknown department"}</span>{u.highest && <Level level={u.highest} />}</span>
    <dl>
      <div><dt>Risk now</dt><dd>{u.risk.now} {u.risk.trend !== "none" && <Risk risk={u.risk} word />}</dd></div>
      <div><dt>Alerts that need a look</dt><dd>{number(u.open_alerts)}</dd></div>
    </dl>
    <small>Last active {moment(u.last_active)}</small>
  </a></li>
);

/** The same facts as the cards. A click anywhere in a row opens the user's page, except while selecting text. */
const UserList = ({ users }) => (
  <div className="table"><div><table>
    <thead><tr><th>User</th><th>Department</th><th>Risk now</th><th>Alerts that need a look</th><th>Last active</th></tr></thead>
    <tbody>{users.map((u) => (
      <tr key={u.user} className="open" onClick={(e) => { if (!e.target.closest("a") && !String(getSelection())) location.hash = personLink(u.user); }}>
        <td><Person user={u.user} /></td><td>{u.department || "Unknown"}</td><td className="fixed"><Risk risk={u.risk} /></td>
        <td className="fixed"><Waiting person={u} /></td><td className="fixed">{moment(u.last_active)}</td></tr>
    ))}</tbody>
  </table></div></div>
);

// Kept in this browser
const savedView = () => { try { return localStorage.getItem("users") === "list" ? "list" : "cards"; } catch { return "cards"; } };

/** The app keeps the filters, so they're still there after looking at a user. */
export function People({ filters, setFilters }) {
  const { data, error } = useData("/users", 10);
  const change = (key) => (value) => setFilters((old) => ({ ...old, [key]: value }));
  const shown = data && chooseUsers(data, filters);
  const departments = [...new Set([...(data || []).map(departmentOf), ...(filters.department === "all" ? [] : [filters.department])])].sort();
  const [view, setView] = useState(savedView);
  const choose = (name) => {
    try { localStorage.setItem("users", name); } catch { /* Then it's only for now */ }
    setView(name);
  };
  return (
    <>
      <Heading title="Users">
        <div className="segmented" role="group" aria-label="View">
          <button aria-pressed={view === "cards"} onClick={() => choose("cards")}>Cards</button>
          <button aria-pressed={view === "list"} onClick={() => choose("list")}>List</button>
        </div>
      </Heading>
      <div className={view === "list" ? "card list" : "list"}>
      <div className={view === "list" ? "filters" : "card filters"}>
        <label className="search"><Icon name="search" />
          <input type="search" aria-label="Search" autoComplete="off" maxLength={100} placeholder="EMP005 or Finance" value={filters.text} onChange={(e) => change("text")(e.target.value)} />
        </label>
        <Choice label="Department" value={filters.department} onChange={change("department")} options={{ all: "All departments", ...Object.fromEntries(departments.map((d) => [d, d])) }} />
        <Choice label="Highest alert" value={filters.level} onChange={change("level")} options={{ all: "Any alert level", High: "High alert", Medium: "Medium alert", Low: "Low alert", none: "No alerts waiting" }} />
        <Choice label="Risk" value={filters.trend} onChange={change("trend")} options={{ all: "Any risk trend", rising: "Rising risk", steady: "Steady risk", falling: "Falling risk", none: "No risk" }} />
        <Choice label="Order" value={filters.sort} onChange={change("sort")} options={{ risk: "Highest risk first", alerts: "Most alerts first", active: "Last active first", name: "By user ID" }} />
        {shown && <span role="status">{shown.length < data.length ? `${number(shown.length)} of ${count(data.length, "user")}` : count(data.length, "user")}</span>}
        {JSON.stringify(filters) !== JSON.stringify(ALL_USERS) && <button className="plain" onClick={() => setFilters(ALL_USERS)}>Reset</button>}
      </div>
      <Status error={error} loading={!data} />
      {data && (data.length === 0 ? <p className="soft">No activity has arrived yet.</p>
        : shown.length === 0 ? <p className="soft">No users match these choices.</p>
        : view === "list" ? <UserList users={shown} />
        : <ul className="users">{shown.map((u) => <UserCard key={u.user} user={u} />)}</ul>)}
      </div>
    </>
  );
}

const FEW = 5;

/** The alerts that need a look come first, then the most serious. Only a few are shown, so the charts below stay in reach. */
function OwnAlerts({ alerts, user }) {
  const [all, setAll] = useState(false);
  const waiting = alerts.filter((a) => a.open);
  const sorted = [...alerts].sort((a, b) => b.open - a.open || b.score - a.score);
  return (
    <Box title={`Alerts for ${user}`} extra={alerts.length > 0 && <span className="soft">{waiting.length ? `${number(waiting.length)} of ${count(alerts.length, "alert")} ${waiting.length === 1 ? "needs" : "need"} a look` : "All of them are answered"}</span>}>
      {alerts.length === 0 ? <p className="soft">None.</p> : <>
        <AlertTable alerts={all ? sorted : sorted.slice(0, FEW)} showPerson={false} />
        {alerts.length > FEW && <p><button className="plain" aria-expanded={all} onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${number(alerts.length)}`}</button></p>}
      </>}
    </Box>
  );
}

/** `jump` goes straight to the day's activity, for links that promise it. */
export function PersonDetail({ user, date, jump }) {
  const activity = useRef(null);
  const goToActivity = useCallback(() => activity.current?.scrollIntoView(), []);
  const { data, error } = useData(`/user?name=${encodeURIComponent(user)}`, 10);
  const chosen = date || data?.days.at(-1)?.day;
  if (!data) return <><Heading title="User profile"><Back to="people">All users</Back></Heading><Status error={error} loading /></>;
  const { usual } = data;
  const top = data.alerts.filter((a) => a.open && a.level !== "Low").sort((a, b) => b.score - a.score)[0];
  const waiting = data.alerts.filter((a) => a.open).length;
  return (
    <>
      <Heading title={data.user}><Back to="people">All users</Back></Heading>
      <Status error={error} />
      {top && <section className={`card banner ${top.level}`} aria-label="Most serious alert">
        <span className="stamp"><Icon name="alerts" /></span>
        <div><h2>{top.level} alert needs a look</h2><p className="soft">{top.rules.join(", ")}. {moment(top.start)}, {top.score} points.</p></div>
        <a className="button" href={`#/alerts/${top.id}`}>Open alert</a>
      </section>}
      <section className="card profile" aria-label="Profile">
        <div className="metric">
          <span className="who-line"><Avatar /><span><strong>{data.user}</strong>{data.department || "Unknown department"}</span></span>
          <p className="end">Activity on {chosen ? day(chosen) : "no day yet"}{chosen && <button className="plain" onClick={goToActivity}>Go to it</button>}</p>
        </div>
        <div className="metric"><h2><Icon name="bars" small />Risk now</h2>
          <strong className={data.risk.trend === "rising" ? "big bad" : "big"}>{data.risk.now}</strong>
          <Risk risk={data.risk} word />
          <p className="end"><span className="label">A week ago</span>{data.risk.before}</p></div>
        <div className="metric"><h2><Icon name="clock" small />Usual hours</h2>
          {usual ? <><strong className="big hours">{usual.hours}</strong><span className="soft">usually active</span></> : <p className="soft">Still learning what's usual</p>}
          <p className="end"><span className="label">Alerts waiting</span>{number(waiting)}</p></div>
        <div className="metric"><h2><Icon name="overview" small />Usual day</h2>
          {usual ? <><strong className="big">{number(usual.files)}</strong><span className="soft">files opened</span><p className="end"><span className="label">Data sent</span>{size(usual.sent)}</p></> : <p className="soft">Still learning what's usual</p>}</div>
      </section>
      <DayChart title="Risk on each of the last 30 days, in points" days={data.risk.days} series={[{ key: "risk", name: "Risk", className: "one" }]} format={number} minTop={50}
        note="Each sign adds its points, which then halve every 7 days. Alerts you marked as a false alarm don't count. This only shows the trend; it doesn't create alerts." />
      <OwnAlerts alerts={data.alerts} user={data.user} />
      <div className="charts">
        <DayChart title={`Files opened, last ${data.days.length} active days`} days={data.days} series={[{ key: "files", name: "Files", className: "one" }]} format={number} usual={usual?.files} />
        <DayChart title={`Data sent, last ${data.days.length} active days`} days={data.days} series={[{ key: "sent", name: "Sent", className: "one" }]} format={size} unit={1e6} usual={usual?.sent} />
      </div>
      <div ref={activity}><Box title={`What ${data.user} did${chosen ? ` on ${day(chosen)}` : ""}`}
        extra={<label className="day-choice">Day<input type="date" value={chosen || ""} max={data.days.at(-1)?.day} onChange={(e) => e.target.value && (location.hash = personLink(user, e.target.value))} /></label>}>
        {chosen && <DayActivity user={user} date={chosen} onReady={jump ? goToActivity : null} />}
      </Box></div>
    </>
  );
}

function DayActivity({ user, date, onReady }) {
  const { data, error } = useData(`/user/day?name=${encodeURIComponent(user)}&day=${date}`);
  const ready = !!data;
  useEffect(() => { if (ready) onReady?.(); }, [ready, onReady]);   // Only then is the page long enough to scroll
  return (
    <>
      <Status error={error} loading={!data} />
      {data && <Timeline activity={data} />}
    </>
  );
}

const STATES = { reporting: "Reporting", silent: "Gone silent", unused: "Not in use", cancelled: "Key cancelled" };

export function Computers() {
  const { data, error } = useData("/computers");
  return (
    <>
      <Heading title="Computers" />
      <Status error={error} loading={!data} />
      {data?.length > 0 && <div className="card stats">
        {Object.entries(STATES).map(([state, name]) => {
          const n = data.filter((c) => c.state === state).length;
          return <Stat key={state} title={name} value={n} note={`of ${data.length}`} bad={state === "silent" && n > 0} />;
        })}
      </div>}
      {data && (data.length === 0 ? <p className="soft">No computers are registered yet.</p> : (
        <Box title="All computers" extra={<span className="soft">"Gone silent": someone is logged in, but nothing has arrived for 5 minutes</span>}><div className="table"><div><table>
          <thead><tr><th>Computer</th><th>State</th><th>Logged in</th><th>Last heard from (real time)</th><th className="right">Events</th></tr></thead>
          <tbody>{data.map((c) => (
            <tr key={c.name}><td className="id">{c.name}</td><td><span className={`pill ${c.state}`}>{STATES[c.state]}</span></td>
              <td>{c.people.length ? c.people.map((p, i) => <span key={p}>{i > 0 && ", "}<Person user={p} /></span>) : "Nobody"}</td>
              <td>{moment(c.last_seen)}</td><td className="right">{number(c.events)}</td></tr>
          ))}</tbody>
        </table></div></div></Box>
      ))}
    </>
  );
}

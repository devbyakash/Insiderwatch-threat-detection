import { useEffect, useState } from "react";
import { Icon } from "./icons.jsx";
import { clock, count, day, EVERYONE, moment, personLink, size } from "./format.js";

export const LEVELS = ["High", "Medium", "Low"];

/** The page's name with its buttons on the right. */
export function Heading({ title, children }) {
  useEffect(() => { document.title = `${title} · InsiderWatch`; }, [title]);
  return <div className="heading"><h1>{title}</h1>{children && <div>{children}</div>}</div>;
}

/** A panel with its title in a bar on top. */
export const Box = ({ title, extra, className = "", children, ...rest }) => (
  <section className={`card box ${className}`} {...rest}><header><h2>{title}</h2>{extra}</header>{children}</section>
);

/** Points with a small bar. The bar is full at 120 points, twice what High needs. */
export const Points = ({ score, level }) => (
  <span className="points"><b>{score}</b><i aria-hidden="true"><i className={level} style={{ width: `${Math.min(score / 120, 1) * 100}%` }} /></i></span>
);

export const Level = ({ level }) => <span className={`pill ${level}`}>{level}</span>;

const TRENDS = { rising: ["↑", "Rising"], falling: ["↓", "Falling"], steady: ["→", "Steady"], none: ["", "None"] };
/** Risk in points and its direction. The word is always there, so color and arrow aren't needed to read it. */
export const Risk = ({ risk, word: onlyWord }) => {
  const [arrow, word] = TRENDS[risk.trend];
  return risk.trend === "none" ? <span className="soft">{word}</span>
    : <span className={`trend ${risk.trend}`}>{!onlyWord && <b>{risk.now} </b>}<span aria-hidden="true">{arrow}</span> {word}</span>;
};

export const Status = ({ error, loading }) =>
  error ? <p className="problem" role="alert">{error}</p> : loading ? <p className="soft">Loading…</p> : null;

export const Person = ({ user, date }) =>
  user === EVERYONE ? user : <a href={personLink(user, date)}>{user}</a>;

export const answer = (alert) =>
  alert.open ? (alert.verdict ? "Look again: more points" : "Needs a look") : alert.verdict === "real" ? "Real" : "False alarm";

/** A click anywhere in the row opens the alert, except on a link or while selecting text. */
export const openAlert = (event, id) => {
  if (!event.target.closest("a") && !String(getSelection())) location.hash = `#/alerts/${id}`;
};

/** `brief` leaves out the time and your answer, for a list beside something else. */
export function AlertTable({ alerts, showPerson = true, brief, onOpen }) {
  return (
    <div className="table alerts"><div>
      <table>
        <thead><tr><th>Alert</th><th>Level</th><th>Points</th>{showPerson && <th>Employee</th>}<th>What was unusual</th>{!brief && <><th>When</th><th>Your answer</th></>}<th aria-hidden="true" /></tr></thead>
        <tbody>
          {alerts.map((a) => (
            <tr key={a.id} className="open" onClick={(e) => openAlert(e, a.id)} onClickCapture={onOpen}>
              <td className="id"><a href={`#/alerts/${a.id}`}>#{a.id}</a></td>
              <td className="lvl"><Level level={a.level} /></td>
              <td className="pts"><Points score={a.score} level={a.level} /></td>
              {showPerson && <td className="fixed who"><Person user={a.user} date={a.start.slice(0, 10)} /> {a.department && <span className="soft">{a.department}</span>}</td>}
              <td className="why">{a.rules.join(", ")}</td>
              {!brief && <td className="fixed when">{moment(a.start)}</td>}
              {!brief && <td className="fixed ans">{answer(a)}</td>}
              <td className="go" aria-hidden="true"><Icon name="right" /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div></div>
  );
}

const niceTop = (value) => {
  const step = 10 ** Math.floor(Math.log10(Math.max(value, 1)));
  return [1, 2, 4, 6, 8, 10].map((n) => n * step).find((n) => n >= value);
};

/** Columns per day. series: [{ key, name, className }], drawn from the bottom up. */
export function DayChart({ title, days, series, format, unit = 1, usual, minTop = 4, note }) {
  const [active, setActive] = useState(null);
  const total = (d) => series.reduce((sum, s) => sum + d[s.key], 0);
  const top = niceTop(Math.max(minTop, usual ? usual / unit : 0, ...days.map((d) => total(d) / unit))) * unit;
  const every = Math.ceil(days.length / 7);
  const most = series.length === 1 ? Math.max(...days.map(total)) : 0;       // One full red bar: the highest day
  const highest = most > 0 ? days.findLastIndex((d) => total(d) === most) : -1;
  const shown = active === null ? null : days[active];
  return (
    <figure className="chart">
      <figcaption>{title}</figcaption>
      {series.length > 1 && <div className="legend">{[...series].reverse().map((s) => <span key={s.key}><i className={s.className} />{s.name}</span>)}</div>}
      {usual > 0 && <div className="legend"><span><i className="dash" />Usual day: {format(usual)}</span></div>}
      <div className="plot" onMouseLeave={() => setActive(null)}>
        {[top, top / 2, 0].map((v) => <div className="grid" key={v} style={{ bottom: `${(v / top) * 100}%` }}><span>{format(v)}</span></div>)}
        <div className="columns">
          {days.map((d, i) => (
            <div key={d.day} className={i === highest ? "column most" : "column"} tabIndex={0} role="img" onMouseEnter={() => setActive(i)} onFocus={() => setActive(i)} onBlur={() => setActive(null)}
              aria-label={`${day(d.day)}: ${series.map((s) => (series.length > 1 ? `${s.name} ` : "") + format(d[s.key])).join(", ")}`}>
              {[...series].reverse().filter((s) => d[s.key] > 0).map((s) => <div key={s.key} className={`bar-part ${s.className}`} style={{ height: `${(d[s.key] / top) * 100}%` }} />)}
              {(days.length - 1 - i) % every === 0 && <span className={((days.length - 1 - i) / every) % 2 ? "tick extra" : "tick"}>{day(d.day)}</span>}
            </div>
          ))}
        </div>
        {usual > 0 && <div className="usual" style={{ bottom: `${(usual / top) * 100}%` }} />}
        {shown && (
          <div className="tip" style={active < days.length / 2 ? { left: `${((active + 1) / days.length) * 100}%` } : { right: `${(1 - active / days.length) * 100}%` }}>
            <b>{day(shown.day)}</b>
            {series.map((s) => <div key={s.key}>{series.length > 1 && <><i className={s.className} />{s.name} </>}{format(shown[s.key])}</div>)}
            {usual > 0 && <div>Usual {format(usual)}</div>}
          </div>
        )}
      </div>
      {note && <p className="soft">{note}</p>}
      <details>
        <summary>Show as a table</summary>
        <div className="scroll"><table>
          <thead><tr><th>Day</th>{series.map((s) => <th className="right" key={s.key}>{s.name}</th>)}</tr></thead>
          <tbody>{[...days].reverse().map((d) => <tr key={d.day}><td>{day(d.day)}</td>{series.map((s) => <td className="right" key={s.key}>{format(d[s.key])}</td>)}</tr>)}</tbody>
        </table></div>
      </details>
    </figure>
  );
}

/** The steps of a possible attack, in the order they happened. */
export function Chain({ chain }) {
  const days = new Set(chain.steps.map((s) => s.time.slice(0, 10))).size;
  return (
    <Box title={`Attack chain: ${chain.title.toLowerCase()}`}>
      <ol className="chain">
        {chain.steps.map((s) => (
          <li key={s.kind} className={s.unusual ? "odd" : ""}>
            <time>{days > 1 ? moment(s.time) : clock(s.time)}</time>
            <div>{s.text}{!s.unusual && <span className="soft"> (not unusual by itself)</span>}</div>
          </li>
        ))}
      </ol>
      <p className="soft">These steps happened in the order of a known kind of attack. That isn't proof: check the activity below. The chain adds no points.</p>
    </Box>
  );
}

const fileName = (path) => path.split(/[\\/]/).slice(1).join(" / ");
const LABELS = {
  login: () => "Logged in", login_failed: () => "Wrong password", logout: () => "Logged out",
  file_opened: (d) => `Opened ${fileName(d.path)}${d.sensitive ? " (sensitive)" : ""}`,
  usb_connected: (d) => `Connected USB device ${d.device_name}`,
  usb_copy: (d) => `Copied ${d.sensitive ? 'sensitive file ' : ''}${fileName(d.path)} to USB (${size(d.size_bytes)})`,
  program_started: (d) => `Started ${d.program}`,
  network_usage: (d) => `Sent ${size(d.bytes_sent)} of data${d.outside_bytes ? `, ${size(d.outside_bytes)} of it outside the company` : ''}`,
};
const GROUPS = {
  login_failed: (all) => `${all.length} wrong passwords`,
  file_opened: (all) => {
    const secret = all.filter((e) => e.details.sensitive).length;
    return `Opened ${all.length} files${secret ? `, ${secret} of them sensitive` : ""}`;
  },
  usb_copy: (all) => `Copied ${all.length} files to USB (${size(all.reduce((sum, e) => sum + e.details.size_bytes, 0))})`,
  program_started: (all) => `Started ${all.length} programs`,
};

/** A list of what happened. Repeated actions become one line that can be opened. */
export function Timeline({ activity }) {
  const groups = [];
  for (const e of activity.events) {
    const last = groups.at(-1);
    const same = last && GROUPS[e.type] && last[0].type === e.type && last[0].time.slice(0, 10) === e.time.slice(0, 10) && last[0].computer === e.computer && last[0].signs.join() === e.signs.join();
    if (same) last.push(e);
    else groups.push([e]);
  }
  const severalDays = new Set(activity.events.map((e) => e.time.slice(0, 10))).size > 1;
  if (!groups.length) return <p className="soft">No activity on this day.</p>;
  return (
    <>
      <ol className="timeline">
        {groups.map((g) => {
          const [first] = g, last = g.at(-1);
          return (
            <li key={first.event_id} className={first.signs.length ? "odd" : ""}>
              <time>{severalDays && `${day(first.time)}, `}{clock(first.time)}{clock(last.time) !== clock(first.time) && ` to ${clock(last.time)}`}</time>
              <div>
                {g.length === 1 ? LABELS[first.type](first.details) : (
                  <details><summary>{GROUPS[first.type](g)}</summary>
                    <ul>{g.map((e) => <li key={e.event_id}>{clock(e.time)} {LABELS[e.type](e.details)}</li>)}</ul>
                  </details>
                )}
                {first.signs.length > 0 && <div className="sign">Unusual: {first.signs.join(", ").toLowerCase().replaceAll("usb", "USB")}</div>}
              </div>
              <span className="soft">{first.computer}</span>
            </li>
          );
        })}
      </ol>
      {activity.total > activity.events.length && <p className="soft">Showing the first {activity.events.length} of {count(activity.total, "event")}.</p>}
    </>
  );
}

import { StrictMode, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { call, useData } from "./api.js";
import { Ask } from "./ask.jsx";
import { moment, personLink } from "./format.js";
import { Icon, Logo } from "./icons.jsx";
import { ALL_USERS } from "./order.js";
import { ALL_WAITING, AlertDetail, Alerts, Computers, Overview, People, PersonDetail } from "./pages.jsx";
import { Level } from "./parts.jsx";
import "./style.css";

const GROUPS = [
  ["Monitor", [["overview", "Overview"], ["alerts", "Alerts"], ["computers", "Computers"]]],
  ["Investigate", [["people", "Users"], ["ask", "Ask"]]],
];
const LINKS = GROUPS.flatMap(([, links]) => links);

// Kept in this browser. The design is dark, so that's what a new browser starts with
const savedTheme = () => { try { return localStorage.getItem("console-theme") === "light" ? "light" : "dark"; } catch { return "dark"; } };
document.documentElement.dataset.theme = savedTheme();

function Theme() {
  const [theme, setTheme] = useState(savedTheme);
  const dark = theme === "dark";
  const change = () => {
    const name = dark ? "light" : "dark";
    document.documentElement.dataset.theme = name;
    try { localStorage.setItem("console-theme", name); } catch { /* Then it's only for now */ }
    setTheme(name);
  };
  return (
    <button className="switch" role="switch" aria-checked={dark} aria-label="Dark mode" onClick={change}>
      <span><Icon name="sun" small /></span><span><Icon name="moon" small /></span>
    </button>
  );
}

/** The newest High alerts that need a look. Loaded only while it's open. */
function Latest({ onClose }) {
  const { data, error } = useData("/alerts?level=High&sort=newest", 10);
  return (
    <div className="latest">
      <h2>Newest High alerts</h2>
      {!data ? <p className="soft">{error || "Loading…"}</p> : !data.length && <p className="soft">None need a look.</p>}
      {data?.slice(0, 5).map((a) => (
        <a key={a.id} href={`#/alerts/${a.id}`} onClick={onClose}><span>{a.user}<small>{moment(a.start)}</small></span><Level level={a.level} /></a>
      ))}
      <a className="all" href="#/alerts" onClick={onClose}>View all alerts</a>
    </div>
  );
}

/** Whether the computers are reporting, on every page. */
function Live() {
  const { data, error } = useData("/computers", 10);
  if (error) return <a className="live bad" href="#/computers"><i />No connection to the server</a>;
  if (!data) return <span className="live" />;
  const how = (state) => data.filter((c) => c.state === state).length;
  const silent = how("silent"), reporting = how("reporting");
  return (
    <a className={silent ? "live bad" : reporting ? "live on" : "live"} href="#/computers">
      <i /><span><b>{reporting}</b> reporting</span><span><b>{silent}</b> silent</span>
    </a>
  );
}

function TopBar({ onMenu, setFilters }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => { if (e.key === "Escape" || (e.type === "mousedown" && !box.current?.contains(e.target))) setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", close); };
  }, [open]);
  return (
    <header className="topbar">
      <button className="open-menu" aria-label="Open menu" onClick={onMenu}><Icon name="menu" /></button>
      <Find setFilters={setFilters} />
      <Live />
      <div className="bell" ref={box}>
        <button aria-expanded={open} aria-label="Notifications" onClick={() => setOpen(!open)}><Icon name="bell" /></button>
        {open && <Latest onClose={() => setOpen(false)} />}
      </div>
      <Theme />
    </header>
  );
}

const readRoute = () => {
  try {
    return location.hash.replace(/^#\/?/, "").split("/").map(decodeURIComponent);
  } catch {
    return [""];
  }
};

function Login({ onDone }) {
  const [password, setPassword] = useState("");
  const [problem, setProblem] = useState(null);
  const [busy, setBusy] = useState(false);
  const submit = async (event) => {
    event.preventDefault();
    setBusy(true);
    try {
      await call("/login", { password });
      onDone();
    } catch (e) {
      setProblem(e.status === 409 ? "No password has been set. In the project folder, run: venv\\Scripts\\python -m server.manage password" : e.message);
      setPassword("");
      setBusy(false);
    }
  };
  return (
    <main className="login"><div className="card">
      <p className="brand"><Logo />InsiderWatch</p>
      <h1>Admin login</h1>
      <p className="soft">Log in to see alerts and activity.</p>
      <form onSubmit={submit}>
        <label htmlFor="password">Admin password</label>
        <input id="password" type="password" autoComplete="current-password" autoFocus required maxLength={200} value={password} onChange={(e) => setPassword(e.target.value)} />
        {problem && <p className="problem" role="alert">{problem}</p>}
        <button disabled={busy}>Log in</button>
      </form>
    </div></main>
  );
}

/** An employee's ID opens that person. Anything else is looked for in all alerts. */
function Find({ setFilters }) {
  const [text, setText] = useState("");
  const find = (event) => {
    event.preventDefault();
    const wanted = text.trim();
    if (!wanted) return;
    if (/^emp\d+$/i.test(wanted)) location.hash = personLink(wanted.toUpperCase());
    else {
      setFilters({ ...ALL_WAITING, level: "all", state: "all", text: wanted });
      location.hash = "#/alerts";
    }
    setText("");
    event.currentTarget.querySelector("input").blur();
  };
  return (
    <form className="find" role="search" onSubmit={find}>
      <Icon name="search" small />
      <input type="search" autoComplete="off" maxLength={100} placeholder="Search a user, rule or #alert" aria-label="Search for an employee or alert" value={text} onChange={(e) => setText(e.target.value)} />
    </form>
  );
}

function Menu({ current, open, onClose }) {
  const waiting = useData("/alerts", 10).data?.length;       // High and Medium that need a look
  const logOut = () => call("/logout", {}).catch(() => {}).then(() => window.dispatchEvent(new Event("logged-out")));
  return (
    <>
      {open && <div className="shade" onClick={onClose} />}
      <aside className={open ? "side shown" : "side"}>
        <a className="brand" href="#/overview" onClick={onClose}><Logo />InsiderWatch</a>
        <nav aria-label="Pages">
          {GROUPS.map(([group, links]) => (
            <div key={group}>
              <p aria-hidden="true">{group}</p>
              {links.map(([key, name]) => (
                <a key={key} className="item" href={`#/${key}`} onClick={onClose} aria-current={key === current ? "page" : undefined}>
                  <Icon name={key} />{name}
                  {key === "alerts" && waiting > 0 && <span className="badge"><span className="hidden">, </span>{waiting}<span className="hidden"> need a look</span></span>}
                </a>
              ))}
            </div>
          ))}
        </nav>
        <div className="side-end"><button className="item" onClick={logOut}><Icon name="logout" />Log out</button></div>
      </aside>
    </>
  );
}

function App() {
  const [loggedIn, setLoggedIn] = useState(null);
  const [asked, setAsked] = useState([]);
  const [filters, setFilters] = useState(ALL_WAITING);
  const [userFilters, setUserFilters] = useState(ALL_USERS);
  const [route, setRoute] = useState(readRoute);
  const [menu, setMenu] = useState(false);
  useEffect(() => {
    const move = () => {
      setRoute((old) => {
        const next = readRoute();
        if (next[0] !== old[0] || next[1] !== old[1]) document.querySelector(".panel")?.scrollTo(0, 0);   // Another day of the same person stays in place
        return next;
      });
    };
    const out = () => { setLoggedIn(false); setAsked([]); setFilters(ALL_WAITING); setUserFilters(ALL_USERS); };
    window.addEventListener("hashchange", move);
    window.addEventListener("logged-out", out);
    call("/session").then(() => setLoggedIn(true), () => setLoggedIn(false));
    return () => { window.removeEventListener("hashchange", move); window.removeEventListener("logged-out", out); };
  }, []);
  if (loggedIn === null) return null;
  if (!loggedIn) return <Login onDone={() => setLoggedIn(true)} />;
  const [page, item, extra, part] = route;
  const view = page === "alerts" ? (item ? <AlertDetail key={item} id={encodeURIComponent(item)} filters={filters} /> : <Alerts filters={filters} setFilters={setFilters} />)
    : page === "people" ? (item ? <PersonDetail key={item} user={item} date={/^\d{4}-\d\d-\d\d$/.test(extra) ? extra : null} jump={part === "activity"} /> : <People filters={userFilters} setFilters={setUserFilters} />)
    : page === "computers" ? <Computers />
    : page === "ask" ? <Ask asked={asked} setAsked={setAsked} /> : <Overview setFilters={setFilters} />;
  const current = LINKS.some(([key]) => key === page) ? page : "overview";
  return (
    <div className="app">
      <Menu current={current} open={menu} onClose={() => setMenu(false)} />
      <div className="body">
        <TopBar onMenu={() => setMenu(true)} setFilters={setFilters} />
        <main className="panel"><div className="view">{view}</div></main>
      </div>
    </div>
  );
}

createRoot(document.getElementById("root")).render(<StrictMode><App /></StrictMode>);

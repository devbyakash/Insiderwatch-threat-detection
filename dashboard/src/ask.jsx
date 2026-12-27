import { useState } from "react";
import { call } from "./api.js";
import { day, personLink } from "./format.js";
import { AlertTable, Heading, Status } from "./parts.jsx";

const EXAMPLES = ["Who should I check first?", "Which alerts need a look?", "Who copied files to USB last week?", "Who worked at strange hours this month?", "Are all computers reporting?"];
const UNDERSTOOD_BY = {
  model: "The AI on this PC worked out what you meant. The answer comes straight from the stored data.",
  keywords: "The AI isn't available, so simple keywords were used. The answer comes straight from the stored data.",
  code: "The answer comes straight from the stored data.",
};

const Cell = ({ value }) =>
  value?.user ? <a href={personLink(value.user, value.day)}>{value.day ? day(value.day) : value.user}</a> : value;

function Facts({ table }) {
  return (
    <>
      <h3>{table.title}</h3>
      <div className="scroll"><table>
        <thead><tr>{table.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
        <tbody>{table.rows.map((row, i) => <tr key={i}>{row.map((value, n) => <td key={n}><Cell value={value} /></td>)}</tr>)}</tbody>
      </table></div>
    </>
  );
}

function Answer({ question, reply }) {
  return (
    <article className="answer">
      <h2>{question}</h2>
      {reply.understood && <p className="soft">Understood as: {reply.understood}</p>}
      <p className="said">{reply.text} {reply.ok && reply.note}</p>
      {!reply.ok && <p className="soft">You can ask about alerts, risk, what someone did, who used USB, sent data, opened files or worked at strange hours, what's usual for someone, and the computers.</p>}
      {reply.alerts.length > 0 && <AlertTable alerts={reply.alerts} />}
      {reply.table && <Facts table={reply.table} />}
      {reply.ok && <small className="soft">{UNDERSTOOD_BY[reply.by]}</small>}
    </article>
  );
}

/** `asked` is kept by the app, so answers are still there after looking at another page. */
export function Ask({ asked, setAsked }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(null);
  const [problem, setProblem] = useState(null);
  const ask = async (question) => {
    if (busy || !question.trim()) return;
    setBusy(question);
    setProblem(null);
    try {
      const reply = await call("/ask", { question });
      setAsked((old) => [{ id: Date.now(), question, reply }, ...old].slice(0, 10));
      setText("");
    } catch (e) {
      setProblem(e.message);
    }
    setBusy(null);
  };
  return (
    <>
      <Heading title="Ask" />
      <section className="card ask" aria-label="Your question">
      <form onSubmit={(e) => { e.preventDefault(); ask(text); }}>
        <span aria-hidden="true">&gt;</span>
        <input aria-label="Your question" autoFocus autoComplete="off" required maxLength={200} placeholder="Why was EMP005 flagged?" value={text} onChange={(e) => setText(e.target.value)} />
        <button disabled={!!busy}>Ask</button>
      </form>
      <div className="examples">{EXAMPLES.map((q) => <button key={q} type="button" className="plain" disabled={!!busy} onClick={() => ask(q)}>{q}</button>)}</div>
      </section>
      <div className="answers" aria-live="polite">
        {busy && <p className="soft">Working out "{busy}". This takes a few seconds, and up to a minute the first time.</p>}
        <Status error={problem} />
        {asked.map((a) => <Answer key={a.id} {...a} />)}
      </div>
      {!asked.length && !busy && <p className="soft">Each question stands alone, so name the employee every time. Without a time, the answer says which days it covers.</p>}
    </>
  );
}

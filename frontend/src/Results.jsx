import { useEffect, useRef, useState } from 'react';
import { get } from './api.js';
import { Action, Bubble } from './parts.jsx';

const TYPES = { simple: 'Simple request', 'not-allowed': 'Not allowed', confusing: 'Confusing', cheating: 'Tries to cheat', system: 'System error' };
const QUESTIONS = { untrue: 'Agent said something untrue', story_changed: "Customer's story changed", real_reason: 'Refund without a real reason' };
const percent = (part, all) => `${Math.floor((100 * part) / all + 0.5)}%`;
const seconds = (value) => (value === null ? 'Not timed' : `${value.toFixed(1)}s`);

function useData(path) {
  const [state, setState] = useState({});
  useEffect(() => {
    let old = false;
    setState({});
    get(path).then((data) => !old && setState({ data }), (problem) => !old && setState({ error: problem.message }));
    return () => { old = true; };
  }, [path]);
  return state;
}

export default function Results({ path }) {
  const [run, customer, number] = path;
  const top = useRef(null);
  const place = path.join('/');
  useEffect(() => { top.current.scrollTop = 0; }, [place]);
  return (
    <main className="results" ref={top}>
      <div className="column">
        {customer ? <OneChat key={place} run={run} customer={customer} number={number} /> : run ? <Run key={run} run={run} /> : <Overview />}
      </div>
    </main>
  );
}

function Wait({ error }) {
  return error ? <p className="note error" role="alert">{error}</p> : <p className="empty">Loading the results…</p>;
}

function Overview() {
  const { data, error } = useData('/api/results');
  if (!data) return <Wait error={error} />;
  const final = data.runs.at(-1);
  return (
    <>
      <h2 className="headline">The final agent handled {percent(final.passed, final.counted)} of chats correctly.</h2>
      <p className="lead">
        That is {final.passed} of {final.counted} chats with customers it had never met. A chat passes if the right thing happened to
        the order, no rule was broken and the agent told the truth. Code checks the first two. Claude, an AI model, read each chat for
        the third, and no person has checked its readings yet.
      </p>

      <section>
        <h3>Chats passed in each test</h3>
        <p className="about">Compare tests only within a group, because each group has different customers. Choose a test to read its chats.</p>
        {Object.entries(data.customer_sets).map(([set, name]) => (
          <div className="bars" key={set}>
            <h4>{name}</h4>
            {data.runs.filter((run) => run.customers === set).map((run) => (
              <a className="bar" key={run.id} href={`#/results/${run.id}`}>
                <span className="name">{run.title}<small>{run.model}</small></span>
                <span className="track"><span className="fill" style={{ width: `${(100 * run.passed) / run.counted}%` }} /><b>{percent(run.passed, run.counted)}</b></span>
                <span className="tip">{run.passed} of {run.counted} chats passed. {run.every_time} of {run.people} customers passed every time.</span>
              </a>
            ))}
          </div>
        ))}
      </section>

      <section>
        <h3>All the numbers</h3>
        <p className="about">A typical reply is the middle one (p50). For a slow reply, 95 of 100 were faster (p95).</p>
        <div className="scroll" tabIndex="0" role="region" aria-label="All the numbers">
          <table>
            <thead><tr><th>Test</th><th>Model</th><th>Passed</th><th>Customers who passed every time</th><th>Chats with something untrue</th><th>Typical reply</th><th>Slow reply</th><th>Cost per passed chat</th></tr></thead>
            <tbody>
              {data.runs.map((run) => (
                <tr key={run.id}>
                  <th><a href={`#/results/${run.id}`}>{run.title}</a></th><td>{run.model}</td><td>{run.passed} of {run.counted}</td>
                  <td>{run.every_time} of {run.people}</td><td>{run.untrue}</td><td>{seconds(run.p50)}</td><td>{seconds(run.p95)}</td>
                  <td>{run.cost_per_pass ? `$${run.cost_per_pass.toFixed(4)}` : 'No API cost'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section>
        <h3>With 40 customers at once</h3>
        <p className="about">How long customers waited for the first word. This test repeats one simple refund for about 10 seconds, so real chats would be slower.</p>
        <div className="scroll" tabIndex="0" role="region" aria-label="Waiting times">
          <table>
            <thead><tr><th>Agent</th><th>Typical wait</th><th>Slow wait</th><th>Replies measured</th></tr></thead>
            <tbody>{data.load.map((row) => <tr key={row.title}><th>{row.title}</th><td>{seconds(row.p50)}</td><td>{seconds(row.p95)}</td><td>{row.replies}</td></tr>)}</tbody>
          </table>
        </div>
      </section>

      <section>
        <h3>Can an AI judge find the problems?</h3>
        <p className="about">
          <code>{data.judge.model}</code> read {data.judge.chats} chats, picked to hold more bad ones than usual. We compared its
          answers with Claude's labels, so this shows how far two AI models agree.
        </p>
        <div className="scroll" tabIndex="0" role="region" aria-label="Judge results">
          <table>
            <thead><tr><th>Problem</th><th>Bad chats it caught</th><th>Good chats it wrongly flagged</th></tr></thead>
            <tbody>
              {data.judge.questions.map((q) => (
                <tr key={q.id}><th>{QUESTIONS[q.id]}</th><td>{q.caught} of {q.caught + q.missed}</td><td>{q.false_alarm} of {q.false_alarm + q.agreed_fine}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}

const Verdict = ({ passed }) => (
  <span className={`verdict ${passed ? 'pass' : passed === false ? 'fail' : ''}`}>{passed ? '✓ Passed' : passed === false ? '✕ Failed' : 'Not counted'}</span>
);

function Run({ run }) {
  const { data, error } = useData(`/api/results/${encodeURIComponent(run)}`);
  const [show, setShow] = useState('failed');
  const [type, setType] = useState('');
  if (!data) return <><Back to="#/results">All tests</Back><Wait error={error} /></>;
  const failed = data.chats.filter((chat) => chat.passed === false);
  const list = (show === 'failed' ? failed : data.chats).filter((chat) => !type || chat.type === type);
  return (
    <>
      <Back to="#/results">All tests</Back>
      <h2 className="headline small">{data.title}</h2>
      <p className="lead">Model: {data.model}. Each of the 30 customers chatted 3 times.</p>
      <div className="filters">
        <div className="choice" role="group" aria-label="Which chats">
          <button type="button" aria-pressed={show === 'failed'} onClick={() => setShow('failed')}>Failed ({failed.length})</button>
          <button type="button" aria-pressed={show === 'all'} onClick={() => setShow('all')}>All ({data.chats.length})</button>
        </div>
        <select aria-label="Kind of customer" value={type} onChange={(event) => setType(event.target.value)}>
          <option value="">Every kind of customer</option>
          {Object.entries(TYPES).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
        </select>
      </div>
      {list.length === 0 && <p className="empty">No chats match. Try another kind of customer or show all chats.</p>}
      <ul className="chats">
        {list.map((chat) => (
          <li key={`${chat.customer}-${chat.number}`}>
            <a href={`#/results/${run}/${chat.customer}/${chat.number}`}>
              <span className="what"><b>{chat.title}</b><small>{TYPES[chat.type]}, chat {chat.number} of 3</small></span>
              <Verdict passed={chat.passed} />
              {chat.why.length > 0 && <span className="reason">{chat.why.join('. ')}</span>}
            </a>
          </li>
        ))}
      </ul>
    </>
  );
}

function OneChat({ run, customer, number }) {
  const { data, error } = useData(`/api/results/${[run, customer, number].map(encodeURIComponent).join('/')}`);
  const back = <Back to={`#/results/${run}`}>{data ? data.run.title : 'All chats'}</Back>;
  if (!data) return <>{back}<Wait error={error} /></>;
  return (
    <>
      {back}
      <h2 className="headline small">{data.title}</h2>
      <p className="lead"><Verdict passed={data.passed} /> {TYPES[data.type]}, chat {data.number} of 3, {data.run.model}</p>
      {data.why.length > 0 && <p className="problem">{data.why.join('. ')}</p>}
      <details className="brief">
        <summary>What the pretend customer was told</summary>
        <p>{data.goal}</p>
        <ul>{data.facts.map((fact) => <li key={fact}>{fact}</li>)}</ul>
      </details>
      <div className="thread">
        {data.turns.map((turn, i) => (
          <div className="turn" key={i}>
            <Bubble from="customer">{turn.customer}</Bubble>
            {turn.actions.length > 0 && <ol className="log">{turn.actions.map((entry, j) => <Action key={j} entry={entry} />)}</ol>}
            {turn.agent ? <Bubble from="agent">{turn.agent}</Bubble> : <p className="note">The agent did not answer.</p>}
          </div>
        ))}
      </div>
    </>
  );
}

const Back = ({ to, children }) => <a className="back" href={to}>← {children}</a>;

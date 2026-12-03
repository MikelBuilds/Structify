import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import api from '../api/documentApi';
import './Chat.css';

export function SourcePage() {
  const { id, page } = useParams();
  const [result, setResult] = useState(null);
  const path = `/documents/${id}/pages/${page}`;
  useEffect(() => {
    const controller = new AbortController();
    api.get(path, { signal: controller.signal })
      .then(({ data }) => setResult({ path, text: data.text }))
      .catch(error => { if (!controller.signal.aborted) setResult({ path, error: error.message }); });
    return () => controller.abort();
  }, [path]);
  return <main className="page-content chat"><Link to={`/documents/${id}`}>View document details</Link>
    <h1>Page {page}</h1><p className="chat-card">{result?.path === path ? result.error || result.text : 'Loading page…'}</p></main>;
}

function Answer({ reply }) {
  const filters = Object.values(reply.filters || {}).filter(Boolean);
  return <div className="chat-card">
    {filters.length > 0 && <small>{filters.join(' · ')}</small>}
    {(reply.kind !== 'document' || !reply.sources.length) && <p>{reply.answer}</p>}
    {reply.kind === 'document' && reply.sources.map((s, i) => <blockquote key={i}>
      <p>{s.text}</p><Link target="_blank" rel="noreferrer" to={`/documents/${s.document_id}/pages/${s.page_number}`}>{s.filename} · page {s.page_number}</Link>
    </blockquote>)}
    {reply.kind === 'spending' && reply.sources.length > 0 && <details>
      <summary>{reply.more_receipts ? 'View 10 recent matching receipts' : 'View matching receipts'}</summary>
      {reply.sources.map(s => <div key={s.document_id}><Link target="_blank" rel="noreferrer" to={`/documents/${s.document_id}`}>{s.filename}</Link></div>)}
    </details>}
  </div>;
}

export default function Chat() {
  const [question, setQuestion] = useState('');
  const [turns, setTurns] = useState([]);
  const [pending, setPending] = useState('');
  const [error, setError] = useState('');
  async function submit(event) {
    event.preventDefault();
    const value = question.trim();
    if (!value || pending) return;
    setPending(value);
    setError('');
    const last = turns.at(-1);
    const context = last?.reply.kind === 'clarify' ?
      { previous_question: last.original, clarification: last.reply.answer } : {};
    try {
      const { data } = await api.post('/chat', { question: value, ...context });
      setTurns(prev => [...prev, { question: value, original: context.previous_question || value, reply: data }]);
      setQuestion('');
    } catch (err) { setError(err.message); }
    finally { setPending(''); }
  }
  return <main className="page-content chat"><h1>Ask Structify</h1>
    {!turns.length && <p>Ask about your spending or find a passage in an uploaded document.</p>}
    {!turns.length && <div className="suggestions">{["How much did I spend last month?", "Which merchants did I spend the most with?", "What is the return policy?"].map(q=><button key={q} disabled={!!pending} onClick={()=>{setQuestion(q); document.getElementById("question")?.focus();}}>{q} ↗</button>)}</div>}
    <section aria-live="polite">{turns.map((t, i) => <article key={i}><h2>{t.question}</h2><Answer reply={t.reply} /></article>)}
      {pending && <p role="status">Looking up your answer…</p>}</section>
    <form onSubmit={submit}><label htmlFor="question">Your question</label>
      <textarea id="question" rows={2} maxLength={4000} value={question} disabled={!!pending}
        placeholder="How much did I spend last month?" onChange={e => setQuestion(e.target.value)} />
      {error && <p role="alert">{error}</p>}
      <button className="btn btn-primary" disabled={!!pending || !question.trim()}>Ask</button>
    </form></main>;
}

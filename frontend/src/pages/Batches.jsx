import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { uploadSelection } from '../utils/uploadSelection';
import api, { retryJob } from '../api/documentApi';

const statusLabel = (status) => status.replaceAll('_', ' ');

export default function Batches() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [recent, setRecent] = useState([]);
  const [batch, setBatch] = useState(null);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const [transfers, setTransfers] = useState({});
  const files = useRef(new Map());

  useEffect(() => {
    const controller = new AbortController();
    let timer;
    async function refresh() {
      try {
        const { data } = await api.get(id ? `/batches/${id}` : '/batches', { signal: controller.signal });
        if (controller.signal.aborted) return;
        if (!id) {
          setRecent(data);
          return;
        }
        setBatch(data);
        if (data.files.every(f => ['completed', 'failed', 'upload_failed'].includes(f.status))) return;
      } catch (error) {
        if (controller.signal.aborted) return;
        setMessage(error.message);
      }
      timer = setTimeout(refresh, 2500);
    }
    refresh();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [id, revision]);

  async function send(batchId, position, file) {
    const key = `${batchId}/${position}`;
    files.current.set(key, file);
    setTransfers(prev => ({ ...prev, [key]: { sending: true } }));
    const form = new FormData();
    form.append('file', file);
    try {
      await api.post(`/batches/${batchId}/files/${position}`, form);
      files.current.delete(key);
      setTransfers(prev => ({ ...prev, [key]: {} }));
    } catch (error) {
      setTransfers(prev => ({ ...prev, [key]: { error: error.message } }));
    }
  }

  async function start(selected) {
    setMessage('');
    if (!selected.length) return;
    if (selected.length > 100) { setMessage('Choose up to 100 files per batch.'); return; }
    setBusy(true);
    try {
      const { data } = await api.post('/batches', { filenames: selected.map(f => f.name) });
      navigate(`/batches/${data.id}`);
      await uploadSelection(selected, (file, position) => send(data.id, position, file));
    } catch (error) { setMessage(error.message); }
    finally { setBusy(false); setRevision(n => n + 1); }
  }

  async function retry(action) {
    setBusy(true);
    setMessage('');
    try { await action(); }
    catch (error) { setMessage(error.message); }
    finally { setBusy(false); setRevision(n => n + 1); }
  }

  const current = id && String(batch?.id) === id ? batch : null;
  return (
    <main className="page-content">
      <div className="section-header">
        <h1 className="section-title">{id ? `Batch #${id}` : 'Receipt batches'}</h1>
        {id && <Link className="btn btn-ghost" to="/batches">All batches</Link>}
      </div>
      {message && <p role="alert">{message}</p>}
      {!id && <>
        <div className="card" style={{ padding: 20 }}>
          <label>Upload up to 100 PDFs (20 MiB each)
            <input type="file" accept=".pdf,application/pdf" multiple disabled={busy} style={{ display: 'block', marginTop: 12 }}
              onChange={event => { start(Array.from(event.target.files)); event.target.value = ''; }} />
          </label>
        </div>
        <h2 className="section-title" style={{ marginTop: 24 }}>Recent batches</h2>
        {recent.map(row => <p key={row.id}><Link to={`/batches/${row.id}`}>Batch #{row.id} · {row.total} files</Link></p>)}
      </>}
      {id && !current && !message && <p role="status">Loading batch…</p>}
      {current && <>
        <p role="status">{current.files.length} selected · {Object.entries(current.counts).map(([state, n]) => `${n} ${statusLabel(state)}`).join(' · ')}</p>
        {busy && <p>Keep this tab open until the files finish uploading.</p>}
        <ol className="card" style={{ padding: '12px 32px' }}>
          {current.files.map(row => {
            const key = `${id}/${row.position}`;
            const transfer = transfers[key];
            const local = files.current.get(key);
            return <li key={key} style={{ padding: '10px 0' }}>
              {row.document_id ? <Link to={`/documents/${row.document_id}`}>{row.filename}</Link> : row.filename}
              {' · '}{transfer?.sending ? 'uploading' : statusLabel(row.status)}
              {row.validation_status && ` · ${statusLabel(row.validation_status)}`}
              {(row.upload_error || row.error_message || (!row.document_id && transfer?.error)) &&
                <p>{row.upload_error || row.error_message || transfer.error}</p>}
              {row.status === 'failed' && <button disabled={busy} className="btn btn-ghost"
                onClick={() => retry(() => retryJob(row.document_id))}>Retry processing</button>}
              {!row.document_id && !busy && <>
                {local && <button className="btn btn-ghost" onClick={() => retry(() => send(id, row.position, local))}>Retry upload</button>}
                <label>Choose file <input type="file" accept=".pdf,application/pdf"
                  onChange={event => { const file = event.target.files[0]; if (file) retry(() => send(id, row.position, file)); event.target.value = ''; }} /></label>
              </>}
            </li>;
          })}
        </ol>
      </>}
    </main>
  );
}

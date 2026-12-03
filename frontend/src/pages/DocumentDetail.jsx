import { useEffect, useState } from 'react';
import Icon from '../components/Icon';
import { Link, useParams, useNavigate } from 'react-router-dom';
import { useDocuments } from '../hooks/useDocuments';
import { retryJob } from '../api/documentApi';
import StatusBadge    from '../components/StatusBadge';
import JSONViewer     from '../components/JSONViewer';
import LoadingSpinner from '../components/LoadingSpinner';

/**
 * DocumentDetail page
 * Route: /documents/:id
 *
 * Displays retained metadata and extracted JSON.
 */
const DocumentDetail = () => {
  const { id }   = useParams();
  const navigate = useNavigate();

  const { selectedDoc, loadingDoc, docError, selectDocument } = useDocuments();

  const [revision, setRevision] = useState(0);
  const [retryError, setRetryError] = useState(null);

  useEffect(() => {
    const controller = new AbortController();
    let timer;
    const poll = async (refresh) => {
      const status = await selectDocument(id, controller.signal, refresh);
      if (!controller.signal.aborted && ['queued', 'processing', 'waiting_for_quota'].includes(status)) {
        timer = setTimeout(() => poll(true), 2000);
      }
    };
    poll(false);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [id, revision, selectDocument]);

  const retry = async () => {
    setRetryError(null);
    try {
      await retryJob(id);
      setRevision((n) => n + 1);
    } catch (err) {
      setRetryError(err.message);
    }
  };

  const handleBack = () => navigate(-1);

  // ── Loading ────────────────────────────────────────────────
  if (loadingDoc) {
    return (
      <main className="page-content">
        <LoadingSpinner message="Loading document…" size="lg" />
      </main>
    );
  }

  // ── Error ──────────────────────────────────────────────────
  if (docError || (!loadingDoc && !selectedDoc)) {
    return (
      <main className="page-content">
        <button className="back-btn" onClick={handleBack}>← Back</button>
        <div className="empty-state">
          <div className="empty-state__icon">⚠</div>
          <p className="text-sm" style={{ color: 'var(--status-failed-fg)' }}>
            {docError ?? 'Document not found.'}
          </p>
          <button className="btn btn-ghost" onClick={handleBack} style={{ marginTop: 8 }}>
            Go Back
          </button>
        </div>
      </main>
    );
  }

  const doc = selectedDoc;
  const date = doc.created_at
    ? new Date(doc.created_at).toLocaleString('en-IN', {
        weekday: 'short',
        year:    'numeric',
        month:   'long',
        day:     'numeric',
        hour:    '2-digit',
        minute:  '2-digit',
      })
    : '—';

  const fieldCount = doc.structured_data
    ? Object.keys(doc.structured_data).length
    : 0;

  return (
    <main className="page-content">
      {/* Back */}
      <button className="back-btn" onClick={handleBack}>
        ← Back to Documents
      </button>

      {/* Hero Card — always full width */}
      <div className="detail-hero animate-slide-up">
        <div className="detail-hero__top">
          <div className="detail-hero__title-group">
            <div className="detail-hero__file-icon"><Icon name="file" size={25}/></div>
            <div>
              <h1 className="detail-hero__filename">{doc.filename}</h1>
              <span className="detail-hero__id">Document ID: #{doc.id}</span>
            </div>
          </div>
          <StatusBadge status={doc.status} />
        </div>

        <div className="detail-meta-grid">
          <div className="detail-meta-item">
            <span className="detail-meta-item__label">Created</span>
            <span className="detail-meta-item__value">{date}</span>
          </div>
          <div className="detail-meta-item">
            <span className="detail-meta-item__label">Status</span>
            <span className="detail-meta-item__value" style={{ textTransform: 'capitalize' }}>
              {doc.status}
            </span>
          </div>
          <div className="detail-meta-item">
            <span className="detail-meta-item__label">Fields Extracted</span>
            <span className="detail-meta-item__value">{fieldCount}</span>
          </div>
          <div className="detail-meta-item">
            <span className="detail-meta-item__label">File Name</span>
            <span
              className="detail-meta-item__value"
              style={{ fontSize: '0.8rem', fontFamily: 'var(--font-mono)', wordBreak: 'break-all' }}
            >
              {doc.filename}
            </span>
          </div>
        </div>
      </div>

      {/* Extracted results */}
      {doc.status === 'completed' && (
        <div className="animate-slide-up" style={{ animationDelay: '80ms' }}>
          <p className="text-sm text-muted" style={{ marginBottom: 16 }}>
            <Link to={`/documents/${doc.id}/pages/1`}>View extracted source page →</Link>
          </p>
          {doc.structured_data?.validation_status && <div className="validation"><StatusBadge status={doc.structured_data.validation_status}/>{doc.structured_data.review_fields?.length > 0 && <span>Check {doc.structured_data.review_fields.join(', ').replaceAll('_',' ')}</span>}</div>}
          {/* RIGHT — Extracted Data */}
          <div className="detail-split__data">
            <div className="section-header" style={{ marginBottom: 12 }}>
              <h2 className="section-title">Extracted Data</h2>
              <span className="text-xs text-muted">
                {fieldCount} field{fieldCount !== 1 ? 's' : ''}
              </span>
            </div>
            <JSONViewer
              data={doc.structured_data}
              title="Structured Output"
              documentId={doc.id}
            />
          </div>
        </div>
      )}

      {['queued', 'processing', 'waiting_for_quota'].includes(doc.status) && (
        <div className="card" style={{ textAlign: 'center', padding: 48 }}>
          <LoadingSpinner dots message={doc.status === 'waiting_for_quota' ? 'Waiting for Gemini quota. Processing will resume automatically.' : 'Your document is in the processing queue.'} />
        </div>
      )}

      {doc.status === 'failed' && (
        <div className="card" style={{ textAlign: 'center', padding: 48 }}>
          <p className="text-sm" style={{ color: 'var(--status-failed-fg)' }}>
            {retryError || doc.error_message || 'Extraction failed for this document.'}
          </p>
          {doc.can_retry && <button className="btn btn-primary" onClick={retry}>Retry processing</button>}
        </div>
      )}
    </main>
  );
};

export default DocumentDetail;

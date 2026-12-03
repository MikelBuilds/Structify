import { useState, useMemo } from 'react';
import { useNavigate }  from 'react-router-dom';
import { useDocuments } from '../hooks/useDocuments';
import Icon from '../components/Icon';
import DocumentList     from '../components/documents/DocumentList';
import SearchBar        from '../components/SearchBar';
import FilterChips      from '../components/FilterChips';

// ── Stat Card helper ───────────────────────────────────────────
const StatCard = ({ icon, value, label }) => (
  <div className="stat-card">
    <span className="stat-card__icon"><Icon name={icon}/></span>
    <div className="stat-card__value">{value}</div>
    <div className="stat-card__label">{label}</div>
  </div>
);

// ── Dashboard ─────────────────────────────────────────────────

const Dashboard = () => {
  const navigate = useNavigate();

  const [searchQuery, setSearchQuery] = useState('');
  const [activeFilter, setActiveFilter] = useState('all');

  const {
    documents,
    loading,
    error: listError,
    fetchDocuments,
  } = useDocuments();

  // Stats
  const total      = documents.length;
  const completed  = documents.filter((d) => d.status === 'completed').length;
  const processing = documents.filter((d) => d.status === 'processing').length;
  const failed     = documents.filter((d) => d.status === 'failed').length;

  const counts = { all: total, completed, processing, failed };

  // Filtered + searched list (shown max 8 on dashboard)
  const filteredDocs = useMemo(() => {
    const q = searchQuery.toLowerCase().trim();

    return documents
      .filter((doc) => {
        // Filter by status
        if (activeFilter !== 'all' && doc.status !== activeFilter) return false;
        // Filter by search query
        if (q) {
          return (
            doc.filename?.toLowerCase().includes(q) ||
            doc.status?.toLowerCase().includes(q) ||
            String(doc.id).includes(q)
          );
        }
        return true;
      })
      .slice(0, 8);
  }, [documents, searchQuery, activeFilter]);

  return (
    <main className="page-content">
      <div className="section-header"><div><h1>Workspace overview</h1><p className="section-subtitle">Track your documents and extraction activity.</p></div></div>
      <div className="stats-grid">{[['file', total, 'Total documents'],['check', completed, 'Completed'],['clock', processing, 'Processing'],['alert', failed, 'Failed']].map(([icon,n,label])=><StatCard key={icon} icon={icon} value={loading || listError ? '—' : n} label={label}/>)}</div>
      <section className="intake"><div><h2>Upload documents</h2><p>Extract receipt details from a PDF or upload up to 100 files in a batch.</p><div className="actions"><button className="btn btn-primary" onClick={()=>navigate('/upload')}><Icon name="upload"/>Upload PDF</button><button className="btn btn-ghost" onClick={()=>navigate('/batches')}>Receipt batches →</button></div></div><div className="paper-art" aria-hidden="true"><div><Icon name="file" size={28}/><i/><i/><i/><b>✓</b></div></div></section>
      {/* Recent documents */}
      <div>
        <div className="section-header">
          <div>
            <h2 className="section-title">Recent documents</h2>
            <p className="section-subtitle">
              {!loading && !listError && `${filteredDocs.length} of ${total} documents`}
            </p>
          </div>
          <button
            className="btn btn-ghost"
            onClick={fetchDocuments}
            style={{ fontSize: '0.8125rem', padding: '8px 14px' }}
          >
            ↺ Refresh
          </button>
        </div>

        {/* Search Bar */}
        <div style={{ marginBottom: 12 }}>
          <SearchBar
            value={searchQuery}
            onChange={setSearchQuery}
            placeholder="Search by filename, status, ID…"
          />
        </div>

        {/* Filter Chips */}
        <div style={{ marginBottom: 16 }}>
          <FilterChips
            active={activeFilter}
            onChange={setActiveFilter}
            counts={counts}
          />
        </div>

        <DocumentList
          documents={filteredDocs}
          loading={loading}
          error={listError}
          filtered={Boolean(searchQuery.trim() || activeFilter !== 'all')}
          onRefresh={fetchDocuments}
        />
      </div>
    </main>
  );
};

export default Dashboard;

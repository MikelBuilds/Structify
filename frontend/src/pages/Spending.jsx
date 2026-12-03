import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import api from '../api/documentApi';
import LoadingSpinner from '../components/LoadingSpinner';
import { barWidths, formatAmount, queryPath } from '../utils/analytics';
import './Spending.css';

const emptyFilters = { start: '', end: '', merchant: '', currency: '' };
const pageSize = 25;

function useReport(path) {
  const [response, setResponse] = useState(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    api.get(path, { signal: controller.signal })
      .then(({ data }) => { if (!controller.signal.aborted) setResponse({ path, attempt, data }); })
      .catch(error => { if (!controller.signal.aborted) setResponse({ path, attempt, error: error.message }); });
    return () => controller.abort();
  }, [path, attempt]);
  const current = response?.path === path && response?.attempt === attempt ? response : {};
  return { ...current, retry: () => setAttempt(n => n + 1) };
}

function ReportError({ report }) {
  return <div role="alert" className="sp-message">{report.error} <button className="btn btn-ghost" onClick={report.retry}>Try again</button></div>;
}

function ReceiptList({ filters, selection }) {
  const [page, setPage] = useState(0);
  const report = useReport(queryPath('receipts', { ...filters, ...selection.criteria, offset: page * pageSize, limit: pageSize }));
  if (report.error) return <ReportError report={report} />;
  if (!report.data) return <LoadingSpinner message="Loading receipts…" />;
  const { rows, has_more } = report.data;
  if (!rows.length) return <p className="sp-message">No matching receipts.</p>;
  return <>
    <div className="sp-table-scroll"><table><thead><tr>
      {['Receipt', 'Merchant', 'Date', 'Amount', 'Validation'].map(name => <th key={name}>{name}</th>)}
    </tr></thead><tbody>{rows.map(row => <tr key={row.document_id}>
      <td><Link to={`/documents/${row.document_id}`}>{row.filename}</Link></td>
      <td>{row.merchant ?? '—'}</td><td>{row.receipt_date ?? '—'}</td>
      <td>{row.currency ?? 'Unknown currency'} {formatAmount(row.amount)}</td>
      <td>{row.validation_status === 'needs_review' ? 'Needs review' : 'Eligible'}</td>
    </tr>)}</tbody></table></div>
    {(page > 0 || has_more) && <div className="sp-pager">
      <button className="btn btn-ghost" disabled={!page} onClick={() => setPage(page - 1)}>Previous</button>
      <span>Page {page + 1}</span>
      <button className="btn btn-ghost" disabled={!has_more} onClick={() => setPage(page + 1)}>Next</button>
    </div>}
  </>;
}

function CurrencyReport({ total, monthly, merchants, inspect }) {
  const { currency, amount } = total;
  const widths = barWidths(monthly);
  const drill = (label, criteria) => inspect(label, { status: 'eligible', currency, ...criteria });
  return <section className="card sp-currency">
    <div className="sp-total">
      <div><h2>Total spending · {currency}</h2><strong>{formatAmount(amount)}</strong></div>
      <button className="btn btn-ghost" onClick={() => drill(`${currency} spending`, {})}>View receipts</button>
    </div>
    <div className="sp-breakdowns">
      <div><h3>Monthly spending</h3>
        {monthly.map((row, i) => <button key={row.month} className="sp-month" onClick={() => drill(`${currency} spending · ${row.month}`, { month: row.month })}>
          <span>{row.month}</span><span>{formatAmount(row.amount)}</span>
          <span className="sp-track"><i style={{ width: `${widths[i]}%` }} /></span>
        </button>)}
      </div>
      <div><h3>Top merchants</h3>{merchants.map(row =>
        <button key={row.merchant} className="sp-merchant" onClick={() => drill(`${row.merchant} · ${currency}`, { merchant: row.merchant })}>
          <span>{row.merchant}</span><span>{formatAmount(row.amount)}</span>
        </button>)}</div>
    </div>
  </section>;
}

const all = { label: 'All receipts', criteria: {} };

export default function Spending() {
  const [filters, setFilters] = useState(emptyFilters);
  const [selection, setSelection] = useState(all);
  const details = useRef(null);
  const invalid = filters.start && filters.end && filters.start > filters.end;
  const summary = useReport(invalid ? null : queryPath('spending', filters));
  const options = useReport('/analytics/options');
  function change(next) { setFilters(next); setSelection(all); }
  function inspect(label, criteria) {
    setSelection({ label, criteria });
    details.current?.scrollIntoView({ block: 'start' });
  }
  return <main className="page-content spending">
    <h1>Spending analytics</h1>
    <div className="card sp-filters">
      {[['start', 'From'], ['end', 'Through']].map(([key, label]) => <label key={key}>{label}
        <input type="date" value={filters[key]} onChange={e => change({ ...filters, [key]: e.target.value })} />
      </label>)}
      {[['currency', 'Currency', 'currencies'], ['merchant', 'Merchant', 'merchants']].map(([key, label, list]) =>
        <label key={key}>{label}<select value={filters[key]} onChange={e => change({ ...filters, [key]: e.target.value })}>
          <option value="">All {list}</option>
          {options.data?.[list].map(value => <option key={value}>{value}</option>)}
        </select></label>)}
      <button className="btn btn-ghost" onClick={() => change(emptyFilters)}>Reset filters</button>
    </div>
    {options.error && <ReportError report={options} />}
    {invalid ? <p role="alert">Choose an end date on or after the start date.</p>
      : summary.error ? <ReportError report={summary} />
      : !summary.data ? <LoadingSpinner message="Loading spending…" />
      : <>
        <div className="sp-counts">{[['total', 'All receipts'], ['eligible', 'Eligible'], ['needs_review', 'Needs review']].map(([key, label]) =>
          <button key={key} className="card sp-count" onClick={() => inspect(label, key === 'total' ? {} : { status: key })}>
            <span>{label}</span><strong>{summary.data.counts[key]}</strong>
          </button>)}</div>
        {summary.data.totals.map(total => <CurrencyReport key={total.currency} total={total} inspect={inspect}
          monthly={summary.data.monthly.filter(r => r.currency === total.currency)}
          merchants={summary.data.merchants.filter(r => r.currency === total.currency)} />)}
        {!summary.data.totals.length && <p className="card sp-message">{summary.data.counts.total
          ? 'No eligible spending for these filters.' : 'No receipts match these filters.'}</p>}
        {summary.data.counts.total > 0 && <section ref={details} className="card sp-details">
          <h2>{selection.label}</h2>
          <ReceiptList key={JSON.stringify([filters, selection])} filters={filters} selection={selection} />
        </section>}
      </>}
  </main>;
}

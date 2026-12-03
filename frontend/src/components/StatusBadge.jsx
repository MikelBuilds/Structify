export default function StatusBadge({status='unknown'}) {
 return <span className={'status-badge status-badge--'+status}><i/>{status.replaceAll('_',' ')}</span>;
}

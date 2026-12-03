import { Link } from 'react-router-dom';
import StatusBadge from '../StatusBadge';
import LoadingSpinner from '../LoadingSpinner';
import Icon from '../Icon';
export default function DocumentList({documents,loading,error,onRefresh,filtered}){
 if(loading)return <LoadingSpinner message="Loading documents…" dots/>;
 if(error)return <div className="empty-state" role="alert"><Icon name="alert"/><p>{error}</p><button className="btn btn-ghost" onClick={onRefresh}>Retry</button></div>;
 if(!documents.length)return <div className="empty-state"><Icon name="file" size={26}/><strong>{filtered?'No matching documents':'No documents yet'}</strong>{filtered?'Try another search or status.':<Link to="/upload">Upload your first PDF</Link>}</div>;
 return <div className="doc-table"><table><thead><tr><th>Document name</th><th>Uploaded</th><th>Status</th></tr></thead><tbody>{documents.map(d=><tr key={d.id}><td><Link to={'/documents/'+d.id}><Icon name="file"/><span>{d.filename}</span></Link></td><td>{d.created_at?new Date(d.created_at).toLocaleDateString(undefined,{month:'short',day:'numeric',year:'numeric'}):'—'}</td><td><StatusBadge status={d.status}/></td></tr>)}</tbody></table></div>;
}

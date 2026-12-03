import { useNavigate, Link } from 'react-router-dom';
import UploadCard from '../components/upload/UploadCard';
import {useUpload} from '../hooks/useUpload';
export default function Upload(){
 const upload=useUpload();
 const navigate=useNavigate();
 return <main className="page-content"><div className="section-header"><h1>Upload document</h1><Link className="btn btn-ghost" to="/batches">Upload a batch</Link></div>
 <UploadCard {...upload} onUpload={upload.handleUpload} onReset={upload.reset} onViewResult={id=>navigate('/documents/'+id)}/></main>;
}

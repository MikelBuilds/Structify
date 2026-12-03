import { useState } from 'react';
import {useLocation} from 'react-router-dom';
import Icon from './Icon';
const titles={ '':'Overview', upload:'Upload document', batches:'Receipt batches', analytics:'Spending', history:'Document history', chat:'Ask Structify', documents:'Document details' };
export default function Navbar({onMenuToggle,expanded}) {
 const [dark,setDark]=useState(()=>document.documentElement.dataset.theme==='dark');
 function toggleTheme(){const next=dark?'light':'dark'; document.documentElement.dataset.theme=next;localStorage.setItem('structify-theme',next);setDark(!dark);}
 const path=useLocation().pathname;
 return <header className="navbar"><button onClick={onMenuToggle} aria-label="Toggle navigation" aria-expanded={expanded} aria-controls="navigation"><Icon name="panel"/></button><span>Workspace</span><span aria-hidden="true">/</span><strong>{path.includes('/pages/')?'Source page':titles[path.split('/')[1]]}</strong><button className="theme-toggle" onClick={toggleTheme} aria-label="Dark mode" aria-pressed={dark}>{dark?'Light mode':'Dark mode'}</button></header>;
}

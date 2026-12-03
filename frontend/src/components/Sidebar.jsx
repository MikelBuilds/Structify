import {useEffect, useRef} from 'react';
import { NavLink } from 'react-router-dom';
import Icon from './Icon';
const sections = [
 ['Workspace', [['/', 'dashboard', 'Overview'], ['/upload', 'upload', 'Upload document'], ['/batches', 'batches', 'Receipt batches'], ['/history', 'history', 'Document history']]],
 ['Insights', [['/analytics', 'spending', 'Spending'], ['/chat', 'chat', 'Ask Structify']]]
];
export default function Sidebar({isOpen,onClose}) {
 const drawer = useRef(null);
 useEffect(()=>{
   if(!isOpen)return;
   const trigger=document.activeElement;
   const buttons=drawer.current.querySelectorAll('button,a');
   buttons[0].focus();
   const trap=e=>{
     if(e.key!=='Tab')return;
     const end=e.shiftKey?buttons[0]:buttons[buttons.length-1];
     if(document.activeElement===end){e.preventDefault();buttons[e.shiftKey?buttons.length-1:0].focus();}
   };
   document.addEventListener('keydown',trap);
   return ()=>{document.removeEventListener('keydown',trap);trigger?.focus();};
 },[isOpen]);
 return <aside ref={drawer} role={isOpen?'dialog':undefined} aria-label="Workspace navigation" aria-modal={isOpen||undefined} id="navigation" className={'sidebar '+(isOpen?'open':'')}>
 <div className="brand"><span className="brand-mark"><Icon name="batches" size={24}/></span><strong>Structify</strong><button className="mobile-close" onClick={onClose} aria-label="Close navigation">×</button></div>
 <nav aria-label="Main navigation">{sections.map(([group,items])=><section key={group}><small>{group}</small>{items.map(([url,icon,label])=>
 <NavLink end={url==='/'} key={url} to={url} title={label} aria-label={label} onClick={onClose}><Icon name={icon}/><span>{label}</span></NavLink>)}</section>)}</nav>
 </aside>;
}

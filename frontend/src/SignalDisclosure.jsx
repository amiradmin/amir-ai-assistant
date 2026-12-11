import React,{useEffect,useRef,useState} from 'react';
import {readDisclosure,writeDisclosure} from './signalPreferences.js';

// Stable explicit keys keep each timeframe/provider independent across refreshes.
export function useDisclosurePreference(key,defaultOpen=false){
 const [open,setOpen]=useState(()=>readDisclosure(key,defaultOpen));
 function update(next){
  setOpen(next);
  writeDisclosure(key,next);
 }
 return [open,update];
}

export default function SignalDisclosure({title,summary,children,enabled=true,anchor,defaultOpen=false,storageKey}){
 const ref=useRef(null);
 const [open,setOpen]=useDisclosurePreference(enabled?storageKey:null,defaultOpen);
 useEffect(()=>{
  if(!enabled||!anchor)return;
  function reveal(){if(window.location.hash==='#'+anchor&&ref.current)ref.current.open=true;}
  // Restore saved state on reload; explicit navigation still opens the target.
  window.addEventListener('hashchange',reveal);
  function click(event){if(event.target.closest?.('a')?.getAttribute('href')==='#'+anchor&&ref.current)ref.current.open=true;}
  document.addEventListener('click',click);
  return()=>{window.removeEventListener('hashchange',reveal);document.removeEventListener('click',click);};
 },[enabled,anchor]);
 if(!enabled)return <>{children}</>;
 return <details ref={ref} className="signal-row-disclosure" open={open} onToggle={e=>setOpen(e.currentTarget.open)}>
  <summary><span className="signal-row-title">{title}</span>{summary&&<span className="signal-row-preview">{summary}</span>}<span className="signal-row-toggle" aria-hidden="true"><span className="signal-expand-label">Expand</span><span className="signal-collapse-label">Collapse</span><span className="signal-chevron">⌄</span></span></summary>
  <div className="signal-row-content">{children}</div>
 </details>;
}

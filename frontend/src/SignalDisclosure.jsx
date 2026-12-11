import React,{useEffect,useRef} from 'react';

// Native details preserves mounted children, form state and ongoing monitoring.
export default function SignalDisclosure({title,summary,children,enabled=true,anchor,defaultOpen=false}){
 const ref=useRef(null);
 useEffect(()=>{
  if(!enabled||!anchor)return;
  function reveal(){if(window.location.hash==='#'+anchor&&ref.current)ref.current.open=true;}
  reveal();
  window.addEventListener('hashchange',reveal);
  // Clicking an already selected hash does not dispatch hashchange.
  function click(event){if(event.target.closest?.('a')?.getAttribute('href')==='#'+anchor&&ref.current)ref.current.open=true;}
  document.addEventListener('click',click);
  return()=>{window.removeEventListener('hashchange',reveal);document.removeEventListener('click',click);};
 },[enabled,anchor]);
 if(!enabled)return <>{children}</>;
 return <details ref={ref} className="signal-row-disclosure" open={defaultOpen||undefined}>
  <summary><span className="signal-row-title">{title}</span>{summary&&<span className="signal-row-preview">{summary}</span>}<span className="signal-row-toggle" aria-hidden="true"><span className="signal-expand-label">Expand</span><span className="signal-collapse-label">Collapse</span><span className="signal-chevron">⌄</span></span></summary>
  <div className="signal-row-content">{children}</div>
 </details>;
}

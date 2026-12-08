// Never parse an HTML gateway error as JSON, and bound browser requests.
export async function researchFetch(url,options={}){
 const controller=new AbortController();
 const parent=options.signal;
 const abort=()=>controller.abort();
 if(parent?.aborted)abort();
 else parent?.addEventListener('abort',abort,{once:true});
 const timer=setTimeout(abort,190000);
 try{
  const response=await fetch(url,{...options,signal:controller.signal});
  const type=response.headers.get('content-type')||'';
  if(!type.includes('json')){
   throw Error(response.status===504?'Analysis request timed out. Refresh saved results before trying again.':'API returned an unexpected response (HTTP '+response.status+').');
  }
  let data;
  try{data=await response.json();}catch{throw Error('API returned invalid JSON (HTTP '+response.status+').');}
  return {ok:response.ok,status:response.status,json:async()=>data};
 }catch(e){if(controller.signal.aborted&&!parent?.aborted)throw Error('Analysis request timed out. Refresh saved results before trying again.');throw e;}
 finally{clearTimeout(timer);parent?.removeEventListener('abort',abort);}
}

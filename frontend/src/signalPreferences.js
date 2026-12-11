const PREFIX='amir.ai-signals.disclosure.v1:';
export function readDisclosure(key,fallback=false,storage){
 if(!key)return fallback;
 try{const value=(storage??window.localStorage).getItem(PREFIX+key);return value==='1'?true:value==='0'?false:fallback;}catch{return fallback;}
}
export function writeDisclosure(key,open,storage){
 if(!key)return;
 try{(storage??window.localStorage).setItem(PREFIX+key,open?'1':'0');}catch{/* Private browsing or disabled storage. */}
}

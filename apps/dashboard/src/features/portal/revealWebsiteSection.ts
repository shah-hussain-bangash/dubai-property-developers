/** Reveal nested disclosures before navigating to a public homepage anchor. */
export function revealWebsiteSection(hash:string){
 let id:string;try{id=decodeURIComponent(hash.replace(/^#/,''));}catch{return;}
 if(!id)return;
 const target=document.getElementById(id);if(!target)return;
 let ancestor:HTMLElement|null=target;
 while(ancestor){if(ancestor instanceof HTMLDetailsElement)ancestor.open=true;ancestor=ancestor.parentElement;}
 requestAnimationFrame(()=>{if(target.isConnected)target.scrollIntoView?.({block:'start'});});
}

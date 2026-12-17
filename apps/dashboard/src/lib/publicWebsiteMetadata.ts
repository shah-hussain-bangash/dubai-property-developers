import type {Metadata} from 'next';
/** Canonical origin only; no requests are made to this address. Local portfolio stays noindex. */
export function publicWebsiteOrigin(value=process.env.DUBAI_PUBLIC_SITE_URL){
 try{if(value){const url=new URL(value);if(url.protocol==='https:'&&!url.username&&!url.password&&url.pathname==='/'&&!url.search&&!url.hash)return url.origin;}}catch{}
 return 'http://localhost:3137';
}
export function publicMetadata(title:string,description:string,path:string):Metadata{return {title,description,alternates:{canonical:path},openGraph:{title,description,url:path,type:'website',siteName:'Dubai Property Developers',images:[{url:'/opengraph-image',width:1200,height:630,alt:'Dubai Property Developers local portfolio'}]},twitter:{card:'summary_large_image',title,description,images:['/opengraph-image']},robots:{index:false,follow:false}};}

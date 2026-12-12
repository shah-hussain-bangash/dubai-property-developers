'use client';
import Image from 'next/image';
import Link from 'next/link';
import {useState} from 'react';
import {WebsiteHeader} from './WebsiteHeader';
import {WebsiteIntroduction,WebsiteOffers,WebsiteProperties,WebsiteTestimonials,WebsiteEnquiry,WebsiteFooter} from './WebsitePhases';
import s from './PublicHome.module.css';
const image='/images/developers/';
const collection=[
 {name:'Dubai Marina',type:'Apartments',tag:'WATERFRONT LIVING',photo:'marina.webp',mood:'A different perspective.',text:'Considering a waterfront apartment? Compare the exact building, access, service charges and relevant rental evidence before shortlisting.',detail:'Waterfront · City living'},
 {name:'Downtown Dubai',type:'Off-plan',tag:'AT THE HEART OF THE CITY',photo:'skyline.webp',mood:'Closer to the extraordinary.',text:'Exploring a central Dubai address? Check the specific project, delivery status, total price and the surrounding amenities.',detail:'Urban · Connected'},
 {name:'Dubai villa communities',type:'Villas',tag:'ROOM FOR WHAT MATTERS',photo:'villa.webp',mood:'Space to live your way.',text:'Exploring a villa? Compare plot and internal areas, maintenance needs, community charges and the features future occupiers may value.',detail:'Green spaces · Family living'}
];
const enquiry=(interest:string,purpose?:'Partnership')=>'/enquire?source=home&interest='+encodeURIComponent(interest)+(purpose?'&purpose='+purpose:'');
const Arrow=()=> <span aria-hidden="true">↗</span>;
export function PublicHome(){
 const [scene,setScene]=useState(0);
 const spotlight=collection[scene];
 return <div className={s.website}>
 <a href="#main-content" className={s.skip}>Skip to content</a>
 <div className={s.utility}><span>DUBAI, UNITED ARAB EMIRATES</span><span>FOR PROPERTY INVESTORS & DEVELOPMENT PARTNERS</span><Link href="/admin/login">Admin console <Arrow/></Link></div>
 <WebsiteHeader/>
 <main id="main-content">
 <section id="home" className={s.hero} aria-labelledby="home-title"><div className={s.heroCopy}><p className={s.eyebrow}>DUBAI PROPERTY. A CLEARER INVESTMENT PERSPECTIVE.</p><h1 id="home-title">Invest. Build.<br/><em>Grow together.</em></h1><p className={s.heroText}>Explore Dubai communities, compare ready and off-plan property routes, and prepare a focused brief for your next investment conversation.</p><div className={s.heroActions}><Link href="/enquire?source=home&interest=Investor%20brief" className={s.gold}>Start your investment enquiry <Arrow/></Link><Link href="/catalogue" className={s.textLink}>Browse properties <Arrow/></Link></div><p className={s.enquiryReassurance}>No account needed · Contact consent is for your enquiry, not marketing.</p><div className={s.heroNote}><span/>DUBAI PROPERTY DEVELOPERS<span>/</span>INVEST · BUILD · GROW TOGETHER</div></div><div className={s.heroVisual}><Image key={spotlight.photo} src={image+(scene===0?'luxury-waterfront-concept.webp':spotlight.photo)} alt={scene===0?'Fictional luxury waterfront architecture concept':'Illustrative '+spotlight.name+' property scene'} fill sizes="100vw" priority/><div className={s.visualTop}><span>THE DUBAI EDIT</span><span>0{scene+1} / 03</span></div><div className={s.visualBottom}><p>{spotlight.tag}</p><h2>{spotlight.mood}</h2><div className={s.visualControls}><Link href={enquiry(spotlight.name)}>{spotlight.name} <Arrow/></Link><div role="group" aria-label="Featured community images">{collection.map((p,i)=><button type="button" key={p.name} aria-label={'Show '+p.name} aria-pressed={scene===i} onClick={()=>setScene(i)}>0{i+1}</button>)}</div></div><small>AI-created architectural inspiration · Not a live listing</small></div></div></section>
 <WebsiteIntroduction/>
 <WebsiteOffers/>
 <WebsiteProperties/>
 <WebsiteTestimonials/>
 <WebsiteEnquiry/>
 </main><WebsiteFooter/><aside className={s.mobileEnquiry} aria-label="Investment enquiry"><span>Have a property brief?</span><Link href="/enquire?source=home&interest=Investor%20brief">Start an enquiry <Arrow/></Link></aside>
 </div>;
}

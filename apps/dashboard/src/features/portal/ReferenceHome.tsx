'use client';
import Image from 'next/image';
import Link from 'next/link';
import {useRef,useState,type ReactNode} from 'react';
import {PublicEnquiryForm} from '@/features/enquiries/PublicEnquiryForm';
import {Brand} from './Brand';
import {WebsiteProperties} from './WebsitePhases';
import s from './ReferenceHome.module.css';
type SymbolName='chart'|'shield'|'coins'|'users'|'globe'|'document'|'building'|'briefcase'|'check'|'search'|'key'|'speaker';
function Icon({name}:{name:SymbolName}){
 const paths:Record<SymbolName,ReactNode>={
  chart:<path d="M3 3v18h18M6 14l5-5 4 4 6-8M15 5h6v6"/>,
  shield:<><path d="M12 2 3 6v6c0 5 9 10 9 10s9-5 9-10V6Z"/><path d="M12 3v17"/></>,
  coins:<><ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v5c0 4 18 4 18 0V5M3 10v5c0 4 18 4 18 0v-5M3 15v4c0 4 18 4 18 0v-4"/></>,
  users:<><circle cx="12" cy="7" r="3"/><circle cx="3" cy="10" r="2"/><circle cx="21" cy="10" r="2"/><path d="M6 22v-5a6 6 0 0 1 12 0v5M1 21v-5M23 21v-5"/></>,
  globe:<><circle cx="12" cy="12" r="10"/><ellipse cx="12" cy="12" rx="4" ry="10"/><path d="M2 12h20M4 6h16M4 18h16"/></>,
  document:<path d="M6 2h9l5 5v15H6ZM14 2v6h6M9 12h8M9 16h8M9 19h5"/>,
  building:<path d="M5 22V2h14v20M2 22h20M9 6h1m4 0h1M9 10h1m4 0h1M9 14h1m4 0h1M10 22v-4h4v4"/>,
  briefcase:<><rect x="2" y="6" width="20" height="15" rx="2"/><path d="M8 6V2h8v4M2 12h20M10 12v3h4v-3"/></>,
  check:<path d="M8 4H4v18h16V4h-4M8 2h8v5H8ZM7 14l3 3 7-7"/>,
  search:<><circle cx="10" cy="10" r="7"/><path d="m16 16 7 7M8 8h4M10 6v8"/></>,
  key:<><circle cx="7" cy="8" r="5"/><path d="m10 12 10 10 3-3-3-3-2 2-3-3"/></>,
  speaker:<path d="M3 9h5l12-6v18L8 15H3ZM8 15l2 7h4l-2-5M23 8v8"/>
 };
 return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>;
}
const enquiry='/enquire?source=home&interest=Investor%20brief';
const routes:{name:string;interest:string;purpose:string;image:string;icon:SymbolName;description:string}[]=[
 {name:'Property development partnerships',interest:'Development partnership',purpose:'Partnership',image:'construction',icon:'building',description:'Define a potential project collaboration, roles, funding and delivery scope. Bring the project brief and the questions you need answered.'},
 {name:'Joint venture investments',interest:'Joint venture with a plot owner',purpose:'Partnership',image:'partnership',icon:'key',description:'Start with land ownership, permitted use and a feasibility discussion. Clarify each party’s contribution and proposed responsibilities.'},
 {name:'Pooled investment programs',interest:'Pooled investment',purpose:'Partnership',image:'residences',icon:'users',description:'Discuss a structured investment concept, its documentation, eligibility and risks. Request the participation terms before deciding.'},
 {name:'Off-plan property investment',interest:'Off-plan sales',purpose:'Sale',image:'interior',icon:'chart',description:'Explore a home before completion and review the project-specific purchase terms, total costs and proposed payment schedule.'},
 {name:'Business investment opportunities',interest:'Business investment brief',purpose:'Partnership',image:'partnership',icon:'briefcase',description:'Share a focused collaboration brief. Identify the scope, funding needs and the information required for an informed discussion.'}
];
const reasons:{icon:SymbolName;title:string;text:string}[]=[
 {icon:'globe',title:'Connected locations',text:'Compare communities, transport links and the places that matter to you.'},
 {icon:'document',title:'Documented decisions',text:'Bring project details, ownership terms and your unanswered questions together.'},
 {icon:'chart',title:'Property fundamentals',text:'Look beyond the headline price to costs, demand and property condition.'},
 {icon:'shield',title:'Different routes',text:'Explore ready property, off-plan purchases and development discussions.'},
 {icon:'users',title:'Your time horizon',text:'Set out your objectives, preferred timing and plans for the property.'}
];
const strengths:{icon:SymbolName;title:string;text:string}[]=[
 {icon:'building',title:'Property context',text:'Location, property type and the questions behind your brief.'},
 {icon:'document',title:'Source references',text:'Reference projects retain links to their original information.'},
 {icon:'key',title:'Clear ownership',text:'Assigned enquiries retain their source and operator ownership.'},
 {icon:'check',title:'Human review',text:'Your enquiry is recorded for the property team to review.'},
 {icon:'users',title:'Investor focused',text:'A structured brief helps explain what matters to your next move.'},
 {icon:'shield',title:'Contact consent',text:'Your enquiry permission is separate from marketing consent.'}
];
const steps:{icon:SymbolName;title:string;text:string}[]=[
 {icon:'document',title:'Share your requirements',text:'Explain your objective, location and preferred timing.'},
 {icon:'search',title:'Explore the property routes',text:'Compare the information available for your brief.'},
 {icon:'check',title:'Identify the review questions',text:'List the documents, costs and risks to examine.'},
 {icon:'key',title:'Clarify the proposed terms',text:'Request the responsibilities and conditions in writing.'},
 {icon:'building',title:'Keep your enquiry reference',text:'Use the recorded brief for the next conversation.'},
 {icon:'chart',title:'Decide your next step',text:'Make your decision after the appropriate independent review.'}
];
const faqs=[
 ['Which property route should I explore?','Start with your own brief: the location, property type, budget and timing you have in mind. Ready property, off-plan purchases and development discussions require different questions. Use the enquiry form to explain your requirements; this portfolio does not give personalised investment advice.'],
 ['Are the reference projects live listings?','The reference collection is separate from the approved catalogue. Its source-reported snapshots are not confirmed availability, pricing or offers. Follow the original source and confirm the current details directly.'],
 ['Are investment returns guaranteed?','No return, buy-back, financing or delivery guarantee is represented by this portfolio. Obtain the relevant documents and independent advice before making a commitment.'],
 ['What happens when I send an enquiry?','The local portal records your brief and enquiry consent for team review and assignment. Keep the receipt for follow-up. This demonstration does not send a real email, call or WhatsApp message.']
];
export function ReferenceHome(){
 const [menu,setMenu]=useState(false),[faq,setFaq]=useState<number|null>(0);
 const toggle=useRef<HTMLButtonElement>(null);
 return <div className={s.site}>
 <a className={s.skip} href="#main-content">Skip to content</a>
 <header className={s.header} onKeyDown={e=>{if(e.key==='Escape'&&menu){setMenu(false);toggle.current?.focus();}}}>
  <Brand/><button ref={toggle} className={s.menuToggle} aria-label="Toggle navigation" aria-expanded={menu} aria-controls="reference-navigation" onClick={()=>setMenu(!menu)}>{menu?'Close −':'Menu +'}</button>
  <nav id="reference-navigation" aria-label="Website navigation" className={menu?s.navigation+' '+s.open:s.navigation} onClick={e=>{if((e.target as HTMLElement).closest('a'))setMenu(false);}}>
   <a href="#home">Home</a><a href="#about">Property investment</a><Link href="/current-offers">Current offers</Link><a href="#approach">About us</a><Link href="/login" className={s.agent}>Agent sign in ↗</Link><Link href="/admin/login" className={s.admin}>Admin sign in</Link><Link href={enquiry} className={s.mobileContact}>Make an enquiry</Link>
  </nav>
 </header>
 <main id="main-content">
  <section id="home" className={s.hero} aria-labelledby="home-title"><Image src="/images/developers/reference/hero.avif" alt="Illustrative Dubai skyline at dusk from the selected design reference" fill sizes="100vw" priority/><div className={s.heroContent}><p className={s.kicker}>INVEST IN</p><div className={s.dubai}>DUBAI</div><h1 id="home-title">Dubai Property Developers</h1><p className={s.heroText}>Explore Dubai communities, compare ready and off-plan property routes, and prepare a focused brief for your next investment conversation.</p><div className={s.heroBenefits}>{(['chart','shield','coins','users'] as SymbolName[]).map((icon,i)=><div key={icon}><Icon name={icon}/><h3>{['Property potential','Clear process','Multiple routes','Your next step'][i]}</h3></div>)}</div><div className={s.actions}><a href="#offers" className={s.gold}>Explore opportunities →</a><Link href={enquiry} className={s.outline}>Book consultation</Link></div></div></section>
  <section className={s.credibility} aria-label="Property exploration">{(['building','key','chart','shield','globe'] as SymbolName[]).map((icon,i)=><div key={icon}><Icon name={icon}/><p><strong>{['PROPERTY','PROJECTS','YOUR BRIEF','CLARITY','DUBAI'][i]}</strong><span>{['READY & OFF-PLAN','SOURCE REFERENCES','PROPERTY OBJECTIVES','DOCUMENTED ENQUIRY','YOUR NEXT CONVERSATION'][i]}</span></p></div>)}</section>
  <section id="about" className={s.why}><p className={s.kicker}>WHY</p><h2>INVEST IN <em>DUBAI?</em></h2><p className={s.intro}>For investors, buyers, landowners and property professionals exploring Dubai.<br/>Start with the information that matters to your next move.</p><div className={s.reasonGrid}>{reasons.map(x=><article key={x.title}><span className={s.circle}><Icon name={x.icon}/></span><h3>{x.title}</h3><p>{x.text}</p></article>)}</div></section>
  <section id="offers" className={s.opportunities}><p className={s.kicker}>INVESTMENT</p><h2>OPPORTUNITIES</h2><p className={s.intro}>Explore five enquiry routes for your objectives,<br/>budget and preferred level of involvement.</p><div className={s.routeGrid}>{routes.map(x=><article key={x.name}><div className={s.routeImage}><Image src={'/images/developers/reference/'+x.image+'.avif'} alt={'Illustrative '+x.name.toLowerCase()+' scene from the design reference'} fill sizes="(max-width:600px) 100vw,(max-width:1000px) 50vw,20vw"/></div><span className={s.routeIcon}><Icon name={x.icon}/></span><h3>{x.name}</h3><p>{x.description}</p><Link aria-label={'Explore '+x.interest} href={'/enquire?source=home&purpose='+x.purpose+'&interest='+encodeURIComponent(x.interest)}>Explore →</Link></article>)}</div><p className={s.disclosure}>Portfolio enquiry topics, not confirmed investment offers. Reference imagery is illustrative and does not show verified inventory.</p><details className={s.collection}><summary>Explore the eight reference projects and investor checklist</summary><WebsiteProperties/></details></section>
  <section id="approach" className={s.strengths}><p className={s.kicker}>YOUR PROPERTY CONVERSATION</p><h2>A CLEARER WAY FORWARD.</h2><p className={s.intro}>Bring your requirements into a focused enquiry,<br/>with the context the property team needs.</p><div className={s.strengthGrid}>{strengths.map(x=><article key={x.title}><Icon name={x.icon}/><h3>{x.title}</h3><p>{x.text}</p></article>)}</div></section>
  <section id="process" className={s.process}><p className={s.kicker}>YOUR ENQUIRY PROCESS</p><h2>From your brief to your next step.</h2><p className={s.intro}>A practical starting point for your property discussion,<br/>with room for the questions that matter.</p><ol className={s.steps}>{steps.map((x,i)=><li key={x.title}><span className={s.circle}><Icon name={x.icon}/></span><small>STEP {i+1}</small><h3>{x.title}</h3><p>{x.text}</p></li>)}</ol><p className={s.processNote}>No account needed · Contact consent is for your enquiry, not marketing.</p></section>
  <section id="testimonials" className={s.testimonials}><h2>INVESTOR PERSPECTIVES</h2><p>Fictional examples, not customer reviews.</p><div className={s.quotes}>{[
   ['PROPERTY BUYER','“I want to understand the location, total costs and next steps before making a decision.”'],
   ['DEVELOPMENT INVESTOR','“A clear property brief helps me explain what matters for my next home.”'],
   ['LANDOWNER','“A useful partnership discussion starts with the land, the scope and clear responsibilities.”']
  ].map(([name,quote])=><figure key={name}><span aria-hidden="true">❝</span><blockquote>{quote}</blockquote><figcaption>{name}<small>SAMPLE · NOT A REAL REVIEW</small></figcaption></figure>)}</div></section>
  <section id="faq" className={s.faqContact}><div><h2>FREQUENTLY ASKED QUESTIONS</h2><div className={s.faqList}>{faqs.map(([question,answer],i)=><div key={question}><h3><button id={'question-'+i} aria-expanded={faq===i} aria-controls={'answer-'+i} onClick={()=>setFaq(faq===i?null:i)}><span aria-hidden="true">{faq===i?'−':'+'}</span>{question}</button></h3><div id={'answer-'+i} role="region" aria-labelledby={'question-'+i} hidden={faq!==i}><p>{answer}</p></div></div>)}</div></div><div className={s.contact}><h2>CONTACT US</h2><p>Share your property requirements and the questions you would like the team to review.</p><a className={s.gold} href="#enquiry">Request a consultation</a><div className={s.contactImage}><Image src="/images/developers/reference/hero.avif" alt="Illustrative Dubai skyline" fill sizes="(max-width:760px) 100vw,40vw"/></div></div></section>
  <section id="enquiry" className={s.enquiry}><div><h2>FIND THE RIGHT PROPERTY FOR YOU</h2><p>Tell us what you’re looking for. Share your preferred location, property type, budget and timing so the property team can understand your requirements.</p><p>This local portfolio records your enquiry for review. Keep the reference for your next conversation; no real email or message is sent.</p></div><div className={s.enquiryForm}><PublicEnquiryForm page="home" interest="Investor brief"/></div></section>
 </main>
 <footer className={s.footer}><div className={s.footerGrid}><div><Brand/><p>Property exploration, investor information and a structured starting point for your enquiry. Dubai, United Arab Emirates.</p><h3>Quick links</h3><div className={s.footerLinks}><a href="#home">Home</a><Link href="/current-offers">Current opportunities</Link><Link href="/catalogue">Browse properties</Link></div><div className={s.footerBox}><h3>Your next conversation</h3><p>Bring your vision. Let’s shape the brief.</p><Link href={enquiry}>Start an enquiry</Link></div></div><div><h2>DUBAI<br/><small>PROPERTY DEVELOPERS</small></h2><p>Explore property directions, compare project information and bring your requirements into a focused enquiry.</p><a href="#about" className={s.footerTitle}>Invest. Build. Grow together.</a><div className={s.footerLinks}><span>Dubai, UAE</span><a href="#enquiry">Property enquiry ↗</a></div><div className={s.footerBox}><h3>Explore the project</h3><Link href="/catalogue">Published property catalogue</Link><Link href="/current-offers">Property opportunities</Link><a href="/guides/dubai-property-investor-checklist.txt" download>Download investor checklist</a></div></div><div><h2>YOUR<br/><small>PROPERTY WORKSPACE</small></h2><p>Return to your agent or member account, or open the separate operations workspace.</p><Link href="/login" className={s.footerTitle}>Agent sign in</Link><div className={s.footerLinks}><Link href="/signup">Join our network</Link><Link href="/admin/login">Admin console</Link></div><div className={s.footerBox}><h3>Your workspace</h3><Link href="/account">Member area</Link><Link href="/admin/login">Admin sign in</Link><p>Portfolio edition · Illustrative reference images and sample perspectives.</p></div></div></div><p className={s.copyright}>© {new Date().getFullYear()} Dubai Property Developers. <a href="#home">Back to top ↑</a></p></footer>
 </div>;
}

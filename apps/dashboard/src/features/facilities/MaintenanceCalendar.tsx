'use client';

import {useState} from 'react';
import type {Resource} from './previewCatalog';
import s from './FacilitiesWorkspace.module.css';

/** Scheduled dates only; this preview never creates jobs or records task completion. */
export function scheduledDays(row:Resource,month:string):string[]{
 const start=row.values.due;
 if(!/^\d{4}-\d{2}-\d{2}$/.test(start)||!/^\d{4}-\d{2}$/.test(month))return [];
 const first=new Date(month+'-01T00:00:00Z');const begin=new Date(start+'T00:00:00Z');
 if(!Number.isFinite(first.getTime())||!Number.isFinite(begin.getTime()))return [];
 const year=first.getUTCFullYear(),index=first.getUTCMonth();
 const count=new Date(Date.UTC(year,index+1,0)).getUTCDate();
 const months=(year-begin.getUTCFullYear())*12+index-begin.getUTCMonth();
 return Array.from({length:count},(_,i)=>month+'-'+String(i+1).padStart(2,'0')).filter(date=>{
  if(date<start)return false;
  if(row.values.cadence==='Weekly')return (Date.parse(date)-begin.getTime())/86400000%7===0;
  const interval=row.values.cadence==='Quarterly'?3:1;
  return months>=0&&months%interval===0&&Number(date.slice(-2))===Math.min(begin.getUTCDate(),count);
 });
}

export function MaintenanceCalendar({rows,arabic}:{rows:Resource[];arabic:boolean}){
 const t=(en:string,ar:string)=>arabic?ar:en;
 const [month,setMonth]=useState('2026-12');const [selected,setSelected]=useState('');
 const first=new Date(month+'-01T00:00:00Z');
 const count=new Date(Date.UTC(first.getUTCFullYear(),first.getUTCMonth()+1,0)).getUTCDate();
 const offset=first.getUTCDay();const slots=Math.ceil((offset+count)/7)*7;
 const dates=rows.flatMap(row=>scheduledDays(row,month).map(date=>({date,row})));
 const locale=arabic?'ar-AE':'en-GB';
 return <section className={s.card} aria-label={t('Synthetic maintenance calendar','تقويم الصيانة التجريبي')}>
  <h3>{t('Scheduled inspection dates','تواريخ الفحص المجدولة')}</h3>
  <p>{t('Fictional recurrence preview only. These dates do not create inspections or prove completion. The initial month is the supplied December 2026 fixture, not live operating data.','معاينة تكرار تجريبية فقط. لا تنشئ هذه التواريخ فحوصاً ولا تثبت الإكمال. الشهر الأول من عينة ديسمبر ٢٠٢٦، وليس بيانات تشغيل فعلية.')}</p>
  <label>{t('Calendar month','شهر التقويم')}<input type="month" value={month} min="2020-01" max="2100-12" onChange={e=>{if(/^\d{4}-\d{2}$/.test(e.target.value)&&e.target.validity.valid){setMonth(e.target.value);setSelected('');}}}/></label>
  <div className={s.tableRegion} role="region" tabIndex={0} aria-label={t('Scrollable inspection calendar','تقويم الفحص القابل للتمرير')}>
   <table className={s.calendar}><caption>{first.toLocaleDateString(locale,{month:'long',year:'numeric',timeZone:'UTC'})}</caption>
    <thead><tr>{Array.from({length:7},(_,i)=><th scope="col" key={i}>{new Date(Date.UTC(2026,0,4+i)).toLocaleDateString(locale,{weekday:'short',timeZone:'UTC'})}</th>)}</tr></thead>
    <tbody>{Array.from({length:slots/7},(_,week)=><tr key={week}>{Array.from({length:7},(_,day)=>{
     const number=week*7+day-offset+1;const date=month+'-'+String(number).padStart(2,'0');const tasks=dates.filter(item=>item.date===date);
     return <td key={day}>{number>0&&number<=count&&<><time dateTime={date}>{number.toLocaleString(locale)}</time>{tasks.length>0&&<button type="button" aria-pressed={selected===date} aria-label={t(`Inspect ${date}: ${tasks.length} scheduled samples`,`عرض ${date}: ${tasks.length} مواعيد تجريبية`)} onClick={()=>setSelected(date)}>{tasks.length} {t('scheduled','مجدول')}</button>}</>}</td>;
    })}</tr>)}</tbody>
   </table>
  </div>
  <p role="status">{dates.length} {t('scheduled sample dates in this month; no worker or notification is connected.','تواريخ تجريبية مجدولة هذا الشهر؛ لا عامل خلفي ولا تنبيه متصل.')}</p>
  {selected&&<div className={s.record}><h3><bdi>{selected}</bdi></h3>{dates.filter(item=>item.date===selected).map(({row})=><p key={row.id}><bdi>{row.id} · {row.values.name} · {row.values.scope} · {row.values.owner}</bdi></p>)}<p>{t('Inspect the source schedule and its history below. Individual occurrence outcomes remain unconnected.','راجع الجدول المصدر وسجله أدناه. نتائج كل فحص غير متصلة بعد.')}</p></div>}
 </section>;
}

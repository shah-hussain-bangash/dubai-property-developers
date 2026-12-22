'use client';

import {useState,type FormEvent} from 'react';
import type {Resource} from './previewCatalog';
import type {Role} from './previewModel';
import s from './FacilitiesWorkspace.module.css';

export function IncidentIntake({registry,role,actor,arabic,onDirty,onSubmit}:{registry:Record<string,Resource[]>;role:Role;actor:string;arabic:boolean;onDirty:()=>void;onSubmit:(event:FormEvent<HTMLFormElement>)=>void}){
 const [category,setCategory]=useState('water');const t=(en:string,ar:string)=>arabic?ar:en;
 const assets=registry.assets.filter(asset=>asset.values.category===category&&registry.units.some(unit=>asset.values.scope===unit.values.scope+' / '+unit.values.name&&(role!=='resident'||unit.values.owner===actor))&&registry.buildings.some(building=>registry.units.some(unit=>building.values.name===unit.values.scope&&asset.values.scope===unit.values.scope+' / '+unit.values.name)));
 return <section className={s.card}><h3>{t('Report a fictional issue','الإبلاغ عن مشكلة تجريبية')}</h3>
  {['resident','supervisor'].includes(role)?<form className={s.form} onSubmit={onSubmit} onChange={onDirty}>
   <label>{t('Report title','عنوان البلاغ')}<input name="title" required maxLength={120}/></label>
   <div className={s.grid}><label>{t('Fault category','فئة العطل')}<select name="category" value={category} onChange={e=>setCategory(e.target.value)}><option value="water">{t('Water leak','تسرب مياه')}</option><option value="ac">{t('AC fault','عطل تكييف')}</option></select></label>
    <label>{t('Permitted location and asset','الموقع والأصل المصرح بهما')}<select key={category} name="assetRef" required disabled={!assets.length}>{assets.map(asset=><option key={asset.id} value={asset.id}>{asset.values.scope} / {asset.values.name}</option>)}</select></label>
   </div>
   {!assets.length&&<p role="status">{t('No matching asset in this preview scope. An admin must add the building, unit and category-linked asset first.','لا يوجد أصل مطابق ضمن النطاق التجريبي. على المدير إضافة المبنى والوحدة والأصل المرتبط بالفئة أولاً.')}</p>}
   <label>{t('Observed details; do not infer cause or safety','التفاصيل المرصودة؛ لا تستنتج السبب أو السلامة')}<textarea name="details" required maxLength={1500}/></label>
   <label className={s.checkbox}><input type="checkbox" name="urgent"/>{t('Request urgent human review','طلب مراجعة بشرية عاجلة')}</label>
   <button className={s.primary} disabled={!assets.length}>{t('Create sample report','إنشاء بلاغ تجريبي')}</button>
  </form>:<p>{t('This persona cannot create reports.','لا تستطيع هذه الشخصية إنشاء بلاغات.')}</p>}
 </section>;
}

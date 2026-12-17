import type {Metadata} from 'next';
import {FacilitiesWorkspace} from '@/features/facilities/FacilitiesWorkspace';
import {FacilitiesAccess} from '@/features/facilities/FacilitiesAccess';
import {facilitiesEntryUrl} from '@/lib/facilitiesEntry';
import {headers} from 'next/headers';
export const metadata:Metadata={title:'Facilities · Workspace access and UI preview'};
export const dynamic='force-dynamic';
export default async function FacilitiesPage(){
 const host=(await headers()).get('host');
 const entry=facilitiesEntryUrl(process.env.DUBAI_FACILITIES_LOCAL_ENTRY_ENABLED,process.env.DUBAI_FACILITIES_MEMBER_ORIGIN,host);
 return <><FacilitiesAccess entryUrl={entry}/><FacilitiesWorkspace/></>;
}

import {notFound} from 'next/navigation';
import {FacilitiesWorkspace} from '@/features/facilities/FacilitiesWorkspace';
export const dynamic='force-dynamic';
export default function FacilitiesPreview(){
 if(process.env.DUBAI_FACILITIES_UI_PREVIEW!=='1')notFound();
 return <main style={{padding:'clamp(12px,3vw,35px)',background:'var(--color-bg)',minHeight:'100vh'}}><FacilitiesWorkspace/></main>;
}

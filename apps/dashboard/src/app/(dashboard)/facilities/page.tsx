import type {Metadata} from 'next';
import {FacilitiesWorkspace} from '@/features/facilities/FacilitiesWorkspace';
export const metadata:Metadata={title:'Facilities Operations · UI preview'};
export default function FacilitiesPage(){return <FacilitiesWorkspace/>;}

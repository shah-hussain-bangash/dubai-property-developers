import type {Metadata} from 'next';
import {PublicHome} from '@/features/portal/PublicHome';
export const metadata:Metadata={title:{absolute:'Dubai Property Developers | Invest. Build. Grow Together.'},alternates:{canonical:'/'},description:'Explore Dubai property investment routes, compare community ideas and prepare an investor brief. Ready property, off-plan and development partnership guidance.'};
export default function HomePage(){return <PublicHome/>;}

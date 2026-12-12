import type {MetadataRoute} from 'next';
import {publicWebsiteOrigin} from '@/lib/publicWebsiteMetadata';
export default function sitemap():MetadataRoute.Sitemap{return ['/','/catalogue','/current-offers','/about','/contact','/privacy','/terms','/case-study'].map(path=>({url:publicWebsiteOrigin()+path}));}

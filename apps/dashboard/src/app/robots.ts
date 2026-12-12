import type {MetadataRoute} from 'next';
import {publicWebsiteOrigin} from '@/lib/publicWebsiteMetadata';
export default function robots():MetadataRoute.Robots{return {rules:{userAgent:'*',disallow:'/'},sitemap:publicWebsiteOrigin()+'/sitemap.xml'};}

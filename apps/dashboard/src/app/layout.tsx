import type { Metadata, Viewport } from 'next';
import type { ReactNode } from 'react';
import './globals.css';
import {publicWebsiteOrigin} from '@/lib/publicWebsiteMetadata';

export const metadata: Metadata = {
  metadataBase:new URL(publicWebsiteOrigin()),
  openGraph:{type:'website',siteName:'Dubai Property Developers',title:'Dubai Property Developers',description:'A local portfolio for property discovery and accountable enquiries.',images:[{url:'/opengraph-image',width:1200,height:630,alt:'Dubai Property Developers local portfolio'}]},
  twitter:{card:'summary_large_image',images:['/opengraph-image']},
  title: {
    default: 'Dubai Property Developers',
    template: '%s · Dubai Property Developers',
  },
  description: 'Dubai Property Developers — explore property communities, developer collaboration and your next Dubai property move.',
  robots: { index: false, follow: false },
};

export const viewport: Viewport = {
  themeColor: '#060f1d',
  colorScheme: 'dark',
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}

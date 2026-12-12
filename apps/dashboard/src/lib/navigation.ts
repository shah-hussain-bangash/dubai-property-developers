export type NavIconName =
  | 'team' | 'search' | 'shield' | 'recovery' | 'review' | 'lab' | 'outreach'
  | 'overview'
  | 'leads'
  | 'agents'
  | 'conversations'
  | 'properties'
  | 'workflows'
  | 'knowledge'
  | 'integrations'
  | 'analytics'
  | 'settings';

export interface NavItem {
  href: string;
  label: string;
  icon: NavIconName;
  planned?: boolean;
}

export interface NavSection {
  title: string;
  items: NavItem[];
}

export const NAV_SECTIONS: NavSection[] = [
  {
    title: 'Operations',
    items: [
      { href: '/overview', label: 'Overview', icon: 'overview' },
      { href: '/facilities', label: 'Facilities · UI preview', icon: 'properties' },
      { href: '/enquiries', label: 'Leads & enquiries', icon: 'leads' },
      { href: '/agent-properties', label: 'Properties', icon: 'properties' },
      { href: '/listing-review', label: 'Website listing review', icon: 'review' },
      { href: '/agent-management', label: 'Agent management', icon: 'team' },
      { href: '/prospect-research', label: 'Prospect Research', icon: 'search' },
      { href: '/prospect-research/outreach', label: 'Social outreach', icon: 'outreach' },
    ],
  },
  {
    title: 'AI tools & demos',
    items: [
      { href: '/demo-guide', label: 'Demo walkthrough', icon: 'knowledge' },
      { href: '/demo-lab', label: 'Demo Lab', icon: 'lab' },
      { href: '/leads', label: 'Lead qualification demo', icon: 'leads' },
      { href: '/conversations', label: 'Reply draft demo', icon: 'conversations' },
      { href: '/properties', label: 'Property AI demo', icon: 'properties' },
      { href: '/agents', label: 'Agents', icon: 'agents' },
      { href: '/workflows', label: 'Workflows', icon: 'workflows' },
      { href: '/knowledge', label: 'Knowledge', icon: 'knowledge' },
    ],
  },
  {
    title: 'Platform',
    items: [
      { href: '/integrations', label: 'Integrations', icon: 'integrations' },
      { href: '/analytics', label: 'Analytics demo', icon: 'analytics' },
      { href: '/security', label: 'Account security', icon: 'shield' },
      { href: '/recovery', label: 'Portal recovery', icon: 'recovery' },
      { href: '/settings', label: 'Settings', icon: 'settings' },
    ],
  },
];

export function isNavItemActive(href: string, pathname: string): boolean {
  if (href === '/') return pathname === '/';
  return pathname === href || pathname.startsWith(`${href}/`);
}

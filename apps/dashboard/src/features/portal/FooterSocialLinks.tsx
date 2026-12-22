import s from './ReferenceHome.module.css';

type Network = 'Facebook' | 'Instagram' | 'LinkedIn' | 'YouTube';
type Brand = 'Dubai Property Development' | 'Zenith Group';

// Public destinations observed in the supplied pool-investment.com footer, 12 Dec 2026.
const profiles: Record<Brand, Record<Network, string>> = {
  'Dubai Property Development': {
    Facebook: 'https://www.facebook.com/people/Dubai-Property-Development/61579149105127/',
    Instagram: 'https://www.instagram.com/dubaipropertydevelopment/',
    LinkedIn: 'https://www.linkedin.com/company/dubaipropertydevelopment/',
    YouTube: 'https://www.youtube.com/channel/UC1AaI7cu5Kym5M-4qyQVbLg',
  },
  'Zenith Group': {
    Facebook: 'https://www.facebook.com/zenithgroupuae',
    Instagram: 'https://www.instagram.com/zenith.developers/',
    LinkedIn: 'https://www.linkedin.com/company/zenith.group/',
    YouTube: 'https://www.youtube.com/channel/UCjQkM8VZwICO0K_b13GVg2Q',
  },
};

function SocialIcon({network}: {network: Network}) {
  return <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">
    {network === 'Facebook' && <path fill="currentColor" d="M14 22v-9h3l.5-4H14V6.5c0-1.2.4-2 2-2H18V1.2C17.4 1.1 16.2 1 14.7 1 11.5 1 9.5 3 9.5 6.3V9H6v4h3.5v9z"/>}
    {network === 'Instagram' && <><rect x="3" y="3" width="18" height="18" rx="5" fill="none" stroke="currentColor" strokeWidth="2"/><circle cx="12" cy="12" r="4" fill="none" stroke="currentColor" strokeWidth="2"/><circle cx="17.5" cy="6.5" r="1.2" fill="currentColor"/></>}
    {network === 'LinkedIn' && <><rect x="3" y="3" width="18" height="18" rx="1" fill="currentColor"/><path d="M7 10v7m0-10v.1M11 17v-7m0 3c0-4 6-4 6 0v4" fill="none" stroke="#0077a5" strokeWidth="2"/></>}
    {network === 'YouTube' && <><rect x="2" y="5" width="20" height="14" rx="4" fill="currentColor"/><path d="m10 8 6 4-6 4z" fill="#c9151e"/></>}
  </svg>;
}

export function FooterSocialLinks({brand}: {brand: Brand}) {
  return <div className={s.footerSocialGroup}>
    <span>{brand}</span>
    <nav className={s.footerSocials} aria-label={`${brand} social profiles`}>
      {(Object.keys(profiles[brand]) as Network[]).map(network => <a
        key={network}
        href={profiles[brand][network]}
        className={s[`social${network}`]}
        aria-label={`${brand} on ${network} (opens in a new tab)`}
        title={`${brand} on ${network}`}
        target="_blank"
        rel="noopener noreferrer"
      ><SocialIcon network={network}/></a>)}
    </nav>
  </div>;
}

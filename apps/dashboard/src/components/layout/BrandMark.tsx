import Image from 'next/image';
import styles from './BrandMark.module.css';
export function BrandMark(){return <span className={styles.brand}><span className={styles.logo} aria-hidden="true"><Image src="/images/developers/dubai-property-developers-logo.png" alt="" width={42} height={42}/></span><span className={styles.text}><span className={styles.name}>Dubai Property Developers</span><span className={styles.tagline}>Operations workspace</span></span></span>;}

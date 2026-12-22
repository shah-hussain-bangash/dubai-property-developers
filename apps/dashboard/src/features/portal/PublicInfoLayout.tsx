import type {ReactNode} from 'react';
import {WebsiteHeader} from './WebsiteHeader';
import {PublicWebsiteFooter} from './PublicWebsiteFooter';
import s from './PublicInfo.module.css';
export function PublicInfoLayout({title,intro,children}:{title:string;intro:string;children:ReactNode}){return <div className={s.page}><WebsiteHeader page="info"/><main id="main-content" tabIndex={-1} className={s.content}><p className={s.kicker}>DUBAI PROPERTY DEVELOPERS · PORTFOLIO</p><h1>{title}</h1><p className={s.intro}>{intro}</p>{children}</main><PublicWebsiteFooter/></div>;}

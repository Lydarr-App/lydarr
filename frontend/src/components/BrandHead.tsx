import type { ReactNode } from 'react';
import { apiUrl } from '../api/client';
import { uiStamp } from '../version';
export function BrandHead({ version, heading: Titulo = 'h2', children, }: {
    version: string;
    heading?: 'h1' | 'h2';
    children?: ReactNode;
}) {
    return (<div className="brand-head">
      <img className="brand-mark" src={apiUrl('/brand/mark.svg')} alt="" width={64} height={64}/>
      <div>
        <Titulo className="brand-name">Lydarr</Titulo>
        <div className="brand-version mono">{version}</div>
        
        <div className="brand-stamps mono">{uiStamp()}</div>
        <p className="brand-tagline">Lyrics manager for Lidarr-managed music libraries</p>
        {children}
      </div>
    </div>);
}

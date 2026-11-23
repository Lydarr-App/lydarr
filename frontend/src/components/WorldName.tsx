import type { ReactNode } from 'react';
export function WorldName({ world, children }: {
    world: 'lidarr' | 'own';
    children: ReactNode;
}) {
    const propio = world === 'own';
    return (<span style={{ display: 'inline-flex', alignItems: 'center', gap: 7 }}>
      <span className="pan-swatch" title={propio ? 'Your own collection' : 'Lidarr'} style={{ width: 7, height: 7, background: propio ? 'var(--cov-own)' : 'var(--cov-lidarr)' }}/>
      {children}
    </span>);
}

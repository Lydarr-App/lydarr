import type { ReactNode } from 'react';
import { useExactMoment, useRelativeMoment } from '../../hooks/useMoment';
import { corto, RANGOS } from './serie';
import { formatCount } from '../../services/cifras';
export interface FilaDeMejora {
    key: string;
    que: string;
    quien: string;
    titulo?: string;
    de: ReactNode;
    a: ReactNode;
    cuando: string;
}
export function Mejoras({ titulo, nota, dias, onDias, cifra, etiqueta, fuente, desglose, junto, children, filas, vacio, desde, antes, }: {
    titulo: string;
    nota: string;
    dias: number;
    onDias: (dias: number) => void;
    cifra: number | null;
    etiqueta: string;
    fuente: string;
    desglose?: ReactNode;
    junto?: ReactNode;
    children?: ReactNode;
    filas: FilaDeMejora[];
    vacio: string;
    desde: string | null | undefined;
    antes: string;
}) {
    const hace = useRelativeMoment();
    const exacto = useExactMoment();
    return (<section className="pan-section quaver">
      <div className="pan-section-head">
        <span className="pan-section-title">{titulo}</span>
        <span className="pan-section-note">{nota}</span>
      </div>
      <div className="cov-aq-ups">
        <div className="cov-aq-block" style={{ gap: 10 }}>
          <div className="pill-row">
            {RANGOS.map((r) => (<button key={r.label} type="button" className={`pill${r.dias === dias ? ' is-active' : ''}`} onClick={() => onDias(r.dias)}>
                {r.label}
              </button>))}
          </div>
          <div className="cov-hero" style={{ gap: 14 }}>
            <span style={{ display: 'inline-flex', alignItems: 'baseline', gap: 6 }}>
              <span className="cov-hero-n is-md" style={{ fontSize: 18 }} title={fuente}>
                {cifra === null ? '—' : formatCount(cifra)}
              </span>
              <span className="cov-hero-label is-sm">{etiqueta}</span>
              {desglose}
            </span>
            {junto}
          </div>
          {children}
        </div>
        <div className="cov-aq-block">
          {filas.length ? (<div className="cov-aq-up-list">
              {filas.map((u) => (<span key={u.key} style={{ display: 'contents' }}>
                  <span className="cov-aq-up-what" title={u.titulo}>
                    <span>{u.que}</span>
                    <span>{u.quien}</span>
                  </span>
                  <span className="cov-aq-up-cell cov-aq-up-from">{u.de}</span>
                  <span className="cov-aq-up-cell cov-aq-up-arrow">→</span>
                  <span className="cov-aq-up-cell cov-aq-up-to">{u.a}</span>
                  <span className="cov-aq-up-cell cov-aq-up-when">{hace(u.cuando)}</span>
                </span>))}
            </div>) : (<div className="cov-note">{vacio}</div>)}
          {desde && (<div className="cov-note">
              Counted since {corto(exacto(desde).slice(0, 10))}: {antes}
            </div>)}
        </div>
      </div>
    </section>);
}

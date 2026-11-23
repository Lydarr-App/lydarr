import type { ReactNode } from 'react';
import { formatCount } from '../services/cifras';
export interface Segment {
    n: number;
    bg: string;
    label?: string;
    title?: string;
    swatch?: string;
    outline?: boolean;
}
const formato = (n: number) => formatCount(n);
export function StackBar({ segments, size = 'md', }: {
    segments: Segment[];
    size?: 'thin' | 'mid' | 'md' | 'tall';
}) {
    return (<div className={`cov-stack${size === 'md' ? '' : ` is-${size}`}`}>
      {segments
            .filter((s) => s.n > 0)
            .map((s, i) => (<span key={i} title={s.title ?? (s.label ? `${formato(s.n)} ${s.label}` : undefined)} className={s.outline ? 'is-outline' : undefined} style={{ flex: `${s.n} 1 0`, background: s.bg }}/>))}
    </div>);
}
export function Legend({ segments, extra }: {
    segments: Segment[];
    extra?: ReactNode;
}) {
    return (<div className="cov-legend">
      {segments
            .filter((s) => s.label)
            .map((s, i) => (<span key={i} className={`cov-legend-item${s.n ? '' : ' is-zero'}`}>
            <span className="pan-swatch" style={{ background: s.swatch ?? s.bg }}/>
            <span className="mono">{formato(s.n)}</span>
            {s.label}
          </span>))}
      {extra}
    </div>);
}
interface BarRow {
    label: string;
    n: number;
    bg: string;
    title?: string;
}
export function BarRows({ rows }: {
    rows: BarRow[];
}) {
    const mayor = Math.max(1, ...rows.map((r) => r.n));
    return (<div className="cov-bars">
      {rows.map((r) => (<div className="cov-bar-row" key={r.label} title={r.title}>
          <span className="cov-bar-label">{r.label}</span>
          <span className="cov-bar-n">{formato(r.n)}</span>
          <div className="cov-bar-track">
            <span className="cov-bar-fill" style={{ width: `${(r.n / mayor) * 100}%`, background: r.bg }}/>
          </div>
        </div>))}
    </div>);
}
interface FractionRow {
    label: string;
    n: number;
    of: number;
    bg: string;
    title?: string;
    pct?: boolean;
    waiting?: boolean;
}
export function FractionRows({ rows }: {
    rows: FractionRow[];
}) {
    return (<div className="cov-bars">
      {rows.map((r) => {
            const hecho = r.of ? r.n / r.of : 0;
            return (<div className={`cov-bar-row is-fraction${r.pct ? ' has-pct' : ''}`} key={r.label} title={r.title}>
            <span className="cov-bar-label">{r.label}</span>
            <span className="cov-bar-n">
              {formato(r.n)} of {formato(r.of)}
            </span>
            <div className="cov-bar-track" style={{ display: 'flex' }}>
              {r.waiting ? (<>
                  <span style={{ width: `${(1 - hecho) * 100}%`, background: r.bg }}/>
                  <span style={{ width: `${hecho * 100}%`, background: 'var(--cov-hatch)' }}/>
                </>) : (<>
                  <span style={{ width: `${hecho * 100}%`, background: r.bg }}/>
                  <span style={{ width: `${(1 - hecho) * 100}%`, background: 'var(--cov-hatch)' }}/>
                </>)}
            </div>
            {r.pct && (<span className="cov-bar-pct mono">{r.of ? `${Math.round(hecho * 100)}%` : '—'}</span>)}
          </div>);
        })}
    </div>);
}

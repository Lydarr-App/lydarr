import { useEffect, useRef, type ReactNode } from 'react';
function lrcLines(text: string): {
    stamp: string;
    text: string;
    at: number | null;
    exact: number | null;
}[] {
    return text.split(/\r\n|\r|\n/).map((line) => {
        const m = /^\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]\s?(.*)$/.exec(line);
        if (!m)
            return { stamp: '', text: line, at: null, exact: null };
        const at = Number(m[1]) * 60 + Number(m[2]);
        const exact = at + (m[3] ? Number(`0.${m[3]}`) : 0);
        return { stamp: `${m[1]}:${m[2]}.${m[3]?.[0] ?? '0'}`, text: m[4], at, exact };
    });
}
function sounding(lines: {
    exact: number | null;
}[], at: number | null | undefined): number {
    if (at === null || at === undefined)
        return -1;
    let found = -1;
    lines.forEach((line, index) => {
        if (line.exact !== null && line.exact <= at)
            found = index;
    });
    return found;
}
export function LyricPreview({ text, synced, limit, label, at, children, }: {
    text: string | null;
    synced: boolean;
    limit: number | null;
    label?: string;
    at?: number | null;
    children?: ReactNode;
}) {
    const body = useRef<HTMLDivElement>(null);
    const lines = text ? lrcLines(text) : [];
    const now = synced ? sounding(lines, at) : -1;
    useEffect(() => {
        const caja = body.current;
        const linea = caja?.children[now] as HTMLElement | undefined;
        if (!caja || !linea)
            return;
        const arriba = linea.offsetTop - caja.offsetTop;
        if (arriba < caja.scrollTop || arriba + linea.offsetHeight > caja.scrollTop + caja.clientHeight) {
            caja.scrollTop = arriba - caja.clientHeight / 2 + linea.offsetHeight / 2;
        }
    }, [now]);
    if (!text)
        return null;
    return (<div className="review-lrc">
      <div className="label">
        {label ?? (synced ? 'Synced lyric' : 'Plain lyric')}
        
        <span className="review-lrc-count"> · {lines.length} Lines</span>
      </div>
      <div className="review-lrc-body mono" ref={body}>
        {lines.map((line, index) => (<div className={`review-lrc-line${limit !== null && line.at !== null && line.at > limit ? ' is-past' : ''}${index === now ? ' is-current' : ''}`} aria-current={index === now ? 'true' : undefined} key={index}>
            <span className="review-lrc-stamp">{line.stamp}</span>
            <span className="review-lrc-text">{line.text}</span>
          </div>))}
      </div>
      {children}
    </div>);
}

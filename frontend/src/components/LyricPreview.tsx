import type { ReactNode } from 'react';
function lrcLines(text: string): {
    stamp: string;
    text: string;
    at: number | null;
}[] {
    return text.split(/\r\n|\r|\n/).map((line) => {
        const m = /^\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]\s?(.*)$/.exec(line);
        if (!m)
            return { stamp: '', text: line, at: null };
        const at = Number(m[1]) * 60 + Number(m[2]);
        return { stamp: `${m[1]}:${m[2]}`, text: m[4], at };
    });
}
export function LyricPreview({ text, synced, limit, label, children, }: {
    text: string | null;
    synced: boolean;
    limit: number | null;
    label?: string;
    children?: ReactNode;
}) {
    if (!text)
        return null;
    const lines = lrcLines(text);
    return (<div className="review-lrc">
      <div className="label">
        {label ?? (synced ? 'Synced lyric' : 'Plain lyric')}
        
        <span className="review-lrc-count"> · {lines.length} Lines</span>
      </div>
      <div className="review-lrc-body mono">
        {lines.map((line, index) => (<div className={`review-lrc-line${limit !== null && line.at !== null && line.at > limit ? ' is-past' : ''}`} key={index}>
            <span className="review-lrc-stamp">{line.stamp}</span>
            <span className="review-lrc-text">{line.text}</span>
          </div>))}
      </div>
      {children}
    </div>);
}

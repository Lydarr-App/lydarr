interface LyricSpread {
    files_total: number;
    synced: number;
    plain: number;
    instrumental: number;
}
export function spreadParts(data: LyricSpread): [
    string,
    number,
    string
][] {
    const none = Math.max(0, data.files_total - data.synced - data.plain - data.instrumental);
    return [
        ['synced', data.synced, 'var(--lyr-synced, var(--ac))'],
        ['plain', data.plain, 'var(--plain)'],
        ['instrumental', data.instrumental, 'var(--inst)'],
        ['no lyrics', none, 'var(--none)'],
    ];
}
export function spreadTitle(data: LyricSpread): string {
    return spreadParts(data)
        .filter(([, count]) => count > 0)
        .map(([label, count]) => `${count} ${label}`)
        .join(' · ');
}
export function LyricBar({ data, className = '', }: {
    data: LyricSpread;
    className?: string;
}) {
    return (<div className={`lyric-bar ${className}`.trim()}>
      {spreadParts(data).map(([label, count, color]) => (<span key={label} className="lyric-bar-part" style={{ flex: count, background: color }}/>))}
    </div>);
}

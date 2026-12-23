import { wentAway } from './papelera';
export interface Side {
    artist: string | null;
    title: string | null;
    album: string | null;
    duration: number | null;
    lines: number;
    synced: boolean;
}
export interface Line {
    t: number | null;
    text: string;
    problem: 'out_of_order' | 'past_the_end' | null;
}
export type Decision = 'keep_file' | 'use_lydarr' | 'discard_and_search';
export interface Comparison {
    lyric_file?: string;
    file: {
        id: number;
        path: string;
    };
    reasons: string[];
    noted?: string[];
    timing_only: boolean;
    tags: {
        artist: string | null;
        title: string | null;
        album: string | null;
        duration: number | null;
    };
    lrc: Side;
    lydarr: (Side & {
        source: string | null;
        shared_with: number;
    }) | null;
    mismatch: {
        artist: boolean;
        title: boolean;
        duration: boolean;
    };
    lrc_lines: Line[];
    lydarr_lines: Line[];
    accepted: boolean;
    downgrade?: {
        from: 'synced' | 'plain';
        to: 'plain' | 'none';
        shared_with: number;
        version_doubt: string | null;
        gap_s: number | null;
    } | null;
    decisions: Decision[];
}
export interface Row {
    lrc: Line | null;
    lydarr: Line | null;
}
function clave(text: string): string {
    return text
        .normalize('NFKD')
        .toLowerCase()
        .replace(/[^\p{L}\p{N}]+/gu, '');
}
export function align(izquierda: Line[], derecha: Line[]): Row[] {
    const a = izquierda.map((l) => clave(l.text));
    const b = derecha.map((l) => clave(l.text));
    const tabla = Array.from({ length: a.length + 1 }, () => new Array<number>(b.length + 1).fill(0));
    for (let i = a.length - 1; i >= 0; i--)
        for (let j = b.length - 1; j >= 0; j--)
            tabla[i][j] =
                a[i] === b[j] ? tabla[i + 1][j + 1] + 1 : Math.max(tabla[i + 1][j], tabla[i][j + 1]);
    const filas: Row[] = [];
    let i = 0;
    let j = 0;
    while (i < a.length || j < b.length) {
        if (i < a.length && j < b.length && a[i] === b[j]) {
            filas.push({ lrc: izquierda[i++], lydarr: derecha[j++] });
        }
        else if (j >= b.length || (i < a.length && tabla[i + 1][j] >= tabla[i][j + 1])) {
            filas.push({ lrc: izquierda[i++], lydarr: null });
        }
        else {
            filas.push({ lrc: null, lydarr: derecha[j++] });
        }
    }
    return filas;
}
export function decisionResult(decision: Decision, respuesta: Record<string, unknown>, papelera: boolean, ext: string): string {
    const lrc = `The ${ext} ${wentAway(papelera)}.`;
    if (decision === 'keep_file')
        return `The file’s ${ext} is now the lyric of this song.`;
    if (decision === 'use_lydarr')
        return respuesta.written === 0 && Number(respuesta.unchanged) > 0
            ? 'The file already had Lydarr’s lyric, so nothing was rewritten. It was checked again.'
            : `Lydarr’s lyric was written. The previous ${ext} ${wentAway(papelera)}.`;
    if (respuesta.searched === false)
        return `${lrc} A lyric pass is running, so the search will happen with the next one.`;
    const r = (respuesta.search ?? {}) as Record<string, unknown>;
    const n = (k: string) => (typeof r[k] === 'number' ? (r[k] as number) : 0);
    const despues = n('protected') > 0 && n('written') > 0
        ? 'Your own lyric was written back in its place: Lydarr does not search over a lyric you edited.'
        : n('written') > 0 && n('synced') > 0
            ? 'A synced lyric was written in its place.'
            : n('written') > 0 && n('plain') > 0
                ? 'A plain lyric was written in its place.'
                : n('instrumental') > 0
                    ?
                        n('written') > 0
                            ? 'It is instrumental, and its .lrc now says so.'
                            : 'It looks instrumental.'
                    : n('written') > 0
                        ? 'Lydarr’s lyric was written back in its place.'
                        : 'Nothing turned up on LRCLIB yet. Lydarr tries again on the next retry.';
    return `${lrc} ${despues}`;
}
export function extensionDe(data: Comparison): string {
    return extensionOf(data.lyric_file);
}
export function extensionOf(path: string | undefined): string {
    return path?.toLowerCase().endsWith('.txt') ? '.txt' : '.lrc';
}

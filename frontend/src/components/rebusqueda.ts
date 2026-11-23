import { goAway, goesAway } from './papelera';
import { formatCount } from '../services/cifras';
export type SearchAgain = Record<string, unknown>;
const n = (r: SearchAgain, k: string) => (typeof r[k] === 'number' ? (r[k] as number) : 0);
export function needsPermission(r: SearchAgain): boolean {
    return n(r, 'protected') > 0 && n(r, 'written') === 0;
}
export function searchAgainText(r: SearchAgain): string {
    if (n(r, 'written') > 0 && n(r, 'synced') > 0)
        return 'A synced lyric was found and written.';
    if (n(r, 'written') > 0 && n(r, 'plain') > 0)
        return 'A plain lyric was found and written.';
    if (n(r, 'instrumental') > 0)
        return n(r, 'written') > 0
            ? 'LRCLIB says it is instrumental, and its .lrc now says so.'
            : 'LRCLIB says it is instrumental.';
    if (n(r, 'written') > 0)
        return 'The lyric was written.';
    if (n(r, 'synced') > 0 || n(r, 'plain') > 0)
        return 'LRCLIB has the same lyric you already have.';
    return 'Nothing better turned up on LRCLIB. The lyric stays as it was.';
}
export function permissionText(r: SearchAgain, papelera: boolean): string {
    const otros = n(r, 'shared_with');
    const base = `This lyric is yours, so Lydarr did not search over it. Replace it with what LRCLIB has? Yours ${goesAway(papelera)}.`;
    if (otros === 0)
        return base;
    const archivos = otros === 1 ? '1 other file' : `${otros} other files`;
    const suyos = papelera ? 'theirs to the recycle bin as well' : 'theirs deleted for good as well';
    return `${base} It is also the lyric of ${archivos} of this song, which will be rewritten too, ${suyos}.`;
}
export interface ResearchPreview {
    total: number;
    without_lyrics: number;
    with_fetched_lyrics: number;
    with_manual_lyrics: number;
    settled_by_you: number;
    with_synced_lyrics: number;
    shared_with: number;
}
const archivos = (n: number) => (n === 1 ? '1 file' : `${formatCount(n)} files`);
export function researchText(p: ResearchPreview, name: string, papelera: boolean): string {
    const partes = [`Lydarr asks LRCLIB again for the ${archivos(p.total)} of ${name}.`];
    if (p.with_fetched_lyrics > 0)
        partes.push(`${archivos(p.with_fetched_lyrics)} with a lyric from LRCLIB get a better one if it ` +
            `exists; nothing gets worse, and what is replaced ${goesAway(papelera)}.`);
    if (p.with_manual_lyrics > 0)
        partes.push(`${archivos(p.with_manual_lyrics)} have a lyric you made, and keep it.`);
    if (p.settled_by_you > 0)
        partes.push(`What you settled in Lyrics Review stays settled: ${archivos(p.settled_by_you)}.`);
    return partes.join(' ');
}
export function replaceMineText(p: ResearchPreview, papelera: boolean): string {
    const otros = p.shared_with > 0
        ? `, and the ${archivos(p.shared_with)} elsewhere that share them`
        : '';
    return `Also replace the ${archivos(p.with_manual_lyrics)} with a lyric you made${otros}. Yours ${goAway(papelera)}.`;
}

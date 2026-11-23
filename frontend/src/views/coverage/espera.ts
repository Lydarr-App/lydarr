import { href } from '../../router';
export type NeedsYouCounts = Record<'lidarr' | 'own', Partial<Record<string, number>>>;
export interface Fila {
    key: string;
    label: string;
    sub: string;
    link: string;
    to: string;
    tone: string;
    pide: boolean;
    soloLidarr?: boolean;
    na?: string;
}
const AVISO = 'var(--warn)';
const FALLO = 'var(--err-text)';
const INFORMA = 'var(--text-2)';
export const LETRAS: Fila[] = [
    { key: 'review', label: 'lyrics waiting for your review', sub: 'Medleys, ambiguous works and lyrics that may be from another version.', link: 'Lyrics Review →', to: href('review'), tone: AVISO, pide: true },
    { key: 'possible_instrumental', label: 'may be instrumental', sub: 'Confirm or reject it.', link: 'Lyrics Review →', to: href('review'), tone: AVISO, pide: true },
    { key: 'lrc_invalid', label: '.lrc written but invalid', sub: 'Timings or encoding are wrong.', link: 'Problem files →', to: href('problems'), tone: FALLO, pide: true },
    { key: 'lyric_unused', label: 'lyric files Lydarr does not use', sub: 'A .txt it does not know, an edit it did not keep, or a file that differs from its lyric.', link: 'Problem files →', to: href('problems'), tone: AVISO, pide: true },
    { key: 'found_not_written', label: 'lyric found, not written yet', sub: 'The next write pass picks it up.', link: 'Tasks →', to: href('tasks'), tone: INFORMA, pide: false },
];
export const ARCHIVOS: Fila[] = [
    { key: 'vanished', label: 'files gone since the last scan', sub: 'Their lyrics are kept.', link: 'History →', to: href('history'), tone: INFORMA, pide: false },
    { key: 'loose', label: "files loose in Lidarr's folders", sub: 'Not matched to any album.', link: 'My Own Collection →', to: href('uncataloged', 'review'), tone: AVISO, pide: true, soloLidarr: true, na: "Only happens in Lidarr's folders." },
    { key: 'read_errors', label: 'files that could not be read', sub: 'Damaged or locked.', link: 'Problem files →', to: href('problems'), tone: FALLO, pide: true },
    { key: 'length_unreadable', label: 'files whose length could not be read', sub: 'No synced lyric can be checked against them yet.', link: 'Problem files →', to: href('problems'), tone: INFORMA, pide: false },
    { key: 'empty_folders', label: 'empty folders', sub: 'Left behind by moves.', link: 'Empty folders →', to: href('empty-folders'), tone: AVISO, pide: true },
    { key: 'duplicate_files', label: 'same audio in two places', sub: 'Two copies share their audio.', link: 'Problem files →', to: href('problems'), tone: AVISO, pide: true },
];
export type Mundo = 'lidarr' | 'own';
export const aplica = (fila: Fila, mundo: Mundo) => !(fila.soloLidarr && mundo === 'own');
export function abiertas(cuentas: NeedsYouCounts, mundo: Mundo): {
    abiertas: number;
    todas: number;
} {
    const suyas = [...LETRAS, ...ARCHIVOS].filter((r) => r.pide && aplica(r, mundo));
    return {
        abiertas: suyas.filter((r) => (cuentas[mundo][r.key] ?? 0) > 0).length,
        todas: suyas.length,
    };
}
export function somethingNeedsYou(cuentas: NeedsYouCounts | undefined): boolean {
    return !!cuentas && (['lidarr', 'own'] as const).some((m) => abiertas(cuentas, m).abiertas > 0);
}

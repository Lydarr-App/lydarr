import { api } from '../api/client';
import { countOf } from '../services/cifras';
export interface ArtistAlias {
    id: number;
    artist: string;
    alias: string;
    source: string;
}
export interface AliasSaved {
    alias: ArtistAlias;
    searched?: boolean;
    files?: number;
    search?: Record<string, unknown>;
}
export function saveAlias(artist: string, alias: string): Promise<AliasSaved> {
    return api.post<AliasSaved>('/api/v1/artist-aliases', { artist, alias, search: true });
}
interface OtherName {
    name: string;
    songs: number;
    titles: string[];
}
export interface OtherNames {
    looked_at: number;
    names: OtherName[];
}
export function lookForOtherNames(artistId: number): Promise<OtherNames> {
    return api.post<OtherNames>(`/api/v1/artists/${artistId}/other-names`);
}
export function sourceLabel(source: string): string {
    if (source === 'manual')
        return 'added by you';
    if (source === 'musicbrainz')
        return 'from MusicBrainz';
    return source;
}
export function canciones(n: number): string {
    return countOf(n, 'song');
}
export function aliasSavedText(r: AliasSaved): string {
    const { artist, alias } = r.alias;
    const guardado = `Saved: ${artist} is also ${alias}.`;
    const total = r.files ?? 0;
    if (r.searched === undefined)
        return guardado;
    if (total === 0)
        return `${guardado} No song by ${artist} is missing its lyrics.`;
    if (!r.searched)
        return `${guardado} A lyrics search is already running, so the next one will use it.`;
    const escritas = Number(r.search?.written ?? 0);
    if (escritas === 0)
        return `${guardado} Searched ${canciones(total)} again and found nothing new.`;
    return `${guardado} Searched ${canciones(total)} again: ${escritas} now ${escritas === 1 ? 'has its lyrics' : 'have their lyrics'}.`;
}

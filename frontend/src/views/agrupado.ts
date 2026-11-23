import type { Track, Medium } from './AlbumDetail';
import type { AlbumSummary } from './ArtistDetail';
export function groupByDisc(tracks: Track[]): [
    number,
    Track[]
][] {
    const discs = new Map<number, Track[]>();
    for (const track of tracks) {
        const disc = track.medium_number ?? 1;
        const rows = discs.get(disc);
        if (rows)
            rows.push(track);
        else
            discs.set(disc, [track]);
    }
    return [...discs.entries()].sort(([a], [b]) => a - b);
}
export function discName(media: Medium[] | null, disc: number): string {
    const found = media?.find((item) => item.number === disc);
    const label = `${found?.format ?? 'Disc'} ${disc}`;
    return found?.name ? `${label} · ${found.name}` : label;
}
const TYPE_ORDER = ['Album', 'EP', 'Single', 'Broadcast', 'Other'];
export function groupByType(albums: AlbumSummary[]): [
    string,
    AlbumSummary[]
][] {
    const groups = new Map<string, AlbumSummary[]>();
    for (const album of albums) {
        const type = album.album_type ?? 'Other';
        const rows = groups.get(type);
        if (rows)
            rows.push(album);
        else
            groups.set(type, [album]);
    }
    return [...groups.entries()].sort(([a], [b]) => {
        const left = TYPE_ORDER.indexOf(a);
        const right = TYPE_ORDER.indexOf(b);
        return (left === -1 ? TYPE_ORDER.length : left) - (right === -1 ? TYPE_ORDER.length : right);
    });
}
export function toggle(open: ReadonlySet<string>, key: string): Set<string> {
    const next = new Set(open);
    if (!next.delete(key))
        next.add(key);
    return next;
}
export function fileName(path: string): string {
    return path.slice(path.lastIndexOf('/') + 1);
}

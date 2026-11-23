export interface Reason {
    code: string;
    detail?: string | null;
}
function tail(value: string): string {
    return value.slice(value.lastIndexOf('/') + 1);
}
export function reasonLabel(reason: Reason | null | undefined): string {
    switch (reason?.code) {
        case 'no_artist_tag':
            return 'no artist tag';
        case 'same_audio_as_cataloged':
            return 'same audio as catalogued';
        case 'similar_title_in_album':
            return 'similar title in album';
        case 'lidarr_file_missing':
            return 'Lidarr points elsewhere';
        case 'lidarr_track_without_file':
            return 'Lidarr has no file for it';
        case 'not_in_catalog':
            return 'not in the album';
        case 'folder_has_no_cataloged_files':
            return 'no catalogued files here';
        default:
            return reason?.code ?? 'unknown';
    }
}
export function reasonTone(reason: Reason | null | undefined): string {
    switch (reason?.code) {
        case 'no_artist_tag':
            return 'var(--err)';
        case 'same_audio_as_cataloged':
            return 'var(--ac)';
        case 'similar_title_in_album':
            return 'var(--inst)';
        case 'lidarr_file_missing':
        case 'lidarr_track_without_file':
            return 'var(--warn)';
        case 'not_in_catalog':
            return 'var(--plain)';
        case 'folder_has_no_cataloged_files':
            return 'var(--warn)';
        default:
            return 'var(--none)';
    }
}
export function reasonText(reason: Reason | null | undefined): string {
    const detail = reason?.detail ?? '';
    switch (reason?.code) {
        case 'no_artist_tag':
            return 'It carries no artist tag, so no lyric can be looked up for it.';
        case 'same_audio_as_cataloged':
            return `Same audio as ${tail(detail)}, which is in the catalogue. Both are kept.`;
        case 'similar_title_in_album':
            return `The album has a track called “${detail}”, and this is a different recording of it — a live take, an extended version, a remix.`;
        case 'lidarr_file_missing':
            return (`Lidarr has this track at ${detail}, and there is no file there. In Lidarr, ` +
                'run Refresh & Scan on the artist so it picks this one up.');
        case 'lidarr_track_without_file':
            return (`Lidarr lists “${detail}” with no file, and this is probably it. In Lidarr, ` +
                'import it from Library › Unmapped Files.');
        case 'not_in_catalog':
            return `Lidarr's “${detail}” does not list this track.`;
        case 'folder_has_no_cataloged_files':
            return ('No file in this folder is in the Lidarr catalogue, so there is no album to ' +
                'compare this one against. If the folder belongs in Lidarr, import it there.');
        default:
            return 'Lidarr does not know this file.';
    }
}
export function whySort(node: string): string {
    return node === 'review' ? 'reason' : 'lyric';
}

import type { Freshness } from '../components/PanelFreshness';
import { statusLabel } from '../components/StatusChip';
export interface Tree {
    root: string | null;
    bin_name: string | null;
    states: {
        review: number;
        collection: number;
        bin: number;
    };
    bin_kinds: {
        audio: number;
        lyrics: number;
    };
    folders: {
        id: string;
        name: string;
        parent: string | null;
        files: number;
    }[];
    freshness: Freshness;
}
export type FileKind = 'audio' | 'lyric' | 'other';
export interface CollectionFile {
    id: number;
    folder?: string;
    emptyFolder?: boolean;
    kind?: FileKind;
    origin?: string | null;
    discardedAt?: string | null;
    name: string;
    dir: string;
    tags: {
        artist: string | null;
        title: string | null;
        album: string | null;
        embedded_lyrics?: boolean;
        embedded_cover?: boolean | null;
    };
    audio: {
        format: string | null;
        bit_depth: number | null;
        sample_rate: number | null;
        bitrate: number | null;
        quality_class?: string | null;
        duration_s: number | null;
        duration_suspect?: boolean;
        bytes: number | null;
        hash: string | null;
    };
    lyric: {
        id: number | null;
        state: string | null;
        on_disk: boolean;
        accepted_invalid?: boolean;
    };
    reason: {
        code: string;
        detail?: string | null;
    };
}
const DISCARD_REASONS: Record<string, string> = {
    replaced: 'replaced by a new lyric',
    format_changed: 'the lyric changed format, plain ↔ synced',
    instrumental: 'the track became instrumental',
    removed: 'lyric removed',
    orphan: 'its audio is gone',
    loose: 'loose file, no audio claims it',
    deleted: 'deleted from your collection',
    hygiene: 'set aside by Library hygiene',
    review: 'set aside when comparing the .lrc',
    foreign_txt: 'unknown .txt replaced in Problem files',
};
export function binLabel(code: string, detail?: string | null): string {
    if (code === 'put_there_by_hand')
        return 'put there by hand — no origin to restore to';
    if (detail && Object.hasOwn(DISCARD_REASONS, detail))
        return DISCARD_REASONS[detail];
    return 'not recorded';
}
export function lyricStateLabel(lyric: CollectionFile['lyric']): string {
    if (lyric.state)
        return statusLabel(lyric.state);
    return lyric.on_disk ? 'on disk' : 'none';
}
export interface LyricBreakdown {
    synced: number;
    plain: number;
    instrumental: number;
    none: number;
}
const BUCKETS: Record<string, string> = {
    synced: 'synced',
    resolved_via_work: 'synced',
    plain: 'plain',
    instrumental: 'instrumental',
    instrumental_confirmed: 'instrumental',
};
export function lyricBucket(state: string | null | undefined): string {
    return (state && BUCKETS[state]) || 'none';
}
export interface FileList {
    total: number;
    limit: number;
    offset: number;
    items: CollectionFile[];
    lyrics: LyricBreakdown;
    initials?: string[];
}
export interface BatchResult {
    moved?: {
        id: string;
        to: string;
    }[];
    discarded?: {
        id: string;
        to: string;
    }[];
    restored?: {
        id: string;
        to: string;
    }[];
    refused?: {
        id: string;
        reason: string;
    }[];
    unknown_ids?: number[];
}

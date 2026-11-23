import type { RestartState } from '../services/reinicio';
export interface Page<T> {
    total: number;
    limit: number;
    offset: number;
    items: T[];
}
export interface SetupStatus {
    pending: ('lidarr' | 'music')[];
    closed: boolean;
    find_lyrics_decided: boolean;
    first_step: number | null;
}
export interface Health {
    configured: boolean;
    degraded: boolean;
    version: string;
    timezone: string;
    instance_name: string;
    time_format?: '24h' | '12h';
    relative_dates?: boolean;
    show_hidden?: boolean;
    recycle_enabled?: boolean;
    running_tasks: string[];
    action_timeout_ms: number;
    counts: {
        uncataloged: number;
        review: number;
        messages: number;
        problems: number;
        empty_folders: number;
        messages_level: 'info' | 'warning' | 'error' | null;
    };
    circuits: Record<string, Circuit>;
}
export interface Circuit {
    state: 'closed' | 'open' | 'half_open';
    consecutive_failures: number;
    rate_limited: number;
    seconds_until_probe: number;
    last_failure: string | null;
}
export interface ArtistSummary {
    id: number;
    name: string;
    monitored: boolean;
    images: unknown;
    files_total: number;
    files_with_lyrics: number;
    coverage_pct: number;
    lyrics_expected_on_disk: number;
    lyrics_written: number;
    written_pct: number;
    lyrics_possible: number;
    lyrics_note: string;
    lyrics_detail: string;
    synced: number;
    plain: number;
    instrumental: number;
    needs_review: number;
    albums_total: number;
    catalog_tracks_total: number;
    catalog_tracks_with_file: number;
    completeness_pct: number;
}
export interface Task {
    name: string;
    description: string;
    summary: string;
    interval_seconds: number | null;
    cron: string | null;
    last_run_at: string | null;
    last_finished_at: string | null;
    last_status: string | null;
    last_message: string | null;
    last_detail: Record<string, unknown> | null;
    running: boolean;
    next_run_at: string | null;
    enabled: boolean;
    allowed_by_environment: boolean;
    manual_only: boolean;
    internal: boolean;
    waiting_for?: 'lidarr' | 'music' | null;
    undecided?: boolean;
    parent: string | null;
    process: string;
    every_days: number | null;
    can_run: boolean;
    setting_key: string | null;
    progress: TaskProgress | null;
}
export interface TaskProgress {
    phase: string;
    current: number;
    total: number | null;
    percent: number | null;
    detail: string;
    step: number;
    steps: number;
}
export interface SystemMessage {
    id: number;
    key: string;
    level: 'info' | 'warning' | 'error';
    detail: Record<string, unknown> | null;
    since: string;
    last_seen: string;
    read_at: string | null;
    occurrences: number;
}
export interface LogListing {
    directory: string;
    max_bytes: number;
    max_bytes_human: string;
    backup_count: number;
    level: string;
    levels: string[];
    level_guide: Record<string, {
        short: string;
        full: string;
    }>;
    elevated_minutes: number;
    quiet_every_minutes: number;
    items: LogFile[];
}
export interface LogFile {
    name: string;
    size: number;
    size_human: string;
    modified: string;
    current: boolean;
}
export interface LogContent {
    name: string;
    size: number;
    lines: number;
    matched: number;
    limit: number;
    offset: number;
    items: LogLine[];
}
export interface LogLine {
    timestamp: string;
    level: string;
    component: string;
    message: string;
}
export type Settings = Record<string, unknown> & {
    accent: 'turquoise' | 'coral';
    lidarr_url: string;
    lidarr_api_key: string;
    webhook_token: string;
};
export type HostConfig = Record<string, unknown> & {
    log_level: string;
    api_key: string;
    config_xml: string;
    restart?: RestartState;
};
export interface SearchResults {
    query: string;
    too_short: boolean;
    artists: {
        id: number;
        name: string;
    }[];
    albums: {
        id: number;
        title: string;
        year: number | null;
        artist_id: number | null;
        artist: string | null;
    }[];
    tracks: {
        id: number;
        title: string;
        album_id: number | null;
        album: string | null;
        artist_id: number | null;
        artist: string | null;
    }[];
    uncataloged: {
        id: number;
        path: string;
        tag_artist: string | null;
        tag_title: string | null;
    }[];
}

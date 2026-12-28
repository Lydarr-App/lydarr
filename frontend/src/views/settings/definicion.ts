export type Control = {
    kind: 'text';
    placeholder?: string;
} | {
    kind: 'secret';
} | {
    kind: 'password';
    removable?: boolean;
} | {
    kind: 'number';
    min?: number;
    max?: number;
    step?: number;
    unit?: string;
} | {
    kind: 'toggle';
} | {
    kind: 'locked';
    note: string;
} | {
    kind: 'fixed';
} | {
    kind: 'elsewhere';
    view: 'tasks' | 'logs';
    text: string;
    showValue?: boolean;
} | {
    kind: 'choice';
    options: {
        value: string;
        label: string;
    }[];
} | {
    kind: 'list';
    placeholder?: string;
} | {
    kind: 'lrclib-servers';
} | {
    kind: 'recycle-switch';
} | {
    kind: 'artist-aliases';
} | {
    kind: 'kept-names';
} | {
    kind: 'accent';
} | {
    kind: 'timezone';
} | {
    kind: 'cron';
} | {
    kind: 'folder';
    relative?: boolean;
    scope?: 'library' | 'system';
} | {
    kind: 'reveal';
} | {
    kind: 'megabytes';
    min?: number;
    max?: number;
} | {
    kind: 'minutes';
    min?: number;
    max?: number;
};
export interface Row {
    hidden?: boolean;
    internal?: boolean;
    key: string;
    label: string;
    note?: string;
    control: Control;
    enabledBy?: string;
    warn?: 'host-names' | 'credential' | 'bind-address' | 'unreadable-extensions';
    restart?: true;
}
interface Section {
    title: string;
    rows: Row[];
}
interface Subpage {
    hidden?: boolean;
    internal?: boolean;
    key: string;
    title: string;
    description: string;
    sections: Section[];
}
export function settingLabel(key: string): string {
    for (const subpage of SUBPAGES)
        for (const section of subpage.sections)
            for (const row of section.rows)
                if (row.key === key)
                    return row.label;
    return key;
}
export function settingRow(key: string): Row {
    for (const subpage of SUBPAGES)
        for (const section of subpage.sections)
            for (const row of section.rows)
                if (row.key === key)
                    return row;
    throw new Error(`No setting row for ${key}`);
}
export const SUBPAGES: Subpage[] = [
    {
        key: 'general',
        title: 'General',
        description: "host, security, logging and backups — Lydarr's own configuration",
        sections: [
            {
                title: 'Host',
                rows: [
                    {
                        key: 'instance_name',
                        label: 'Instance name',
                        note: 'The name on the browser tab. If you run more than one Lydarr, give each a unique name.',
                        control: { kind: 'text', placeholder: 'Lydarr' },
                    },
                    {
                        key: 'port',
                        label: 'Port',
                        note: "The port Lydarr listens on inside its container. The one you open in the browser can differ: the docker-compose port mapping points from it to this one.",
                        control: { kind: 'number', min: 1, max: 65535 },
                        restart: true,
                    },
                    {
                        key: 'bind_address',
                        label: 'Bind address',
                        note: '* listens on every interface, and is what goes inside a container. Otherwise, an IP address of this machine.',
                        control: { kind: 'text', placeholder: '*' },
                        warn: 'bind-address',
                        restart: true,
                    },
                    {
                        key: 'url_base',
                        label: 'URL base',
                        note: 'Only behind a reverse proxy that serves Lydarr under a path, like /lydarr. Empty for the root.',
                        control: { kind: 'text', placeholder: '/lydarr' },
                        restart: true,
                    },
                ],
            },
            {
                title: 'Security',
                rows: [
                    {
                        key: 'auth_method',
                        label: 'Authentication Required',
                        note: 'For the web interface only; the API always needs its key.',
                        control: {
                            kind: 'choice',
                            options: [
                                { value: 'except_local', label: 'Except on your networks' },
                                { value: 'always', label: 'Always' },
                            ],
                        },
                    },
                    {
                        key: 'auth_username',
                        label: 'Username',
                        note: 'Only used when authentication is required.',
                        control: { kind: 'text' },
                    },
                    {
                        key: 'auth_password',
                        label: 'Password',
                        note: 'Leave empty to keep the current one. Changing it does not change the API key: if someone you want out had access, press Regenerate on the API key too.',
                        control: { kind: 'password', removable: true },
                    },
                    {
                        key: 'auth_password_confirm',
                        label: 'Confirm password',
                        note: 'Type it again: a typo would lock you out.',
                        control: { kind: 'password' },
                    },
                    {
                        key: 'local_networks',
                        label: 'Your networks',
                        note: 'Addresses let in without a password, separated by commas, like 192.168.1.0/24, 192.168.2.0/24. Empty means any private address.',
                        control: { kind: 'list', placeholder: '192.168.1.0/24, 192.168.2.0/24' },
                    },
                    {
                        key: 'trusted_hosts',
                        label: 'Host names',
                        note: 'The names you use to reach Lydarr — your domain or DDNS name if you open it to the internet. Left empty, a malicious website opened from your network can take control of Lydarr through your browser; this is a weakness of browsers, not of Lydarr, and this list is how Lydarr closes it. If you only use the IP address, write any name — lydarr is fine. IP addresses and localhost always work.',
                        control: { kind: 'list', placeholder: 'lydarr.casa' },
                        warn: 'host-names',
                    },
                    {
                        key: 'api_key',
                        label: 'API key',
                        note: 'Used by other apps to talk to Lydarr. Never written to the log. If Lydarr was open on your network without a password, regenerate it when you turn sign-in on: anyone there could read it, and it does not expire.',
                        control: { kind: 'reveal' },
                    },
                    {
                        key: 'webhook_token',
                        label: 'Webhook token',
                        note: 'What Lidarr sends so Lydarr knows an event really came from it. Different from the API key: it can only tell Lydarr that something changed. Never written to the log.',
                        control: { kind: 'reveal' },
                    },
                ],
            },
            {
                title: 'LRCLIB-compatible API',
                rows: [
                    {
                        key: 'lrclib_api_requires_key',
                        label: 'Ask players for the API key',
                        note: 'Players send it in the URL, as ?api_key=. Off, anyone who can reach Lydarr can read lyrics through it.',
                        control: { kind: 'toggle' },
                    },
                    {
                        key: 'lrclib_api_forwards',
                        internal: true,
                        label: 'Ask LRCLIB for what Lydarr does not have',
                        note: 'Off, players only get the lyrics already in Lydarr.',
                        control: { kind: 'toggle' },
                    },
                ],
            },
            {
                title: 'Outgoing connections',
                rows: [
                    {
                        key: 'verify_certificates',
                        label: 'Verify certificates',
                        note: 'Checks that HTTPS services are who they say they are. Turn it off only if your Lidarr uses a self-signed certificate.',
                        control: { kind: 'toggle' },
                    },
                    {
                        key: 'outbound_proxy',
                        label: 'Proxy',
                        note: 'Only if your network does not let Lydarr out directly. Used for every outgoing connection: Lidarr, LRCLIB, Plex, cover images and the update check.',
                        control: { kind: 'text', placeholder: 'http://user:pass@proxy:3128' },
                    },
                ],
            },
            {
                title: 'Logging',
                rows: [
                    {
                        key: 'log_level',
                        label: 'Detail level',
                        note: 'See Logs to set it.',
                        control: { kind: 'elsewhere', view: 'logs', text: 'Logs', showValue: true },
                    },
                    {
                        key: 'log_max_bytes',
                        label: 'Size per file',
                        note: 'A new file starts when the current one reaches this size.',
                        control: { kind: 'megabytes', min: 1, max: 500 },
                    },
                    {
                        key: 'log_backup_count',
                        label: 'Files kept',
                        note: 'Older files beyond this are deleted.',
                        control: { kind: 'number', min: 1, max: 100 },
                    },
                    {
                        key: 'log_to_console',
                        label: 'Also print to the container output',
                        note: 'Useful when Lydarr will not start and the interface is unreachable.',
                        control: { kind: 'toggle' },
                    },
                    {
                        key: '',
                        label: 'Secret masking in the log',
                        note: 'Anything that looks like a key is masked before it is written.',
                        control: { kind: 'locked', note: 'always on' },
                    },
                ],
            },
            {
                title: 'Backups and how long things are kept',
                rows: [
                    {
                        key: '',
                        label: 'How often to back up',
                        control: { kind: 'elsewhere', view: 'tasks', text: 'When: Tasks › Database backup' },
                    },
                    {
                        key: 'backup_retention_days',
                        label: 'Keep backups for',
                        note: 'Older backups are deleted.',
                        control: { kind: 'number', min: 1, unit: 'days' },
                    },
                    {
                        key: 'action_log_retention_days',
                        label: 'Keep the action history for',
                        note: 'What you see in History. Older entries are deleted.',
                        control: { kind: 'number', min: 1, unit: 'days' },
                    },
                    {
                        key: 'history_retention_days',
                        label: 'Keep records of deleted items for',
                        note: 'Lets a file that comes back be recognised as the same one.',
                        control: { kind: 'number', min: 1, unit: 'days' },
                    },
                    {
                        key: 'webhook_runs_retention_days',
                        internal: true,
                        label: 'Keep webhook results',
                        note: 'how long API & webhooks remembers what Lydarr did with each event from Lidarr',
                        control: { kind: 'number', min: 1, max: 3650, unit: 'days' },
                    },
                    {
                        key: 'webhook_window_s',
                        internal: true,
                        label: 'Webhook grouping window',
                        note: 'how long an artist must go without events from Lidarr before Lydarr acts on them',
                        control: { kind: 'number', min: 5, max: 3600, unit: 'seconds' },
                    },
                    {
                        key: 'webhook_avalanche_artists',
                        internal: true,
                        label: 'Webhook avalanche threshold',
                        note: 'more artists than this waiting at once means a bulk change in Lidarr: Lydarr waits and runs one full sync instead',
                        control: { kind: 'number', min: 2, max: 10000, unit: 'artists' },
                    },
                    {
                        key: 'webhook_calm_s',
                        internal: true,
                        label: 'Webhook calm period',
                        note: 'during a bulk change, how long without events before the full sync starts',
                        control: { kind: 'number', min: 30, max: 86400, unit: 'seconds' },
                    },
                    {
                        key: 'webhook_full_sync_min_interval_s',
                        internal: true,
                        label: 'Webhook full sync limit',
                        note: 'the shortest time between two full syncs started by Lidarr events',
                        control: { kind: 'number', min: 300, max: 86400, unit: 'seconds' },
                    },
                ],
            },
            {
                title: 'Updates',
                rows: [
                    {
                        key: '',
                        label: 'Check for new versions',
                        note: 'Lydarr only tells you; updating means pulling a new image.',
                        control: { kind: 'elsewhere', view: 'tasks', text: 'On, off and when: Tasks › Check for updates' },
                    },
                ],
            },
        ],
    },
    {
        key: 'ui',
        title: 'UI',
        description: 'style and defaults for the interface',
        sections: [
            {
                title: 'Style',
                rows: [
                    {
                        key: 'accent',
                        label: 'Accent',
                        note: 'Applies straight away, across the whole interface.',
                        control: { kind: 'accent' },
                    },
                ],
            },
            {
                title: 'Dates & times',
                rows: [
                    {
                        key: '',
                        label: 'Time zone',
                        note: 'Set by TZ in your container.',
                        control: { kind: 'timezone' },
                    },
                    {
                        key: 'time_format',
                        label: 'Time format',
                        note: 'Only how times are shown; everything is stored in UTC.',
                        control: {
                            kind: 'choice',
                            options: [
                                { value: '24h', label: '24 hour' },
                                { value: '12h', label: '12 hour' },
                            ],
                        },
                    },
                    {
                        key: 'relative_dates',
                        label: 'Show relative dates',
                        note: 'Shows "12 min ago" and "yesterday" for recent events, and the date for older ones.',
                        control: { kind: 'toggle' },
                    },
                ],
            },
            {
                title: 'Albums',
                rows: [
                    {
                        key: 'catalog_duration_tolerance_s',
                        label: 'Flag duration differences over',
                        note: "In an album, a track is marked when its file and Lidarr differ in length by more than this. Only a marker: Lydarr always uses the file's length.",
                        control: { kind: 'number', min: 0, max: 120, step: 0.5, unit: 'seconds' },
                    },
                ],
            },
            {
                title: 'Defaults',
                rows: [
                    {
                        key: 'page_size_default',
                        label: 'Rows per page',
                        control: { kind: 'number', min: 1 },
                    },
                    {
                        key: 'artists_page_size',
                        label: 'Artists per page',
                        note: 'Artists shows this many cards before it pages. The other long lists use Rows per page; a few compact lists keep a fixed size.',
                        control: { kind: 'number', min: 1 },
                    },
                    {
                        key: 'page_size_max',
                        label: 'Maximum rows per page',
                        note: 'The most any list or API call returns at once; Rows per page and Artists per page cannot go over it. It keeps one request from asking for the whole library.',
                        control: { kind: 'number', min: 1 },
                    },
                ],
            },
        ],
    },
    {
        key: 'lidarr',
        title: 'Lidarr',
        description: 'the connection everything else depends on',
        sections: [
            {
                title: 'Connection',
                rows: [
                    {
                        key: 'lidarr_url',
                        label: 'URL',
                        note: 'The address Lydarr uses to reach Lidarr. Inside Docker, the container name and its internal port: http://lidarr:8686.',
                        control: { kind: 'text', placeholder: 'http://lidarr:8686' },
                    },
                    {
                        key: 'lidarr_api_key',
                        label: 'API key',
                        note: 'Found in Lidarr, under Settings → General → Security.',
                        control: { kind: 'password' },
                        warn: 'credential',
                    },
                    {
                        key: 'lidarr_timeout_s',
                        label: 'Timeout',
                        note: 'How long to wait for Lidarr to answer before giving up.',
                        control: { kind: 'number', min: 1, step: 1, unit: 'seconds' },
                    },
                    {
                        key: 'lidarr_retries',
                        label: 'Retries',
                        note: 'How many times to retry when Lidarr does not answer or fails, waiting longer each time. A rejected API key is not retried.',
                        control: { kind: 'number', min: 0 },
                    },
                    {
                        key: 'sync_incomplete_red_after_h',
                        label: 'Unfinished sync turns red after',
                        note: 'A sync that keeps stopping halfway is a warning at first; after this long its message turns into an error, so it stands out in Messages.',
                        control: { kind: 'number', min: 1, step: 1, unit: 'hours' },
                    },
                ],
            },
        ],
    },
    {
        key: 'library',
        title: 'Library',
        description: 'what gets scanned, how, and the guards that stop it',
        sections: [
            {
                title: 'Recycle bin',
                rows: [
                    {
                        key: 'recycle_enabled',
                        label: 'Recycle bin',
                        note: 'On, what Lydarr removes waits in the recycle bin until you decide. Off, it is deleted for good, audio and lyric files alike. Turning it off deletes what is in it.',
                        control: { kind: 'recycle-switch' },
                    },
                    {
                        key: 'recycle_folder_name',
                        enabledBy: 'recycle_enabled',
                        label: 'Folder',
                        note: 'Files Lydarr sets aside go here, inside your own collection, and stay until you decide, in My Own Collection › Recycle bin. Without a collection, Lydarr uses a hidden .lydarr-recycle folder in each Lidarr root folder instead. Changing the name does not move what is already there.',
                        control: { kind: 'folder', relative: true },
                    },
                    {
                        key: 'discarded_notice_days',
                        enabledBy: 'recycle_enabled',
                        label: 'Recycle bin notice',
                        note: 'How long a file waits in the recycle bin before Lydarr reminds you of it. The scheduled cleanup normally empties it first, so the reminder is there for when that cleanup is not running.',
                        control: { kind: 'number', min: 1, max: 3650, step: 1, unit: 'days' },
                    },
                ],
            },
            {
                title: 'Scanning',
                rows: [
                    {
                        key: 'audio_extensions',
                        label: 'Audio extensions',
                        note: 'Files with these extensions are scanned.',
                        control: { kind: 'list', placeholder: 'flac, mp3, m4a' },
                        warn: 'unreadable-extensions',
                    },
                    {
                        key: 'excluded_folders',
                        label: 'Excluded folders',
                        note: 'Folders with these names are skipped. Both recycle folders are always skipped.',
                        control: { kind: 'list' },
                    },
                    {
                        key: 'hygiene_kept_names',
                        label: 'Kept next to music',
                        note: 'Files with these names are left alone by Library hygiene when there is music in the folder — the folder.jpg your Plex reads, for example. A folder without music still lists them. Names are added with Keep.',
                        control: { kind: 'kept-names' },
                    },
                    {
                        key: 'scan_workers',
                        label: 'Parallel readers',
                        note: 'the hash reads the whole file, so over a network share parallelism helps a lot — overdoing it saturates the link',
                        control: { kind: 'number', min: 1, max: 8 },
                    },
                    {
                        key: 'cover_max_size_kb',
                        label: 'Largest cover shown',
                        note: 'covers embedded in your files, or from Lidarr, larger than this are not shown in Lydarr, and the log says so. Your files are never touched. High-resolution covers often pass 4 MB',
                        control: { kind: 'number', min: 1, max: 65536, unit: 'KB' },
                    },
                    {
                        key: 'scan_commit_batch_size',
                        internal: true,
                        label: 'Commit batch',
                        note: 'one commit per file would be very slow over 6,000; a single one would hold the database locked for the whole scan',
                        control: { kind: 'number', min: 1 },
                    },
                    {
                        key: 'remove_empty_folders',
                        label: 'Remove empty folders on scan',
                        note: "Removes the empty folders a scan finds, in Lidarr's root folders and your own, without asking. Off: they are listed in Empty folders.",
                        control: { kind: 'toggle' },
                    },
                ],
            },
            {
                title: 'Audio reading',
                rows: [
                    {
                        key: 'ffmpeg_path',
                        label: 'ffmpeg',
                        note: "Reads each file's audio to identify it, measure its real length and extract its cover.",
                        control: { kind: 'fixed' },
                    },
                    {
                        key: 'ffprobe_path',
                        label: 'ffprobe',
                        note: "Reads each file's tags, format and bitrate.",
                        control: { kind: 'fixed' },
                    },
                    {
                        key: 'audio_hash_timeout_s',
                        label: 'Hash timeout',
                        note: 'the audio-stream hash reads the entire file',
                        control: { kind: 'number', min: 30, max: 3600, unit: 'seconds' },
                    },
                    {
                        key: 'mtime_tolerance_s',
                        internal: true,
                        label: 'mtime tolerance',
                        note: 'absorbs the different timestamp resolution between filesystems without letting a real rewrite through',
                        control: { kind: 'number', min: 0, step: 0.5, unit: 'seconds' },
                    },
                ],
            },
            {
                title: 'Browser playback',
                rows: [
                    {
                        key: 'transcode_opus_max_kbps',
                        internal: true,
                        label: 'Opus bitrate cap',
                        note: 'lossy files the browser cannot play are converted to Opus at this bitrate, or at the original one if it is lower',
                        control: { kind: 'number', min: 32, max: 512, unit: 'kbps' },
                    },
                    {
                        key: 'transcode_max_copies',
                        internal: true,
                        label: 'Copies at once',
                        note: 'converted copies that can exist at the same time, waiting, converting or being listened to; one converts at a time',
                        control: { kind: 'number', min: 1, max: 50 },
                    },
                    {
                        key: 'transcode_timeout_s',
                        internal: true,
                        label: 'Conversion timeout',
                        note: 'a one-hour WMA mix takes about a minute',
                        control: { kind: 'number', min: 30, max: 7200, unit: 'seconds' },
                    },
                    {
                        key: 'transcode_lease_s',
                        internal: true,
                        label: 'Copy kept without the player',
                        note: 'a converted copy nobody is listening to is deleted after this long; the player renews it every minute',
                        control: { kind: 'number', min: 60, max: 86400, unit: 'seconds' },
                    },
                ],
            },
            {
                title: 'Guards',
                rows: [
                    {
                        key: 'missing_files_alarm_pct',
                        label: 'Missing files alarm',
                        note: 'Above this share of missing files, a full scan marks nothing: it looks like a downed disk. Raise it if you removed that much on purpose.',
                        control: { kind: 'number', min: 0, max: 100, step: 0.5, unit: 'percent' },
                    },
                    {
                        key: 'missing_scans_before_recycle',
                        internal: true,
                        label: 'Scans before recycling a lyric',
                        note: 'a missing file keeps its lyric file until this many scans have looked and not found it. Scans, not days: what confirms an absence is looking again.',
                        control: { kind: 'number', min: 1, max: 10, step: 1, unit: 'complete scans' },
                    },
                    {
                        key: 'path_migration_confirm_pct',
                        internal: true,
                        label: 'Path migration confirmation',
                        note: 'moving a few files is Lidarr renaming an album; moving half the library is you moving the library',
                        control: { kind: 'number', min: 0, max: 100, step: 0.5, unit: 'percent' },
                    },
                    {
                        key: 'catalog_shrink_confirm_pct',
                        internal: true,
                        label: 'Catalogue shrink confirmation',
                        note: 'Above this, artists Lidarr stopped reporting are kept for the grace period below. A Lidarr rebuilt from scratch reports its catalogue in pieces for hours.',
                        control: { kind: 'number', min: 0, max: 99.9, step: 0.5, unit: 'percent' },
                    },
                    {
                        key: 'catalog_shrink_grace_hours',
                        internal: true,
                        label: 'Catalogue shrink grace',
                        note: 'how long an artist may be missing before a massive shrink retires it. This is what tells a Lidarr that is still importing from a real deletion.',
                        control: { kind: 'number', min: 1, unit: 'hours' },
                    },
                    {
                        key: 'reconcile_freshness_hours',
                        internal: true,
                        label: 'Data freshness',
                        note: 'older than this, reconciliation still runs but warns',
                        control: { kind: 'number', min: 1, unit: 'hours' },
                    },
                ],
            },
        ],
    },
    {
        key: 'matching',
        title: 'Matching',
        description: 'what gets searched and when, the thresholds, and what can never be turned off',
        sections: [
            {
                title: 'Lyrics search',
                rows: [
                    {
                        key: 'lyrics_enabled_stages',
                        hidden: true,
                        label: 'Active stages',
                        note: 'stage 4 searches by title alone and has an 87% measured error rate: it can be enabled, but it only feeds the review queue and never writes',
                        control: { kind: 'list', placeholder: '1, 2, 3' },
                    },
                    {
                        key: 'skip_when_lrc_exists',
                        internal: true,
                        label: 'Skip when the .lrc is already there',
                        note: "a file with a .lrc that Lydarr doesn't know yet is not looked up on LRCLIB: that .lrc is imported instead. Lyrics already in Lydarr follow their retry schedule, so a plain one is still upgraded to synced",
                        control: { kind: 'toggle' },
                    },
                    {
                        key: 'search_own_collection',
                        label: 'Search lyrics for My Own Collection',
                        note: "off: your own folders only get lyrics by hand, from My Own Collection. Files in Lidarr's folders that Lidarr doesn't know never get lyrics — move them into your collection first",
                        control: { kind: 'toggle' },
                    },
                    {
                        key: 'lyrics_retry_days',
                        label: 'Retry what was not found',
                        note: "how long to wait before asking LRCLIB again for a song it didn't have, or that looked instrumental. LRCLIB keeps growing, so what is missing today may appear later",
                        control: { kind: 'number', min: 1, unit: 'days' },
                    },
                    {
                        key: 'upgrade_plain_to_synced',
                        label: 'Upgrade plain to synced',
                        note: 'the synced version is a strict superset of the plain one, so the upgrade is never a loss',
                        control: { kind: 'toggle' },
                    },
                    {
                        key: 'plain_upgrade_retry_days',
                        label: 'Upgrade cadence',
                        note: 'how long to wait before asking LRCLIB again whether a plain lyric now has a synced version. Slower on purpose: you already have the lyric, so a monthly check is enough',
                        control: { kind: 'number', min: 1, unit: 'days' },
                    },
                ],
            },
            {
                title: 'Artist aliases',
                rows: [
                    {
                        key: '',
                        label: 'Other names of artists',
                        note: "when LRCLIB has nothing under the artist the file tag says, Lydarr tries these names too. The title is checked the same way, and what is found is kept under the tag's artist",
                        control: { kind: 'artist-aliases' },
                    },
                    {
                        key: 'artist_aliases_max',
                        label: 'Most aliases per artist',
                        note: 'each alias repeats the search for every song of that artist without lyrics, so a long list makes every pass longer',
                        control: { kind: 'number', min: 1, max: 100, step: 1, unit: 'names' },
                    },
                    {
                        key: 'alias_hint_min_songs',
                        hidden: true,
                        label: 'Songs missing before suggesting',
                        note: 'an artist’s page offers to look for another name only with at least this many songs not found',
                        control: { kind: 'number', min: 2, max: 1000, step: 1, unit: 'songs' },
                    },
                    {
                        key: 'alias_hint_min_pct',
                        hidden: true,
                        label: 'Share missing before suggesting',
                        note: 'and only when they are at least this share of the songs already searched',
                        control: { kind: 'number', min: 0, max: 100, step: 1, unit: '%' },
                    },
                    {
                        key: 'alias_lookup_songs_max',
                        hidden: true,
                        label: 'Songs asked when looking',
                        note: 'each one is a request to every LRCLIB server',
                        control: { kind: 'number', min: 2, max: 100, step: 1, unit: 'songs' },
                    },
                ],
            },
            {
                title: 'Thresholds',
                rows: [
                    {
                        key: 'title_similarity_threshold',
                        label: 'Title similarity',
                        note: 'how alike a title from LRCLIB must be to yours to accept its lyrics, from 0 to 1. Only for long titles: short ones must match exactly',
                        control: { kind: 'number', min: 0, max: 1, step: 0.01 },
                    },
                    {
                        key: 'title_min_length_for_similarity',
                        label: 'Minimum length for similarity',
                        note: 'titles shorter than this must match exactly; longer ones use Title similarity. Counted without accents or punctuation. This keeps Dreamer from matching Daydreamer, and Cars from matching Cars 2',
                        control: { kind: 'number', min: 1, unit: 'characters' },
                    },
                    {
                        key: 'artist_min_match_length',
                        label: 'Minimum artist length',
                        note: 'artists match when one name contains the other as whole words — Soraya and Soraya Arnelas. If the shorter name has fewer characters than this, they must match exactly',
                        control: { kind: 'number', min: 1, unit: 'characters' },
                    },
                    {
                        key: 'lyrics_reuse_tolerance_s',
                        label: 'Synced lyric tolerance',
                        note: "how much a synced lyric's length may differ from your file's and still be used: when picking among LRCLIB's search results, and when two files of the same song share one. Beyond it, a search falls back to the plain lyric, while a synced lyric already shared is kept and flagged for review. Two seconds is what LRCLIB itself allows",
                        control: { kind: 'number', min: 0, max: 30, step: 0.5, unit: 'seconds' },
                    },
                    {
                        key: 'lyrics_ends_early_pct',
                        label: 'Synced lyric ends early',
                        note: "a synced lyric whose last sung line comes before this share of your file goes to Lyrics Review, to decide by listening: it may be from a shorter version, or a mix with a long instrumental ending. Zero turns it off",
                        control: { kind: 'number', min: 0, max: 90, unit: 'percent' },
                    },
                ],
            },
            {
                title: 'LRCLIB',
                rows: [
                    {
                        key: 'lrclib_mirrors',
                        label: 'Servers',
                        note: 'where Lydarr asks for lyrics, in this order: up to two servers of your own, then lrclib.net',
                        control: { kind: 'lrclib-servers' },
                    },
                    {
                        key: 'lrclib_request_delay_ms',
                        label: 'Delay between requests',
                        note: 'pause between two requests to LRCLIB. Their documentation asks for 200 to 500 ms; below 200 is not allowed, because it can get Lydarr blocked',
                        control: { kind: 'number', min: 200, max: 10000, unit: 'milliseconds' },
                    },
                    {
                        key: 'lrclib_timeout_s',
                        label: 'Timeout',
                        note: "how long to wait for LRCLIB to answer before giving up on that request. Generous on purpose: when it doesn't have a lyric, it may look elsewhere before answering",
                        control: { kind: 'number', min: 1, max: 300, unit: 'seconds' },
                    },
                    {
                        key: 'lrclib_connect_timeout_s',
                        label: 'Connect timeout',
                        note: "how long to wait for a server to accept the connection. A server that doesn't accept it won't answer either, so this stays short and the next server is asked",
                        control: { kind: 'number', min: 1, max: 120, unit: 'seconds' },
                    },
                    {
                        key: 'lrclib_max_retry_after_s',
                        label: 'Retry-After ceiling',
                        note: 'if LRCLIB asks Lydarr to wait longer than this before asking again, the search stops and is left for the next run instead of waiting',
                        control: { kind: 'number', min: 1, max: 3600, unit: 'seconds' },
                    },
                    {
                        key: 'circuit_failure_threshold',
                        internal: true,
                        label: 'Circuit failure threshold',
                        note: 'consecutive failures before pausing queries. An HTTP 429 does not count: it is rate limiting, not an outage.',
                        control: { kind: 'number', min: 1, max: 100 },
                    },
                    {
                        key: 'lidarr_circuit_failure_threshold',
                        internal: true,
                        label: 'Lidarr failure threshold',
                        note: 'consecutive failed polls before Lydarr reports Lidarr as down',
                        control: { kind: 'number', min: 1, max: 100 },
                    },
                    {
                        key: 'circuit_probe_interval_s',
                        internal: true,
                        label: 'Probe interval',
                        note: 'while a service is down, how often Lydarr checks whether it is back',
                        control: { kind: 'number', min: 5, max: 3600, unit: 'seconds' },
                    },
                    {
                        key: 'lyric_max_size_kb',
                        internal: true,
                        label: 'Largest lyric accepted',
                        note: 'a lyric from LRCLIB larger than this is discarded, and the log says so; one sent to the API is refused. Lyric files on disk have their own limit, under Writing → Lyric file checks',
                        control: { kind: 'number', min: 1, max: 1024, unit: 'KB' },
                    },
                    {
                        key: 'lrclib_name_max_chars',
                        internal: true,
                        label: 'Longest name from LRCLIB',
                        note: 'an LRCLIB entry with an artist, album or title longer than this is discarded as a broken answer, and the log says so',
                        control: { kind: 'number', min: 64, max: 65536, unit: 'characters' },
                    },
                ],
            },
        ],
    },
    {
        key: 'writing',
        title: 'Writing',
        description: 'the only process that writes into your library',
        sections: [
            {
                title: 'Files',
                rows: [
                    {
                        key: 'lrc_by_tag',
                        internal: true,
                        label: '[by:] tag',
                        note: 'empty means the source of the lyric, which is the honest value: if it came from LRCLIB the work is a contributor’s, not yours',
                        control: { kind: 'text', placeholder: 'source of the lyric' },
                    },
                    {
                        key: 'embedded_lyrics',
                        label: 'Embedded lyrics',
                        note: "the lyric some files carry inside them. Keep leaves it alone; Remove takes it out; Replace puts Lydarr's lyric there instead. Both only act where Lydarr has the lyric, except on junk — a web address, a few stray characters — which they always clean. Saving either one asks, with the count, whether it also applies to the files you already have. APE files, and files hard-linked to another copy, are never changed",
                        control: {
                            kind: 'choice',
                            options: [
                                { value: 'keep', label: 'Keep' },
                                { value: 'remove', label: 'Remove' },
                                { value: 'replace', label: "Replace with Lydarr's" },
                            ],
                        },
                    },
                    {
                        key: 'embedded_lyrics_min_chars',
                        internal: true,
                        label: 'Shortest embedded lyric',
                        note: 'an embedded lyric shorter than this is junk, and Remove and Replace clean it',
                        control: { kind: 'number', min: 1, max: 1000, unit: 'characters' },
                    },
                ],
            },
            {
                title: 'Overwriting',
                rows: [
                    {
                        key: 'external_edit_policy',
                        label: 'Edited with another tool',
                        note: "when you edit a .lrc or .txt with another program. Protect: your file wins, and Lydarr keeps it as a hand-made lyric. Rewrite: Lydarr's copy wins, and yours goes to the recycle bin, or is deleted if the recycle bin is off",
                        control: {
                            kind: 'choice',
                            options: [
                                { value: 'protect', label: 'Protect it' },
                                { value: 'sync', label: 'Rewrite from the database' },
                            ],
                        },
                    },
                ],
            },
            {
                title: 'Lyric file checks',
                rows: [
                    {
                        key: 'lrc_duration_tolerance_s',
                        label: 'Duration tolerance',
                        note: 'a .lrc whose last line comes more than this after the song ends is flagged: it is probably for another version of the song',
                        control: { kind: 'number', min: 0, max: 120, step: 0.5, unit: 'seconds' },
                    },
                    {
                        key: 'lrc_max_lines_per_minute',
                        label: 'Maximum line density',
                        note: 'a .lrc with more lines per minute than this is flagged as broken. Even the fastest rap stays around forty',
                        control: { kind: 'number', min: 1, max: 1000, unit: 'lines per minute' },
                    },
                    {
                        key: 'lrc_max_size_kb',
                        internal: true,
                        label: 'Largest .lrc file read',
                        note: 'a .lrc on disk larger than this is not read, and the log says so. Lyrics that come from LRCLIB or the API have their own limit, under Matching → LRCLIB',
                        control: { kind: 'number', min: 1, max: 10240, unit: 'KB' },
                    },
                ],
            },
        ],
    },
    {
        key: 'schedule',
        internal: true,
        title: 'Task schedule',
        description: 'how a running task holds its lock, and when a dead one lets go',
        sections: [
            {
                title: 'Locks',
                rows: [
                    {
                        key: 'lock_heartbeat_seconds',
                        internal: true,
                        label: 'Lock heartbeat',
                        note: 'a running pass pushes its lock deadline this often, so a long run does not lose it halfway. On a large library the lyrics pass can take hours, and the sync runs every hour.',
                        control: { kind: 'number', min: 10, max: 3600, unit: 'seconds' },
                    },
                    {
                        key: 'task_lock_timeout_hours',
                        internal: true,
                        label: 'Stale lock timeout',
                        note: 'If a process dies halfway its lock would stay set and block the task forever',
                        control: { kind: 'number', min: 1, max: 24, unit: 'hours' },
                    },
                ],
            },
        ],
    },
    {
        key: 'connect',
        title: 'Connect',
        description: 'apps Lydarr tells when lyrics change',
        sections: [],
    },
];

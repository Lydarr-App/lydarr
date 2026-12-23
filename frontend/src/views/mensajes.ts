import { settingLabel } from './settings/definicion.ts';
import { countOf, formatCount } from '../services/cifras.ts';
import { enTabla } from '../services/tabla.ts';
interface MessagePresentation {
    title: string;
    action?: {
        label: string;
        segments: (string | number)[];
    };
    text?: (detail: Record<string, unknown>) => string;
}
const PRESENTATION: Record<string, MessagePresentation> = {
    duplicate_files_found: {
        title: 'Duplicate recordings',
        action: { label: 'See them', segments: ['problems'] },
    },
    library_not_writable: {
        title: 'The library is read-only',
        action: { label: 'Library settings', segments: ['settings', 'library'] },
    },
    lyrics_unwritten: {
        title: 'Lyrics found but not on disk',
        action: { label: 'See tasks', segments: ['tasks'] },
    },
    lyric_format_converted: {
        title: 'Lyric files moved to the format players read',
        action: { label: 'See history', segments: ['history'] },
    },
    lyrics_never_looked_up: {
        title: 'Files waiting for a lyrics lookup',
        action: { label: 'See tasks', segments: ['tasks'] },
    },
    task_never_ran: {
        title: 'A task never got its turn',
        action: { label: 'See tasks', segments: ['tasks'] },
    },
    task_running_long: {
        title: 'A task is taking much longer than usual',
        action: { label: 'See tasks', segments: ['tasks'] },
    },
    library_root_unavailable: {
        title: 'The library root is unavailable',
        action: { label: 'Lidarr settings', segments: ['settings', 'lidarr'] },
    },
    lidarr_invalid_api_key: {
        title: 'Lidarr rejected the API key',
        action: { label: 'Lidarr settings', segments: ['settings', 'lidarr'] },
    },
    lidarr_not_configured: {
        title: 'Lidarr is not configured yet',
        action: { label: 'Configure Lidarr', segments: ['settings', 'lidarr'] },
    },
    lidarr_catalog_shrunk: {
        title: 'Lidarr is reporting much less than Lydarr has',
        action: { label: 'Lidarr settings', segments: ['settings', 'lidarr'] },
    },
    lidarr_sync_incomplete: {
        title: 'The last sync did not finish',
        action: { label: 'Tasks', segments: ['tasks'] },
    },
    lidarr_unavailable: {
        title: 'Lidarr is not responding',
        action: { label: 'Lidarr settings', segments: ['settings', 'lidarr'] },
    },
    lrclib_unavailable: {
        title: 'LRCLIB cannot be reached',
        action: { label: 'Tasks', segments: ['tasks'] },
    },
    log_level_elevated: {
        title: 'The log level is still raised',
        action: { label: 'Logging settings', segments: ['settings', 'general'] },
    },
    lyrics_write_failed: {
        title: 'Some lyrics could not be written',
        action: { label: 'Problem files', segments: ['problems'] },
    },
    missing_files_threshold_exceeded: {
        title: 'Too many files went missing at once',
        action: { label: 'Library settings', segments: ['settings', 'library'] },
    },
    path_migration_needs_confirmation: {
        title: 'The library seems to have moved',
        action: { label: 'Library', segments: ['artists'] },
    },
    reconcile_refused: {
        title: 'Reconciliation refused to run',
        action: { label: 'Tasks', segments: ['tasks'] },
    },
    reconcile_stale_data: {
        title: 'Reconciliation ran on old data',
        action: { label: 'Tasks', segments: ['tasks'] },
    },
    scan_incomplete: {
        title: 'The last disk scan did not finish',
        action: { label: 'Tasks', segments: ['tasks'] },
    },
    task_failed: {
        title: 'A task did not finish',
        action: { label: 'Tasks', segments: ['tasks'] },
    },
    task_interrupted: {
        title: 'A task was cut short',
        action: { label: 'Tasks', segments: ['tasks'] },
    },
    backup_database_damaged: {
        title: 'The database is damaged, so it was not backed up',
        action: { label: 'Backup', segments: ['backup'] },
    },
    backup_restored: {
        title: 'The database was restored from a backup',
        action: { label: 'Backup', segments: ['backup'] },
        text: (detail) => typeof detail.backup === 'string'
            ? `Lydarr started with the database from ${detail.backup}.` +
                (typeof detail.previous === 'string' && detail.previous
                    ? ` The one it replaced is kept as ${detail.previous}.`
                    : '')
            : 'Lydarr started with the database from a backup.',
    },
    backup_restore_failed: {
        title: 'The backup could not be restored',
        action: { label: 'Backup', segments: ['backup'] },
        text: (detail) => `Nothing changed: Lydarr kept the database it had. ${typeof detail.error === 'string' ? detail.error : ''}`.trim(),
    },
    update_available: {
        title: 'A newer version is available',
        action: { label: 'About', segments: ['about'] },
        text: (detail) => typeof detail.version === 'string'
            ? `Lydarr ${detail.version} is available. About has its release notes.`
            : 'A newer Lydarr is available. About has its release notes.',
    },
    absence_pending: {
        title: 'Some files are missing, and their lyric files are waiting',
        action: { label: 'Tasks', segments: ['tasks'] },
        text: (detail) => {
            const total = Number(detail.count) || 0;
            const escaneos = Number(detail.scans_required) || 0;
            const fuera = Number(detail.out_of_every_root) || 0;
            const nombrados = Array.isArray(detail.files) ? detail.files.map(String) : [];
            const resto = total - nombrados.length;
            return [
                `${total === 1 ? 'A file is' : `${countOf(total, 'file')} are`} no longer where Lydarr last saw ` +
                    `${total === 1 ? 'it' : 'them'}. Lydarr keeps ${total === 1 ? 'its' : 'their'} lyric ` +
                    `files until ${countOf(escaneos, 'complete scan')} confirm it, in case a drive was only ` +
                    `disconnected. If you moved or deleted ${total === 1 ? 'it' : 'them'}, there is ` +
                    'nothing to do: a moved file ' +
                    'keeps its lyric where it is now, and a library scan from Tasks confirms it sooner.',
                detail.scan_runs_on_its_own === false
                    ? 'The library scan does not run on its own, so this waits until you run it from Tasks.'
                    : '',
                fuera > 0
                    ? `${fuera === 1 ? 'One of them sits' : `${formatCount(fuera)} of them sit`} under a root folder ` +
                        'Lydarr cannot reach, so no scan will confirm it until that folder is declared again.'
                    : '',
                nombrados.length
                    ? `Missing: ${nombrados.join(', ')}${resto > 0 ? `, and ${formatCount(resto)} more` : ''}.`
                    : '',
            ]
                .filter(Boolean)
                .join(' ');
        },
    },
    discarded_files_old: {
        title: 'Some files have been sitting in the recycle bin for a while',
        action: { label: 'Recycle bin', segments: ['uncataloged', 'bin'] },
    },
    trusted_hosts_empty: {
        title: 'Host names is empty, so a website opened on your network could control Lydarr',
        action: { label: 'Security settings', segments: ['settings', 'general'] },
    },
    trusted_hosts_dropped: {
        title: 'Some entries were removed from Host names',
        action: { label: 'Security settings', segments: ['settings', 'general'] },
        text: (detail) => {
            const quitados = Array.isArray(detail.dropped) ? detail.dropped.map(String) : [];
            const cuales = quitados.join(', ') || 'Some entries';
            const verbo = quitados.length === 1 ? 'was' : 'were';
            const vacia = detail.now_any
                ? ' The list is now empty, so Lydarr accepts any host name until you add one.'
                : '';
            return (`${cuales} ${verbo} removed from Host names when it moved to config.xml: ` +
                'this field is for host names. IP addresses always work without being listed, and ' +
                `networks go in Your networks.${vacia}`);
        },
    },
    config_xml_problems: {
        title: 'Part of config.xml could not be used',
        action: { label: 'General settings', segments: ['settings', 'general'] },
        text: (detail) => {
            const problemas = Array.isArray(detail.problems)
                ? detail.problems.map((p) => String(p).trim().replace(/\.$/, '')).filter(Boolean)
                : [];
            return [
                problemas.length ? `${problemas.join('; ')}.` : '',
                detail.closed ? 'Until it is fixed, everyone is asked for a username and password.' : '',
                'Fix it by editing config.xml in your config folder, then restart Lydarr.',
            ]
                .filter(Boolean)
                .join(' ');
        },
    },
    bind_address_fell_back: {
        title: 'Bind address went back to *, so Lydarr listens on every interface',
        action: { label: 'General settings', segments: ['settings', 'general'] },
        text: (detail) => [
            typeof detail.problem === 'string' ? detail.problem.trim() : '',
            'If you set an address to limit who can reach Lydarr, set a valid one in Settings › General and restart.',
        ]
            .filter(Boolean)
            .join(' '),
    },
    access_settings_fell_back: {
        title: 'A setting that controls who can get in could not be read',
        action: { label: 'Security settings', segments: ['settings', 'general'] },
    },
    database_newer_than_app: {
        title: 'This database was already used by a newer version of Lydarr',
        text: (detail) => `The database ran Lydarr ${String(detail.database)}; this is ${String(detail.app)}. ` +
            'Go back to that version: an older one may not read the database correctly.',
        action: { label: 'About', segments: ['about'] },
    },
    lrclib_servers_fell_back: {
        title: 'The LRCLIB servers could not be used as saved; asking lrclib.net meanwhile',
        action: { label: 'Matching settings', segments: ['settings', 'matching'] },
    },
    audio_extensions_fell_back: {
        title: 'None of the saved audio extensions can be read; scanning the default ones',
        action: { label: 'Library settings', segments: ['settings', 'library'] },
    },
    audio_extensions_ignored: {
        title: 'Some saved audio extensions cannot be read and are ignored',
        text: (detail) => {
            const ignoradas = Array.isArray(detail.ignored) ? detail.ignored.map(String) : [];
            return [
                ignoradas.length ? `Ignored: ${ignoradas.join(', ')}.` : '',
                'Files with these extensions are not scanned, and the next full scan marks the ones it knew as missing.',
            ]
                .filter(Boolean)
                .join(' ');
        },
        action: { label: 'Library settings', segments: ['settings', 'library'] },
    },
    codec_table_fell_back: {
        title: 'Lydarr could not ask ffmpeg which formats are lossless',
        action: { label: 'Library settings', segments: ['settings', 'library'] },
    },
    library_roots_skipped: {
        title: 'Some of your root folders could not be read',
        action: { label: 'Lidarr settings', segments: ['settings', 'lidarr'] },
    },
    library_roots_discarded: {
        title: 'Lydarr is ignoring some of your root folders',
        action: { label: 'Lidarr settings', segments: ['settings', 'lidarr'] },
    },
    library_root_mapping_removed: {
        title: 'Lydarr removed a root folder mapping it could not use',
        action: { label: 'Lidarr settings', segments: ['settings', 'lidarr'] },
        text: (detail) => {
            const pares = Array.isArray(detail.mappings) ? detail.mappings : [];
            const lineas = pares.map((par: Record<string, unknown>) => {
                const lidarr = String(par.lidarr ?? '');
                const local = String(par.local ?? '');
                const motivo = String(par.reason ?? '');
                return `${lidarr} → ${local}${motivo ? `: ${motivo}` : ''}`;
            });
            return ((lineas.length ? `${lineas.join('; ')}. ` : '') +
                'If you still need it, add it again in Lidarr settings.');
        },
    },
    audio_formats_not_catalogued: {
        title: 'Lidarr manages files in a format Lydarr is not cataloguing',
        action: { label: 'Library settings', segments: ['settings', 'library'] },
    },
    foreign_recycle_bin: {
        title: 'There is a Lydarr recycle bin this installation is not using',
        action: { label: 'Library settings', segments: ['settings', 'library'] },
        text: (detail) => {
            const carpetas = Array.isArray(detail.folders) ? detail.folders.map(String) : [];
            const resto = (Number(detail.count) || carpetas.length) - carpetas.length;
            const donde = (carpetas.length ? carpetas.join(', ') : 'it') +
                (resto > 0 ? ` and ${resto} more` : '');
            return (`Lydarr skips ${donde}: another installation left it there, or it is this ` +
                'one under an earlier name. Lydarr only empties what it set aside itself. If ' +
                'you do not need what is inside, delete the folder.');
        },
    },
    lidarr_setup_incomplete: {
        title: 'Your Lidarr is set up in a way that will cost you later',
        action: { label: 'Lidarr settings', segments: ['settings', 'lidarr'] },
    },
    empty_folders_found: {
        title: 'Some folders in your library are empty',
        action: { label: 'Empty folders', segments: ['empty-folders'] },
    },
    lidarr_root_folder_unresolved: {
        title: 'Lydarr cannot find one of your root folders',
        action: { label: 'Lidarr settings', segments: ['settings', 'lidarr'] },
    },
    lidarr_root_folders_empty: {
        title: 'Lidarr reported no root folders, and Lydarr knows of some',
        action: { label: 'Lidarr settings', segments: ['settings', 'lidarr'] },
    },
    lidarr_no_root_folders: {
        title: 'Lidarr has no root folders configured',
        action: { label: 'Lidarr settings', segments: ['settings', 'lidarr'] },
    },
    own_folder_overlaps_lidarr: {
        title: 'One of your own folders overlaps a Lidarr root folder',
        action: { label: 'Library settings', segments: ['settings', 'library'] },
    },
};
export function present(key: string): MessagePresentation {
    const [base] = key.split(':');
    return enTabla(PRESENTATION, base) ?? { title: base.replace(/_/g, ' ') };
}
export function detailText(raw: Record<string, unknown> | null | undefined, messageKey?: string): string {
    const detail = raw ?? {};
    const propio = messageKey ? present(messageKey).text : undefined;
    if (propio)
        return propio(detail);
    const main = typeof detail.detail === 'string' ? detail.detail : '';
    const rest: string[] = [];
    for (const [key, value] of Object.entries(detail)) {
        if (key === 'detail' || value === null || value === undefined)
            continue;
        if (key.endsWith('_id'))
            continue;
        if (key === 'task_keys')
            continue;
        const advertencia = WARNINGS[key];
        if (advertencia) {
            const texto = advertencia(value);
            if (texto)
                rest.push(texto);
            continue;
        }
        if (Array.isArray(value)) {
            const summary = summarize(value);
            if (summary)
                rest.push(`${key}: ${summary}`);
            continue;
        }
        if (typeof value === 'object')
            continue;
        rest.push(`${key}: ${String(value)}`);
    }
    return [main, rest.join(' · ')].filter(Boolean).join(' — ');
}
const WARNINGS: Record<string, (value: unknown) => string> = {
    fell_back: (value) => Array.isArray(value) && value.length
        ? `could not be read: ${value.map((key) => settingLabel(String(key))).join(', ')}`
        : '',
    scan_runs_on_its_own: (value) => value === false ? 'the disk scan is off, so this will not clear on its own' : '',
    oldest_days: (value) => typeof value === 'number' && value > 0
        ? `the oldest has been there ${value} days`
        : '',
    overlaps: (value) => {
        if (!Array.isArray(value))
            return '';
        const pares = value
            .filter((item): item is Record<string, unknown> => item !== null && typeof item === 'object')
            .map((item) => `${String(item.folder)} overlaps ${String(item.root)}`);
        return pares.length
            ? `${pares.join(', ')}. Your collection is not scanned there, and Settings will not save, until your folder sits beside Lidarr's instead of around or inside it`
            : '';
    },
    out_of_every_root: (value) => typeof value === 'number' && value > 0
        ? `${value} sit under a root folder Lydarr cannot reach, so those will not clear until it is declared again`
        : '',
};
function summarize(items: unknown[]): string {
    if (items.length === 0)
        return '';
    const changes = new Set<string>();
    for (const item of items) {
        if (item === null || typeof item !== 'object') {
            changes.add(String(item));
            continue;
        }
        const row = item as Record<string, unknown>;
        if (row.old_format || row.new_format) {
            changes.add(`${String(row.old_format ?? '?')} → ${String(row.new_format ?? '?')}`);
            continue;
        }
        return '';
    }
    return [...changes].join(', ');
}
export function tone(level: string): string {
    if (level === 'error')
        return 'err';
    if (level === 'warning')
        return 'warn';
    return 'plain';
}
export function levelName(level: string): string {
    if (level === 'error')
        return 'Error';
    if (level === 'warning')
        return 'Warning';
    return 'Info';
}

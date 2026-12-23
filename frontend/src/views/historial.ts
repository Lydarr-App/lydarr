import { REASON_TAGS } from '../components/motivosLrc';
import { enTabla } from '../services/tabla';
import { present } from './mensajes';
import { countOf, formatCount } from '../services/cifras';
import { qualityShort } from '../services/calidadAudio';
type Detail = Record<string, unknown> | null;
interface Presentation {
    label: string;
    target?: (d: Detail) => string | null;
    summary?: (d: Detail) => string | null;
}
const nombre = (ruta: unknown): string | null => typeof ruta === 'string' && ruta ? (ruta.split('/').filter(Boolean).at(-1) ?? ruta) : null;
const num = (valor: unknown): number => (typeof valor === 'number' ? valor : 0);
const partes = (...cosas: (string | null | false | undefined)[]): string | null => cosas.filter(Boolean).join(' · ') || null;
const si = (cuantos: unknown, que: string): string | null => num(cuantos) > 0 ? `${formatCount(num(cuantos))} ${que}` : null;
const linea = (texto: unknown, tope = 120): string | null => {
    if (typeof texto !== 'string' || !texto)
        return null;
    const primera = texto.split('\n')[0].trim();
    return primera.length > tope ? `${primera.slice(0, tope - 1)}…` : primera;
};
const servicio = (clave: unknown): string | null => clave === 'lidarr' ? 'Lidarr' : clave === 'lrclib' ? 'LRCLIB' : typeof clave === 'string' ? clave : null;
const duracion = (segundos: number): string => {
    if (segundos < 60)
        return `${segundos} s`;
    const minutos = Math.round(segundos / 60);
    if (minutos < 60)
        return `${minutos} min`;
    const horas = Math.floor(minutos / 60);
    const resto = minutos % 60;
    return resto ? `${horas} h ${resto} min` : `${horas} h`;
};
const motivos = (issues: unknown): string => {
    if (!Array.isArray(issues))
        return '';
    const textos = issues
        .map((issue) => (typeof issue === 'string' ? enTabla(REASON_TAGS, issue) : null))
        .filter(Boolean);
    return textos.length ? `: ${textos.join(', ')}` : '';
};
const escritura = (d: Detail) => partes(typeof d?.source === 'string' && d.source, d?.synced === true ? 'synced' : d?.synced === false ? 'plain' : null, d?.valid === false && `kept, failed validation${motivos(d?.issues)}`, d?.recycled_to ? 'previous one to the recycle bin' : null);
const PRESENTATION: Record<string, Presentation> = {
    lyrics_written: { label: 'lyric written', summary: escritura },
    lyrics_replaced: { label: 'lyric replaced', summary: escritura },
    lyrics_edited: {
        label: 'lyric edited',
        summary: (d) => num(d?.files) > 0 ? `${countOf(num(d?.files), 'file')} to rewrite` : null,
    },
    embedded_lyrics_changed: {
        label: 'embedded lyric changed',
        target: (d) => nombre(d?.path),
        summary: (d) => partes(d?.written === true ? "replaced with Lydarr's" : 'removed', Array.isArray(d?.removed) &&
            d.removed.length > 0 &&
            `${countOf(d.removed.length, 'field')} taken out`),
    },
    lyrics_captured: {
        label: 'lyric captured',
        target: (d) => nombre(d?.path),
        summary: (d) => partes(d?.synced === true ? 'synced' : 'plain', num(d?.shared_total) > 1 && `shared by ${num(d?.shared_total)} files`),
    },
    lyrics_lookup_run: {
        label: 'lyrics lookup',
        target: () => 'library',
        summary: (d) => partes(countOf(num(d?.queries), 'query', 'queries'), si(d?.synced, 'synced'), si(d?.plain, 'plain'), si(d?.not_found, 'not found'), si(d?.reused, 'reused')),
    },
    lrc_moved: {
        label: '.lrc moved',
        target: (d) => nombre(d?.to),
        summary: (d) => partes(si(d?.moved, 'moved'), si(d?.failed, 'failed')),
    },
    lrc_recycled: {
        label: '.lrc to recycle bin',
        target: (d) => nombre(d?.from ?? d?.moved_to),
        summary: (d) => (typeof d?.reason === 'string' ? d.reason : null),
    },
    file_recycled: {
        label: 'sent to recycle bin',
        target: (d) => nombre(d?.from),
        summary: (d) => (d?.lyric ? 'with its .lrc' : null),
    },
    file_deleted: {
        label: 'deleted for good',
        target: (d) => nombre(d?.path),
        summary: (d) => (d?.lyric ? 'with its .lrc' : 'recycle bin off'),
    },
    lrc_deleted: {
        label: '.lrc deleted for good',
        target: (d) => nombre(d?.path),
        summary: (d) => (typeof d?.reason === 'string' ? d.reason : null),
    },
    recycle_bin_turned_off: {
        label: 'recycle bin turned off',
        target: () => 'recycle bin',
        summary: (d) => `${countOf(num(d?.deleted), 'file')} deleted`,
    },
    file_replaced: {
        label: 'file replaced',
        target: (d) => nombre(d?.new_path),
        summary: (d) => {
            const lado = (cual: 'old' | 'new') => {
                const texto = (clave: string) => {
                    const valor = d?.[`${cual}_${clave}`];
                    return typeof valor === 'string' && valor ? valor : null;
                };
                const numero = (clave: string) => {
                    const valor = d?.[`${cual}_${clave}`];
                    return typeof valor === 'number' ? valor : null;
                };
                return qualityShort({
                    codec: texto('codec') ?? texto('format'),
                    format: texto('format'),
                    bit_depth: numero('bit_depth'),
                    sample_rate: numero('sample_rate'),
                });
            };
            const antes = lado('old');
            const despues = lado('new');
            return antes === '—' && despues === '—' ? null : `${antes} → ${despues}`;
        },
    },
    file_moved_to_collection: {
        label: 'moved to collection',
        target: (d) => nombre(d?.to),
        summary: (d) => (d?.lyric ? 'with its .lrc' : null),
    },
    file_renamed_in_collection: {
        label: 'renamed',
        target: (d) => nombre(d?.to),
        summary: (d) => (nombre(d?.from) ? `was ${nombre(d?.from)}` : null),
    },
    file_tags_fixed: {
        label: 'tags fixed',
        summary: (d) => partes(typeof d?.artist === 'string' && d.artist, typeof d?.title === 'string' && d.title),
    },
    discard_restored: { label: 'restored', target: (d) => nombre(d?.path) },
    discard_deleted: {
        label: 'deleted for good',
        target: (d) => nombre(d?.path),
        summary: (d) => (nombre(d?.origin) ? `from ${String(d?.origin)}` : null),
    },
    empty_folder_removed: {
        label: 'empty folder removed',
        target: (d) => (typeof d?.path === 'string' ? d.path : null),
        summary: (d) => (d?.automatic ? 'by the scan' : 'by hand'),
    },
    review_resolved: {
        label: 'review resolved',
        summary: (d) => partes(typeof d?.decision === 'string' && d.decision.replace(/_/g, ' '), typeof d?.from === 'string' && `was ${d.from.replace(/_/g, ' ')}`),
    },
    sync_run: {
        label: 'sync',
        target: (d) => (typeof d?.artist === 'string' ? d.artist : 'Lidarr'),
        summary: (d) => partes(typeof d?.album === 'string' && d.album, d?.artists_seen !== undefined &&
            `${formatCount(num(d?.artists_synced))} of ${countOf(num(d?.artists_seen), 'artist')}`, si(d?.albums, 'albums'), si(d?.tracks, 'tracks'), typeof d?.failed_artist === 'string' && `stopped at ${d.failed_artist}`),
    },
    scan_run: {
        label: 'scan',
        target: (d) => (typeof d?.root === 'string' && d.root ? d.root : 'library'),
        summary: (d) => linea(d?.status !== 'complete' ? d?.message : null) ??
            partes(`${formatCount(num(d?.files_seen))} files`, si(d?.files_new, 'new'), si(d?.files_missing, 'missing'), si(d?.read_errors, 'unreadable')),
    },
    reconcile_run: {
        label: 'reconcile',
        target: () => 'library',
        summary: (d) => linea(d?.status !== 'complete' ? d?.message : null) ??
            partes(si(d?.cataloged, 'catalogued'), si(d?.replaced, 'replaced'), si(d?.moved, 'moved'), si(d?.duplicates, 'duplicates')),
    },
    backup_created: {
        label: 'backup created',
        target: (d) => nombre(d?.backup),
        summary: (d) => si(d?.removed_old, 'old removed'),
    },
    backup_restored: {
        label: 'backup restored',
        target: (d) => nombre(d?.backup),
        summary: (d) => typeof d?.previous === 'string' && d.previous ? `previous saved as ${d.previous}` : null,
    },
    backup_deleted: {
        label: 'backup deleted',
        target: (d) => nombre(d?.backup),
    },
    task_failed: {
        label: 'task failed',
        target: (d) => (typeof d?.task === 'string' ? d.task : null),
        summary: (d) => linea(d?.message),
    },
    message_read: {
        label: 'notice read',
        target: (d) => (typeof d?.key === 'string' ? present(d.key).title : null),
    },
    plex_notified: {
        label: 'Plex notified',
        target: () => 'Plex',
        summary: (d) => partes(countOf(num(d?.albums), 'album'), si(d?.not_found, 'not in Plex yet')),
    },
    log_level_restored: {
        label: 'log level restored',
        target: (d) => (typeof d?.level === 'string' ? d.level : null),
        summary: (d) => (typeof d?.from === 'string' ? `was ${d.from}` : null),
    },
    root_folder_removed: {
        label: 'root folder removed',
        target: (d) => nombre(d?.path ?? d?.source_path),
    },
    api_key_regenerated: { label: 'API key regenerated', target: () => 'Lydarr' },
    webhook_token_regenerated: { label: 'Webhook token regenerated', target: () => 'Lydarr' },
    sign_in_removed: { label: 'Sign-in removed', target: () => 'Lydarr' },
    service_down: {
        label: 'service down',
        target: (d) => servicio(d?.service),
        summary: (d) => linea(d?.reason),
    },
    service_recovered: {
        label: 'service recovered',
        target: (d) => servicio(d?.service),
        summary: (d) => (typeof d?.down_for_s === 'number' ? `down for ${duracion(d.down_for_s)}` : null),
    },
};
export function actionLabel(action: string): string {
    return PRESENTATION[action]?.label ?? action.replace(/_/g, ' ');
}
export function targetText(action: string, target: string | null, detail: Detail): string {
    return target ?? PRESENTATION[action]?.target?.(detail) ?? '—';
}
export function summaryText(action: string, detail: Detail): string {
    return PRESENTATION[action]?.summary?.(detail) ?? '—';
}
export function actionTone(action: string, detail: Detail): string {
    const estado = typeof detail?.status === 'string' ? detail.status : null;
    if (action === 'task_failed' || action === 'service_down')
        return 'is-down';
    if (estado === 'failed' || estado === 'aborted' || estado === 'incomplete')
        return 'is-down';
    if (detail?.valid === false && ['lyrics_written', 'lyrics_replaced'].includes(action)) {
        return 'is-warn';
    }
    if (['lyrics_written', 'lyrics_replaced', 'lyrics_captured', 'lrc_moved'].includes(action)) {
        return 'is-write';
    }
    if ([
        'lrc_recycled',
        'file_recycled',
        'discard_deleted',
        'file_replaced',
        'file_deleted',
        'lrc_deleted',
        'recycle_bin_turned_off',
        'backup_deleted',
    ].includes(action)) {
        return 'is-remove';
    }
    return '';
}
export interface HistoryRow {
    occurred_at: string;
    action: string;
    target: string | null;
    detail: Record<string, unknown> | null;
}
function celda(valor: string): string {
    const seguro = /^[=+\-@\t\r]/.test(valor) ? `'${valor}` : valor;
    return /["\t\n\r]/.test(seguro) ? `"${seguro.replace(/"/g, '""')}"` : seguro;
}
export function historyTable(filas: HistoryRow[]): string {
    const cabecera = ['When', 'Action', 'Target', 'Summary', 'Detail'];
    const lineas = filas.map((fila) => [
        fila.occurred_at,
        actionLabel(fila.action),
        targetText(fila.action, fila.target, fila.detail),
        summaryText(fila.action, fila.detail),
        fila.detail ? JSON.stringify(fila.detail) : '',
    ]
        .map(celda)
        .join('\t'));
    return [cabecera.join('\t'), ...lineas].join('\r\n') + '\r\n';
}
export function utf16le(texto: string): Uint8Array<ArrayBuffer> {
    const bytes = new Uint8Array(new ArrayBuffer(2 + texto.length * 2));
    bytes[0] = 0xff;
    bytes[1] = 0xfe;
    for (let i = 0; i < texto.length; i++) {
        const unidad = texto.charCodeAt(i);
        bytes[2 + i * 2] = unidad & 0xff;
        bytes[3 + i * 2] = unidad >> 8;
    }
    return bytes;
}

export interface PlexStatus {
    configured: boolean;
    enabled: boolean;
    answering: boolean;
    retry_in_s: number | null;
    pending_folders: number;
    last_notice: {
        at: string;
        albums: number;
        not_found: number;
    } | null;
}
interface Linea {
    text: string;
    tone: string;
}
const BIEN = 'var(--ok)';
const MAL = 'var(--err-text)';
const APAGADO = 'var(--text-dim)';
const ESPERA = 'var(--warn)';
const NADA = 'var(--text-dimmest)';
export function plexBadge(estado: PlexStatus, rechazado: boolean, conectado = false): Linea {
    if (!estado.configured && !rechazado && !conectado) {
        return { text: 'NOT SET UP', tone: APAGADO };
    }
    if (!estado.enabled)
        return { text: 'OFF', tone: APAGADO };
    if (rechazado)
        return { text: 'NOT CONNECTED', tone: MAL };
    if (!estado.answering)
        return { text: 'NOT ANSWERING', tone: MAL };
    return { text: 'CONNECTED', tone: BIEN };
}
function minutos(segundos: number | null): string {
    return `${Math.max(1, Math.ceil((segundos ?? 0) / 60))} min`;
}
export function plexCircuit(estado: PlexStatus): Linea {
    if (!estado.enabled)
        return { text: 'off · nothing is sent', tone: APAGADO };
    if (!estado.answering) {
        return { text: `not answering · retries in ${minutos(estado.retry_in_s)}`, tone: MAL };
    }
    return { text: 'answering', tone: BIEN };
}
export function plexPending(estado: PlexStatus): Linea {
    const n = estado.pending_folders;
    if (!n)
        return { text: 'nothing', tone: NADA };
    const carpetas = `${n} folder${n === 1 ? '' : 's'}`;
    if (!estado.enabled)
        return { text: `${carpetas} · sent when you turn it back on`, tone: ESPERA };
    if (!estado.answering)
        return { text: `${carpetas} · sent when Plex answers`, tone: ESPERA };
    return { text: `${carpetas} · sent after the next writing pass`, tone: ESPERA };
}
export function plexLast(estado: PlexStatus, cuando: (valor: string) => string): string {
    const ultimo = estado.last_notice;
    if (!ultimo)
        return 'never';
    const albumes = `${ultimo.albums} album${ultimo.albums === 1 ? '' : 's'}`;
    const fuera = ultimo.not_found ? ` · ${ultimo.not_found} not in Plex yet` : '';
    return `${cuando(ultimo.at)} · ${albumes}${fuera}`;
}
export function plexLine(estado: PlexStatus, cuando: (valor: string) => string): Linea {
    if (!estado.configured)
        return { text: 'not set up', tone: APAGADO };
    if (!estado.enabled)
        return { text: 'off', tone: APAGADO };
    if (!estado.answering) {
        const espera = estado.pending_folders
            ? ` · ${estado.pending_folders} folder${estado.pending_folders === 1 ? '' : 's'} waiting`
            : '';
        return { text: `not answering${espera}`, tone: MAL };
    }
    const ultimo = estado.last_notice ? ` · last notice ${cuando(estado.last_notice.at)}` : '';
    return { text: `connected${ultimo}`, tone: BIEN };
}

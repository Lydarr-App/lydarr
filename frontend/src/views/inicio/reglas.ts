import type { Settings } from '../../api/types';
import { countOf } from '../../services/cifras';
import { alwaysAllowed, hostListed } from '../../services/hosts';
export type Ajustes = Settings & Record<string, unknown>;
export const CAMPOS_SEGURIDAD = [
    'local_networks',
    'trusted_hosts',
    'auth_username',
    'auth_password',
    'auth_password_confirm',
] as const;
export function proposedHost(hostname: string): string {
    return !hostname || alwaysAllowed(hostname) ? 'lydarr' : hostname;
}
export function hostToAdd(hostname: string, value: unknown): string | null {
    const vacia = !String(Array.isArray(value) ? value.join('') : (value ?? '')).trim();
    if (!hostname || vacia || alwaysAllowed(hostname) || hostListed(hostname, value))
        return null;
    return hostname;
}
export function withHost(value: unknown, hostname: string): string {
    const texto = Array.isArray(value) ? value.join(', ') : String(value ?? '');
    return `${texto.trim().replace(/,\s*$/, '')}, ${hostname}`;
}
interface LineaResumen {
    label: string;
    value: string;
    tone: 'ok' | 'muted' | 'warn';
}
function servidor(valor: unknown): string {
    const url = String(valor ?? '').trim().replace(/\/+$/, '');
    const sinEsquema = url.replace(/^https?:\/\//, '');
    return sinEsquema === 'lrclib.net' || !url ? 'lrclib.net (public)' : sinEsquema;
}
function servidores(propios: unknown, oficial: unknown): string {
    const delante = lista(propios);
    if (delante.length === 0)
        return servidor(oficial);
    return `${servidor(delante[0])}, then ${delante.length > 1 ? 'one more and ' : ''}${servidor(oficial)}`;
}
function lista(valor: unknown): string[] {
    if (Array.isArray(valor))
        return valor.map(String).filter(Boolean);
    return String(valor ?? '')
        .split(',')
        .map((parte) => parte.trim())
        .filter(Boolean);
}
export function openToPrivateNetworks(ajustes: Ajustes): boolean {
    return lista(ajustes.local_networks).length === 0 && ajustes.auth_method !== 'always';
}
export function summary(ajustes: Ajustes, pendiente: string[], letras: {
    decided: boolean;
    on: boolean;
}, porMirar: number | null = null): LineaResumen[] {
    const propias = lista(ajustes.own_root_folders);
    const redes = lista(ajustes.local_networks);
    const nombres = lista(ajustes.trusted_hosts);
    const plex = Boolean(ajustes.plex_url && ajustes.plex_token && ajustes.plex_enabled);
    return [
        pendiente.includes('lidarr')
            ? { label: 'Lidarr', value: 'not set up', tone: 'warn' }
            : { label: 'Lidarr', value: 'connected', tone: 'ok' },
        pendiente.length > 0
            ? { label: 'Where your music is', value: 'not found yet', tone: 'warn' }
            : { label: 'Where your music is', value: 'found', tone: 'ok' },
        porMirar === null
            ? { label: 'Lidarr settings', value: 'not read', tone: 'muted' }
            : porMirar === 0
                ? { label: 'Lidarr settings', value: 'as Lydarr recommends', tone: 'ok' }
                : { label: 'Lidarr settings', value: `${porMirar} to look at`, tone: 'warn' },
        propias.length > 0
            ? { label: 'Your own collection', value: countOf(propias.length, 'folder'), tone: 'ok' }
            : { label: 'Your own collection', value: 'skipped', tone: 'muted' },
        redes.length > 0
            ? {
                label: 'Security',
                value: `${countOf(redes.length, 'network')} · ${countOf(nombres.length, 'host name')}`,
                tone: 'ok',
            }
            : !openToPrivateNetworks(ajustes)
                ? {
                    label: 'Security',
                    value: `${nombres.length > 0 ? countOf(nombres.length, 'host name') : 'no networks'} · password from every address`,
                    tone: 'ok',
                }
                : {
                    label: 'Security',
                    value: `${nombres.length > 0 ? countOf(nombres.length, 'host name') : 'skipped'} · open to your private networks`,
                    tone: 'warn',
                },
        {
            label: 'LRCLIB',
            value: servidores(ajustes.lrclib_mirrors, ajustes.lrclib_base_url),
            tone: 'ok',
        },
        !letras.decided
            ? { label: 'Find lyrics', value: 'not decided · off', tone: 'muted' }
            : letras.on
                ? { label: 'Find lyrics', value: 'on · runs on its schedule', tone: 'ok' }
                : { label: 'Find lyrics', value: 'off', tone: 'muted' },
        plex
            ? { label: 'Plex', value: 'on', tone: 'ok' }
            : { label: 'Plex', value: 'skipped · off', tone: 'muted' },
    ];
}

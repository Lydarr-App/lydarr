export const CREDENCIAL_DE: Readonly<Record<string, string>> = {
    lidarr_url: 'lidarr_api_key',
    plex_url: 'plex_token',
};
function direccion(url: string): string | null {
    try {
        const u = new URL(url.trim());
        const puerto = u.port || (u.protocol === 'https:' ? '443' : u.protocol === 'http:' ? '80' : '');
        return `${u.protocol}//${u.hostname.toLowerCase()}:${puerto}${u.pathname.replace(/\/+$/, '')}`;
    }
    catch {
        return null;
    }
}
export function mismaDireccion(una: unknown, otra: unknown): boolean {
    const a = String(una ?? '');
    const b = String(otra ?? '');
    if (a.trim() === b.trim())
        return true;
    const da = direccion(a);
    return da !== null && da === direccion(b);
}

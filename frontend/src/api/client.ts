const PREFIX = window.location.pathname.replace(/\/(index\.html)?$/, '');
const KEY_STORAGE = 'lydarr.apiKey';
const mutationListeners = new Set<() => void>();
let notifying = false;
export function onMutation(listener: () => void): () => void {
    mutationListeners.add(listener);
    return () => mutationListeners.delete(listener);
}
export class ApiError extends Error {
    readonly status: number;
    readonly timedOut: boolean;
    readonly code: string | undefined;
    constructor(status: number, message: string, timedOut = false, code?: string) {
        super(message);
        this.name = 'ApiError';
        this.status = status;
        this.timedOut = timedOut;
        this.code = code;
    }
    get isUnauthorized(): boolean {
        return this.status === 401 || this.status === 403;
    }
}
export function apiUrl(path: string): string {
    return `${PREFIX}${path}`;
}
export function getApiKey(): string {
    return sessionStorage.getItem(KEY_STORAGE) ?? '';
}
export function setApiKey(value: string): void {
    if (value)
        sessionStorage.setItem(KEY_STORAGE, value);
    else
        sessionStorage.removeItem(KEY_STORAGE);
}
type Params = Record<string, string | number | boolean | undefined | null>;
function buildUrl(path: string, params?: Params, prefix: string = PREFIX): string {
    const url = new URL(`${prefix}${path}`, window.location.origin);
    for (const [key, value] of Object.entries(params ?? {})) {
        if (value === undefined || value === null || value === '')
            continue;
        url.searchParams.set(key, String(value));
    }
    return url.pathname + url.search;
}
const READ_TIMEOUT_MS = 60 * 1000;
const WRITE_TIMEOUT_FALLBACK_MS = 18 * 60 * 60 * 1000;
let writeTimeoutMs = WRITE_TIMEOUT_FALLBACK_MS;
const WRITE_TIMEOUT_MAX_MS = 72 * 60 * 60 * 1000;
export function setActionTimeout(ms: number | undefined): void {
    if (typeof ms !== 'number' || !Number.isFinite(ms))
        return;
    writeTimeoutMs = Math.min(Math.max(ms, READ_TIMEOUT_MS), WRITE_TIMEOUT_MAX_MS);
}
interface RequestOptions {
    params?: Params;
    body?: unknown;
    prefix?: string;
    keepalive?: boolean;
}
async function pedir(method: string, path: string, options: RequestOptions, headers: Record<string, string>): Promise<Response> {
    return fetch(buildUrl(path, options.params, options.prefix), {
        method,
        headers,
        keepalive: options.keepalive,
        signal: AbortSignal.timeout(method === 'GET' ? READ_TIMEOUT_MS : writeTimeoutMs),
        cache: 'no-store',
        body: options.body === undefined ? undefined : JSON.stringify(options.body),
    });
}
async function request<T>(method: string, path: string, options: RequestOptions = {}): Promise<T> {
    const headers: Record<string, string> = { 'X-Api-Key': getApiKey() };
    if (options.body !== undefined)
        headers['Content-Type'] = 'application/json';
    let response: Response;
    try {
        response = await pedir(method, path, options, headers);
    }
    catch (error) {
        if (error instanceof DOMException && error.name === 'TimeoutError') {
            throw new ApiError(0, method === 'GET'
                ? 'Lydarr took too long to answer. It may be busy with a scan; try again in a moment.'
                : 'Lydarr stopped answering. The action may still be running — check Tasks.', true);
        }
        throw error;
    }
    if (!response.ok) {
        const fallo = await readError(response);
        throw new ApiError(response.status, fallo.message, false, fallo.code);
    }
    if (method !== 'GET' && !notifying) {
        notifying = true;
        try {
            for (const listener of mutationListeners) {
                try {
                    listener();
                }
                catch {
                }
            }
        }
        finally {
            notifying = false;
        }
    }
    if (response.status === 204)
        return undefined as T;
    return (await response.json()) as T;
}
async function readError(response: Response): Promise<{
    message: string;
    code?: string;
}> {
    try {
        const payload = await response.json();
        const detail = (payload as {
            detail?: unknown;
        }).detail;
        if (typeof detail === 'string')
            return { message: detail };
        if (detail && typeof detail === 'object') {
            const objeto = detail as {
                code?: unknown;
                message?: unknown;
            };
            if (typeof objeto.message === 'string') {
                return {
                    message: objeto.message,
                    code: typeof objeto.code === 'string' ? objeto.code : undefined,
                };
            }
        }
        const validacion = validationText(detail);
        if (validacion)
            return { message: validacion };
    }
    catch {
    }
    return { message: response.statusText || `HTTP ${response.status}` };
}
const VALIDATION_SHOWN = 3;
function validationText(detail: unknown): string | null {
    if (!Array.isArray(detail) || detail.length === 0)
        return null;
    const lineas: string[] = [];
    for (const fallo of detail) {
        if (!fallo || typeof fallo !== 'object')
            return null;
        const { loc, msg } = fallo as {
            loc?: unknown;
            msg?: unknown;
        };
        if (typeof msg !== 'string' || !Array.isArray(loc))
            return null;
        const campo = loc.map(String).filter((parte) => parte !== 'body').join('.');
        lineas.push(campo ? `${campo}: ${msg}` : msg);
    }
    const mas = lineas.length - VALIDATION_SHOWN;
    return lineas.slice(0, VALIDATION_SHOWN).join('; ') + (mas > 0 ? `; and ${mas} more` : '');
}
export const api = {
    get: <T>(path: string, params?: Params) => request<T>('GET', path, { params }),
    post: <T>(path: string, body?: unknown) => request<T>('POST', path, { body }),
    put: <T>(path: string, body?: unknown) => request<T>('PUT', path, { body }),
    patch: <T>(path: string, body?: unknown) => request<T>('PATCH', path, { body }),
    delete: <T>(path: string) => request<T>('DELETE', path),
    deleteOnLeave: <T>(path: string) => request<T>('DELETE', path, { keepalive: true }),
    getUnder: <T>(prefix: string, path: string) => request<T>('GET', path, { prefix }),
};
export async function downloadFile(path: string, filename: string): Promise<void> {
    const response = await fetch(`${PREFIX}${path}`, {
        headers: { 'X-Api-Key': getApiKey() },
    });
    if (!response.ok) {
        const fallo = await readError(response);
        throw new ApiError(response.status, fallo.message, false, fallo.code);
    }
    saveBlob(await response.blob(), filename);
}
export function saveBlob(blob: Blob, filename: string): void {
    const url = URL.createObjectURL(blob);
    try {
        const anchor = document.createElement('a');
        anchor.href = url;
        anchor.download = filename;
        anchor.click();
    }
    finally {
        URL.revokeObjectURL(url);
    }
}

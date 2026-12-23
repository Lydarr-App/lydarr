const RESTART_POLL_MS = 2000;
const RESTART_LIMIT_MS = 60000;
interface Options {
    everyMs?: number;
    limitMs?: number;
    signal?: AbortSignal;
    onDown?: () => void;
}
export async function waitForNewProcess(startedAt: () => Promise<string>, before: string, { everyMs = RESTART_POLL_MS, limitMs = RESTART_LIMIT_MS, signal, onDown }: Options = {}): Promise<boolean> {
    const inicio = Date.now();
    let caido = false;
    while (Date.now() - inicio < limitMs) {
        await new Promise((resolve) => setTimeout(resolve, everyMs));
        if (signal?.aborted)
            return false;
        try {
            if ((await startedAt()) !== before)
                return true;
        }
        catch {
            if (!caido) {
                caido = true;
                onDown?.();
            }
        }
    }
    return false;
}
export interface PendingRestart {
    port?: {
        running: number;
        saved: number;
    };
    bind_address?: {
        running: string;
        saved: string;
    };
    url_base?: {
        running: string;
        saved: string;
    };
}
export interface RestartState {
    supervisor: 'systemd' | 's6' | null;
    container?: boolean;
    running?: {
        port: number | null;
        bind_address: string | null;
        url_base: string;
    };
    pending?: PendingRestart;
    started_at: string;
}
export function pendingLine(pending: PendingRestart): string {
    const partes: string[] = [];
    if (pending.port)
        partes.push(`Port: ${pending.port.saved}`);
    if (pending.bind_address)
        partes.push(`Bind address: ${pending.bind_address.saved}`);
    if (pending.url_base)
        partes.push(`URL base: ${pending.url_base.saved || 'none'}`);
    return partes.length ? `${partes.join(' · ')} after restart` : '';
}
type RestartPlan = {
    kind: 'wait';
    prefix: string;
    reloadTo: string | null;
} | {
    kind: 'port';
    port: number;
    container: boolean;
    address: string | null;
};
export function restartPlan(pending: PendingRestart, container: boolean, currentPrefix: string, where: {
    protocol: string;
    hostname: string;
    origin: string;
    hash: string;
}): RestartPlan {
    const prefix = pending.url_base?.saved ?? currentPrefix;
    if (pending.port) {
        const host = where.hostname.includes(':') && !where.hostname.startsWith('[')
            ? `[${where.hostname}]`
            : where.hostname;
        return {
            kind: 'port',
            port: pending.port.saved,
            container,
            address: container ? null : `${where.protocol}//${host}:${pending.port.saved}${prefix}/`,
        };
    }
    if (pending.url_base) {
        return { kind: 'wait', prefix, reloadTo: `${where.origin}${prefix}/${where.hash}` };
    }
    return { kind: 'wait', prefix, reloadTo: null };
}
export function restartWarning(plan: RestartPlan): string {
    const corta = 'Anything running now is interrupted.';
    if (plan.kind === 'port' && plan.container) {
        return (`Lydarr stops and starts again listening on port ${plan.port} inside its container. ` +
            `Change the port mapping in your docker-compose to ${plan.port} and recreate the ` +
            `container, or Lydarr will be unreachable. ${corta}`);
    }
    if (plan.kind === 'port') {
        return `Lydarr stops and starts again at ${plan.address} — open it there. ${corta}`;
    }
    if (plan.reloadTo) {
        return `Lydarr stops and starts again at ${plan.reloadTo.split('#')[0]}. ${corta}`;
    }
    return `Lydarr stops and starts again. ${corta}`;
}

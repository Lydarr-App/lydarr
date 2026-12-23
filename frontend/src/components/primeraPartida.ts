import type { SetupStatus } from '../api/types';
import { TASK_REFRESH } from '../hooks/useRunningTasks';
import { SONDEO_NORMAL_MS } from '../services/sondeo';
export const FALTA: Record<SetupStatus['pending'][number], {
    title: string;
    text: string;
}> = {
    lidarr: {
        title: 'Lydarr is waiting for Lidarr.',
        text: 'Nothing runs until it can read your catalogue.',
    },
    music: {
        title: 'Lydarr cannot find your music yet.',
        text: 'It syncs with Lidarr, but does not scan or write lyrics.',
    },
};
export const ESPERA: Record<NonNullable<SetupStatus['pending'][number]>, {
    chip: string;
    hint: string;
}> = {
    lidarr: {
        chip: 'WAITING FOR LIDARR',
        hint: 'Runs on its own once Lidarr is connected. Nothing failed.',
    },
    music: {
        chip: 'WAITING FOR YOUR MUSIC',
        hint: 'Runs on its own once Lydarr finds your music. Nothing failed.',
    },
};
export function opensOnItsOwn(status: SetupStatus): boolean {
    return !status.closed && Boolean(status.pending?.includes('lidarr'));
}
const MARCA = 'lydarr.first-run';
const VISTA = 'running';
const ESPERA_INICIO_MS = 3 * SONDEO_NORMAL_MS;
function leer(): string | null {
    try {
        return sessionStorage.getItem(MARCA);
    }
    catch {
        return null;
    }
}
function escribir(valor: string | null): void {
    try {
        if (valor === null)
            sessionStorage.removeItem(MARCA);
        else
            sessionStorage.setItem(MARCA, valor);
    }
    catch {
    }
}
export function markFirstRun(now = Date.now()): void {
    escribir(String(now));
    try {
        sessionStorage.setItem(AVISO, '1');
    }
    catch {
    }
}
const AVISO = 'lydarr.first-run-explained';
export function explainerPending(): boolean {
    try {
        return sessionStorage.getItem(AVISO) === '1';
    }
    catch {
        return false;
    }
}
export function explainerSeen(): void {
    try {
        sessionStorage.removeItem(AVISO);
    }
    catch {
    }
}
export function firstRunState(runningTasks: readonly string[], now = Date.now()): 'running' | 'starting' | null {
    const marca = leer();
    if (marca === null)
        return null;
    if (runningTasks.includes(TASK_REFRESH)) {
        escribir(VISTA);
        return 'running';
    }
    if (marca === VISTA || now - Number(marca) > ESPERA_INICIO_MS) {
        escribir(null);
        return null;
    }
    return 'starting';
}

import { useEffect, useState } from 'react';
import { api } from '../api/client';
import { errorText } from '../hooks/useAction';
import { waitForNewProcess } from '../services/reinicio';
type EtapaId = 'check' | 'restart' | 'restore' | 'reload';
export const ETAPAS: {
    id: EtapaId;
    label: string;
}[] = [
    { id: 'check', label: 'Check the backup' },
    { id: 'restart', label: 'Restart Lydarr' },
    { id: 'restore', label: 'Restore the database' },
    { id: 'reload', label: 'Reload the page' },
];
export type EstadoEtapa = 'waiting' | 'running' | 'done' | 'failed';
interface Paso {
    estado: EstadoEtapa;
    desde?: number;
    hasta?: number;
}
export type Pasos = Record<EtapaId, Paso>;
interface LastRestore {
    backup: string;
    created: string | null;
    previous: string | null;
    error: string | null;
}
interface EnCurso {
    name: string;
    created: string | null;
    before: string;
    pasos: Pasos;
    reloaded?: boolean;
}
export type Desenlace = {
    ok: true;
    previous: string | null;
} | {
    ok: false;
    text: string;
};
interface Vista {
    curso: EnCurso | null;
    desenlace: Desenlace | null;
}
const CLAVE = 'lydarr.restore';
const LIMITE_MS = 180000;
const CADA_MS = 1000;
export function pasosNuevos(): Pasos {
    return {
        check: { estado: 'waiting' },
        restart: { estado: 'waiting' },
        restore: { estado: 'waiting' },
        reload: { estado: 'waiting' },
    };
}
function leer(): EnCurso | null {
    try {
        const dato = JSON.parse(sessionStorage.getItem(CLAVE) ?? 'null') as EnCurso | null;
        const valido = dato !== null &&
            typeof dato.name === 'string' &&
            typeof dato.before === 'string' &&
            (dato.created === null || typeof dato.created === 'string') &&
            ETAPAS.every(({ id }) => typeof dato.pasos?.[id]?.estado === 'string');
        return valido ? dato : null;
    }
    catch {
        return null;
    }
}
function guardar(curso: EnCurso | null): void {
    try {
        if (curso && curso.pasos.check.estado === 'done') {
            sessionStorage.setItem(CLAVE, JSON.stringify(curso));
        }
        else {
            sessionStorage.removeItem(CLAVE);
        }
    }
    catch {
    }
}
class Restauracion {
    private vista: Vista = { curso: null, desenlace: null };
    private corte: AbortController | null = null;
    private readonly publicar: (vista: Vista) => void;
    constructor(publicar: (vista: Vista) => void) {
        this.publicar = publicar;
    }
    private poner(cambio: Partial<Vista>): void {
        this.vista = { ...this.vista, ...cambio };
        guardar(this.vista.desenlace ? null : this.vista.curso);
        this.publicar(this.vista);
    }
    private estado(id: EtapaId): EstadoEtapa | undefined {
        return this.vista.curso?.pasos[id].estado;
    }
    private marcar(id: EtapaId, estado: EstadoEtapa): void {
        const curso = this.vista.curso;
        if (!curso)
            return;
        const ahora = Date.now();
        const previo = curso.pasos[id];
        const paso: Paso = { estado, desde: previo.desde ?? ahora };
        if (estado !== 'running')
            paso.hasta = ahora;
        this.poner({ curso: { ...curso, pasos: { ...curso.pasos, [id]: paso } } });
    }
    private fallar(id: EtapaId, text: string): void {
        this.marcar(id, 'failed');
        this.poner({ desenlace: { ok: false, text } });
    }
    empezar = async (name: string, created: string | null): Promise<void> => {
        this.poner({
            curso: { name, created, before: '', pasos: pasosNuevos() },
            desenlace: null,
        });
        this.marcar('check', 'running');
        let before: string;
        try {
            before = (await api.get<{
                started_at: string;
            }>('/api/v1/about')).started_at;
            await api.post(`/api/v1/system/backups/${encodeURIComponent(name)}/restore`, {});
        }
        catch (error) {
            this.fallar('check', errorText(error));
            return;
        }
        const curso = this.vista.curso as EnCurso;
        this.poner({ curso: { ...curso, before } });
        this.marcar('check', 'done');
        await this.seguir();
    };
    reanudar(): void {
        const curso = this.vista.curso ?? leer();
        if (!curso || curso.pasos.check.estado !== 'done')
            return;
        this.poner({ curso });
        void this.seguir();
    }
    cortar(): void {
        this.corte?.abort();
    }
    cerrar = (): void => {
        this.poner({ curso: null, desenlace: null });
    };
    private async seguir(): Promise<void> {
        this.corte?.abort();
        const corte = new AbortController();
        this.corte = corte;
        const { signal } = corte;
        const { name, before } = this.vista.curso as EnCurso;
        if (this.estado('restart') !== 'done')
            this.marcar('restart', 'running');
        const volvio = await waitForNewProcess(async () => (await api.get<{
            started_at: string;
        }>('/api/v1/about')).started_at, before, {
            everyMs: CADA_MS,
            limitMs: LIMITE_MS,
            signal,
            onDown: () => {
                this.marcar('restart', 'done');
                this.marcar('restore', 'running');
            },
        });
        if (signal.aborted)
            return;
        if (!volvio) {
            this.fallar(this.estado('restore') === 'running' ? 'restore' : 'restart', 'Lydarr has not come back after three minutes. Check whatever runs it, then reload this page.');
            return;
        }
        if (this.estado('restart') !== 'done')
            this.marcar('restart', 'done');
        if (this.estado('restore') !== 'running')
            this.marcar('restore', 'running');
        let ultima: LastRestore | null;
        try {
            ultima = (await api.get<{
                last_restore: LastRestore | null;
            }>('/api/v1/system/backups'))
                .last_restore;
        }
        catch (error) {
            if (!signal.aborted) {
                this.fallar('restore', `Lydarr is back, but could not say how the restore went: ${errorText(error)}`);
            }
            return;
        }
        if (signal.aborted)
            return;
        if (!ultima || ultima.backup !== name) {
            this.fallar('restore', 'Lydarr started again without restoring anything. Its log says why.');
            return;
        }
        if (ultima.error) {
            this.fallar('restore', `The restore failed: ${ultima.error}. Lydarr is running on the database it had.`);
            return;
        }
        this.marcar('restore', 'done');
        if (this.vista.curso?.reloaded) {
            this.marcar('reload', 'done');
            this.poner({ desenlace: { ok: true, previous: ultima.previous } });
            return;
        }
        this.marcar('reload', 'running');
        this.poner({ curso: { ...(this.vista.curso as EnCurso), reloaded: true } });
        window.location.reload();
    }
}
export function useRestore() {
    const [vista, setVista] = useState<Vista>({ curso: null, desenlace: null });
    const [control] = useState(() => new Restauracion(setVista));
    useEffect(() => {
        control.reanudar();
        return () => control.cortar();
    }, [control]);
    return { ...vista, empezar: control.empezar, cerrar: control.cerrar };
}

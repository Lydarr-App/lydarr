import { useCallback, useEffect, useRef, useState } from 'react';
import { api, ApiError } from '../api/client';
const POLL_MS = 1000;
const RENEW_MS = 30000;
interface Estado {
    mode: 'direct' | 'queued' | 'converting' | 'ready' | 'failed';
    source: string;
    target: string;
    lease: string | null;
    queue_position: number | null;
    eta_s: number | null;
}
export type PlayableCopy = {
    phase: 'idle';
} | {
    phase: 'direct';
} | {
    phase: 'preparing';
    source: string;
    target: string;
    ahead: number | null;
    etaS: number | null;
} | {
    phase: 'ready';
    source: string;
    target: string;
} | {
    phase: 'failed';
    message: string;
};
type Outcome = 'direct' | 'ready' | 'failed' | 'gone';
const NO_CONVERTIDA = "Lydarr couldn't convert this file for the browser.";
function esperar(ms: number): Promise<void> {
    return new Promise((resolve) => setTimeout(resolve, ms));
}
export function usePlayableCopy(fileId: number): {
    copy: PlayableCopy;
    prepare: (force?: boolean) => Promise<Outcome>;
    stillHeld: () => Promise<boolean>;
} {
    const [copy, setCopy] = useState<PlayableCopy>({ phase: 'idle' });
    const prestamo = useRef<string | null>(null);
    const montado = useRef(true);
    const enCurso = useRef<Promise<Outcome> | null>(null);
    const soltar = useCallback(() => {
        const lease = prestamo.current;
        prestamo.current = null;
        if (lease)
            api.deleteOnLeave(`/api/v1/playback/leases/${lease}`).catch(() => { });
    }, []);
    useEffect(() => {
        montado.current = true;
        function alVolver(event: PageTransitionEvent) {
            if (event.persisted)
                setCopy({ phase: 'idle' });
        }
        window.addEventListener('pagehide', soltar);
        window.addEventListener('pageshow', alVolver);
        return () => {
            montado.current = false;
            window.removeEventListener('pagehide', soltar);
            window.removeEventListener('pageshow', alVolver);
            soltar();
        };
    }, [soltar]);
    const lista = copy.phase === 'ready';
    useEffect(() => {
        if (!lista)
            return;
        const reloj = setInterval(() => {
            const lease = prestamo.current;
            if (!lease)
                return;
            api.get<Estado>(`/api/v1/playback/leases/${lease}`).catch((error) => {
                if (error instanceof ApiError && error.status === 404 && prestamo.current === lease) {
                    prestamo.current = null;
                    setCopy({ phase: 'idle' });
                }
            });
        }, RENEW_MS);
        return () => clearInterval(reloj);
    }, [lista]);
    const pedir = useCallback(async (force: boolean, repetida = false): Promise<Outcome> => {
        soltar();
        let estado: Estado;
        try {
            estado = await api.post<Estado>(`/api/v1/playback/${fileId}`, force ? { force: true } : undefined);
        }
        catch (error) {
            if (!montado.current)
                return 'gone';
            setCopy({ phase: 'failed', message: error instanceof ApiError ? error.message : NO_CONVERTIDA });
            return 'failed';
        }
        if (!montado.current) {
            prestamo.current = estado.lease;
            soltar();
            return 'gone';
        }
        if (estado.mode === 'direct') {
            setCopy({ phase: 'direct' });
            return 'direct';
        }
        prestamo.current = estado.lease;
        for (;;) {
            if (estado.mode === 'ready') {
                setCopy({ phase: 'ready', source: estado.source, target: estado.target });
                return 'ready';
            }
            if (estado.mode === 'failed') {
                soltar();
                setCopy({ phase: 'failed', message: NO_CONVERTIDA });
                return 'failed';
            }
            setCopy({
                phase: 'preparing',
                source: estado.source,
                target: estado.target,
                ahead: estado.queue_position,
                etaS: estado.eta_s,
            });
            await esperar(POLL_MS);
            const lease = prestamo.current;
            if (!lease)
                return 'gone';
            try {
                estado = await api.get<Estado>(`/api/v1/playback/leases/${lease}`);
            }
            catch (error) {
                if (!montado.current)
                    return 'gone';
                if (error instanceof ApiError && error.status === 404 && !repetida) {
                    return pedir(force, true);
                }
                const propio = error instanceof ApiError && error.status !== 404;
                setCopy({ phase: 'failed', message: propio ? error.message : NO_CONVERTIDA });
                return 'failed';
            }
        }
    }, [fileId, soltar]);
    const prepare = useCallback((force = false): Promise<Outcome> => {
        if (!enCurso.current) {
            enCurso.current = pedir(force).finally(() => {
                enCurso.current = null;
            });
        }
        return enCurso.current;
    }, [pedir]);
    const stillHeld = useCallback(async (): Promise<boolean> => {
        const lease = prestamo.current;
        if (!lease)
            return false;
        try {
            await api.get<Estado>(`/api/v1/playback/leases/${lease}`);
            return true;
        }
        catch (error) {
            if (!(error instanceof ApiError && error.status === 404))
                return true;
            if (prestamo.current !== lease)
                return false;
            prestamo.current = null;
            if (montado.current)
                setCopy({ phase: 'idle' });
            return false;
        }
    }, []);
    return { copy, prepare, stillHeld };
}

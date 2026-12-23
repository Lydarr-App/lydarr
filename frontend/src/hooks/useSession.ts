import { useCallback, useEffect, useState } from 'react';
import { api, setApiKey } from '../api/client';
const RENUEVA_COMO_MUCHO_MS = 60 * 60 * 1000;
function renewEveryMs(sessionHours: number | undefined): number {
    if (!sessionHours || sessionHours <= 0)
        return RENUEVA_COMO_MUCHO_MS;
    return Math.min((sessionHours * 3600 * 1000) / 3, RENUEVA_COMO_MUCHO_MS);
}
interface SessionState {
    loading: boolean;
    authMethod: 'except_local' | 'always';
    authenticated: boolean;
    username: string | null;
    signInAvailable: boolean;
    canSignOut: boolean;
    unreachable: boolean;
    sessionHours: number;
    refresh: () => void;
}
interface SessionResponse {
    auth_method: 'except_local' | 'always';
    authenticated: boolean;
    username: string | null;
    api_key: string | null;
    sign_in_available: boolean;
    can_sign_out: boolean;
    session_hours: number;
}
export function useSession(): SessionState {
    const [state, setState] = useState<Omit<SessionState, 'refresh'>>({
        loading: true,
        authMethod: 'except_local',
        authenticated: false,
        username: null,
        signInAvailable: true,
        canSignOut: false,
        unreachable: false,
        sessionHours: 24,
    });
    const [tick, setTick] = useState(0);
    const refresh = useCallback(() => setTick((value) => value + 1), []);
    useEffect(() => {
        let current = true;
        api
            .get<SessionResponse>('/api/session')
            .then((session) => {
            if (!current)
                return;
            setApiKey(session.api_key ?? '');
            setState({
                loading: false,
                authMethod: session.auth_method,
                authenticated: session.authenticated,
                username: session.username,
                signInAvailable: session.sign_in_available,
                canSignOut: session.can_sign_out,
                unreachable: false,
                sessionHours: session.session_hours,
            });
        })
            .catch(() => {
            if (!current)
                return;
            setState((previous) => ({ ...previous, loading: false, unreachable: true }));
        });
        return () => {
            current = false;
        };
    }, [tick]);
    useEffect(() => {
        if (!state.authenticated)
            return;
        const reloj = setInterval(refresh, renewEveryMs(state.sessionHours));
        const alVolver = () => {
            if (document.visibilityState === 'visible')
                refresh();
        };
        document.addEventListener('visibilitychange', alVolver);
        return () => {
            clearInterval(reloj);
            document.removeEventListener('visibilitychange', alVolver);
        };
    }, [state.authenticated, state.sessionHours, refresh]);
    return { ...state, refresh };
}

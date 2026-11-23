import { useCallback, useEffect, useState } from 'react';
import { api, setApiKey } from '../api/client';
const RENUEVA_CADA_MS = 60 * 60 * 1000;
interface SessionState {
    loading: boolean;
    authMethod: 'except_local' | 'always';
    authenticated: boolean;
    username: string | null;
    signInAvailable: boolean;
    unreachable: boolean;
    refresh: () => void;
}
interface SessionResponse {
    auth_method: 'except_local' | 'always';
    authenticated: boolean;
    username: string | null;
    api_key: string | null;
    sign_in_available: boolean;
}
export function useSession(): SessionState {
    const [state, setState] = useState<Omit<SessionState, 'refresh'>>({
        loading: true,
        authMethod: 'except_local',
        authenticated: false,
        username: null,
        signInAvailable: true,
        unreachable: false,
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
                unreachable: false,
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
        const reloj = setInterval(refresh, RENUEVA_CADA_MS);
        const alVolver = () => {
            if (document.visibilityState === 'visible')
                refresh();
        };
        document.addEventListener('visibilitychange', alVolver);
        return () => {
            clearInterval(reloj);
            document.removeEventListener('visibilitychange', alVolver);
        };
    }, [state.authenticated, refresh]);
    return { ...state, refresh };
}

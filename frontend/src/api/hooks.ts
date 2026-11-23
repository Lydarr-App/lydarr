import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, api } from './client';
import { errorText } from '../hooks/useAction';
export interface Query<T> {
    data: T | null;
    loading: boolean;
    error: ApiError | null;
    reload: () => void;
}
export function useQuery<T>(path: string | null, params?: Record<string, string | number | boolean | undefined | null>, refreshMs?: number): Query<T> {
    const [data, setData] = useState<T | null>(null);
    const [loading, setLoading] = useState(path !== null);
    const [error, setError] = useState<ApiError | null>(null);
    const [tick, setTick] = useState(0);
    const serialized = JSON.stringify(params ?? {});
    const reload = useCallback(() => setTick((value) => value + 1), []);
    const enVuelo = useRef(false);
    useEffect(() => {
        if (path === null) {
            setData(null);
            setLoading(false);
            return;
        }
        let current = true;
        setLoading(true);
        enVuelo.current = true;
        api
            .get<T>(path, JSON.parse(serialized))
            .then((payload) => {
            if (!current)
                return;
            setData(payload);
            setError(null);
        })
            .catch((failure: unknown) => {
            if (!current)
                return;
            setError(failure instanceof ApiError
                ? failure
                : new ApiError(0, errorText(failure)));
        })
            .finally(() => {
            if (current) {
                setLoading(false);
                enVuelo.current = false;
            }
        });
        return () => {
            current = false;
        };
    }, [path, serialized, tick]);
    useEffect(() => {
        if (!refreshMs || path === null)
            return;
        function latir() {
            if (document.visibilityState === 'hidden')
                return;
            if (enVuelo.current)
                return;
            reload();
        }
        const timer = setInterval(latir, refreshMs);
        document.addEventListener('visibilitychange', latir);
        return () => {
            clearInterval(timer);
            document.removeEventListener('visibilitychange', latir);
        };
    }, [refreshMs, path, reload]);
    return { data, loading, error, reload };
}

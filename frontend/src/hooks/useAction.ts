import { useCallback, useRef, useState } from 'react';
export function errorText(error: unknown): string {
    if (error instanceof Error)
        return error.message;
    if (typeof error === 'string')
        return error;
    return 'Something went wrong.';
}
interface Action<T> {
    run: (call: () => Promise<T>, key?: string) => Promise<T | undefined>;
    busy: boolean;
    failure: string | null;
    clear: () => void;
}
export function useAction<T = unknown>(): Action<T> {
    const [busy, setBusy] = useState(false);
    const [failure, setFailure] = useState<string | null>(null);
    const enVuelo = useRef(new Set<string>());
    const run = useCallback(async (call: () => Promise<T>, key = '') => {
        if (enVuelo.current.has(key))
            return undefined;
        enVuelo.current.add(key);
        setBusy(true);
        setFailure(null);
        try {
            return await call();
        }
        catch (error) {
            setFailure(errorText(error));
            return undefined;
        }
        finally {
            enVuelo.current.delete(key);
            if (enVuelo.current.size === 0)
                setBusy(false);
        }
    }, []);
    const clear = useCallback(() => setFailure(null), []);
    return { run, busy, failure, clear };
}

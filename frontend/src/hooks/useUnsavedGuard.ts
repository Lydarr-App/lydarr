import { useCallback, useEffect, useRef, useState } from 'react';
const sinGuardar = new Set<symbol>();
export function hasUnsavedChanges(): boolean {
    return sinGuardar.size > 0;
}
interface Guard {
    target: string | null;
    stay: () => void;
    discard: () => void;
    proceed: () => void;
}
export function useUnsavedGuard({ dirty, origin, inside = (hash) => hash === origin, onDiscard, }: {
    dirty: boolean;
    origin: string;
    inside?: (hash: string) => boolean;
    onDiscard: () => void;
}): Guard {
    const [target, setTarget] = useState<string | null>(null);
    const state = useRef({ dirty, origin, inside });
    state.current = { dirty, origin, inside };
    const ignoreNext = useRef(false);
    useEffect(() => {
        const onClick = (event: MouseEvent) => {
            if (!state.current.dirty)
                return;
            if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey)
                return;
            const anchor = (event.target as Element | null)?.closest?.('a[href^="#/"]');
            const intended = anchor?.getAttribute('href');
            if (!intended || state.current.inside(intended))
                return;
            event.preventDefault();
            setTarget(intended);
        };
        document.addEventListener('click', onClick, true);
        return () => document.removeEventListener('click', onClick, true);
    }, []);
    useEffect(() => {
        const onHashChange = () => {
            if (ignoreNext.current) {
                ignoreNext.current = false;
                return;
            }
            const { dirty: unsaved, origin: desde, inside: dentro } = state.current;
            const intended = window.location.hash;
            if (!unsaved || dentro(intended))
                return;
            ignoreNext.current = true;
            window.location.hash = desde;
            setTarget(intended);
        };
        window.addEventListener('hashchange', onHashChange);
        return () => window.removeEventListener('hashchange', onHashChange);
    }, []);
    useEffect(() => {
        if (!dirty)
            return;
        const yo = Symbol();
        sinGuardar.add(yo);
        const onBeforeUnload = (event: BeforeUnloadEvent) => event.preventDefault();
        window.addEventListener('beforeunload', onBeforeUnload);
        return () => {
            sinGuardar.delete(yo);
            window.removeEventListener('beforeunload', onBeforeUnload);
        };
    }, [dirty]);
    const go = useCallback(() => {
        const intended = target;
        setTarget(null);
        if (intended && intended !== window.location.hash) {
            ignoreNext.current = true;
            window.location.hash = intended;
        }
    }, [target]);
    return {
        target,
        stay: useCallback(() => setTarget(null), []),
        discard: useCallback(() => {
            onDiscard();
            go();
        }, [onDiscard, go]),
        proceed: go,
    };
}

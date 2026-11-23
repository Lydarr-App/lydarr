import { useEffect, useRef } from 'react';
import { useRunningTasks } from './useRunningTasks';
export function useReloadWhenDone(tasks: readonly string[], reload: () => void): void {
    const corriendo = useRunningTasks();
    const anterior = useRef<readonly string[] | null>(null);
    useEffect(() => {
        const antes = anterior.current;
        anterior.current = corriendo;
        if (antes === null)
            return;
        const termino = tasks.some((name) => antes.includes(name) && !corriendo.includes(name));
        if (termino)
            reload();
    }, [tasks, corriendo, reload]);
}

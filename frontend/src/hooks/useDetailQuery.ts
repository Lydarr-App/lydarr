import { useQuery, type Query } from '../api/hooks';
import { DETAIL_REFRESH_MS } from '../services/sondeo';
import { useReloadWhenDone } from './useReloadWhenDone';
import { anyRunning, DETAIL_LOCKS, useRunningTasks } from './useRunningTasks';
export function useDetailQuery<T>(path: string | null, params?: Record<string, string | number | boolean | undefined | null>): Query<T> {
    const corriendo = useRunningTasks();
    const query = useQuery<T>(path, params, anyRunning(corriendo, DETAIL_LOCKS) ? DETAIL_REFRESH_MS : undefined);
    useReloadWhenDone(DETAIL_LOCKS, query.reload);
    return query;
}

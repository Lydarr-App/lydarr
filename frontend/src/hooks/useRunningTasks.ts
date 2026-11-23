import { createContext, use } from 'react';
export const RunningTasksContext = createContext<readonly string[]>([]);
export function useRunningTasks(): readonly string[] {
    return use(RunningTasksContext);
}
export function anyRunning(running: readonly string[], names: readonly string[]): boolean {
    return names.some((name) => running.includes(name));
}
export const LYRIC_LOCKS = ['resolve_lyrics', 'write_lyrics'] as const;
export const SCAN_LOCKS = [
    'refresh',
    'sync_lidarr',
    'scan_library',
    'reconcile',
    'write_lyrics',
    'capture_coverage',
] as const;
export const MIGRATION_LOCKS = ['reconcile', 'write_lyrics'] as const;
export const PROBE_LOCKS = ['check_lidarr'] as const;
export const DETAIL_LOCKS = [
    ...SCAN_LOCKS,
    ...LYRIC_LOCKS,
    'retry_lyrics',
    'validate_lrc',
    'reconcile_state',
    'orphan_lyrics',
    'handle_decataloged',
] as const;
export const COVERAGE_LOCKS = [...DETAIL_LOCKS, 'capture_coverage'] as const;

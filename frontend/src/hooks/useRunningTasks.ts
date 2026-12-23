import { createContext, use } from 'react';
export const RunningTasksContext = createContext<readonly string[]>([]);
export function useRunningTasks(): readonly string[] {
    return use(RunningTasksContext);
}
export function anyRunning(running: readonly string[], names: readonly string[]): boolean {
    return names.some((name) => running.includes(name));
}
export const TASK_REFRESH = 'refresh';
export const TASK_RESOLVE_LYRICS = 'resolve_lyrics';
export const TASK_RETRY_LYRICS = 'retry_lyrics';
export const TASK_SCAN_LIBRARY = 'scan_library';
export const TASK_CHECK_LIDARR = 'check_lidarr';
export const TASK_BACKUP_DATABASE = 'backup_database';
export const TASK_CHECK_FOR_UPDATE = 'check_for_update';
export const LYRIC_LOCKS = ['resolve_lyrics', 'write_lyrics'] as const;
export const SCAN_LOCKS = [
    'refresh',
    'sync_lidarr',
    'scan_library',
    'reconcile',
    'write_lyrics',
    'capture_coverage',
] as const;
export const DISK_SCAN_LOCKS = ['scan_library'] as const;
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

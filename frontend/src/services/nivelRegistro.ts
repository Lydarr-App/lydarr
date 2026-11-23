export const LOG_LEVEL_CHANGED = 'lydarr:log-level-changed';
export function avisarCambioDeNivel(): void {
    window.dispatchEvent(new Event(LOG_LEVEL_CHANGED));
}

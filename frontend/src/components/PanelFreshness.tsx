import { use } from 'react';
import { api } from '../api/client';
import type { TaskProgress } from '../api/types';
import { useQuery } from '../api/hooks';
import { useAction } from '../hooks/useAction';
import { useExactMoment, useRelativeMoment } from '../hooks/useMoment';
import { anyRunning, RunningTasksContext, SCAN_LOCKS } from '../hooks/useRunningTasks';
export interface TaskFreshness {
    at: string | null;
    stale: boolean;
    status: string | null;
}
export interface Freshness {
    sync: TaskFreshness;
    disk_scan: TaskFreshness;
    reconcile: TaskFreshness;
    threshold_hours: number;
}
const TAREAS: {
    key: keyof Omit<Freshness, 'threshold_hours'>;
    label: string;
}[] = [
    { key: 'sync', label: 'SYNC' },
    { key: 'disk_scan', label: 'DISK SCAN' },
    { key: 'reconcile', label: 'RECONCILED' },
];
export function freshnessState(tarea: TaskFreshness, hace: (v: string | null) => string) {
    if (!tarea.at) {
        return { color: 'var(--none-text)', text: 'never', tone: 'var(--text-dim)' };
    }
    const cuando = hace(tarea.at);
    switch (tarea.status) {
        case 'complete':
            return {
                color: tarea.stale ? 'var(--warn)' : 'var(--ok)',
                text: cuando,
                tone: tarea.stale ? 'var(--warn-text)' : 'var(--text-2)',
            };
        case 'running':
            return {
                color: 'var(--plain)',
                text: `${cuando} · running`,
                tone: 'var(--plain-text)',
            };
        case 'failed':
            return { color: 'var(--err)', text: 'last run failed', tone: 'var(--err-text)' };
        case 'aborted':
            return { color: 'var(--err)', text: 'last run aborted', tone: 'var(--err-text)' };
        case 'incomplete':
            return { color: 'var(--warn)', text: 'some roots skipped', tone: 'var(--warn-text)' };
        default:
            return {
                color: 'var(--warn)',
                text: `last run: ${tarea.status}`,
                tone: 'var(--warn-text)',
            };
    }
}
type Etapa = Pick<TaskProgress, 'phase' | 'step' | 'steps'>;
export function PanelFreshness({ freshness }: {
    freshness: Freshness;
}) {
    const hace = useRelativeMoment();
    const exacto = useExactMoment();
    const { run: accion, busy: pasada, failure } = useAction();
    const corriendo = use(RunningTasksContext);
    const otraPasada = anyRunning(corriendo, SCAN_LOCKS);
    const tareas = useQuery<{
        items: {
            name: string;
            progress: Etapa | null;
        }[];
    }>(pasada ? '/api/v1/tasks' : null, undefined, 1500);
    const etapa = tareas.data?.items.find((t) => t.name === 'refresh')?.progress ?? null;
    async function refrescar() {
        await accion(async () => {
            await api.post('/api/v1/refresh');
        }, 'refresh:library');
    }
    const ocupado = pasada || otraPasada;
    return (<div className="pan-fresh" title={'Every number on this screen comes from these three tasks. If any of them is ' +
            `stale, so is the screen. The threshold is ${freshness.threshold_hours} hours ` +
            'and it is the reconcile_freshness_hours setting, not a figure written here.'}>
      {TAREAS.map(({ key, label }) => {
            const estado = freshnessState(freshness[key], hace);
            return (<div key={key} style={{ minWidth: 0 }}>
            <div className="pan-fresh-label">
              <span className="pan-fresh-dot" style={{ background: estado.color }}/>
              <span className="pan-fresh-name">{label}</span>
            </div>
            <div className="pan-fresh-when" style={{ color: estado.tone }} title={freshness[key].at ? exacto(freshness[key].at) : undefined}>
              {estado.text}
            </div>
          </div>);
        })}

      <span className="pan-fresh-gap"/>

      
      {pasada && etapa && (<span className="pan-fresh-stage mono">
          {etapa.phase}
          <small>
            {' '}
            · {etapa.step} of {etapa.steps}
          </small>
        </span>)}
      
      {!pasada && otraPasada && (<span className="pan-fresh-busy mono">
          another pass is running · it will refresh these
        </span>)}
      {failure && <span className="pan-fresh-busy mono">{failure}</span>}

      <button type="button" className="pan-fresh-run" onClick={refrescar} disabled={ocupado} title={'Reads the catalogue from Lidarr, then the files from disk, then reconciles ' +
            'the two. It writes no lyrics and moves no audio. Empty folders are removed ' +
            'only with "Remove empty folders on scan" on, the same as any other scan.'}>
        {pasada ? 'Working…' : 'Refresh now'}
      </button>

      
      {pasada && (<div className="pan-fresh-wipe" aria-hidden="true">
          <span />
        </div>)}
    </div>);
}

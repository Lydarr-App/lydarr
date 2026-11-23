import { useEffect, useState } from 'react';
import { api } from '../api/client';
import { useQuery } from '../api/hooks';
import type { Task, TaskProgress } from '../api/types';
import { Placeholder } from '../components/Placeholder';
import { Toggle } from '../components/Toggle';
import { useMoment } from '../hooks/useMoment';
import { ScheduleCell } from './ScheduleCell';
import { ErrorPanel } from '../components/ErrorPanel';
import { useAction } from '../hooks/useAction';
import { HiddenTag } from '../components/HiddenTag';
import { ESPERA } from '../components/primeraPartida';
import { useShowHidden } from '../hooks/useShowHidden';
import { OUTCOME_MS } from '../hooks/useVeil';
import { formatCount } from '../services/cifras';
import { SONDEO_NORMAL_MS } from '../services/sondeo';
const REFRESH_MS = SONDEO_NORMAL_MS;
const REFRESH_RUNNING_MS = 4000;
function runsOnItsOwn(task: Task): boolean {
    return task.enabled && task.allowed_by_environment && !task.undecided;
}
export function Tasks() {
    const moment = useMoment();
    const mostrarOcultas = useShowHidden();
    const [busy, setBusy] = useState(false);
    const tasks = useQuery<{
        items: Task[];
    }>('/api/v1/tasks', undefined, busy ? REFRESH_RUNNING_MS : REFRESH_MS);
    const anyRunning = (tasks.data?.items ?? []).some((task) => task.running);
    useEffect(() => setBusy(anyRunning), [anyRunning]);
    const [running, setRunning] = useState<string | null>(null);
    const [terminada, setTerminada] = useState<string | null>(null);
    const { run: accion, failure } = useAction();
    const terminadaCorre = terminada
        ? tasks.data?.items.find((task) => task.name === terminada)?.running
        : undefined;
    useEffect(() => {
        if (!terminada || terminadaCorre)
            return;
        const reloj = setTimeout(() => setTerminada(null), OUTCOME_MS);
        return () => clearTimeout(reloj);
    }, [terminada, terminadaCorre]);
    async function setEnabled(name: string, enabled: boolean) {
        await accion(async () => {
            await api.patch(`/api/v1/tasks/${encodeURIComponent(name)}`, { enabled });
            tasks.reload();
        }, `enable:${name}`);
    }
    async function run(name: string) {
        setRunning(name);
        setTerminada(null);
        await accion(async () => {
            await api.post(`/api/v1/tasks/${encodeURIComponent(name)}/run`);
            tasks.reload();
            setTerminada(name);
        }, `run:${name}`);
        setRunning(null);
    }
    if (!tasks.data)
        return <Placeholder query={tasks} empty=""/>;
    const filas = tasks.data.items.filter((task) => !task.internal || mostrarOcultas);
    const verProceso = filas.some((task) => task.process);
    const recien = terminada ? tasks.data.items.find((task) => task.name === terminada) : undefined;
    return (<>
      <ErrorPanel error={failure}/>
      {recien && !recien.running && (<div className="note mono" style={{ color: statusColor(recien) }}>
          {recien.description || recien.name}: {statusText(recien)}
          {recien.last_message ? ` — ${recien.last_message}` : ''}
        </div>)}

      <div className="card">
        <table>
          <thead className="table-head">
            <tr>
              <th>Task</th>
              
              {verProceso && <th>Proc.</th>}
              <th>Schedule</th>
              <th>Last run</th>
              <th>Next run</th>
              <th>Result</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {filas.map((task) => (<tr className={[
                'table-row',
                runsOnItsOwn(task) || task.manual_only ? '' : 'is-off',
                task.parent ? 'is-sub' : '',
            ]
                .filter(Boolean)
                .join(' ')} key={task.name}>
                
                <td title={task.summary || undefined}>
                  <div className="task-name">
                    <span>{task.description || task.name}</span>
                    
                    {(task.internal || task.parent) && <HiddenTag label="internal"/>}
                  </div>
                  {task.running && task.progress && (<TaskProgressBar progress={task.progress}/>)}
                  
                  {!task.allowed_by_environment && (<div className="cell-sub">
                      Not scheduled: SCHEDULER_TASKS leaves out{' '}
                      <span className="mono">{task.name}</span>. Run it by hand, or change
                      the container setting.
                    </div>)}
                </td>
                {verProceso && (<td>
                    {task.process && (<span className="proc mono">{task.process}</span>)}
                  </td>)}
                <td>
                  <ScheduleCell task={task} onSaved={tasks.reload}/>
                </td>
                <td className="mono cell-data cell-when">{moment(task.last_finished_at)}</td>
                
                <td className={`mono cell-data cell-when${task.waiting_for ? ' is-struck' : ''}${task.undecided ? ' cell-dim' : ''}`} title={task.waiting_for
                ? `Would run then; waits for ${task.waiting_for === 'lidarr' ? 'the Lidarr connection' : 'your music'}.`
                : undefined}>
                  {moment(task.next_run_at)}
                </td>
                
                {task.waiting_for && !task.running ? (<td className="cell-status">
                    <span className="chip mono chip-waiting" title={ESPERA[task.waiting_for].hint}>
                      {ESPERA[task.waiting_for].chip}
                    </span>
                  </td>) : task.undecided && !task.running ? (<td className="mono cell-data cell-status cell-dim">off until you choose</td>) : (<td className="mono cell-data cell-status" style={{ color: statusColor(task) }} title={task.last_status === 'running' && !task.running
                    ? INTERRUPTED
                    : undefined}>
                    {statusText(task)}
                  </td>)}
                <td>
                  
                  <div className="task-actions">
                    
                    {(!task.manual_only || task.parent) && !task.internal && (<Toggle on={runsOnItsOwn(task)} disabled={!task.allowed_by_environment} onToggle={() => setEnabled(task.name, !runsOnItsOwn(task))} label={`Run ${task.description || task.name} on a schedule`} title={!task.allowed_by_environment
                    ? 'SCHEDULER_TASKS leaves this one out'
                    : task.undecided
                        ? 'Off until you choose'
                        : task.enabled
                            ? 'Runs on its own'
                            : 'Only when you ask'}/>)}
                    
                    {task.can_run && (<button className="btn" onClick={() => run(task.name)} disabled={running !== null || task.running}>
                        {running === task.name || task.running ? 'Running…' : 'Run'}
                      </button>)}
                  </div>
                </td>
              </tr>))}
          </tbody>
        </table>
      </div>
    </>);
}
function TaskProgressBar({ progress }: {
    progress: TaskProgress;
}) {
    const percent = progress.percent;
    return (<div className="task-progress">
      <div className="task-progress-bar">
        <span className={percent === null ? 'is-indeterminate' : ''} style={percent === null ? undefined : { width: `${percent}%` }}/>
      </div>
      <div className="task-progress-text mono">
        {progress.phase}
        {progress.total
            ? ` · ${formatCount(progress.current)} of ${formatCount(progress.total)} (${percent?.toFixed(0)}%)`
            : ''}
        {progress.detail ? ` · ${progress.detail}` : ''}
      </div>
    </div>);
}
const INTERRUPTED = 'It started and never reported an ending — Lydarr stopped mid-run. ' +
    'Nothing was lost; run it again when you want.';
function statusText(task: Task): string {
    if (task.running)
        return 'running';
    if (task.last_status === 'running')
        return 'interrupted';
    return task.last_status ?? '—';
}
function statusColor(task: Task): string {
    if (task.running)
        return 'var(--ac)';
    if (task.last_status === 'running')
        return 'var(--warn)';
    switch (task.last_status) {
        case 'complete':
            return 'var(--ok)';
        case 'incomplete':
            return 'var(--warn)';
        case 'failed':
        case 'aborted':
            return 'var(--err-bright)';
        default:
            return 'var(--text-dim)';
    }
}

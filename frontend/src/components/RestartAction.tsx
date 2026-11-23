import { useEffect, useRef, useState } from 'react';
import { api, apiUrl } from '../api/client';
import { ConfirmPanel } from './ConfirmPanel';
import { ErrorPanel } from './ErrorPanel';
import { useAction } from '../hooks/useAction';
import { type RestartState, pendingLine, restartPlan, restartWarning, waitForNewProcess, } from '../services/reinicio';
export function RestartAction({ state, onlyWhenPending = false, }: {
    state: RestartState;
    onlyWhenPending?: boolean;
}) {
    const [confirmando, setConfirmando] = useState(false);
    const [fase, setFase] = useState<'idle' | 'restarting' | 'timeout' | 'moved'>('idle');
    const reiniciar = useAction<boolean>();
    const corte = useRef<AbortController | null>(null);
    useEffect(() => () => corte.current?.abort(), []);
    const pending = state.pending ?? {};
    const linea = pendingLine(pending);
    const hayPendiente = linea !== '';
    if (!state.supervisor) {
        if (onlyWhenPending)
            return null;
        return (<span className="restart-note">
        Lydarr restarts with whatever started it — for example, by restarting its container.
      </span>);
    }
    if (onlyWhenPending && !hayPendiente && fase === 'idle')
        return null;
    const plan = restartPlan(pending, state.container ?? false, apiUrl(''), window.location);
    async function confirmar() {
        setConfirmando(false);
        const pedido = await reiniciar.run(async () => {
            await api.post('/api/v1/system/restart', {});
            return true;
        });
        if (!pedido)
            return;
        if (plan.kind === 'port') {
            setFase('moved');
            return;
        }
        setFase('restarting');
        corte.current = new AbortController();
        const signal = corte.current.signal;
        const volvio = await waitForNewProcess(async () => (await api.getUnder<{
            started_at: string;
        }>(plan.prefix, '/api/v1/about')).started_at, state.started_at, { signal });
        if (signal.aborted)
            return;
        if (!volvio)
            setFase('timeout');
        else if (plan.reloadTo)
            window.location.assign(plan.reloadTo);
        else
            window.location.reload();
    }
    return (<>
      {!onlyWhenPending && hayPendiente && (<span className="restart-pending mono">{linea}</span>)}
      {fase === 'idle' && !confirmando && (<button className={`btn${hayPendiente ? ' btn-restart' : ''}`} onClick={() => setConfirmando(true)} disabled={reiniciar.busy}>
          {reiniciar.busy ? 'Restarting…' : 'Restart'}
        </button>)}
      {(confirmando || fase !== 'idle' || reiniciar.failure) && (<div className="restart-below">
          {fase === 'restarting' && (<span>Restarting… the page reloads when Lydarr is back.</span>)}
          {fase === 'timeout' && (<span>
              Lydarr has not come back after a minute. Check whatever runs it, then reload this
              page.
            </span>)}
          {fase === 'moved' && plan.kind === 'port' && (<span>
              {plan.container ? (<>
                  Lydarr is restarting on port {plan.port} inside its container. It is reachable
                  again once the port mapping in your docker-compose points to {plan.port} and the
                  container is recreated.
                </>) : (<>
                  Lydarr is restarting on port {plan.port}. It should answer at{' '}
                  <a href={plan.address ?? undefined}>{plan.address}</a>; this page cannot check
                  it from here.
                </>)}
            </span>)}
          {confirmando && (<ConfirmPanel warning={restartWarning(plan)} confirmLabel="Restart" onCancel={() => setConfirmando(false)} onConfirm={confirmar}/>)}
          <ErrorPanel error={reiniciar.failure}/>
        </div>)}
    </>);
}

import { useState } from 'react';
import { api, saveBlob } from '../api/client';
import { useQuery } from '../api/hooks';
import type { Page } from '../api/types';
import { ErrorPanel } from '../components/ErrorPanel';
import { Pager } from '../components/Pager';
import { Placeholder } from '../components/Placeholder';
import { useAction } from '../hooks/useAction';
import { useExactMoment, useMoment } from '../hooks/useMoment';
import type { HistoryRow } from './historial';
import { actionLabel, actionTone, historyTable, summaryText, targetText, utf16le } from './historial';
import { countOf, formatCount } from '../services/cifras';
interface Entry {
    id: number;
    occurred_at: string;
    action: string;
    entity_type: string | null;
    entity_id: number | null;
    target: string | null;
    detail: Record<string, unknown> | null;
}
interface HistoryPage extends Page<Entry> {
    retention_days: number;
    actions: {
        action: string;
        count: number;
        routine: boolean;
    }[];
}
type Filtro = {
    kind: 'changes' | 'routine' | 'all';
} | {
    action: string;
};
const GRUPOS = {
    changes: 'Library changes',
    routine: 'Routine',
    all: 'Everything',
} as const;
function valorDe(filtro: Filtro): string {
    return 'kind' in filtro ? `kind:${filtro.kind}` : `action:${filtro.action}`;
}
function filtroDe(valor: string): Filtro {
    const [tipo, resto] = valor.split(':');
    if (tipo === 'action')
        return { action: resto };
    return { kind: resto as 'changes' | 'routine' | 'all' };
}
function retencion(dias: number): string {
    if (dias % 30 === 0)
        return `${dias / 30} month${dias === 30 ? '' : 's'}`;
    if (dias % 7 === 0)
        return `${dias / 7} week${dias === 7 ? '' : 's'}`;
    return countOf(dias, 'day');
}
export function History() {
    const moment = useMoment();
    const exacto = useExactMoment();
    const [filtro, setFiltro] = useState<Filtro>({ kind: 'changes' });
    const [offset, setOffset] = useState(0);
    const { run: accion, failure, busy } = useAction();
    const parametros = {
        kind: 'kind' in filtro && filtro.kind !== 'all' ? filtro.kind : undefined,
        action: 'action' in filtro ? filtro.action : undefined,
    };
    const history = useQuery<HistoryPage>('/api/v1/history', {
        offset,
        ...parametros,
    });
    async function descargar() {
        await accion(async () => {
            const cuerpo = (await api.get('/api/v1/history/export', parametros)) as {
                items: HistoryRow[];
            };
            const hoy = exacto(new Date().toISOString()).slice(0, 10);
            saveBlob(new Blob([utf16le(historyTable(cuerpo.items))], { type: 'text/csv;charset=utf-16le' }), `lydarr-history-${hoy}.csv`);
        }, 'download');
    }
    if (!history.data)
        return <Placeholder query={history} empty=""/>;
    const { data } = history;
    return (<>
      <div className="section-head">
        <span className="section-title">Action history</span>
        <span className="section-note mono">
          every action with a consequence · retention {retencion(data.retention_days)}
        </span>
        <div className="toolbar-spacer"/>
        <select className="select" aria-label="Filter the history" value={valorDe(filtro)} onChange={(event) => {
            setFiltro(filtroDe(event.target.value));
            setOffset(0);
        }}>
          {Object.entries(GRUPOS).map(([kind, etiqueta]) => (<option key={kind} value={`kind:${kind}`}>
              {etiqueta}
            </option>))}
          <optgroup label="One action">
            {data.actions.map((item) => (<option key={item.action} value={`action:${item.action}`}>
                {actionLabel(item.action)} ({formatCount(item.count)})
              </option>))}
          </optgroup>
        </select>
        <span className="toolbar-count mono">{formatCount(data.total)} entries</span>
        <button className="btn" onClick={descargar} disabled={busy}>
          {busy ? 'Preparing…' : 'Download'}
        </button>
      </div>

      <ErrorPanel error={failure}/>

      <div className="card">
        <table>
          <thead className="table-head">
            <tr>
              <th>When</th>
              <th>Action</th>
              <th>Target</th>
              <th>Detail</th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((entry) => (<tr className="table-row" key={entry.id}>
                <td className="mono cell-data cell-when">{moment(entry.occurred_at)}</td>
                <td>
                  <span className={`chip mono chip-action ${actionTone(entry.action, entry.detail)}`}>
                    {actionLabel(entry.action)}
                  </span>
                </td>
                <td>{targetText(entry.action, entry.target, entry.detail)}</td>
                <td className="mono cell-detail" title={summarize(entry.detail)}>
                  {summaryText(entry.action, entry.detail)}
                </td>
              </tr>))}
          </tbody>
        </table>
        {data.total === 0 && (<div className="placeholder">
            {'kind' in filtro && filtro.kind === 'changes'
                ? 'Nothing has changed the library yet. Routine passes are under Routine.'
                : 'Nothing has happened yet. Every action with a consequence lands here.'}
          </div>)}
      </div>

      <Pager offset={offset} limit={data.limit} total={data.total} onOffset={setOffset} previous="Newer" next="Older"/>
    </>);
}
function summarize(detail: Record<string, unknown> | null): string {
    if (!detail)
        return '—';
    return (Object.entries(detail)
        .filter(([, value]) => value !== null && value !== undefined && value !== '')
        .map(([key, value]) => `${key}: ${String(value)}`)
        .join(' · ') || '—');
}

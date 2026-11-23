import { useEffect, useState } from 'react';
import { api } from '../api/client';
import type { SystemMessage } from '../api/types';
import { useAction } from '../hooks/useAction';
import { useRelativeMoment } from '../hooks/useMoment';
import { avisarCambioDeNivel } from '../services/nivelRegistro';
interface LevelDetail {
    log_level?: string;
    previous?: string;
    expires_at?: string;
    shows_at?: string;
    expired?: boolean;
    enforced?: boolean;
    lines_per_query?: number | null;
}
export function ElevatedLogLevel({ message, onResolved, }: {
    message: SystemMessage;
    onResolved: () => void;
}) {
    const [busy, setBusy] = useState<string | null>(null);
    const { run: accion, failure: failed } = useAction();
    const detail = (message.detail ?? {}) as LevelDetail;
    const level = detail.log_level ?? 'debug';
    const previous = detail.previous ?? 'info';
    const expired = detail.expired === true;
    const perQuery = detail.lines_per_query;
    const enforced = detail.enforced !== false;
    const desde = detail.shows_at ? instante(detail.shows_at) : null;
    const [ahora, setAhora] = useState(() => Date.now());
    useEffect(() => {
        if (desde === null || desde <= ahora)
            return;
        const reloj = setTimeout(() => setAhora(Date.now()), desde - ahora);
        return () => clearTimeout(reloj);
    }, [desde, ahora]);
    const hace = useRelativeMoment();
    const vuelve = detail.expires_at ? hace(detail.expires_at) : null;
    const cuando = vuelve && (vuelve.startsWith('in ') ? vuelve : `at ${vuelve}`);
    async function run(label: string, path: string) {
        setBusy(label);
        await accion(async () => {
            await api.post(path);
            avisarCambioDeNivel();
            onResolved();
        });
        setBusy(null);
    }
    if (!expired && enforced && desde !== null && ahora < desde)
        return null;
    return (<div className={`band ${expired ? 'band-err' : 'band-warn'}`}>
      <div className="band-body">
        <div className="band-title">
          The log level is still on {level}
          {expired && enforced ? ' — it is going back on its own' : ''}
          {!expired && enforced && cuando ? ` — it goes back to ${previous} ${cuando}` : ''}
          {!enforced ? ' — and nothing is going to put it back' : ''}
        </div>
        <p className="band-text">
          <strong>Nothing is lost yet.</strong> {level} is meant for chasing one problem, not
          for running: it is not a level you want left on.{' '}
          {perQuery
            ? `On trace the noisy libraries are let loose — about ${perQuery} lines per database
               query — so the log ceiling is reached in hours of real work instead of months.`
            : 'On debug the noisy libraries stay quiet, so the log grows only a little.'}{' '}
          Once the ceiling is reached, every rotation drops the oldest file, and the history you
          may want later goes with it.
          {expired && enforced
            ? ` Nobody answered, so Lydarr is putting it back to ${previous}. Keep it if you are
               still looking into something.`
            : ''}
          {!enforced
            ? ` The deadline is not being applied: the task that would restore the level is not
               scheduled, so ${level} stays on until you put it back yourself.`
            : ''}
        </p>
        {failed && <p className="band-text is-failed">{failed}</p>}
      </div>
      <div className="band-actions">
        <button className="btn" disabled={busy !== null} onClick={() => run('extend', '/api/v1/logs/level/extend')}>
          {busy === 'extend' ? 'Keeping…' : 'Keep it 30 more minutes'}
        </button>
        <button className="btn btn-primary" disabled={busy !== null} onClick={() => run('restore', '/api/v1/logs/level/restore')}>
          {busy === 'restore' ? 'Restoring…' : `Back to ${previous} now`}
        </button>
      </div>
    </div>);
}
function instante(valor: string): number {
    return Date.parse(/[Z+]|-\d\d:\d\d$/.test(valor) ? valor : `${valor}Z`);
}

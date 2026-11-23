import { useCallback, useEffect, useState, useRef } from 'react';
import { api } from '../api/client';
import type { SystemMessage } from '../api/types';
import { anyRunning, MIGRATION_LOCKS, useRunningTasks } from '../hooks/useRunningTasks';
import { useAction } from '../hooks/useAction';
import { OUTCOME_MS, useEscape, useFocusTrap } from '../hooks/useVeil';
import { Count } from './Count';
import { formatCount } from '../services/cifras';
interface MigrationDetail {
    migration_files?: number;
    migration_pct?: number;
    migration_threshold_pct?: number;
    migration_from?: string | null;
    migration_to?: string | null;
    migration_with_lyrics?: number;
    migration_sample?: [
        string,
        string
    ][];
    scope?: string | null;
}
interface Applied {
    status: string;
    moved: number;
    lyrics: number;
    message: string | null;
    pending?: boolean;
}
export function PathMigration({ message, onApplied, onResolved, }: {
    message: SystemMessage;
    onApplied?: () => void;
    onResolved: () => void;
}) {
    const caja = useRef<HTMLDivElement>(null);
    useFocusTrap(caja);
    const [dismissed, setDismissed] = useState(false);
    const [showing, setShowing] = useState(false);
    const [applied, setApplied] = useState<Applied | null>(null);
    const { run, busy, failure: failed } = useAction<Applied | undefined>();
    const reconciliando = anyRunning(useRunningTasks(), MIGRATION_LOCKS);
    const close = useCallback(() => setDismissed(true), []);
    useEscape(close);
    useEffect(() => {
        if (applied === null)
            return;
        const reloj = setTimeout(() => {
            close();
            onResolved();
        }, OUTCOME_MS);
        return () => clearTimeout(reloj);
    }, [applied, close, onResolved]);
    if (dismissed)
        return null;
    const detail = (message.detail ?? {}) as MigrationDetail;
    const files = detail.migration_files ?? 0;
    const sample = detail.migration_sample ?? [];
    const scope = detail.scope ?? null;
    async function approve() {
        const outcome = await run(async () => {
            const cuerpo = (await api.post('/api/v1/reconcile/confirm-migration')) as Applied;
            if (cuerpo.status !== 'complete') {
                throw new Error(cuerpo.message ?? 'The reconcile did not run, so nothing moved.');
            }
            if (cuerpo.pending) {
                throw new Error('The pass completed but the migration is still pending. A scan of ' +
                    'another folder may have run in between — refresh the whole library ' +
                    'from Coverage and try again.');
            }
            return cuerpo;
        });
        if (outcome) {
            setApplied({ ...outcome, moved: outcome.moved ?? 0, lyrics: outcome.lyrics ?? 0 });
            onApplied?.();
        }
    }
    return (<div className="veil" onClick={close}>
      <div ref={caja} className="modal" onClick={(evento) => evento.stopPropagation()}>
        <div className="modal-head">
          <span className="migration-label mono">
            {applied ? 'DONE' : 'NEEDS CONFIRMATION'}
          </span>
          <strong>
            {applied
            ? 'The move has been applied'
            : scope
                ? 'Files appear to have moved'
                : 'The library appears to have moved'}
          </strong>
        </div>

        <div className="migration-body">
          {applied ? (<>
              
              <p className="migration-text">
                The files now point at their new paths.
                <strong> No audio was moved or rewritten.</strong>
              </p>
              <dl className="migration-counts">
                <Count label="Tracks" value={applied.moved}/>
                <Count label="Lyrics" value={applied.lyrics} note="kept from the database; their .lrc moves on the next write pass"/>
              </dl>
            </>) : (<>
              
              <p className="migration-text">
                {formatCount(files)} files — {detail.migration_pct ?? 0}% of{' '}
                {scope ? 'what this pass looked at' : 'the library'}, above the{' '}
                {detail.migration_threshold_pct ?? 0}% threshold — now sit at new paths
                with exactly the same audio. That is either a move to another disk or a
                large reorganisation. <strong>Nothing has been changed.</strong>
              </p>

              {scope && (<p className="migration-text is-dim">
                  This pass only looked at <span className="mono">{scope}</span>, so the
                  percentage is of that folder and not of your library.
                </p>)}

              
              {detail.migration_from && detail.migration_to ? (<div className="migration-prefixes mono">
                  <div className="migration-prefix">
                    <span className="migration-prefix-label">from</span>
                    <span>{detail.migration_from}</span>
                  </div>
                  <div className="migration-prefix">
                    <span className="migration-prefix-label">to</span>
                    <span className="is-new">{detail.migration_to}</span>
                  </div>
                </div>) : (<p className="migration-text is-dim">
                  The files did not all move the same way, so there is no single old and
                  new folder to show. Review the list before approving.
                </p>)}

              <dl className="migration-counts">
                <Count label="Files with matching audio" value={files}/>
                <Count label="Lyrics that follow them" value={detail.migration_with_lyrics ?? 0} note="rewritten from the database, not searched again"/>
              </dl>

              {showing && sample.length > 0 && (<div className="migration-sample mono">
                  {sample.map(([from, to]) => (<div className="migration-sample-row" key={from}>
                      <div>{from}</div>
                      <div className="is-new">{to}</div>
                    </div>))}
                  {files > sample.length && (<div className="migration-sample-more">
                      and {formatCount(files - sample.length)} more
                    </div>)}
                </div>)}
            </>)}

          
          {busy && (<p className="migration-text is-dim">
              Closing this hides the notice; it does not cancel the move.
            </p>)}

          {failed && <p className="migration-text is-failed">{failed}</p>}
        </div>

        <div className="modal-foot">
          {applied ? (<button className="btn btn-primary" onClick={close}>
              Close
            </button>) : (<>
              
              <button className="btn" onClick={close} title={busy ? 'Hides the notice; the move keeps going' : undefined}>
                Not now
              </button>
              <button className="btn" onClick={() => setShowing((value) => !value)} disabled={busy || sample.length === 0}>
                {showing ? 'Hide the list' : 'Review the list'}
              </button>
              <button className="btn btn-primary" onClick={approve} disabled={busy || reconciliando} title={reconciliando ? 'A reconcile is already running' : undefined}>
                {busy
                ? 'Applying…'
                : reconciliando
                    ? 'Reconcile running'
                    : 'Approve the move'}
              </button>
            </>)}
        </div>
      </div>
    </div>);
}

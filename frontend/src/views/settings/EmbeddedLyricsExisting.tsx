import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../../api/client';
import { useQuery } from '../../api/hooks';
import { Count } from '../../components/Count';
import { ErrorPanel } from '../../components/ErrorPanel';
import { useAction } from '../../hooks/useAction';
import { OUTCOME_MS, useEscape, useFocusTrap } from '../../hooks/useVeil';
import { href } from '../../router';
import { formatCount } from '../../services/cifras';
export type EmbeddedAction = 'remove' | 'replace';
interface Preview {
    setting: EmbeddedAction;
    with_lyric: number;
    junk_only: number;
    untouched: number;
}
interface Answer {
    setting: EmbeddedAction;
    queued?: boolean;
    left_as_they_are?: number;
}
export function EmbeddedLyricsExisting({ setting, onClose, }: {
    setting: EmbeddedAction;
    onClose: () => void;
}) {
    const caja = useRef<HTMLDivElement>(null);
    useFocusTrap(caja);
    useEscape(onClose);
    const preview = useQuery<Preview>('/api/v1/embedded-lyrics/preview', { setting });
    const { run, busy, failure } = useAction<Answer>();
    const [answer, setAnswer] = useState<Answer | null>(null);
    useEffect(() => {
        if (answer === null)
            return;
        const reloj = setTimeout(onClose, OUTCOME_MS);
        return () => clearTimeout(reloj);
    }, [answer, onClose]);
    const choose = useCallback(async (apply: boolean) => {
        const cuerpo = await run(() => api.post<Answer>('/api/v1/embedded-lyrics/existing', { setting, apply }));
        if (cuerpo)
            setAnswer(cuerpo);
    }, [run, setting]);
    const counts = preview.data;
    const verbo = setting === 'remove' ? 'Remove' : "Replace with Lydarr's";
    return (<div className="veil" role="dialog" aria-label="Embedded lyrics in your library">
      
      <div ref={caja} className="modal modal-narrow">
        <div className="modal-head">
          <span className="label">Embedded lyrics</span>
          <strong>{verbo}</strong>
        </div>

        <div className="migration-body">
          {answer ? (<p className="migration-text">
              {answer.queued === undefined ? (<>
                  {formatCount(answer.left_as_they_are ?? 0)} files are left as they
                  are. From now on it reaches new files, and any file whose lyric changes.
                </>) : (<>
                  {answer.queued
                    ? 'The Embedded lyrics task is queued.'
                    : 'The Embedded lyrics task was already queued.'}{' '}
                  Follow it in <a href={href('tasks')}>Tasks</a>.
                </>)}
            </p>) : (<>
              <p className="migration-text">
                From now on this reaches new files, and any file whose lyric changes. Apply it
                to the files already in your library too?
              </p>

              {counts ? (<dl className="migration-counts">
                  <Count label={setting === 'remove'
                    ? 'Embedded lyric removed'
                    : "Embedded lyric replaced with Lydarr's"} value={counts.with_lyric} note="files where Lydarr has the lyric"/>
                  <Count label="Checked for junk only" value={counts.junk_only} note="cleaned only if it is a web address or a few stray characters"/>
                  <Count label="Left alone" value={counts.untouched}/>
                </dl>) : (!preview.error && <p className="migration-text is-dim">Counting…</p>)}
              <ErrorPanel error={preview.error?.message}/>

              <p className="migration-text is-dim">
                An estimate, from the database. APE files are never touched. If you
                close this without choosing, the nightly task applies it to every file.
              </p>
            </>)}

          <ErrorPanel error={failure}/>
        </div>

        <div className="modal-foot">
          {answer ? (<button className="btn btn-primary" onClick={onClose}>
              Close
            </button>) : (<>
              <button className="btn" onClick={onClose}>
                Decide later
              </button>
              <button className="btn" onClick={() => choose(false)} disabled={busy || preview.loading}>
                Only new files
              </button>
              <button className="btn btn-primary" onClick={() => choose(true)} disabled={busy || preview.loading}>
                Existing files too
              </button>
            </>)}
        </div>
      </div>
    </div>);
}

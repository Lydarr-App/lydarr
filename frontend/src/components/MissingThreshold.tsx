import { useState } from 'react';
import { api } from '../api/client';
import type { SystemMessage } from '../api/types';
import { anyRunning, DISK_SCAN_LOCKS, TASK_SCAN_LIBRARY, useRunningTasks } from '../hooks/useRunningTasks';
import { useAction } from '../hooks/useAction';
import { formatCount } from '../services/cifras';
interface ThresholdDetail {
    root?: string;
    would_disappear?: number;
    files_total?: number;
    pct?: number;
    pct_root?: string;
    pct_gone?: number;
    pct_total?: number;
    threshold_pct?: number;
}
export function MissingThreshold({ message, onResolved, }: {
    message: SystemMessage;
    onResolved: () => void;
}) {
    const [busy, setBusy] = useState<string | null>(null);
    const corriendo = useRunningTasks();
    const { run: accion, failure: failed } = useAction();
    const detail = (message.detail ?? {}) as ThresholdDetail;
    const gone = detail.would_disappear ?? 0;
    const raiz = detail.pct_root ?? detail.root;
    async function run(label: string, path: string) {
        setBusy(label);
        await accion(async () => {
            await api.post(path);
            onResolved();
        });
        setBusy(null);
    }
    const escaneando = anyRunning(corriendo, DISK_SCAN_LOCKS);
    const bloqueo = escaneando ? 'A scan is already running' : undefined;
    return (<div className="band band-err">
      <div className="band-body">
        <div className="band-title">
          {detail.pct_root ? (<>
              {detail.pct_root}: {detail.pct ?? 0}% missing —{' '}
              {formatCount(detail.pct_gone ?? 0)} of {formatCount(detail.pct_total ?? 0)} files,
              over the {detail.threshold_pct ?? 0}% threshold
            </>) : (<>
              {formatCount(gone)} files would have disappeared — {detail.pct ?? 0}% of{' '}
              {formatCount(detail.files_total ?? 0)}, above the {detail.threshold_pct ?? 0}%
              threshold
            </>)}
        </div>
        <p className="band-text">
          <strong>Nothing was changed.</strong> No file was marked as missing and no lyric was
          touched. This almost always means the share went down partway through the scan, not
          that the music is gone — check that {raiz ?? 'the library root'} is mounted and
          scan again. If they really are gone, accept it and the scan will record them.
        </p>
        {failed && <p className="band-text is-failed">{failed}</p>}
      </div>
      <div className="band-actions">
        <button className="btn btn-primary" disabled={busy !== null || escaneando} title={bloqueo} onClick={() => run('scan', `/api/v1/tasks/${TASK_SCAN_LIBRARY}/run`)}>
          {busy === 'scan' ? 'Scanning…' : escaneando ? 'Scan running' : 'Re-scan disk'}
        </button>
        <button className="btn" disabled={busy !== null || escaneando} title={bloqueo} onClick={() => run('accept', '/api/v1/scan/accept-missing')}>
          {busy === 'accept' ? 'Accepting…' : 'Accept as real'}
        </button>
      </div>
    </div>);
}

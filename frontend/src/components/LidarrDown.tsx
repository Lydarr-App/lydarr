import { useState } from 'react';
import { api } from '../api/client';
import type { Circuit } from '../api/types';
import { anyRunning, PROBE_LOCKS, TASK_CHECK_LIDARR, useRunningTasks } from '../hooks/useRunningTasks';
export function LidarrDown({ circuit, onRetried, }: {
    circuit: Circuit;
    onRetried: () => void;
}) {
    const [busy, setBusy] = useState(false);
    const sondeando = anyRunning(useRunningTasks(), PROBE_LOCKS);
    async function retry() {
        setBusy(true);
        try {
            await api.post(`/api/v1/tasks/${TASK_CHECK_LIDARR}/run`);
        }
        catch {
        }
        finally {
            setBusy(false);
            onRetried();
        }
    }
    return (<div className="band band-warn">
      <div className="band-body">
        <div className="band-title">
          Lidarr is not responding — {circuit.consecutive_failures} failed attempts
        </div>
        <p className="band-text">
          Lydarr keeps retrying on its own, next in{' '}
          {Math.round(circuit.seconds_until_probe)} s. Everything already known stays
          available: the library, the coverage and the lyrics on disk are all read from
          Lydarr’s own database. What stops until Lidarr comes back is syncing the catalogue
          and fetching new artwork — and <strong>nothing will be written</strong> in the
          meantime.
          {circuit.last_failure ? ` Last error: ${circuit.last_failure}` : ''}
        </p>
      </div>
      <button className="btn" onClick={retry} disabled={busy || sondeando} title={sondeando ? 'A check is already running' : undefined}>
        {busy ? 'Checking…' : sondeando ? 'Checking…' : 'Retry now'}
      </button>
    </div>);
}

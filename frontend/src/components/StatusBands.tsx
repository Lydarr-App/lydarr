import { useCallback, useEffect, useState } from 'react';
import { useQuery } from '../api/hooks';
import type { Health, SetupStatus, SystemMessage } from '../api/types';
import { AvisoPrimeraPasada } from './AvisoPrimeraPasada';
import { ElevatedLogLevel } from './ElevatedLogLevel';
import { LidarrDown } from './LidarrDown';
import { MissingThreshold } from './MissingThreshold';
import { PathMigration } from './PathMigration';
import { SetupBand } from './SetupBand';
import { SONDEO_NORMAL_MS } from '../services/sondeo';
export const MESSAGES_REFRESH_MS = SONDEO_NORMAL_MS;
const LIDARR = 'lidarr';
const KEY_MISSING_THRESHOLD = 'missing_files_threshold_exceeded';
const KEY_PATH_MIGRATION = 'path_migration_needs_confirmation';
const KEY_LOG_LEVEL = 'log_level_elevated';
export function StatusBands({ health, setup = null, }: {
    health: Health | null;
    setup?: SetupStatus | null;
}) {
    const [abierto, setAbierto] = useState<SystemMessage | null>(null);
    const messages = useQuery<{
        items: SystemMessage[];
    }>(health ? '/api/v1/messages' : null, undefined, MESSAGES_REFRESH_MS);
    const raised = (messages.data?.items ?? []).filter((item) => item.read_at === null);
    const migration = raised.find((item) => item.key === KEY_PATH_MIGRATION);
    const [aplicado, setAplicado] = useState(false);
    const aplicó = useCallback(() => setAplicado(true), []);
    const resuelto = useCallback(() => {
        setAplicado(false);
        setAbierto(null);
        messages.reload();
    }, [messages.reload]);
    useEffect(() => {
        if (migration)
            setAbierto(migration);
        else if (!aplicado)
            setAbierto(null);
    }, [migration, aplicado]);
    if (!health)
        return null;
    const openCircuits = Object.entries(health.circuits).filter(([name, circuit]) => circuit.state === 'open' && name !== LIDARR);
    const lidarr = health.circuits[LIDARR];
    const threshold = raised.find((item) => item.key === KEY_MISSING_THRESHOLD);
    const logLevel = raised.find((item) => item.key === KEY_LOG_LEVEL);
    return (<>
      
      <SetupBand setup={setup} runningTasks={health.running_tasks ?? []}/>
      <AvisoPrimeraPasada />

      {lidarr && lidarr.state !== 'closed' && (<LidarrDown circuit={lidarr} onRetried={messages.reload}/>)}

      {openCircuits.map(([name, circuit]) => (<div className="band band-err" key={name}>
          <div className="band-body">
            <div className="band-title">
              {name} cannot be reached — circuit open after {circuit.consecutive_failures}{' '}
              consecutive failures
            </div>
            <p className="band-text">
              Queries are paused and the work is queued. Next probe in{' '}
              {Math.round(circuit.seconds_until_probe)} s. Everything already stored stays
              available, and nothing is lost: the queue resumes when the service comes back.
              {circuit.last_failure ? ` Last failure: ${circuit.last_failure}` : ''}
            </p>
          </div>
        </div>))}

      {threshold && <MissingThreshold message={threshold} onResolved={messages.reload}/>}

      {abierto && (<PathMigration message={abierto} onApplied={aplicó} onResolved={resuelto}/>)}
      
      {logLevel && <ElevatedLogLevel message={logLevel} onResolved={messages.reload}/>}
    </>);
}

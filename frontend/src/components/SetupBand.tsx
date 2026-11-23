import type { SetupStatus } from '../api/types';
import { href } from '../router';
import { FALTA, firstRunState } from './primeraPartida';
export function SetupBand({ setup, runningTasks, }: {
    setup: SetupStatus | null;
    runningTasks: readonly string[];
}) {
    if (firstRunState(runningTasks) !== null) {
        return (<div className="band band-ac" role="status">
        <span className="band-dot" aria-hidden="true"/>
        <div className="band-body">
          <div className="band-title">First sync and scan running.</div>
          <p className="band-text">
            Artists appear here as Lidarr’s catalogue arrives, then the scan fingerprints every
            audio file, which can take a while on a large library. You can use Lydarr meanwhile.
          </p>
        </div>
        
        <a className="band-link" href={href('tasks')}>
          Follow it in Tasks →
        </a>
      </div>);
    }
    const falta = setup?.pending?.[0];
    if (!setup || !falta || !(falta in FALTA))
        return null;
    return (<div className="band band-warn">
      <span className="band-dot is-warn" aria-hidden="true"/>
      <div className="band-body">
        <div className="band-title">{FALTA[falta].title}</div>
        <p className="band-text">{FALTA[falta].text}</p>
      </div>
      
      <a className="band-link" href={href('settings', 'lidarr')}>
        Settings →
      </a>
      <a className="btn btn-primary" href={href('setup', setup.first_step ?? 1)}>
        Set up
      </a>
    </div>);
}

import { useCallback } from 'react';
import { api, apiUrl } from '../../api/client';
import type { SetupStatus } from '../../api/types';
import { navigate, type Route } from '../../router';
import { Assistant } from './Assistant';
import { Welcome } from './Welcome';
export function Inicio({ route, setup, version, }: {
    route: Route;
    setup: SetupStatus | null;
    version: string;
}) {
    const bienvenida = route.view === 'welcome';
    const finishLater = useCallback(() => {
        api.post('/api/v1/setup/close', {}).catch(() => { });
        navigate('artists');
    }, []);
    return (<div className="setup-page quaver is-page">
      <div className="setup-top">
        <img src={apiUrl('/brand/mark.svg')} alt="" width={22} height={22}/>
        <span className="setup-top-title">{bienvenida ? 'Lydarr' : 'Set up Lydarr'}</span>
        <span className="setup-top-gap"/>
        <span className="modal-note">
          {bienvenida
            ? 'You can set it up later from Settings.'
            : 'What you saved stays. A band tells you what is missing.'}
        </span>
        <button type="button" className="btn" onClick={finishLater}>
          Finish later ×
        </button>
      </div>

      {bienvenida ? (<Welcome version={version} onStart={() => navigate('setup', 1)}/>) : (<Assistant step={Number(route.segments[1]) || 1} setup={setup} onFinished={() => navigate('artists')}/>)}
    </div>);
}

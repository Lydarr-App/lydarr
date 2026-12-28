import { lazy, Suspense, useEffect, useRef } from 'react';
import { ApiError, onMutation, setActionTimeout } from './api/client';
import { useQuery } from './api/hooks';
import type { Health, SetupStatus } from './api/types';
import { Boundary, ShellBoundary } from './components/Boundary';
import { Header } from './components/Header';
import { Sidebar } from './components/Sidebar';
import { SignIn } from './components/SignIn';
import { StatusBands } from './components/StatusBands';
import { WhatsNewOnStart } from './components/WhatsNew';
import { NewVersionBand } from './components/NewVersionBand';
import { opensOnItsOwn } from './components/primeraPartida';
import { useAccent } from './hooks/useAccent';
import { useCollapsed } from './hooks/useCollapsed';
import { DateFormatContext, TimezoneContext, dateFormatFrom } from './hooks/useMoment';
import { ConfiguredContext } from './hooks/useConfigured';
import { RunningTasksContext } from './hooks/useRunningTasks';
import { ShowHiddenContext } from './hooks/useShowHidden';
import { RecycleBinContext } from './hooks/useRecycleBin';
import { useSession } from './hooks/useSession';
import { navigate, useRoute } from './router';
import { isFullHeight, renderView } from './views';
import { SONDEO_NORMAL_MS } from './services/sondeo';
const Inicio = lazy(() => import('./views/inicio').then((m) => ({ default: m.Inicio })));
const RUTAS_INICIO = new Set(['welcome', 'setup']);
const HEALTH_REFRESH_MS = SONDEO_NORMAL_MS;
export function App() {
    const route = useRoute();
    const session = useSession();
    useAccent(session.authenticated);
    const [collapsed, toggleCollapsed] = useCollapsed();
    const health = useQuery<Health>(session.authenticated ? '/api/v1/health' : null, undefined, HEALTH_REFRESH_MS);
    const setup = useQuery<SetupStatus>(session.authenticated ? '/api/v1/setup' : null, undefined, HEALTH_REFRESH_MS);
    useEffect(() => onMutation(setup.reload), [setup.reload]);
    const mirada = useRef(false);
    const enInicio = RUTAS_INICIO.has(route.view);
    useEffect(() => {
        if (!setup.data || mirada.current)
            return;
        mirada.current = true;
        if (opensOnItsOwn(setup.data) && !enInicio)
            navigate('welcome');
    }, [setup.data, enInicio]);
    useEffect(() => {
        setActionTimeout(health.data?.action_timeout_ms);
    }, [health.data?.action_timeout_ms]);
    useEffect(() => onMutation(health.reload), [health.reload]);
    useEffect(() => {
        document.title = health.data?.instance_name || 'Lydarr';
    }, [health.data?.instance_name]);
    if (session.loading) {
        return <div className="placeholder mono">Loading…</div>;
    }
    if (session.unreachable) {
        return (<div className="gate">
        <div className="gate-card error-panel">
          <strong>Lydarr is not responding.</strong>
          <div className="error-detail mono">
            The interface loaded but the API did not answer. Check that the service is running.
          </div>
          <button className="btn error-retry" onClick={session.refresh}>
            Retry
          </button>
        </div>
      </div>);
    }
    if (!session.authenticated) {
        return (<SignIn onSignedIn={session.refresh} authMethod={session.authMethod} signInAvailable={session.signInAvailable}/>);
    }
    return (<TimezoneContext value={health.data?.timezone}>
      <DateFormatContext value={dateFormatFrom(health.data)}>
      
      <ConfiguredContext value={health.data?.configured ?? true}>
      <ShowHiddenContext value={health.data?.show_hidden ?? false}>
      <RecycleBinContext value={health.data?.recycle_enabled ?? true}>
        <RunningTasksContext value={health.data?.running_tasks ?? []}>
        {enInicio ? (<Suspense fallback={<div className="placeholder mono">Loading…</div>}>
            <Inicio route={route} setup={setup.data} version={health.data?.version ?? ''}/>
          </Suspense>) : (<div className={`app-shell${collapsed ? ' is-collapsed' : ''}`}>
          
          <ShellBoundary>
            <Sidebar route={route} health={health.data} collapsed={collapsed} onToggle={toggleCollapsed}/>
          </ShellBoundary>
          <div className="app-main">
            <ShellBoundary>
              <Header route={route} logOut={session.canSignOut
                ? { username: session.username, onSignedOut: session.refresh }
                : undefined}/>
              
              {health.error instanceof ApiError && health.error.status === 401 && (<div className="band band-warn" role="alert">
                  <span className="band-dot is-warn" aria-hidden="true"/>
                  <div className="band-body">
                    <div className="band-title">This page has an old API key</div>
                    <p className="band-text">
                      Lydarr was reinstalled or its API key changed. Reload the page to pick up
                      the new one.
                    </p>
                  </div>
                  <button className="btn btn-primary" onClick={() => window.location.reload()}>
                    Reload
                  </button>
                </div>)}
              <NewVersionBand serverVersion={health.data?.version}/>
              <StatusBands health={health.data} setup={setup.data}/>
            </ShellBoundary>
            
            
            
            <main className={`app-view${isFullHeight(route) ? ' is-full' : ' quaver is-page'}`} data-view={route.segments[0] ?? ''}>
              <Boundary key={route.segments.join('/')}>{renderView(route)}</Boundary>
            </main>
            
            <ShellBoundary>
              <WhatsNewOnStart />
            </ShellBoundary>
          </div>
        </div>)}
        </RunningTasksContext>
      </RecycleBinContext>
      </ShowHiddenContext>
      </ConfiguredContext>
      </DateFormatContext>
    </TimezoneContext>);
}

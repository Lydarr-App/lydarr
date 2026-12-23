import { lazy, Suspense, type ReactNode } from 'react';
import type { Route } from '../router';
const About = lazy(() => import('./About').then((m) => ({ default: m.About })));
const ApiAndWebhooks = lazy(() => import('./ApiAndWebhooks').then((m) => ({ default: m.ApiAndWebhooks })));
const AlbumDetail = lazy(() => import('./AlbumDetail').then((m) => ({ default: m.AlbumDetail })));
const ArtistDetail = lazy(() => import('./ArtistDetail').then((m) => ({ default: m.ArtistDetail })));
const ComingLater = lazy(() => import('./ComingLater').then((m) => ({ default: m.ComingLater })));
const Coverage = lazy(() => import('./Coverage').then((m) => ({ default: m.Coverage })));
const History = lazy(() => import('./History').then((m) => ({ default: m.History })));
const Library = lazy(() => import('./Library').then((m) => ({ default: m.Library })));
const Logs = lazy(() => import('./Logs').then((m) => ({ default: m.Logs })));
const Messages = lazy(() => import('./Messages').then((m) => ({ default: m.Messages })));
const Problems = lazy(() => import('./Problems').then((m) => ({ default: m.Problems })));
const Review = lazy(() => import('./Review').then((m) => ({ default: m.Review })));
const SettingsView = lazy(() => import('./settings').then((m) => ({ default: m.SettingsView })));
const Tasks = lazy(() => import('./Tasks').then((m) => ({ default: m.Tasks })));
const Backup = lazy(() => import('./Backup').then((m) => ({ default: m.Backup })));
const EmptyFolders = lazy(() => import('./EmptyFolders').then((m) => ({ default: m.EmptyFolders })));
const MyCollection = lazy(() => import('./MyCollection').then((m) => ({ default: m.MyCollection })));
const FULL_HEIGHT_VIEWS = new Set(['uncataloged']);
export function isFullHeight(route: Route): boolean {
    return FULL_HEIGHT_VIEWS.has(route.segments[0] ?? '');
}
export function renderView(route: Route) {
    return <Suspense fallback={<div className="placeholder">Loading…</div>}>{vista(route)}</Suspense>;
}
function vista(route: Route): ReactNode {
    const [view, param] = route.segments;
    switch (view) {
        case undefined:
        case '':
        case 'artists':
            return <Library />;
        case 'artist':
            return param ? <ArtistDetail key={param} id={param}/> : <Library />;
        case 'album':
            return param ? <AlbumDetail key={param} id={param}/> : <Library />;
        case 'coverage':
            return <Coverage tab={param}/>;
        case 'uncataloged':
            return <MyCollection initialNode={param}/>;
        case 'empty-folders':
            return <EmptyFolders />;
        case 'problems':
            return <Problems />;
        case 'review':
            return <Review />;
        case 'api':
            return <ApiAndWebhooks tab={param}/>;
        case 'tasks':
            return <Tasks />;
        case 'backup':
            return <Backup />;
        case 'messages':
            return <Messages />;
        case 'history':
            return <History />;
        case 'logs':
            return <Logs />;
        case 'about':
            return <About />;
        case 'settings':
            return <SettingsView page={param ?? 'general'}/>;
        case 'editor':
        case 'contribute':
            return <ComingLater which={view}/>;
        default:
            return <NotBuiltYet view={view}/>;
    }
}
function NotBuiltYet({ view }: {
    view: string;
}) {
    return (<div className="placeholder">
      <div className="mono">{view}</div>
      <p>This view is not built yet.</p>
    </div>);
}

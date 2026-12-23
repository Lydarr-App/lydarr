import { useState, type ReactNode } from 'react';
import { apiUrl, getApiKey } from '../api/client';
import { useQuery } from '../api/hooks';
import { HiddenTag } from '../components/HiddenTag';
import { PageTabs } from '../components/PageTabs';
import { Placeholder } from '../components/Placeholder';
import { plexLine, type PlexStatus } from '../components/plexEstado';
import { useCopied } from '../hooks/useCopied';
import { useMoment } from '../hooks/useMoment';
import { useShowHidden } from '../hooks/useShowHidden';
import { href } from '../router';
import { coincide, palabras } from '../services/filtro';
import { enTabla } from '../services/tabla';
import { formatCount } from '../services/cifras';
interface Usage {
    since: string;
    totals: {
        requests: number;
        served_local: number;
        forwarded: number;
        errors: number;
        rejected: number;
    };
    last_at: string | null;
    served_local_pct: number;
    endpoints: {
        day: string;
        api: string;
        endpoint: string;
        requests: number;
        served_local: number;
        forwarded: number;
        errors: number;
        rejected: number;
        last_at: string;
    }[];
}
interface WebhookRun {
    id: number;
    received_at: string;
    processed_at: string;
    mode: 'normal' | 'avalanche';
    outcome: string;
    artist_name: string | null;
    artists: number;
    events: Record<string, number>;
    lyrics_found: number;
    detail: string | null;
}
interface WebhookStatus {
    mode: 'idle' | 'processing' | 'waiting_for_calm';
    pending_artists: number;
    window_seconds: number;
    events_received: number;
    events_ignored: number;
    wrong_token: number;
    invalid_body: number;
    last_event_at: string | null;
    last_test_at: string | null;
    artist_passes: number;
    full_syncs: number;
    lyrics_found: number;
    recent: WebhookRun[];
}
interface WebhookSettings {
    webhook_token: string;
}
interface ApiRoutes {
    base: string;
    total: number;
    routes: {
        method: string;
        path: string;
        summary: string;
        group: string;
    }[];
}
interface LrclibSettings {
    lrclib_api_requires_key: boolean;
    lrclib_api_forwards: boolean;
}
type TabKey = 'lydarr' | 'lrclib' | 'webhook';
const TABS: {
    key: TabKey;
    label: string;
}[] = [
    { key: 'lydarr', label: 'Lydarr API' },
    { key: 'lrclib', label: 'LRCLIB-compatible' },
    { key: 'webhook', label: 'Lidarr webhook' },
];
const LRCLIB_ROUTES = [
    {
        method: 'GET',
        path: '/api/get',
        what: 'one lyric by artist, track, album and duration',
    },
    { method: 'GET', path: '/api/get/{id}', what: 'one lyric by its id' },
    { method: 'GET', path: '/api/search', what: 'search by text or by fields' },
];
export function ApiAndWebhooks({ tab }: {
    tab?: string;
}) {
    const activo = TABS.find((item) => item.key === tab)?.key ?? 'lydarr';
    return (<>
      <PageTabs label="API & webhooks" active={activo} tabs={TABS.map((item) => ({ ...item, href: href('api', item.key) }))}/>

      {activo === 'lydarr' && <LydarrTab />}
      {activo === 'lrclib' && <LrclibTab />}
      {activo === 'webhook' && <WebhookTab />}
    </>);
}
function fullUrl(path: string): string {
    return `${window.location.origin}${apiUrl(path)}`;
}
function LydarrTab() {
    const base = fullUrl('/api/v1');
    const plex = useQuery<PlexStatus>('/api/v1/plex');
    const cuando = useMoment();
    const lineaPlex = plex.data ? plexLine(plex.data, (valor) => cuando(valor)) : null;
    return (<>
      <div className="card">
        <ConnHead title="Connection" badge="KEY, ALWAYS" tone="var(--warn)"/>
        <div className="conn-body">
          <ConnRow label="Base URL">
            <span className="mono">{base}</span>
            <CopyButton text={base} label="Copy API URL"/>
          </ConnRow>
          <ConnRow label="API key">
            <span>
              Use the API key from <a href={href('settings', 'general')}>Settings › General</a>, in
              the <span className="mono">X-Api-Key</span> header of every request.
            </span>
          </ConnRow>
          {lineaPlex && (<ConnRow label="Plex">
              <span className="mono" style={{ color: lineaPlex.tone }}>
                {lineaPlex.text}
              </span>
              <a href={href('settings', 'connect')}>Settings › Connect</a>
            </ConnRow>)}
        </div>
      </div>

      <div className="card">
        <ConnHead title="Example" note="search the library"/>
        <div className="conn-example">
          <pre className="conn-code">
            {`GET /api/v1/search?q={artist}\nX-Api-Key: {api_key}\n\ncurl -H "X-Api-Key: {api_key}" \\\n  "${base}/search?q={artist}"`}
          </pre>
          <pre className="conn-code">
            {`200  {\n  "query": "{artist}",\n  "too_short": false,\n  "artists": [{ "id": 12, "name": "{artist}" }],\n  "albums": [{ "id": 87, "title": "{album}",\n               "year": {year}, "artist_id": 12, "artist": "{artist}" }],\n  "tracks": [ … ],\n  "uncataloged": []\n}\n\n401  missing or wrong key`}
          </pre>
        </div>
      </div>

      <OwnUsage />

      <EndpointList />
    </>);
}
function OwnUsage() {
    const usage = useQuery<Usage>('/api/v1/api-usage', { days: 7, api: 'v1' });
    const moment = useMoment();
    if (!usage.data)
        return <Placeholder query={usage} empty=""/>;
    const porEndpoint = new Map<string, {
        requests: number;
        rejected: number;
        errors: number;
        last: string;
    }>();
    for (const row of usage.data.endpoints) {
        const antes = porEndpoint.get(row.endpoint);
        porEndpoint.set(row.endpoint, {
            requests: (antes?.requests ?? 0) + row.requests,
            rejected: (antes?.rejected ?? 0) + row.rejected,
            errors: (antes?.errors ?? 0) + row.errors,
            last: antes && antes.last > row.last_at ? antes.last : row.last_at,
        });
    }
    const filas = [...porEndpoint].sort((a, b) => b[1].requests - a[1].requests);
    const { totals } = usage.data;
    return (<>
      <div className="section-head">
        <span className="section-title">Usage · last 7 days</span>
        <span className="section-note mono">
          calls from other apps; the interface is not counted
        </span>
      </div>

      <div className="kpi-grid">
        <div className="card kpi">
          <div className="label">External requests</div>
          <div className="kpi-note mono">with or without a valid key</div>
          <div className="kpi-value" style={{ color: 'var(--ac)' }}>
            {formatCount(totals.requests)}
          </div>
        </div>
        <div className="card kpi">
          <div className="label">Rejected</div>
          <div className="kpi-note mono">missing or wrong key</div>
          <div className="kpi-value" style={totals.rejected ? { color: 'var(--err)' } : undefined}>
            {formatCount(totals.rejected)}
          </div>
        </div>
        <div className="card kpi">
          <div className="label">Errors</div>
          <div className="kpi-note mono">Lydarr failed to answer</div>
          <div className="kpi-value">{formatCount(totals.errors)}</div>
        </div>
        <div className="card kpi">
          <div className="label">Last external call</div>
          <div className="kpi-note mono">any endpoint</div>
          <div className="kpi-value conn-last">
            {usage.data.last_at ? moment(usage.data.last_at) : '—'}
          </div>
        </div>
      </div>

      <div className="card">
        <table>
          <thead className="table-head">
            <tr>
              <th>Endpoint</th>
              <th>Requests</th>
              <th>Rejected</th>
              <th>Errors</th>
              <th>Last call</th>
            </tr>
          </thead>
          <tbody>
            {filas.map(([endpoint, fila]) => {
            const [method, path] = endpoint.split(' ');
            return (<tr className="table-row" key={endpoint}>
                  <td className="mono cell-data">
                    <MethodChip method={method}/> {path}
                  </td>
                  <td className="mono cell-data is-key">{fila.requests}</td>
                  <td className="mono cell-data is-key">{fila.rejected}</td>
                  <td className="mono cell-data is-key">{fila.errors}</td>
                  <td className="mono cell-data">{moment(fila.last)}</td>
                </tr>);
        })}
          </tbody>
        </table>
        {filas.length === 0 && (<div className="placeholder">No other app has called the API in the last 7 days.</div>)}
      </div>
    </>);
}
function EndpointList() {
    const routes = useQuery<ApiRoutes>('/api/v1/api-routes');
    const [abiertos, setAbiertos] = useState<Set<string>>(new Set());
    const [filtro, setFiltro] = useState('');
    if (!routes.data)
        return <Placeholder query={routes} empty=""/>;
    const buscadas = palabras(filtro);
    const buscado = buscadas.length > 0;
    const visibles = routes.data.routes.filter((route) => coincide(buscadas, route.path, route.summary));
    const grupos = new Map<string, ApiRoutes['routes']>();
    for (const route of visibles) {
        grupos.set(route.group, [...(grupos.get(route.group) ?? []), route]);
    }
    function alternar(grupo: string) {
        setAbiertos((antes) => {
            const despues = new Set(antes);
            if (despues.has(grupo))
                despues.delete(grupo);
            else
                despues.add(grupo);
            return despues;
        });
    }
    return (<>
      <div className="section-head">
        <span className="section-title">Endpoints · {routes.data.total}</span>
        <label className="section-note conn-filter">
          Filter
          <input className="input" type="search" value={filtro} placeholder="path or description" onChange={(event) => setFiltro(event.target.value)}/>
        </label>
      </div>

      <div className="card">
        {[...grupos].map(([grupo, rutas]) => {
            const abierto = Boolean(buscado) || abiertos.has(grupo);
            return (<div key={grupo} className="endpoint-group">
              <button className="endpoint-group-head" aria-expanded={abierto} onClick={() => alternar(grupo)}>
                <span className="mono endpoint-arrow">{abierto ? '▾' : '▸'}</span>
                <span className="endpoint-group-name">{groupLabel(grupo)}</span>
                <span className="mono endpoint-count">{rutas.length}</span>
              </button>
              {abierto && (<table className="endpoint-table">
                  <tbody>
                    {rutas.map((route) => (<tr className="table-row" key={`${route.method} ${route.path}`}>
                        <td className="conn-method">
                          <MethodChip method={route.method}/>
                        </td>
                        <td className="mono cell-data">{route.path}</td>
                        <td className="cell-data conn-what">{route.summary}</td>
                      </tr>))}
                  </tbody>
                </table>)}
            </div>);
        })}
        {grupos.size === 0 && <div className="placeholder">No endpoint matches the filter.</div>}
      </div>
    </>);
}
function groupLabel(group: string): string {
    const texto = group.replace(/-/g, ' ');
    return texto.charAt(0).toUpperCase() + texto.slice(1);
}
function LrclibTab() {
    const settings = useQuery<LrclibSettings>('/api/v1/settings');
    const usage = useQuery<Usage>('/api/v1/api-usage', {
        days: 7,
        api: 'lrclib',
    });
    const base = fullUrl('/api');
    return (<>
      {settings.data ? (<LrclibConnection base={base} settings={settings.data}/>) : (<Placeholder query={settings} empty=""/>)}

      <div className="conn-pair">
        <div className="card">
          <ConnHead title={`Endpoints · ${LRCLIB_ROUTES.length}`} note="same shape as lrclib.net"/>
          <table>
            <tbody>
              {LRCLIB_ROUTES.map((route) => (<tr className="table-row" key={route.path}>
                  <td className="conn-method">
                    <MethodChip method={route.method}/>
                  </td>
                  <td className="mono cell-data">{route.path}</td>
                  <td className="cell-data conn-what">{route.what}</td>
                </tr>))}
            </tbody>
          </table>
        </div>
        <div className="card">
          <ConnHead title="Example"/>
          <div className="conn-example is-stacked">
            <pre className="conn-code">
              {'GET /api/get?artist_name={artist}&track_name={track}\n    &album_name={album}&duration={seconds}'}
            </pre>
            <pre className="conn-code">
              {'200  {\n  "id": 4182,\n  "trackName": "{track}",\n  "artistName": "{artist}",\n  "duration": {seconds},\n  "instrumental": false,\n  "plainLyrics": "…",\n  "syncedLyrics": "[00:31.20] …"\n}'}
            </pre>
          </div>
        </div>
      </div>

      <div className="section-head">
        <span className="section-title">Usage · last 7 days</span>
        <span className="section-note mono">
          what is served locally never reaches the community service
        </span>
      </div>

      {usage.data ? <LrclibUsage usage={usage.data}/> : <Placeholder query={usage} empty=""/>}
    </>);
}
function LrclibConnection({ base, settings }: {
    base: string;
    settings: LrclibSettings;
}) {
    const showHidden = useShowHidden();
    const pideClave = settings.lrclib_api_requires_key;
    const conClave = pideClave ? `${base}?api_key=${getApiKey()}` : base;
    const enPantalla = pideClave ? `${base}?api_key=••••${getApiKey().slice(-4)}` : base;
    return (<div className="card">
      <ConnHead title="Connection" badge={pideClave ? 'KEY, READ ONLY' : 'OPEN, READ ONLY'} tone={pideClave ? 'var(--ac)' : 'var(--warn)'}/>
      <div className="conn-body">
        <ConnRow label="For your player">
          <span className="mono">{enPantalla}</span>
          <CopyButton text={conClave} label={pideClave ? 'Copy player URL with key' : 'Copy player URL'}/>
        </ConnRow>
        <ConnRow label="API key">
          {pideClave ? (<span>
              The one from Settings › General, in the <span className="mono">X-Api-Key</span> header
              or as <span className="mono">?api_key=</span> in the URL: a player can only change the
              server address, not add a header.
            </span>) : (<span className="conn-what">
              not needed: anyone who can reach Lydarr can read lyrics through it.
            </span>)}
        </ConnRow>
        <ConnRow label="Asks for the key">
          <YesNo value={pideClave}/>
          <a href={href('settings', 'general')}>Settings › General</a>
        </ConnRow>
        
        {showHidden && (<ConnRow label="Forwards misses">
            <YesNo value={settings.lrclib_api_forwards}/>
            <HiddenTag label="internal"/>
          </ConnRow>)}
      </div>
    </div>);
}
function LrclibUsage({ usage }: {
    usage: Usage;
}) {
    return (<>
      <div className="kpi-grid">
        <div className="card kpi">
          <div className="label">Requests</div>
          <div className="kpi-note mono">from players</div>
          <div className="kpi-value">{formatCount(usage.totals.requests)}</div>
        </div>
        <div className="card kpi">
          <div className="label">Found in Lydarr</div>
          <div className="kpi-note mono">answered from its own database</div>
          <div className="kpi-value" style={{ color: 'var(--ac)' }}>
            {usage.served_local_pct.toFixed(1)}%
          </div>
          <div className="kpi-bar">
            <span style={{
            width: `${usage.served_local_pct}%`,
            background: 'var(--ac)',
        }}/>
          </div>
        </div>
        <div className="card kpi">
          <div className="label">Not found</div>
          <div className="kpi-note mono">Lydarr does not have that lyric</div>
          <div className="kpi-value">
            {formatCount(usage.totals.requests - usage.totals.served_local)}
          </div>
        </div>
      </div>

      <div className="card">
        <table>
          <thead className="table-head">
            <tr>
              <th>Day</th>
              <th>Endpoint</th>
              <th>Requests</th>
              <th>Found</th>
              <th>Not found</th>
            </tr>
          </thead>
          <tbody>
            {usage.endpoints.map((row, index) => (<tr className="table-row" key={`${row.day}-${row.endpoint}-${index}`}>
                <td className="mono cell-data">{row.day}</td>
                <td className="mono cell-data">{row.endpoint}</td>
                <td className="mono cell-data is-key">{row.requests}</td>
                <td className="mono cell-data is-key">{row.served_local}</td>
                <td className="mono cell-data is-key">{row.requests - row.served_local}</td>
              </tr>))}
          </tbody>
        </table>
        {usage.endpoints.length === 0 && (<div className="placeholder">
            No request has come in yet. Point a player that speaks the LRCLIB protocol at Lydarr and
            it will appear here.
          </div>)}
      </div>
    </>);
}
const EVENTS_TO_TICK = [
    'On Release Import',
    'On Upgrade',
    'On Rename',
    'On Artist Add',
    'On Artist Delete',
    'On Album Delete',
];
const MODE_TEXT: Record<WebhookStatus['mode'], string> = {
    idle: 'idle: nothing waiting',
    processing: 'processing',
    waiting_for_calm: 'waiting for Lidarr to calm down; one full sync follows',
};
const OUTCOME: Record<string, {
    text: string;
    className: string;
}> = {
    synced: { text: 'synced', className: 'conn-yes' },
    covered: { text: 'covered by a full sync', className: 'conn-what' },
    deferred: { text: 'left to the scheduled sync', className: 'conn-what' },
    root_not_resolved: { text: 'skipped: root folder not resolved', className: 'conn-no' },
    lidarr_down: { text: 'Lidarr did not answer', className: 'conn-no' },
    failed: { text: 'failed', className: 'conn-err' },
};
function WebhookTab() {
    const status = useQuery<WebhookStatus>('/api/webhook/status', { days: 7 });
    const settings = useQuery<WebhookSettings>('/api/v1/settings');
    const moment = useMoment();
    const url = fullUrl('/api/webhook/lidarr');
    const token = settings.data?.webhook_token ?? '';
    return (<>
      <div className="card">
        <ConnHead title="Set it up in Lidarr" badge="OWN TOKEN" tone="var(--plain)"/>
        <div className="conn-body">
          <ConnRow label="In Lidarr">
            <span>
              Settings › Connect › <span className="mono">+</span> › Webhook, method{' '}
              <span className="mono">POST</span>. Leave username and password empty.
            </span>
          </ConnRow>
          <ConnRow label="URL">
            <span className="mono">{url}</span>
            
            <CopyButton text={url} label="Copy webhook URL"/>
          </ConnRow>
          <ConnRow label="Header">
            <span className="mono">X-Webhook-Token</span>
            <span className="mono">{token ? `••••${token.slice(-4)}` : '—'}</span>
            {token && <CopyButton text={token} label="Copy token"/>}
          </ConnRow>
          <ConnRow label="Token">
            <span>
              The one from <a href={href('settings', 'general')}>Settings › General</a>, never
              the API key: the token can only tell Lydarr that something changed in Lidarr.
            </span>
          </ConnRow>
          <ConnRow label="Tick these">
            <span>{EVENTS_TO_TICK.join(', ')}. Leave the rest unticked: Lydarr ignores them.</span>
          </ConnRow>
          <ConnRow label="Not covered">
            <span className="conn-what">
              Lidarr sends nothing for manual imports or a single deleted file. The scheduled
              sync picks those up.
            </span>
          </ConnRow>
        </div>
      </div>

      {status.data ? (<WebhookUsage status={status.data} moment={moment}/>) : (<Placeholder query={status} empty=""/>)}
    </>);
}
function WebhookUsage({ status, moment, }: {
    status: WebhookStatus;
    moment: (value: string | null | undefined) => string;
}) {
    const rechazados = status.wrong_token + status.invalid_body;
    return (<>
      <div className="card">
        <ConnHead title="Status"/>
        <div className="conn-body">
          <ConnRow label="Now">
            <span>{MODE_TEXT[status.mode]}</span>
            {status.pending_artists > 0 && (<span className="conn-what">{status.pending_artists} artists waiting</span>)}
          </ConnRow>
          <ConnRow label="Last event">
            <span className="mono">{status.last_event_at ? moment(status.last_event_at) : '—'}</span>
          </ConnRow>
          <ConnRow label="Last test">
            <span className="mono">{status.last_test_at ? moment(status.last_test_at) : '—'}</span>
          </ConnRow>
        </div>
      </div>

      <div className="section-head">
        <span className="section-title">Usage · last 7 days</span>
        <span className="section-note mono">many events from one artist are one sync</span>
      </div>

      <div className="kpi-grid">
        <div className="card kpi">
          <div className="label">Events received</div>
          <div className="kpi-note mono">{formatCount(status.events_ignored)} ignored</div>
          <div className="kpi-value">{formatCount(status.events_received)}</div>
        </div>
        <div className="card kpi">
          <div className="label">Syncs run</div>
          <div className="kpi-note mono">{formatCount(status.full_syncs)} of the whole library</div>
          <div className="kpi-value" style={{ color: 'var(--ac)' }}>
            {formatCount(status.artist_passes + status.full_syncs)}
          </div>
        </div>
        <div className="card kpi">
          <div className="label">Lyrics found</div>
          <div className="kpi-note mono">for what was imported</div>
          <div className="kpi-value" style={{ color: 'var(--ac)' }}>
            {formatCount(status.lyrics_found)}
          </div>
        </div>
        <div className="card kpi">
          <div className="label">Rejected</div>
          <div className="kpi-note mono">wrong token or not Lidarr’s format</div>
          <div className="kpi-value" style={rechazados ? { color: 'var(--err)' } : undefined}>
            {formatCount(rechazados)}
          </div>
        </div>
      </div>

      <div className="card">
        <ConnHead title="Recent events"/>
        <table>
          <thead className="table-head">
            <tr>
              <th>When</th>
              <th>Artist</th>
              <th>Events</th>
              <th>Result</th>
            </tr>
          </thead>
          <tbody>
            {status.recent.map((run) => {
            const resultado = enTabla(OUTCOME, run.outcome) ?? { text: run.outcome, className: '' };
            return (<tr className="table-row" key={run.id}>
                  <td className="mono cell-data">{moment(run.processed_at)}</td>
                  <td className="cell-data">
                    {run.mode === 'avalanche'
                    ? `${run.artists} artists, at once`
                    : (run.artist_name ?? '—')}
                  </td>
                  <td className="mono cell-data">
                    {Object.entries(run.events)
                    .map(([tipo, cuantos]) => (cuantos > 1 ? `${tipo} ×${cuantos}` : tipo))
                    .join(', ')}
                  </td>
                  <td className="cell-data" title={run.detail ?? undefined}>
                    <span className={resultado.className}>{resultado.text}</span>
                    {run.lyrics_found > 0 && (<span className="conn-what"> · {run.lyrics_found} lyrics found</span>)}
                  </td>
                </tr>);
        })}
          </tbody>
        </table>
        {status.recent.length === 0 && (<div className="placeholder">
            Nothing from Lidarr yet. Set up the connection above and press Test in Lidarr.
          </div>)}
      </div>
    </>);
}
function ConnHead({ title, badge, tone, note, }: {
    title: string;
    badge?: string;
    tone?: string;
    note?: string;
}) {
    return (<div className="card-head conn-head">
      <span className="label">{title}</span>
      {badge && (<span className="conn-badge mono" style={{ color: tone }}>
          {badge}
        </span>)}
      {note && <span className="conn-note mono">{note}</span>}
    </div>);
}
function ConnRow({ label, children }: {
    label: string;
    children: ReactNode;
}) {
    return (<div className="conn-row">
      <span className="conn-key">{label}</span>
      <span className="conn-value">{children}</span>
    </div>);
}
function YesNo({ value }: {
    value: boolean;
}) {
    return <span className={value ? 'conn-yes' : 'conn-no'}>{value ? 'yes' : 'no'}</span>;
}
const METHOD_TONE: Record<string, string> = {
    GET: 'is-get',
    POST: 'is-post',
    PUT: 'is-put',
    PATCH: 'is-patch',
    DELETE: 'is-delete',
};
function MethodChip({ method }: {
    method: string;
}) {
    return <span className={`method-chip mono ${enTabla(METHOD_TONE, method) ?? ''}`}>{method}</span>;
}
function CopyButton({ text, label }: {
    text: string;
    label: string;
}) {
    const { copied, copy } = useCopied();
    const [aMano, setAMano] = useState(false);
    async function copiar() {
        setAMano(!(await copy(text)));
    }
    return (<>
      <button className="btn btn-sm" onClick={() => void copiar()}>
        {copied ? 'Copied' : label}
      </button>
      {aMano && (<input className="input" value={text} readOnly spellCheck={false} aria-label={label} autoFocus onFocus={(event) => event.target.select()}/>)}
    </>);
}

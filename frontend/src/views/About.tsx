import { useState } from 'react';
import { api } from '../api/client';
import { KeyValue } from '../components/KeyValue';
import { useQuery } from '../api/hooks';
import { ErrorPanel } from '../components/ErrorPanel';
import { RestartAction } from '../components/RestartAction';
import { useAction } from '../hooks/useAction';
import { TASK_CHECK_FOR_UPDATE } from '../hooks/useRunningTasks';
import type { RestartState } from '../services/reinicio';
import { enTabla } from '../services/tabla';
import { BrandHead } from '../components/BrandHead';
import { WhatsNewButton } from '../components/WhatsNew';
import { Placeholder } from '../components/Placeholder';
import { useMoment } from '../hooks/useMoment';
import { href } from '../router';
import { formatCount } from '../services/cifras';
interface AboutData {
    version: string;
    version_build: string;
    git_sha: string;
    version_tag: string;
    python: string;
    platform: string;
    timezone: string;
    started_at: string;
    uptime_seconds: number;
    paths: Record<string, string>;
    restart: RestartState;
    roots: {
        lidarr: {
            path: string | null;
            source_path: string;
        }[] | null;
        own: string[];
    };
    database: {
        size_bytes: number;
        schema_revision: string | null;
    };
    tools: Record<string, string | null>;
    log_level: string;
    authentication: string;
    access: {
        your_address: string | null;
        counts_as_local: boolean;
        through_a_proxy: boolean;
        your_networks: {
            written: string;
            resolved: string | null;
            addresses?: number;
            wider_than_written?: boolean;
            error?: string;
        }[];
    };
    update: {
        checked: boolean;
        off?: boolean;
        latest?: string;
        published_at?: string | null;
        url?: string | null;
        available?: boolean;
        failed_at?: string;
        failure?: string;
    };
}
function latestRelease(update: AboutData['update'], moment: (cuando: string) => string): string {
    const fallo = update.failed_at
        ? `the last check failed ${moment(update.failed_at)}${update.failure ? ` (${update.failure})` : ''}`
        : '';
    if (!update.checked)
        return fallo || (update.off ? 'off' : 'not checked yet');
    if (fallo)
        return `${update.latest}${update.available ? ' — newer than this one' : ''} — ${fallo}`;
    return `${update.latest}${update.available ? ' — newer than this one' : ' — you are up to date'}`;
}
export function About() {
    const moment = useMoment();
    const about = useQuery<AboutData>('/api/v1/about');
    if (!about.data)
        return <Placeholder query={about} empty=""/>;
    const data = about.data;
    const missingTools = Object.entries(data.tools).filter(([, version]) => !version);
    return (<>
      <div className="card about-head">
        <BrandHead version={data.version}>
          
          <a className="brand-link" href={href('welcome')}>
            Welcome screen →
          </a>
        </BrandHead>
        
        <div className="about-actions">
          <RestartAction state={data.restart}/>
          <a className="btn" href={href('setup', 1)}>
            Run the setup again
          </a>
          <WhatsNewButton />
        </div>
      </div>

      {data.update.available && (<div className="note note-update">
          <strong>Lydarr {data.update.latest} is available.</strong> You are running{' '}
          {data.version}
          {data.update.published_at ? `, and it was released ${moment(data.update.published_at)}` : ''}.
          {' '}Lydarr does not update itself — it is distributed as an image, so updating means
          pulling the new one with whatever mechanism you use.
          {data.update.url && (<>
              {' '}
              <a href={data.update.url} target="_blank" rel="noreferrer">
                Release notes
              </a>
            </>)}
        </div>)}

      {missingTools.length > 0 && (<div className="error-panel">
          <strong>
            {missingTools.map(([name]) => name).join(' and ')} not found.
          </strong>{' '}
          They are required dependencies: without them no file can be read, so every scan fails
          on every file. Their paths come from the container, <span className="mono">FFMPEG_PATH</span>{' '}
          and <span className="mono">FFPROBE_PATH</span>; Settings › Library › Audio reading shows the
          ones in use.
        </div>)}

      <Section title="Runtime">
        <KeyValue family="about" label="Version" value={data.version}/>
        <KeyValue family="about" label="Python" value={data.python}/>
        <KeyValue family="about" label="Platform" value={data.platform}/>
        <KeyValue family="about" label="Timezone" value={data.timezone}/>
        <KeyValue family="about" label="Started" value={moment(data.started_at)}/>
        <KeyValue family="about" label="Uptime" value={uptime(data.uptime_seconds)}/>
        <KeyValue family="about" label="Log level" value={data.log_level}/>
        <KeyValue family="about" label="Authentication" value={data.authentication}/>
        <KeyValue family="about" label="Latest release" value={<>
              {latestRelease(data.update, moment)}{' '}
              <CheckNow onChecked={about.reload}/>
            </>} color={data.update.available ? 'var(--ac)' : undefined}/>
      </Section>

      
      <Section title="Access">
        
        <KeyValue family="about" label="Connected from" value={data.access.your_address ?? 'unknown'}/>
        <KeyValue family="about" label="Counts as yours" value={data.access.counts_as_local
            ? 'yes — you are let in without a password'
            : 'no — a password is asked for'} color={data.access.counts_as_local ? undefined : 'var(--warn)'}/>
        {data.access.through_a_proxy && (<KeyValue family="about" label="Through a proxy" value="yes — never counts as local, whatever its address says" color="var(--warn)"/>)}
        {data.access.your_networks.length === 0 ? (<KeyValue family="about" label="Your networks" value="not set — any private address counts, including Docker's own"/>) : (data.access.your_networks.map((network) => (<KeyValue family="about" key={network.written} label={network.written} value={network.addresses === undefined
                ? (network.error ?? 'not understood')
                : `${network.resolved} · ${formatCount(network.addresses)} addresses${network.wider_than_written ? ' — wider than it looks' : ''}`} color={network.addresses === undefined || network.wider_than_written
                ? 'var(--warn)'
                : undefined}/>)))}
      </Section>

      
      <Section title="Paths">
        
        <KeyValue family="about" label="Lidarr root" value={data.roots.lidarr === null
            ? 'could not be read — see Logs'
            : data.roots.lidarr.length === 0
                ? 'none read from Lidarr yet'
                : data.roots.lidarr
                    .map((raiz) => raiz.path ?? `${raiz.source_path} (not found here)`)
                    .join('; ')} color={data.roots.lidarr === null || data.roots.lidarr.some((raiz) => raiz.path === null)
            ? 'var(--warn)'
            : undefined}/>
        <KeyValue family="about" label="My own collection" value={data.roots.own.length === 0 ? 'none' : data.roots.own.join('; ')}/>
        {Object.entries(data.paths).map(([key, value]) => (<KeyValue family="about" key={key} label={enTabla(PATH_LABELS, key) ?? key.replace(/_/g, ' ')} value={value}/>))}
      </Section>

      <Section title="Database">
        <KeyValue family="about" label="Size" value={bytes(data.database.size_bytes)}/>
        <KeyValue family="about" label="Schema revision" value={data.database.schema_revision ?? 'unknown'}/>
      </Section>

      <Section title="External tools">
        {Object.entries(data.tools).map(([key, value]) => (<KeyValue family="about" key={key} label={key} value={value ?? 'not found'} color={value ? undefined : 'var(--err-bright)'}/>))}
      </Section>

      
      <Section title="Disclaimer">
        <p className="about-note">
          <strong>Lyrics come from LRCLIB</strong>, a community database. They are
          provided for educational purposes and personal use only. Commercial use is
          not allowed.
        </p>
        <p className="about-note">
          <strong>Lyrics remain the property of their respective rights holders</strong>{' '}
          — the songwriters, composers, publishers and labels that own them. Lydarr
          claims no ownership over any lyric: it fetches them from LRCLIB and stores
          them alongside your own files for your personal use.
        </p>
        <p className="about-note">
          <strong>Lydarr is an independent project</strong> and is not affiliated with,
          endorsed by or sponsored by Lidarr, MusicBrainz or LRCLIB. Those names belong
          to their respective owners and are used here only to say what Lydarr talks
          to.
        </p>
        <p className="about-note">
          <strong>Lydarr is free software</strong>, released under the GNU Affero
          General Public License, version 3 or later. You may use, study, modify and
          share it; anything you distribute — or offer to others over a network — has
          to stay open under the same terms. A separate commercial licence is available
          from the author for uses that cannot meet them.
        </p>
      </Section>
    </>);
}
const PATH_LABELS: Record<string, string> = { config_xml: 'config.xml' };
function CheckNow({ onChecked }: {
    onChecked: () => void;
}) {
    const comprobar = useAction<boolean>();
    const [respuesta, setRespuesta] = useState<string | null>(null);
    return (<>
      <button className="btn btn-inline" disabled={comprobar.busy} onClick={async () => {
            setRespuesta(null);
            const hecho = await comprobar.run(async () => {
                const r = (await api.post(`/api/v1/tasks/${TASK_CHECK_FOR_UPDATE}/run`)) as {
                    message?: string | null;
                } | null;
                setRespuesta(r?.message ?? null);
                return true;
            });
            if (hecho)
                onChecked();
        }}>
        {comprobar.busy ? 'Checking…' : 'Check now'}
      </button>
      {respuesta && <span className="about-note mono">{respuesta}</span>}
      <ErrorPanel error={comprobar.failure}/>
    </>);
}
function Section({ title, children }: {
    title: string;
    children: React.ReactNode;
}) {
    return (<div className="card">
      <div className="card-head label">{title}</div>
      <div className="about-rows">{children}</div>
    </div>);
}
function uptime(seconds: number): string {
    if (seconds < 60)
        return `${seconds} s`;
    if (seconds < 3600)
        return `${Math.floor(seconds / 60)} min`;
    if (seconds < 86400)
        return `${Math.floor(seconds / 3600)} h ${Math.floor((seconds % 3600) / 60)} min`;
    return `${Math.floor(seconds / 86400)} d ${Math.floor((seconds % 86400) / 3600)} h`;
}
function bytes(size: number): string {
    let value = size;
    for (const unit of ['B', 'KB', 'MB', 'GB']) {
        if (value < 1024 || unit === 'GB') {
            return `${value.toFixed(unit === 'B' ? 0 : 1)} ${unit}`;
        }
        value /= 1024;
    }
    return `${value.toFixed(1)} GB`;
}

import { useEffect, useState } from 'react';
import { api, downloadFile } from '../api/client';
import { useQuery } from '../api/hooks';
import type { LogContent, LogListing } from '../api/types';
import { Placeholder } from '../components/Placeholder';
import { href } from '../router';
import { ErrorPanel } from '../components/ErrorPanel';
import { useAction } from '../hooks/useAction';
import { formatCount } from '../services/cifras';
import { LOG_LEVEL_CHANGED } from '../services/nivelRegistro';
import { SONDEO_NORMAL_MS } from '../services/sondeo';
const TAIL_REFRESH_MS = 5000;
const LEVELS = ['trace', 'debug', 'info', 'warn', 'error'];
export function Logs() {
    const [file, setFile] = useState('lydarr.txt');
    const [level, setLevel] = useState('');
    const [grep, setGrep] = useState('');
    const { run: accion, failure } = useAction();
    const listing = useQuery<LogListing>('/api/v1/logs', undefined, SONDEO_NORMAL_MS);
    const content = useQuery<LogContent>(`/api/v1/logs/${encodeURIComponent(file)}`, { level: level || undefined, grep: grep || undefined }, TAIL_REFRESH_MS);
    const recargar = listing.reload;
    useEffect(() => {
        window.addEventListener(LOG_LEVEL_CHANGED, recargar);
        return () => window.removeEventListener(LOG_LEVEL_CHANGED, recargar);
    }, [recargar]);
    async function changeLevel(value: string) {
        await accion(async () => {
            await api.put('/api/v1/config/host', { log_level: value });
            listing.reload();
            content.reload();
        }, 'level');
    }
    async function clear() {
        await accion(async () => {
            await api.delete(`/api/v1/logs/${encodeURIComponent(file)}`);
            listing.reload();
            content.reload();
        }, 'clear');
    }
    if (!listing.data)
        return <Placeholder query={listing} empty=""/>;
    return (<>
      <div className="section-head">
        <span className="section-title">Log files</span>
        <span className="section-note mono">
          rotating files in {listing.data.directory} · {listing.data.max_bytes_human} ×{' '}
          {listing.data.backup_count}, the same defaults as Lidarr · this is the technical log,
          not the action history
        </span>
        
        <a className="section-link" href={href('history')}>
          Action history →
        </a>
      </div>

      <ErrorPanel error={failure}/>

      <div className="logs-layout">
        <div className="logs-side">
          <div className="card">
            <div className="card-head label">Files</div>
            {listing.data.items.map((item) => (<button key={item.name} className={`logs-file${item.name === file ? ' is-active' : ''}`} onClick={() => setFile(item.name)}>
                <span className="mono">{item.name}</span>
                <span className="mono logs-file-size">{item.size_human}</span>
              </button>))}
            <div className="card-foot mono logs-note">
              rotation keeps {listing.data.backup_count} files · oldest is deleted
            </div>
          </div>

          <div className="card logs-controls">
            <div className="label">Log level</div>
            
            <select className="select logs-level-select" value={listing.data.level} onChange={(event) => changeLevel(event.target.value)}>
              {listing.data.levels.map((value) => (<option key={value} value={value}>
                  {value}
                </option>))}
            </select>
            
            <ul className="logs-guide">
              {[...listing.data.levels].reverse().map((value) => (<li key={value} className={value === listing.data?.level ? 'is-current' : ''} title={listing.data?.level_guide[value]?.full}>
                  <span className="mono logs-guide-name">{value}</span>
                  <span>{listing.data?.level_guide[value]?.short}</span>
                </li>))}
            </ul>
            <p className="logs-hint" title={`Tasks that run every ${listing.data.quiet_every_minutes} minutes or more often do not write a line when nothing changed; anything that changes or fails is written.`}>
              Frequent checks: only changes.
            </p>
            <p className="logs-hint" title={`Debug and trace record from the moment you choose them, for ${listing.data.elevated_minutes} minutes; then Lydarr asks, and goes back if nobody answers. What happened before is not recovered.`}>
              Debug and trace: from now on, {listing.data.elevated_minutes} min.
            </p>
            <p className="logs-hint" title="Applied immediately, no restart. Anything that looks like a key is masked before it is written.">
              No restart · keys are masked.
            </p>
            <div className="logs-buttons">
              <button className="btn" onClick={() => downloadFile(`/api/v1/logs/${encodeURIComponent(file)}/download`, file)}>
                Download
              </button>
              <button className="btn" onClick={clear}>
                Clear
              </button>
            </div>
          </div>
        </div>

        <div className="card logs-viewer">
          <div className="logs-viewer-head">
            <span className="mono">{file}</span>
            <span className="mono logs-viewer-meta">
              {content.data
            ? `${formatCount(content.data.lines)} lines · showing ${content.data.items.length} · tailing`
            : 'loading…'}
            </span>
            <div className="toolbar-spacer"/>
            {LEVELS.map((value) => (<button key={value} className={`logs-pill${level === value ? ' is-active' : ''}`} onClick={() => setLevel(level === value ? '' : value)}>
                {value.toUpperCase()}
              </button>))}
            <input className="input logs-grep" value={grep} onChange={(event) => setGrep(event.target.value)} placeholder="grep…" spellCheck={false}/>
          </div>

          <div className="logs-body">
            
            {[...(content.data?.items ?? [])].reverse().map((line, index) => (<div className={`logs-line tone-${line.level.toLowerCase()}`} key={`${line.timestamp}-${index}`}>
                <span className="logs-ts mono">{line.timestamp}</span>
                <span className="logs-level mono">{line.level}</span>
                <span className="logs-component mono">{line.component}</span>
                <span className="logs-message mono">{line.message}</span>
              </div>))}
            {content.data?.items.length === 0 && (<div className="placeholder mono">Nothing matches that filter.</div>)}
            {!content.data && <Placeholder query={content} empty=""/>}
          </div>
        </div>
      </div>
    </>);
}

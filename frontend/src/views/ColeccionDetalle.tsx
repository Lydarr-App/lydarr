import { KeyValue } from '../components/KeyValue';
import { useEffect, useState } from 'react';
import { api } from '../api/client';
import { Cover, TagsModal } from '../components/EtiquetasArchivo';
import { useCopied } from '../hooks/useCopied';
import { refusalText } from '../components/rechazos';
import { useAction } from '../hooks/useAction';
import type { CollectionFile, LyricBreakdown } from './coleccionTipos';
import { LyricsPanel } from './ColeccionLetras';
import { clock } from '../components/marcas';
import { reasonLabel, reasonText, reasonTone } from './sinCatalogar';
import { qualityLong } from '../services/calidadAudio';
import { binLabel, lyricStateLabel } from './coleccionTipos';
import { useMoment } from '../hooks/useMoment';
import { countOf } from '../services/cifras';
function size(bytes: number | null): string {
    if (!bytes)
        return '—';
    if (bytes < 1024 * 1024)
        return `${Math.round(bytes / 1024)} KB`;
    return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
function Note({ node, children }: {
    node: string;
    children: React.ReactNode;
}) {
    if (node !== 'review')
        return null;
    return <p className="mc-note mono">{children}</p>;
}
function Block({ title, children }: {
    title: string;
    children: React.ReactNode;
}) {
    return (<div className="mc-detail-block">
      <div className="mc-block mono">{title}</div>
      {children}
    </div>);
}
export function DetailPanel({ file, selected, files, node, lyrics, onDone, }: {
    file: CollectionFile | null;
    selected: number[];
    files: CollectionFile[];
    node: string;
    lyrics: LyricBreakdown | null;
    onDone: () => void;
}) {
    return (<aside className="mc-detail quaver">
      <Contenido file={file} selected={selected} files={files} node={node} onDone={onDone}/>
      
      {lyrics && (<LyricsPanel node={node} lyrics={lyrics} files={files} onDone={onDone}/>)}
    </aside>);
}
function Contenido({ file, selected, files, node, onDone, }: {
    file: CollectionFile | null;
    selected: number[];
    files: CollectionFile[];
    node: string;
    onDone: () => void;
}) {
    if (selected.length > 1) {
        const bytes = files
            .filter((item) => selected.includes(item.id))
            .reduce((total, item) => total + (item.audio.bytes ?? 0), 0);
        return (<>
        <div className="mc-block mono">SELECTION</div>
        <div className="mc-many mono">{selected.length}</div>
        <p className="mc-nothing mono">files picked · {size(bytes)} in total</p>
        
        {node !== 'review' && node !== 'bin' && (<RenamePanel ids={selected} onDone={onDone}/>)}
      </>);
    }
    if (!file) {
        return (<>
        <div className="mc-block mono">SELECTED FILE</div>
        <p className="mc-nothing mono">
          NOTHING SELECTED — click a row to see what is known about it, or a checkbox
          to pick it for an action.
        </p>
      </>);
    }
    return (<>
      <div className="mc-detail-name mono">{file.name}</div>
      <div className="mc-detail-path mono">{file.dir}</div>

      
      <FileActions key={file.id} file={file}/>

      
      {node === 'bin' ? (<BinBlock file={file}/>) : (<FileBlocks file={file} node={node} onDone={onDone}/>)}
    </>);
}
function BinBlock({ file }: {
    file: CollectionFile;
}) {
    const moment = useMoment();
    return (<Block title="IN THE BIN">
      <KeyValue family="coleccion" label="type" value={file.emptyFolder ? 'empty folder' : (file.kind ?? '—')}/>
      <KeyValue family="coleccion" label="date" value={file.discardedAt ? moment(file.discardedAt) : '—'}/>
      <KeyValue family="coleccion" label="from" value={file.origin ?? 'put here outside Lydarr'} tone={file.origin ? undefined : 'mc-missing'}/>
      <KeyValue family="coleccion" label="size" value={size(file.audio.bytes)}/>
      <KeyValue family="coleccion" label="reason" value={binLabel(file.reason.code, file.reason.detail)}/>
    </Block>);
}
function FileBlocks({ file, node, onDone, }: {
    file: CollectionFile;
    node: string;
    onDone: () => void;
}) {
    const [verTags, setVerTags] = useState(false);
    useEffect(() => setVerTags(false), [file.id]);
    return (<>
      <Block title="AUDIO">
        <KeyValue family="coleccion" label="format" value={file.audio.format ?? '—'}/>
        
        <KeyValue family="coleccion" label="quality" value={qualityLong({ ...file.audio, codec: null })}/>
        <KeyValue family="coleccion" label="size" value={size(file.audio.bytes)}/>
        <KeyValue family="coleccion" label="length" value={file.audio.duration_s != null
            ? `${clock(file.audio.duration_s)} · ${Math.round(file.audio.duration_s)}s`
            : '—'} tone={file.audio.duration_suspect ? 'mc-missing' : undefined}/>
        <KeyValue family="coleccion" label="hash" value={file.audio.hash ? file.audio.hash.slice(0, 16) + '…' : '—'}/>
        
        <Note node={node}>
          hashed from: audio stream only — a rename or a move does not change it
        </Note>
      </Block>

      <Block title="TAGS ON FILE">
        
        <Cover fileKey={file.id}/>
        <KeyValue family="coleccion" label="artist" value={file.tags.artist ?? 'missing'} tone={file.tags.artist ? undefined : 'mc-missing'}/>
        <KeyValue family="coleccion" label="title" value={file.tags.title ?? '—'}/>
        
        <KeyValue family="coleccion" label="album" value={file.tags.album ?? '—'}/>
        
        <KeyValue family="coleccion" label="lyrics" value={file.tags.embedded_lyrics ? 'embedded in the tags' : 'none in the tags'}/>
        
        <KeyValue family="coleccion" label="cover" value={file.tags.embedded_cover == null
            ? 'not scanned yet'
            : file.tags.embedded_cover
                ? 'embedded'
                : 'none'}/>
        
        <button className="btn mc-tags-all" onClick={() => setVerTags(true)}>
          See all tags
        </button>
        <Note node={node}>
          normalised: no — outside the catalogue, there is nothing to normalise
          against
        </Note>
        
        <Note node={node}>
          both are read, not written: Lydarr never strips them, and fixing the tags
          leaves the cover byte for byte as it was
        </Note>
      </Block>

      
      {verTags && (<TagsModal fileKey={file.id} name={file.name} tags={file.tags} editable={node !== 'review'} onDone={onDone} onClose={() => setVerTags(false)}/>)}

      <Block title="LYRIC">
        <KeyValue family="coleccion" label="state" value={lyricStateLabel(file.lyric)}/>
        <KeyValue family="coleccion" label="file" value={file.lyric.on_disk ? 'yes' : 'none on disk'}/>
        <Note node={node}>
          travels with: the audio — renamed and moved in the same operation
        </Note>
      </Block>

      
      <Block title="WHY IT IS UNCATALOGUED">
        <KeyValue family="coleccion" label="reason" value={reasonLabel(file.reason)} color={reasonTone(file.reason)}/>
        
        {node === 'review' && (<KeyValue family="coleccion" label="means" value={reasonText(file.reason)}/>)}
      </Block>

      
      {node !== 'review' && <RenamePanel ids={[file.id]} onDone={onDone}/>}
    </>);
}
interface Preview {
    results: {
        id: number;
        from?: string;
        to?: string;
        refused?: boolean;
        reason?: string;
    }[];
}
function RenamePanel({ ids, onDone }: {
    ids: number[];
    onDone: () => void;
}) {
    const [template, setTemplate] = useState('{artist} - {title}');
    const [preview, setPreview] = useState<Preview['results'] | null>(null);
    const { run, busy, failure } = useAction();
    const clave = ids.join(',');
    useEffect(() => setPreview(null), [clave]);
    async function ver() {
        await run(async () => {
            const answer = (await api.post('/api/v1/collection/rename', {
                ids,
                template,
                dry_run: true,
            })) as Preview;
            setPreview(answer.results ?? []);
        }, 'preview');
    }
    async function aplicar() {
        await run(async () => {
            const answer = (await api.post('/api/v1/collection/rename', {
                ids,
                template,
            })) as Preview;
            const refused = (answer.results ?? []).find((row) => row.refused);
            if (refused)
                throw new Error(refusalText(refused.reason));
            setPreview(null);
            onDone();
        }, 'apply');
    }
    const rechazadas = (preview ?? []).filter((row) => row.refused);
    return (<Block title="RENAME">
      <input className="mc-filter mono" value={template} onChange={(event) => {
            setTemplate(event.target.value);
            setPreview(null);
        }} aria-label="rename template"/>
      <p className="mc-note mono">
        {'{artist}'} and {'{title}'} only — the extension never enters the template,
        and the .lrc is renamed in the same operation
      </p>

      {failure && <p className="mc-selbar-fail mono">{failure}</p>}

      
      {preview?.slice(0, 3).map((row) => (<div key={row.id} className={`mc-prev mono${row.refused ? ' is-bad' : ''}`}>
          {row.refused ? (<span>refused — {refusalText(row.reason)}</span>) : (<>
              <span className="mc-prev-from">{row.from?.split('/').pop()}</span>
              <span className="mc-prev-to">→ {row.to?.split('/').pop()}</span>
            </>)}
        </div>))}
      {preview && preview.length > 3 && (<p className="mc-note mono">…and {preview.length - 3} more</p>)}
      
      {rechazadas.length > 0 && (<p className="mc-selbar-fail mono">
          {countOf(rechazadas.length, 'row')} refused — nothing is
          renamed until every one of them is resolved
        </p>)}

      <div className="mc-detail-actions">
        <button className="btn" disabled={busy} onClick={ver}>
          {busy ? 'Working…' : 'Preview'}
        </button>
        <button className="btn" disabled={busy || preview === null || rechazadas.length > 0} onClick={aplicar}>
          Rename
        </button>
      </div>
    </Block>);
}
function FileActions({ file }: {
    file: CollectionFile;
}) {
    const { copied: copiada, copy } = useCopied();
    const [aMano, setAMano] = useState(false);
    const ruta = `${file.dir}/${file.name}`;
    async function revelar() {
        if (await copy(ruta))
            return;
        setAMano(true);
    }
    return (<>
      <div className="mc-detail-actions">
        <button className="btn" disabled title="Coming soon. The same editor the rest of the library uses: a plain lyric becomes a synced one there, and anything edited by hand is marked manual and protected from every automatic process.">
          Open in lyric editor
        </button>
        <button className="btn" onClick={revelar} title="Copies the full canonical path, for when you want to reach the file from your own file manager.">
          {copiada ? 'Path copied' : 'Copy path'}
        </button>
      </div>
      {aMano && (<input className="mc-filter mono" value={ruta} readOnly spellCheck={false} aria-label="full path" autoFocus onFocus={(event) => event.target.select()}/>)}
    </>);
}

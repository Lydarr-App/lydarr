import { Fragment, useMemo, useState } from 'react';
import { AcceptedLrcMark } from '../components/AcceptedLrcMark';
import { Checkbox } from '../components/Checkbox';
import { Initials } from '../components/Initials';
import { useMoment } from '../hooks/useMoment';
import type { CollectionFile } from './coleccionTipos';
import { lyricStateLabel } from './coleccionTipos';
import { reasonLabel, reasonTone, whySort } from './sinCatalogar';
import { humanSize } from '../services/tamano';
import { QualityBadge, badgeTip } from '../components/QualityBadge';
import { isLossyClass, qualityCompact, qualityLong } from '../services/calidadAudio';
import { clock } from '../components/marcas';
const COLUMNS: {
    key: string;
    label: string;
    sort: string | null;
}[] = [
    { key: 'name', label: 'NAME', sort: 'name' },
    { key: 'artist', label: 'ARTIST', sort: 'artist' },
    { key: 'format', label: 'TYPE', sort: 'format' },
    { key: 'quality', label: 'QUALITY', sort: 'quality' },
    { key: 'class', label: 'CLASS', sort: 'class' },
    { key: 'length', label: 'LENGTH', sort: 'length' },
    { key: 'why', label: '', sort: 'lyric' },
];
function carpetaDe(ruta: string): string {
    const corte = ruta.lastIndexOf('/');
    return corte > 0 ? ruta.slice(0, corte) : ruta;
}
const BIN_COLUMNS: {
    key: string;
    label: string;
    sort: string | null;
}[] = [
    { key: 'name', label: 'NAME', sort: 'name' },
    { key: 'format', label: 'TYPE', sort: 'format' },
    { key: 'origin', label: 'CAME FROM', sort: 'origin' },
    { key: 'size', label: 'SIZE', sort: 'size' },
    { key: 'when', label: 'SET ASIDE', sort: 'when' },
];
function QualityCell({ audio }: {
    audio: CollectionFile['audio'];
}) {
    const partes = { ...audio, codec: null, lossy: isLossyClass(audio.quality_class) };
    return (<span className="mono mc-quality" title={qualityLong(partes)}>
      {qualityCompact(partes)}
    </span>);
}
export function FileTable({ files, node, sort, desc, onSort, selected, onSelected, onInspect, onReadLyric, server, }: {
    files: CollectionFile[];
    node: string;
    sort: string;
    desc: boolean;
    onSort: (column: string) => void;
    selected: Set<number>;
    onSelected: (ids: Set<number>) => void;
    onInspect: (id: number) => void;
    onReadLyric?: (id: number) => void;
    server?: {
        query: string;
        onQuery: (query: string) => void;
        initial: string | null;
        initials?: string[];
        onInitial: (initial: string | null) => void;
    };
}) {
    const moment = useMoment();
    const [anchor, setAnchor] = useState<number | null>(null);
    const [local, setLocal] = useState('');
    const filter = server ? server.query : local;
    const setFilter = server ? server.onQuery : setLocal;
    const shown = useMemo(() => {
        const needle = filter.trim().toLowerCase();
        if (server || !needle)
            return files;
        return files.filter((file) => file.name.toLowerCase().includes(needle) ||
            (file.tags.artist ?? '').toLowerCase().includes(needle));
    }, [files, filter, server]);
    const enLaPapelera = node === 'bin';
    const columnas = enLaPapelera ? BIN_COLUMNS : COLUMNS;
    const agrupado = shown.some((file) => file.folder !== undefined);
    const grupos = useMemo(() => {
        if (!agrupado)
            return [['', shown]] as [
                string,
                CollectionFile[]
            ][];
        const mapa = new Map<string, CollectionFile[]>();
        for (const file of shown) {
            const clave = file.folder ?? '';
            const lista = mapa.get(clave);
            if (lista)
                lista.push(file);
            else
                mapa.set(clave, [file]);
        }
        return [...mapa.entries()];
    }, [agrupado, shown]);
    const allShown = shown.length > 0 && shown.every((file) => selected.has(file.id));
    const someShown = shown.some((file) => selected.has(file.id));
    function toggle(id: number, shiftKey: boolean) {
        const next = new Set(selected);
        if (shiftKey && anchor !== null) {
            const from = shown.findIndex((file) => file.id === anchor);
            const to = shown.findIndex((file) => file.id === id);
            if (from !== -1 && to !== -1) {
                for (const file of shown.slice(Math.min(from, to), Math.max(from, to) + 1)) {
                    next.add(file.id);
                }
                onSelected(next);
                return;
            }
        }
        if (next.has(id))
            next.delete(id);
        else
            next.add(id);
        setAnchor(id);
        onSelected(next);
    }
    function toggleAll() {
        const next = new Set(selected);
        for (const file of shown) {
            if (allShown)
                next.delete(file.id);
            else
                next.add(file.id);
        }
        onSelected(next);
    }
    return (<>
      <div className="mc-filter-bar">
        <input className="mc-filter mono" placeholder="filter by name or artist…" value={filter} onChange={(event) => setFilter(event.target.value)}/>
        {filter && !server && (<span className="mc-filter-note mono">
            {shown.length} of {files.length} loaded
          </span>)}
        {server && (<Initials value={server.initial} available={server.initials} onPick={server.onInitial}/>)}
      </div>

      <div className="mc-table-scroll">
        <div className="mc-table">
          <div className="mc-row mc-head mono">
            <Checkbox checked={allShown} partial={!allShown && someShown} onChange={toggleAll} label="select all"/>
            {columnas.map((columna) => {
            const column = columna.key === 'why' ? { ...columna, sort: whySort(node) } : columna;
            return (<span key={column.key} className={`mc-th${column.sort ? ' is-sortable' : ''}`} onClick={() => column.sort && onSort(column.sort)}>
                  {column.key === 'why'
                    ? node === 'review'
                        ? 'WHY IT IS OUT'
                        : 'LYRIC'
                    : column.label}
                  
                  {column.sort === sort && (<span className="mc-arrow">{desc ? '▾' : '▴'}</span>)}
                </span>);
        })}
          </div>

          {grupos.map(([carpeta, delGrupo]) => (<Fragment key={carpeta}>
              {agrupado && (<GroupHeader folder={carpeta} files={delGrupo} selected={selected} onSelected={onSelected}/>)}
              {delGrupo.map((file) => (<div key={file.id} className={`mc-row${selected.has(file.id) ? ' is-picked' : ''}${selected.size === 1 && selected.has(file.id) ? ' is-on' : ''}`} onClick={() => onInspect(file.id)}>
              <Checkbox checked={selected.has(file.id)} onChange={(shiftKey) => toggle(file.id, shiftKey)} label={`select ${file.name}`}/>
              
              <span className="mc-name mono" title={`${file.dir}/${file.name}`}>
                {file.emptyFolder ? `${file.name}/` : file.name}
              </span>
              {enLaPapelera ? (<>
                  
                  <span className={`mono${file.kind ? ` mc-kind is-${file.kind}` : ''}`}>
                    {file.audio.format ?? '—'}
                  </span>
                  
                  <span className={`mono mc-origin${file.origin ? '' : ' mc-missing'}`} title={file.origin ?? undefined}>
                    
                    {file.emptyFolder
                        ? 'empty folder — nothing inside'
                        : file.origin
                            ? carpetaDe(file.origin)
                            : 'put here outside Lydarr'}
                  </span>
                  <span className="mono mc-right">
                    {file.audio.bytes === null ? '—' : humanSize(file.audio.bytes)}
                  </span>
                  <span className="mono mc-right">
                    {file.discardedAt ? moment(file.discardedAt) : '—'}
                  </span>
                </>) : (<>
                  <span className={`mono${file.tags.artist ? '' : ' mc-missing'}`}>
                    {file.tags.artist ?? 'no artist tag'}
                  </span>
                  <span className="mono">{file.audio.format ?? '—'}</span>
                  <QualityCell audio={file.audio}/>
                  <span className="mc-class" title={badgeTip(file.audio.quality_class) ?? undefined}>
                    <QualityBadge clase={file.audio.quality_class}/>
                  </span>
                  <span className="mono mc-right">{clock(file.audio.duration_s)}</span>
                </>)}
              
              {node === 'review' ? (<span className="mc-why mono" style={{ borderLeftColor: reasonTone(file.reason) }}>
                  {reasonLabel(file.reason)}
                </span>) : enLaPapelera ? null : (<>
                  <LyricChip file={file} onRead={onReadLyric}/>
                  {file.lyric.accepted_invalid && <AcceptedLrcMark />}
                </>)}
            </div>))}
            </Fragment>))}
        </div>
      </div>
    </>);
}
function GroupHeader({ folder, files, selected, onSelected, }: {
    folder: string;
    files: CollectionFile[];
    selected: Set<number>;
    onSelected: (ids: Set<number>) => void;
}) {
    const dentro = files.filter((file) => selected.has(file.id)).length;
    const todos = dentro === files.length && files.length > 0;
    const archivos = files.filter((file) => !file.emptyFolder).length;
    return (<div className="mc-group-row">
      <Checkbox checked={todos} partial={dentro > 0 && !todos} onChange={() => {
            const next = new Set(selected);
            for (const file of files) {
                if (todos)
                    next.delete(file.id);
                else
                    next.add(file.id);
            }
            onSelected(next);
        }} label={`select everything in ${folder || 'the root'}`}/>
      <span className="mono mc-group-name" title={folder || undefined}>
        {folder || 'in the bin itself'}
      </span>
      <span className="mono mc-group-count">
        {archivos}
        {dentro > 0 ? ` · ${dentro} picked` : ''}
      </span>
    </div>);
}
function LyricChip({ file, onRead, }: {
    file: CollectionFile;
    onRead?: (id: number) => void;
}) {
    const state = file.lyric.state ?? (file.lyric.on_disk ? 'on disk' : 'none');
    const label = lyricStateLabel(file.lyric);
    const readable = Boolean(onRead) && (state === 'synced' || state === 'plain');
    if (!readable) {
        return (<span className={`mc-chip mono is-${state.replace(/[^a-z]/g, '')}`} title={state}>
        {label}
      </span>);
    }
    return (<button className={`mc-chip mono is-${state} is-open`} onClick={(event) => {
            event.stopPropagation();
            onRead?.(file.id);
        }}>
      {label}
    </button>);
}

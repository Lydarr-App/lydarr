import { useEffect, useState } from 'react';
import { api, ApiError } from '../api/client';
import { useQuery } from '../api/hooks';
import { useRecycleBin } from '../hooks/useRecycleBin';
import { useAction } from '../hooks/useAction';
import { useDiferido } from '../hooks/useDiferido';
import { useExactMoment, useRelativeMoment } from '../hooks/useMoment';
import type { TaskFreshness } from '../components/PanelFreshness';
import { freshnessState } from '../components/PanelFreshness';
import { ErrorPanel } from '../components/ErrorPanel';
import { Pager } from '../components/Pager';
import { Placeholder } from '../components/Placeholder';
import { TrackInspector } from '../components/TrackInspector';
import { SelectionBar } from './ColeccionAcciones';
import { DetailPanel } from './ColeccionDetalle';
import { DetailsModal } from './ColeccionDetails';
import { FileTable } from './ColeccionLista';
import { whySort } from './sinCatalogar';
import { countOf, formatCount } from '../services/cifras';
import type { CollectionFile, FileKind, FileList, Tree } from './coleccionTipos';
interface DiscardedEntry {
    id: number | null;
    path: string;
    origin: string | null;
    size: number | null;
    registered: boolean;
    discarded_at: string | null;
    folder: string;
    empty_folder?: boolean;
    kind?: FileKind;
    reason?: string | null;
}
const KINDS: {
    kind: FileKind;
    one: string;
    many: string;
}[] = [
    { kind: 'lyric', one: 'lyric file', many: 'lyric files' },
    { kind: 'audio', one: 'audio', many: 'audio' },
    { kind: 'other', one: 'other', many: 'other' },
];
function asFile(entry: DiscardedEntry): CollectionFile {
    const name = entry.path.slice(entry.path.lastIndexOf('/') + 1);
    return {
        id: entry.id ?? -hashOfPath(entry.path),
        name,
        dir: entry.path.slice(0, entry.path.lastIndexOf('/')),
        folder: entry.folder,
        emptyFolder: entry.empty_folder === true,
        kind: entry.kind,
        origin: entry.origin,
        discardedAt: entry.discarded_at ?? null,
        tags: { artist: null, title: null, album: null },
        audio: {
            format: entry.empty_folder ? null : name.slice(name.lastIndexOf('.') + 1),
            bit_depth: null,
            sample_rate: null,
            bitrate: null,
            duration_s: null,
            bytes: entry.size,
            hash: null,
        },
        lyric: { id: null, state: null, on_disk: false },
        reason: { code: entry.registered ? 'in_the_bin' : 'put_there_by_hand', detail: entry.reason ?? null },
    };
}
function hashOfPath(path: string): number {
    let value = 0;
    for (const char of path)
        value = (value * 31 + char.charCodeAt(0)) % 1000000007;
    return value + 1;
}
export function MyCollection({ initialNode }: {
    initialNode?: string;
}) {
    const tree = useQuery<Tree>('/api/v1/collection/tree');
    const [node, setNode] = useState(initialNode ?? 'review');
    function irA(siguiente: string) {
        const otraTabla = (siguiente === 'bin') !== (node === 'bin');
        const sinLaColumna = (sort === 'reason' || sort === 'lyric') && sort !== whySort(siguiente);
        if (otraTabla || sinLaColumna) {
            setSort('name');
            setDesc(false);
        }
        setNode(siguiente);
        setOffset(0);
        setQuery('');
        setInitial(null);
    }
    const [query, setQuery] = useState('');
    const [initial, setInitial] = useState<string | null>(null);
    const consulta = useDiferido(query.trim());
    const [sort, setSort] = useState('name');
    const [desc, setDesc] = useState(false);
    const [selected, setSelected] = useState<Set<number>>(new Set());
    const [showStats, setShowStats] = useState(false);
    const [readingLyric, setReadingLyric] = useState<number | null>(null);
    useEffect(() => setSelected(new Set()), [node]);
    const recargarArbol = tree.reload;
    useEffect(() => {
        recargarArbol();
    }, [node, recargarArbol]);
    useEffect(() => {
        function alVolver() {
            if (document.visibilityState === 'visible')
                recargarArbol();
        }
        document.addEventListener('visibilitychange', alVolver);
        return () => document.removeEventListener('visibilitychange', alVolver);
    }, [recargarArbol]);
    const enLaPapelera = node === 'bin';
    const [offset, setOffset] = useState(0);
    const files = useQuery<FileList>(enLaPapelera ? null : '/api/v1/collection/files', {
        node,
        sort,
        desc,
        offset,
        ...(consulta ? { q: consulta } : {}),
        ...(initial ? { initial } : {}),
    });
    const bin = useQuery<{
        items: DiscardedEntry[];
        retention_days: number | null;
        kinds?: Record<FileKind, number>;
    }>(enLaPapelera ? '/api/v1/discarded' : null, { sort, desc });
    const recargarArchivos = files.reload;
    useEffect(() => {
        function ponerAlDia() {
            api
                .post<{
                scanned: boolean;
            }>('/api/v1/collection/rescan', {})
                .then((respuesta) => {
                if (!respuesta.scanned)
                    return;
                recargarArbol();
                recargarArchivos();
            })
                .catch(() => { });
        }
        ponerAlDia();
        function alVolver() {
            if (document.visibilityState === 'visible')
                ponerAlDia();
        }
        document.addEventListener('visibilitychange', alVolver);
        return () => document.removeEventListener('visibilitychange', alVolver);
    }, [recargarArbol, recargarArchivos]);
    const rescan = useAction();
    const carpetaAbierta = tree.data?.folders.find((folder) => folder.id === node);
    const enLaColeccion = node === 'collection' || carpetaAbierta !== undefined;
    if (!tree.data)
        return <Placeholder query={tree} empty=""/>;
    const items: CollectionFile[] = enLaPapelera
        ? (bin.data?.items ?? []).map(asFile)
        : (files.data?.items ?? []);
    const total = enLaPapelera
        ? items.filter((item) => !item.emptyFolder).length
        : (files.data?.total ?? 0);
    const states = tree.data.states;
    const suma = states.review + states.collection + states.bin;
    const fallo = (enLaPapelera ? bin.error : files.error)?.message ?? null;
    function recargar() {
        tree.reload();
        if (enLaPapelera)
            bin.reload();
        else
            files.reload();
    }
    return (<div className={`mc${enLaPapelera ? ' is-bin' : ''}`}>
      <Header states={states} freshness={tree.data.freshness} node={node} onNode={irA} onDetails={() => setShowStats(true)} rescan={enLaColeccion
            ? {
                busy: rescan.busy,
                label: carpetaAbierta ? `Rescan ${carpetaAbierta.name}` : 'Rescan',
                onClick: () => rescan.run(async () => {
                    await api.post('/api/v1/collection/rescan', {
                        folder: carpetaAbierta?.name ?? '',
                        force: true,
                    });
                    recargar();
                }, 'rescan'),
            }
            : null}/>
      <ErrorPanel error={rescan.failure}/>

      <div className="mc-body">
        <Tree data={tree.data} node={node} onNode={irA} onFolders={tree.reload}/>

        <section className="mc-main">
          <div className="mc-crumb mono">
            {node === 'review'
            ? "in Lidarr's paths — you can only look, and move"
            : (tree.data.root ?? 'no collection folder configured')}
            
            {enLaPapelera && bin.data?.kinds && (<span className="mc-kinds">
                {KINDS.map(({ kind, one, many }, i) => {
                const n = bin.data!.kinds![kind] ?? 0;
                return (<span key={kind} className={`mc-kind is-${kind}${n === 0 ? ' is-zero' : ''}`}>
                      {i > 0 && ' · '}
                      {countOf(n, one, many)}
                    </span>);
            })}
              </span>)}
          </div>

          <SelectionBar pathOf={(id) => {
            const file = items.find((item) => item.id === id);
            return file ? `${file.dir}/${file.name}` : undefined;
        }} node={node} selected={[...selected]} folders={tree.data.folders} onClear={() => setSelected(new Set())} onDone={recargar}/>

          <FileTable files={items} node={node} sort={sort} desc={desc} onSort={(column) => {
            if (column === sort)
                setDesc(!desc);
            else {
                setSort(column);
                setDesc(false);
            }
            setOffset(0);
        }} selected={selected} onSelected={setSelected} onInspect={(id) => setSelected(new Set([id]))} onReadLyric={setReadingLyric} server={enLaPapelera
            ? undefined
            : {
                query,
                onQuery: (texto) => {
                    setQuery(texto);
                    setOffset(0);
                },
                initial,
                initials: files.data?.initials,
                onInitial: (letra) => {
                    setInitial(letra);
                    setOffset(0);
                },
            }}/>

          
          {!enLaPapelera && files.data && (<Pager offset={offset} limit={files.data.limit} total={files.data.total} onOffset={(siguiente) => {
                setSelected(new Set());
                setOffset(siguiente);
            }}/>)}

          
          <div className="mc-status mono">
            {fallo ? (<span className="mc-selbar-fail">{fallo}</span>) : (countOf(total, 'file'))}
            
            {enLaPapelera && bin.data?.retention_days != null && (<span className="mc-retention">
                · deleted for good after {bin.data.retention_days} days
              </span>)}
          </div>
        </section>

        <DetailPanel file={selected.size === 1
            ? (items.find((file) => selected.has(file.id)) ?? null)
            : null} selected={[...selected]} files={items} node={node} lyrics={files.data?.lyrics ?? null} onDone={recargar}/>
      </div>

      
      {showStats && (<DetailsModal states={states} onClose={() => setShowStats(false)}/>)}
      {readingLyric !== null && (<TrackInspector fileId={readingLyric} onClose={() => setReadingLyric(null)} onChanged={recargar}/>)}

      
      <footer className="mc-sum mono">
        Σ {formatCount(states.review)} + {formatCount(states.collection)} +{' '}
        {formatCount(states.bin)} = {formatCount(suma)} in these three piles
      </footer>
    </div>);
}
function Header({ states, freshness, node, onNode, onDetails, rescan, }: {
    states: Tree['states'];
    freshness: Tree['freshness'];
    node: string;
    onNode: (node: string) => void;
    onDetails: () => void;
    rescan: {
        busy: boolean;
        label: string;
        onClick: () => void;
    } | null;
}) {
    const cells: [
        string,
        string,
        number
    ][] = [
        ['review', 'NEEDS REVIEW', states.review],
        ['collection', 'IN MY COLLECTION', states.collection],
        ['bin', 'DELETED', states.bin],
    ];
    return (<header className="mc-head-bar quaver">
      <div className="mc-strip">
        {cells.map(([key, label, count]) => (<button key={key} className={`mc-cell${node === key ? ' is-on' : ''}`} onClick={() => onNode(key)}>
            <span className="mc-count mono">{count}</span>
            <span className="mc-label mono">{label}</span>
          </button>))}
      </div>
      {rescan && (<button className="btn" disabled={rescan.busy} onClick={rescan.onClick}>
          {rescan.busy ? 'Rescanning…' : rescan.label}
        </button>)}
      <button className="btn" onClick={onDetails}>
        Details
      </button>

      <Freshness freshness={freshness}/>
    </header>);
}
function Freshness({ freshness }: {
    freshness: Tree['freshness'];
}) {
    const hace = useRelativeMoment();
    const exacto = useExactMoment();
    const celdas: [
        keyof Tree['freshness'],
        string
    ][] = [
        ['disk_scan', 'DISK SCAN'],
        ['reconcile', 'RECONCILED'],
    ];
    return (<div className="mc-fresh" title={'Both figures come from the disk scan that hashes every audio stream, ' +
            'compared against the catalogue by reconciliation. If either is stale, every ' +
            `count on this screen is stale. The threshold is ${freshness.threshold_hours} hours.`}>
      {celdas.map(([key, label]) => {
            const tarea = freshness[key] as TaskFreshness;
            const estado = freshnessState(tarea, hace);
            return (<div key={key} className="mc-fresh-cell">
            <div className="mc-fresh-top">
              <span className="mc-fresh-dot" style={{ background: estado.color }}/>
              <span className="mc-fresh-name mono">{label}</span>
            </div>
            <div className="mc-fresh-when mono" style={{ color: estado.tone }} title={tarea.at ? exacto(tarea.at) : undefined}>
              {estado.text}
            </div>
          </div>);
        })}
    </div>);
}
function Tree({ data, node, onNode, onFolders, }: {
    data: Tree;
    node: string;
    onNode: (node: string) => void;
    onFolders: () => void;
}) {
    const papelera = useRecycleBin();
    return (<nav className="mc-tree quaver">
      <div className="mc-group mono">NEEDS A DECISION</div>
      <Node id="review" label="Needs review" count={data.states.review} node={node} onNode={onNode} tone="err"/>

      <div className="mc-group mono">MY COLLECTION</div>
      <Node id="collection" label={data.root ?? 'not configured'} count={data.states.collection} node={node} onNode={onNode} tone="ac"/>
      {data.folders.map((folder) => (<FolderNode key={folder.id} folder={folder} node={node} onNode={onNode} onDone={onFolders}/>))}

      
      {data.root && <NewFolder onDone={onFolders}/>}

      
      {(papelera || (data.states.bin ?? 0) > 0) && (<>
          <div className="mc-group mono">RECYCLE BIN</div>
          
          <Node id="bin" label={data.bin_name ?? 'Discarded'} count={data.states.bin} node={node} onNode={onNode} tone="none"/>
        </>)}
    </nav>);
}
function Node({ id, label, count, node, onNode, tone, nested, }: {
    id: string;
    label: string;
    count: number | null;
    node: string;
    onNode: (node: string) => void;
    tone: string;
    nested?: boolean;
}) {
    return (<button className={`mc-node${node === id ? ' is-on' : ''}${nested ? ' is-nested' : ''}`} onClick={() => onNode(id)}>
      <span className={`mc-dot is-${tone}`}/>
      <span className="mc-node-label">{label}</span>
      <span className="mc-node-count mono">{count ?? ''}</span>
    </button>);
}
function NewFolder({ onDone }: {
    onDone: () => void;
}) {
    const [open, setOpen] = useState(false);
    const [name, setName] = useState('');
    const { run, busy, failure } = useAction();
    async function crear() {
        const creada = await run(async () => {
            await api.post('/api/v1/collection/folders', { name });
            return true;
        }, 'folder');
        if (creada) {
            setName('');
            setOpen(false);
            onDone();
        }
    }
    if (!open) {
        return (<button className="mc-node mc-newfolder" onClick={() => setOpen(true)}>
        <span className="mc-node-label">+ New folder</span>
      </button>);
    }
    return (<div className="mc-newfolder-form">
      <input className="mc-filter mono" value={name} onChange={(event) => setName(event.target.value)} placeholder="folder name" aria-label="new folder name" autoFocus onKeyDown={(event) => {
            if (event.key === 'Enter' && name.trim())
                crear();
            if (event.key === 'Escape')
                setOpen(false);
        }}/>
      {failure && <p className="mc-selbar-fail mono">{failure}</p>}
      <div className="mc-detail-actions">
        <button className="btn" disabled={busy || !name.trim()} onClick={crear}>
          {busy ? 'Creating…' : 'Create'}
        </button>
        <button className="btn" onClick={() => setOpen(false)}>
          Cancel
        </button>
      </div>
    </div>);
}
function FolderNode({ folder, node, onNode, onDone, }: {
    folder: {
        id: string;
        name: string;
        files: number;
    };
    node: string;
    onNode: (node: string) => void;
    onDone: () => void;
}) {
    const [asking, setAsking] = useState<string | null>(null);
    const [paraSiempre, setParaSiempre] = useState(false);
    const { run, busy, failure } = useAction();
    async function borrar(conArchivos: boolean) {
        const hecho = await run(async () => {
            try {
                await api.delete(`/api/v1/collection/folders/${encodeURIComponent(folder.name)}` +
                    (conArchivos ? `?with_files=true${paraSiempre ? '&for_good=true' : ''}` : ''));
            }
            catch (error) {
                if (error instanceof ApiError &&
                    (error.code === 'holds_files' || error.code === 'holds_files_for_good')) {
                    setParaSiempre(error.code === 'holds_files_for_good');
                    setAsking(error.message);
                    return false;
                }
                throw error;
            }
            return true;
        }, `del:${folder.id}`);
        onDone();
        if (hecho) {
            setAsking(null);
            if (node === folder.id)
                onNode('collection');
        }
        return hecho;
    }
    return (<>
      <div className={`mc-folder-row${node === folder.id ? ' is-on' : ''}`}>
        <button className={`mc-node is-nested${node === folder.id ? ' is-on' : ''}`} onClick={() => onNode(folder.id)}>
          <span className="mc-dot is-ac"/>
          <span className="mc-node-label">{folder.name}</span>
          <span className="mc-node-count mono">{folder.files || ''}</span>
        </button>
        <button className="mc-folder-del mono" aria-label={`delete ${folder.name}`} title="Delete this folder" disabled={busy} onClick={() => borrar(false)}>
          ✕
        </button>
      </div>
      
      {failure && !asking && <p className="mc-selbar-fail mono">{failure}</p>}
      {asking && (<div className="mc-newfolder-form">
          <p className="mc-note mono">{asking}</p>
          
          {failure && <p className="mc-selbar-fail mono">{failure}</p>}
          <div className="mc-detail-actions">
            <button className="btn btn-danger" disabled={busy} onClick={() => borrar(true)}>
              {busy ? 'Working…' : paraSiempre ? 'Delete all for good' : 'Delete and set aside'}
            </button>
            <button className="btn" onClick={() => setAsking(null)}>
              Cancel
            </button>
          </div>
        </div>)}
    </>);
}

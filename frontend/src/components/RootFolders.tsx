import { useEffect, useState, type ReactNode, useRef } from 'react';
import { api } from '../api/client';
import { FolderField, type BlockedFolder } from '../views/settings/FolderField';
import { useEscape, useFocusTrap } from '../hooks/useVeil';
interface RootFolder {
    lidarrId: number;
    name: string;
    lidarrPath: string;
    localPath: string | null;
    resolved: boolean;
    mounted: boolean | null;
    fetchedAt: string;
}
interface OwnFolder {
    path: string;
    mounted: boolean | null;
}
interface RootFoldersReport {
    rootFolders: RootFolder[];
    pathMappings: {
        lidarrPath: string;
        localPath: string;
    }[];
    ownFolders: OwnFolder[];
    recycleFolder?: string;
}
export function RootFolders({ part, children, foot, intro, destinations, onDestination, ownFolders, onOwnFolders, onOwnPending, }: {
    part: 'lidarr' | 'own';
    children?: ReactNode;
    foot?: ReactNode;
    intro?: ReactNode;
    destinations?: Readonly<Record<number, string>>;
    onDestination?: (lidarrId: number, localPath: string | null) => void;
    ownFolders?: readonly string[];
    onOwnFolders?: (folders: string[]) => void;
    onOwnPending?: (folders: string[] | null) => void;
}) {
    const [report, setReport] = useState<RootFoldersReport | null>(null);
    const [failed, setFailed] = useState(false);
    useEffect(() => {
        api
            .get<RootFoldersReport>('/api/v1/lidarr/root-folders')
            .then(setReport)
            .catch(() => setFailed(true));
    }, []);
    if (part === 'own') {
        if (failed || report === null)
            return null;
        const guardadas = report.ownFolders ?? [];
        return (<OwnFolders folders={ownFolders
                ? ownFolders.map((path) => guardadas.find((folder) => folder.path === path) ?? { path, mounted: null })
                : guardadas} onEdit={onOwnFolders} onPending={onOwnPending} lidarrRoots={(report.rootFolders ?? []).flatMap((root) => root.localPath ? [root.localPath] : [])} recycleFolder={report.recycleFolder}/>);
    }
    return (<div className="card">
      <div className="card-head label">Lidarr root folders</div>
      <div className="preview-body">
        
        {report === null ? null : (report.rootFolders ?? []).length === 0 ? (<p className="preview-warn">
            <strong>Not read from Lidarr yet.</strong> Fill in the connection above and save.
          </p>) : (<>
            <p className="test-intro">
              {intro ?? (<>
                  The folders Lidarr manages, and where Lydarr finds each one in this
                  container. Test checks the connection and a real path from each folder,
                  without saving first.
                </>)}
            </p>
            {(report.rootFolders ?? []).map((root) => (<RootFolderRow key={root.lidarrId} root={root} destination={destinations?.[root.lidarrId]} onDestination={onDestination && ((path) => onDestination(root.lidarrId, path))}/>))}
          </>)}
        {children}
      </div>
      {foot && <div className="card-foot preview-foot">{foot}</div>}
    </div>);
}
function OwnFolders({ folders, lidarrRoots, recycleFolder, onEdit, onPending, }: {
    folders: OwnFolder[];
    lidarrRoots: string[];
    recycleFolder?: string;
    onEdit?: (folders: string[]) => void;
    onPending?: (folders: string[] | null) => void;
}) {
    const [adding, setAdding] = useState('');
    const rutas = folders.map((item) => item.path);
    const elegida = adding.trim();
    const pendiente = elegida && !rutas.includes(elegida) ? [...rutas, elegida] : null;
    const clave = pendiente ? JSON.stringify(pendiente) : '';
    const avisar = useRef(onPending);
    avisar.current = onPending;
    useEffect(() => {
        avisar.current?.(clave ? (JSON.parse(clave) as string[]) : null);
    }, [clave]);
    const [quitando, setQuitando] = useState<string | null>(null);
    function save(next: string[]) {
        onEdit?.(next);
        setAdding('');
    }
    const bloqueadas: BlockedFolder[] = [
        ...lidarrRoots.map((path) => ({ path, reason: 'Lidarr' })),
        ...folders.map((folder) => ({ path: folder.path, reason: 'already yours' })),
    ];
    return (<div className="card">
      <div className="card-head label">Your own folders</div>
      <div className="preview-body">
        {folders.map((folder) => (<div className="preview-row" key={folder.path}>
            <span className="preview-key mono">{folder.path}</span>
            <span className="preview-value mono" style={{
                color: folder.mounted === null
                    ? 'var(--text-muted)'
                    : folder.mounted
                        ? 'var(--ok)'
                        : 'var(--err-bright)',
            }}>
              {folder.mounted === null
                ? 'saved when you go on'
                : folder.mounted
                    ? 'found'
                    : 'not found from here'}
            </span>
            <button className="btn" onClick={() => setQuitando(folder.path)}>
              Remove
            </button>
          </div>))}

        
        {recycleFolder && (<div className="preview-row">
            <span className="preview-key mono">Recycle folder</span>
            <span className="preview-value mono">{recycleFolder}</span>
          </div>)}
      </div>
      <div className="card-foot preview-foot">
        <div className="root-fix-row">
          <FolderField value={adding} scope="system" blocked={bloqueadas} onChange={setAdding}/>
          <button className="btn" disabled={!adding.trim()} onClick={() => save([...folders.map((item) => item.path), adding.trim()])}>
            Add
          </button>
        </div>
      </div>

      {quitando && (<ConfirmRemove path={quitando} folders={folders.map((folder) => folder.path)} recycleFolder={recycleFolder} onCancel={() => setQuitando(null)} onConfirm={() => {
                save(folders.filter((item) => item.path !== quitando).map((item) => item.path));
                setQuitando(null);
            }}/>)}
    </div>);
}
function ConfirmRemove({ path, folders, recycleFolder, onCancel, onConfirm, }: {
    path: string;
    folders: string[];
    recycleFolder?: string;
    onCancel: () => void;
    onConfirm: () => void;
}) {
    const caja = useRef<HTMLDivElement>(null);
    useFocusTrap(caja);
    useEscape(onCancel);
    const nombre = recycleFolder?.split('/').pop() ?? '';
    const quedan = folders.filter((item) => item !== path);
    const mueve = Boolean(recycleFolder) && folders[0] === path;
    const destino = quedan.length > 0 ? `${quedan[0]}/${nombre}` : 'inside your Lidarr library';
    return (<div className="veil" onClick={onCancel}>
      <div ref={caja} className="modal modal-narrow" role="dialog" aria-label="Remove this folder" onClick={(event) => event.stopPropagation()}>
        <div className="modal-head">
          <span className="label">Remove this folder</span>
        </div>
        <p className="modal-text">
          Lydarr stops scanning <span className="mono">{path}</span>.{' '}
          <strong>Nothing on disk is deleted.</strong>
          {mueve && (<>
              {' '}
              The recycle folder moves to <span className="mono">{destino}</span>; what is
              already in it stays where it is.
            </>)}
        </p>
        <div className="modal-foot">
          <button className="btn" onClick={onCancel}>
            Cancel
          </button>
          <button className="btn btn-primary" onClick={onConfirm}>
            Remove
          </button>
        </div>
      </div>
    </div>);
}
function RootFolderRow({ root, destination, onDestination, }: {
    root: RootFolder;
    destination?: string;
    onDestination?: (localPath: string | null) => void;
}) {
    const colour = !root.resolved
        ? 'var(--err-bright)'
        : root.mounted
            ? 'var(--ok)'
            : 'var(--warn)';
    const [cambiando, setChanging] = useState(false);
    const changing = cambiando || destination !== undefined;
    return (<>
      <div className="preview-row">
        <span className="preview-key mono">{root.lidarrPath}</span>
        <span className="preview-value mono" style={{ color: colour }}>
          {root.localPath ?? 'not found from here'}
        </span>
        {root.resolved && !changing && (<button className="btn" onClick={() => setChanging(true)}>
            Change
          </button>)}
      </div>
      {(!root.resolved || changing) && (<RootFix root={root} onCancel={changing
                ? () => {
                    setChanging(false);
                    onDestination?.(null);
                }
                : undefined} value={destination} onChange={onDestination}/>)}
      {root.resolved && root.mounted === false && (<p className="preview-warn">
          This folder is not there right now; the volume is probably down. Nothing under it
          is marked as missing until it comes back.
        </p>)}
    </>);
}
function RootFix({ root, onCancel, value, onChange, }: {
    root: RootFolder;
    onCancel?: () => void;
    value?: string;
    onChange?: (localPath: string) => void;
}) {
    return (<div className="root-fix">
      {root.resolved ? (<p className="test-intro">
          Say where <span className="mono">{root.lidarrPath}</span> really is in this
          container. What you choose wins over the folder Lydarr found.
        </p>) : (<p className="preview-warn">
          Lydarr cannot find this folder, so nothing under it can be read. Mount it in this
          container at <span className="mono">{root.lidarrPath}</span>, or say where it is:
        </p>)}
      
      <div className="root-fix-row">
        <FolderField value={value ?? ''} scope="system" onChange={onChange ?? (() => { })}/>
        {onCancel && (<button className="btn" onClick={onCancel}>
            Cancel
          </button>)}
      </div>
    </div>);
}
export function OwnFoldersIntro() {
    return (<div className="note">
      <strong>Your own folders are for the music Lidarr does not catalogue.</strong> Lydarr
      scans them and finds their lyrics too.
    </div>);
}

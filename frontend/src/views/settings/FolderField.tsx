import { useEffect, useState, useRef } from 'react';
import { api } from '../../api/client';
import { ErrorPanel } from '../../components/ErrorPanel';
import { errorText } from '../../hooks/useAction';
import { useEscape, useFocusTrap } from '../../hooks/useVeil';
interface Listing {
    root: string;
    path: string;
    parent: string | null;
    truncated: boolean;
    items: {
        name: string;
        path: string;
    }[];
}
export interface BlockedFolder {
    path: string;
    reason: string;
}
function bloqueo(path: string, blocked: BlockedFolder[] | undefined): BlockedFolder | null {
    const clave = (ruta: string) => ruta.replace(/\/+$/, '').toLowerCase();
    const actual = clave(path);
    return (blocked?.find((item) => {
        const otra = clave(item.path);
        return actual === otra || actual.startsWith(`${otra}/`) || otra.startsWith(`${actual}/`);
    }) ?? null);
}
interface Props {
    value: string;
    blocked?: BlockedFolder[];
    relative?: boolean;
    scope?: 'library' | 'system';
    onChange: (value: string) => void;
}
export function FolderField({ value, relative, scope, blocked, onChange }: Props) {
    const [open, setOpen] = useState(false);
    return (<>
      <div className="folder-field">
        <span className="folder-value mono" title={value}>
          {value || 'not set'}
        </span>
        <button className="btn" onClick={() => setOpen(true)}>
          Browse
        </button>
      </div>
      {open && (<FolderPicker relative={relative} scope={scope} blocked={blocked} onClose={() => setOpen(false)} onPick={(picked) => {
                onChange(picked);
                setOpen(false);
            }}/>)}
    </>);
}
function FolderPicker({ relative, scope, blocked, onPick, onClose, }: {
    relative?: boolean;
    scope?: 'library' | 'system';
    blocked?: BlockedFolder[];
    onPick: (value: string) => void;
    onClose: () => void;
}) {
    const caja = useRef<HTMLDivElement>(null);
    useFocusTrap(caja);
    const [path, setPath] = useState<string | null>(null);
    const [listing, setListing] = useState<Listing | null>(null);
    const [failure, setFailure] = useState<string | null>(null);
    const [creating, setCreating] = useState('');
    const [busy, setBusy] = useState(false);
    useEffect(() => {
        let current = true;
        setFailure(null);
        api
            .get<Listing>('/api/v1/folders', {
            ...(path ? { path } : {}),
            ...(scope ? { scope } : {}),
        })
            .then((data) => current && setListing(data))
            .catch((error) => current && setFailure(errorText(error)));
        return () => {
            current = false;
        };
    }, [path, scope]);
    useEscape(onClose);
    async function create() {
        if (!creating.trim() || !listing)
            return;
        setBusy(true);
        setFailure(null);
        try {
            const created = await api.post<{
                path: string;
            }>('/api/v1/folders', {
                path: listing.path,
                name: creating.trim(),
            });
            setCreating('');
            setPath(created.path);
        }
        catch (error) {
            setFailure(errorText(error));
        }
        finally {
            setBusy(false);
        }
    }
    function pick() {
        if (!listing)
            return;
        onPick(relative ? relativeTo(listing.root, listing.path) : listing.path);
    }
    return (<div className="veil" onClick={onClose}>
      <div ref={caja} className="modal" onClick={(event) => event.stopPropagation()}>
        <div className="modal-head">
          <span className="label">Choose a folder</span>
          
          <span className="modal-note mono">
            {scope === 'system'
            ? 'mounted volumes first, then the whole filesystem'
            : 'only what lives under the library root is listed'}
          </span>
        </div>

        <div className="modal-path mono">{listing?.path ?? '…'}</div>

        <ErrorPanel error={failure}/>

        <div className="modal-list">
          {listing?.parent && (<button className="folder-row" onClick={() => setPath(listing.parent)}>
              <span className="folder-glyph" aria-hidden="true">
                ↰
              </span>
              <span className="mono">..</span>
            </button>)}
          {listing?.items.map((item) => (<button key={item.path} className="folder-row" onClick={() => setPath(item.path)}>
              <span className="folder-glyph" aria-hidden="true">
                ▸
              </span>
              <span className="mono">{item.name}</span>
              {bloqueo(item.path, blocked) && (<span className="folder-blocked mono">{bloqueo(item.path, blocked)?.reason}</span>)}
            </button>))}
          {listing && listing.items.length === 0 && (<div className="placeholder mono">No subfolders here.</div>)}
          {listing?.truncated && (<div className="placeholder mono">
              Only the first folders are shown — this one has too many to list.
            </div>)}
        </div>

        
        {scope !== 'system' && (<div className="modal-create">
            <input className="input" value={creating} onChange={(event) => setCreating(event.target.value)} placeholder="New folder name…" spellCheck={false}/>
            <button className="btn" onClick={create} disabled={busy || !creating.trim()}>
              Create
            </button>
          </div>)}

        <div className="modal-foot">
          <button className="btn" onClick={onClose}>
            Cancel
          </button>
          
          {listing && bloqueo(listing.path, blocked) && (<span className="modal-note mono">
              {listing.path}: {bloqueo(listing.path, blocked)?.reason}
            </span>)}
          <button className="btn btn-primary" onClick={pick} disabled={!listing || bloqueo(listing.path, blocked) !== null}>
            Use this folder
          </button>
        </div>
      </div>
    </div>);
}
function relativeTo(root: string, path: string): string {
    const clean = root.replace(/\/$/, '');
    return path.startsWith(`${clean}/`) ? path.slice(clean.length + 1) : path;
}

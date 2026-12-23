import { useEffect, useState } from 'react';
import { api } from '../../api/client';
import { ErrorPanel } from '../../components/ErrorPanel';
import { errorText } from '../../hooks/useAction';
import { Modal } from '../../components/Modal';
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
const clave = (ruta: string) => ruta.replace(/\/+$/, '').toLowerCase();
function cruza(path: string, otras: string[] | undefined): boolean {
    const actual = clave(path);
    return (otras ?? []).some((ruta) => {
        const otra = clave(ruta);
        return actual === otra || actual.startsWith(`${otra}/`) || otra.startsWith(`${actual}/`);
    });
}
function esUna(path: string, otras: string[] | undefined): boolean {
    return (otras ?? []).some((ruta) => clave(ruta) === clave(path));
}
type Scope = 'library' | 'system' | 'own';
interface Props {
    value: string;
    exclude?: string[];
    added?: string[];
    relative?: boolean;
    scope?: Scope;
    onChange: (value: string) => void;
}
export function FolderField({ value, relative, scope, exclude, added, onChange }: Props) {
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
      {open && (<FolderPicker relative={relative} scope={scope} exclude={exclude} added={added} onClose={() => setOpen(false)} onPick={(picked) => {
                onChange(picked);
                setOpen(false);
            }}/>)}
    </>);
}
function FolderPicker({ relative, scope, exclude, added, onPick, onClose, }: {
    relative?: boolean;
    scope?: Scope;
    exclude?: string[];
    added?: string[];
    onPick: (value: string) => void;
    onClose: () => void;
}) {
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
    const propias = scope === 'own';
    const items = (listing?.items ?? []).filter((item) => !cruza(item.path, exclude) && (esUna(item.path, added) || !cruza(item.path, added)));
    function pick() {
        if (!listing)
            return;
        onPick(relative ? relativeTo(listing.root, listing.path) : listing.path);
    }
    return (<Modal onClose={onClose} label="Choose a folder">
      <div className="modal-head">
        <span className="label">Choose a folder</span>
        
        <span className="modal-note mono">
          {scope === 'own'
            ? 'mounted volumes that Lidarr does not use'
            : scope === 'system'
                ? 'mounted volumes first, then the whole filesystem'
                : 'only what lives under the library root is listed'}
        </span>
      </div>

      
      {!propias && <div className="modal-path mono">{listing?.path ?? '…'}</div>}

      <ErrorPanel error={failure}/>

      <div className="modal-list">
        {listing?.parent && (<button className="folder-row" onClick={() => setPath(listing.parent)}>
            <span className="folder-glyph" aria-hidden="true">
              ↰
            </span>
            <span className="mono">..</span>
          </button>)}
        
        {items.map((item) => {
            const ya = esUna(item.path, added);
            return (<button key={item.path} className="folder-row" disabled={ya} onClick={() => (propias ? onPick(item.path) : setPath(item.path))}>
              <span className="folder-glyph" aria-hidden="true">
                ▸
              </span>
              <span className="mono">{item.name}</span>
              {ya && <span className="chip mono folder-added">already added</span>}
            </button>);
        })}
        {listing && items.every((item) => esUna(item.path, added)) && (<div className="placeholder mono">
            {propias
                ? 'No more volumes to add. Mount one in the compose to use it here.'
                : 'No subfolders here.'}
          </div>)}
        {listing?.truncated && (<div className="placeholder mono">
            Only the first folders are shown — this one has too many to list.
          </div>)}
      </div>

      
      {!scope || scope === 'library' ? (<div className="modal-create">
          <input className="input" value={creating} onChange={(event) => setCreating(event.target.value)} placeholder="New folder name…" spellCheck={false}/>
          <button className="btn" onClick={create} disabled={busy || !creating.trim()}>
            Create
          </button>
        </div>) : null}

      <div className="modal-foot">
        <button className="btn" onClick={onClose}>
          Cancel
        </button>
        {!propias && (<button className="btn btn-primary" onClick={pick} disabled={!listing}>
            Use this folder
          </button>)}
      </div>
    </Modal>);
}
function relativeTo(root: string, path: string): string {
    const clean = root.replace(/\/$/, '');
    return path.startsWith(`${clean}/`) ? path.slice(clean.length + 1) : path;
}

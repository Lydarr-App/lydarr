import { useState } from 'react';
import { refusalText } from '../components/rechazos';
import { useAction } from '../hooks/useAction';
import { useRecycleBin } from '../hooks/useRecycleBin';
import { api } from '../api/client';
import type { BatchResult } from './coleccionTipos';
export function SelectionBar({ node, selected, folders, pathOf, onClear, onDone, }: {
    node: string;
    selected: number[];
    folders: {
        id: string;
        name: string;
    }[];
    pathOf?: (id: number) => string | undefined;
    onClear: () => void;
    onDone: () => void;
}) {
    const { run, busy, failure } = useAction();
    const [moving, setMoving] = useState(false);
    const [confirmando, setConfirmando] = useState(false);
    const papelera = useRecycleBin();
    const [confirmandoBorrar, setConfirmandoBorrar] = useState(false);
    const [aviso, setAviso] = useState<string | null>(null);
    async function lote(what: string, path: string, body: unknown) {
        setAviso(null);
        await run(async () => {
            const answer = (await api.post(path, body)) as BatchResult;
            const rechazados = answer?.refused ?? [];
            const resumen = rechazados.length > 0
                ? `${rechazados.length} of ${n} ${rechazados.length > 1 ? 'were' : 'was'} ` +
                    `not done. ` +
                    [...new Set(rechazados.map((item) => item.reason))]
                        .map((motivo) => refusalText(motivo))
                        .join(' ')
                : null;
            const faltan = answer?.unknown_ids?.length ?? 0;
            const perdidos = faltan > 0
                ? `${faltan} of them ${faltan > 1 ? 'are' : 'is'} no longer in Lydarr, ` +
                    'so they were skipped. Refresh to see what is there now.'
                : null;
            const dicho = [resumen, perdidos].filter(Boolean).join(' ');
            if (dicho)
                setAviso(dicho);
            if (rechazados.length < n)
                onClear();
            onDone();
        }, what);
    }
    const n = selected.length;
    const ids = selected;
    const restorable = selected.filter((id) => id > 0);
    const sinFila = selected
        .filter((id) => id < 0)
        .map((id) => pathOf?.(id))
        .filter((ruta): ruta is string => ruta !== undefined);
    const borrables = restorable.length + sinFila.length;
    return (<div className="mc-selbar">
      {failure ? (<span className="mc-selbar-fail mono">{failure}</span>) : aviso ? (<span className="mc-selbar-fail mono">{aviso}</span>) : (<span className="mc-selbar-count mono">
          {n === 0 ? 'nothing selected' : `${n} selected`}
        </span>)}

      {n > 0 && (<div className="mc-selbar-actions">
          {node === 'review' && (<button className="btn" disabled={busy} onClick={() => lote('move', '/api/v1/collection/move', { ids })}>
              {busy ? 'Moving…' : `Move ${n} into my collection`}
            </button>)}

          {node !== 'review' && node !== 'bin' && (<>
              
              {moving ? (<select className="mc-filter mono" aria-label="move to folder" autoFocus defaultValue="" onChange={(event) => {
                        setMoving(false);
                        lote('move', '/api/v1/collection/move', {
                            ids,
                            folder: event.target.value,
                        });
                    }}>
                  <option value="" disabled>
                    move to…
                  </option>
                  <option value="">the collection root</option>
                  {folders.map((folder) => (<option key={folder.id} value={folder.name}>
                      {folder.name}
                    </option>))}
                </select>) : (<button className="btn" disabled={busy} onClick={() => setMoving(true)}>
                  Move to…
                </button>)}
              <button className="btn" disabled={busy} onClick={() => lote('lyrics', '/api/v1/files/search-lyrics', { ids })}>
                {busy ? 'Working…' : 'Resolve lyrics'}
              </button>
              
              {!papelera && confirmandoBorrar ? (<>
                  <span className="mc-selbar-fail mono">
                    Deletes {n} for good. This cannot be undone.
                  </span>
                  <button className="btn" onClick={() => setConfirmandoBorrar(false)}>
                    Cancel
                  </button>
                  <button className="btn btn-danger" disabled={busy} onClick={() => {
                        setConfirmandoBorrar(false);
                        lote('delete', '/api/v1/collection/delete', { ids, confirm: true });
                    }}>
                    {busy ? 'Deleting…' : 'Confirm'}
                  </button>
                </>) : (<button className="btn btn-danger" disabled={busy} onClick={() => papelera
                        ? lote('delete', '/api/v1/collection/delete', { ids })
                        : setConfirmandoBorrar(true)}>
                  {busy ? 'Working…' : `Delete ${n}`}
                </button>)}
            </>)}

          {node === 'bin' && (<>
            <button className="btn" disabled={busy || restorable.length === 0} onClick={() => lote('restore', '/api/v1/discarded/restore', { ids: restorable })}>
              {busy
                    ? 'Restoring…'
                    : restorable.length === n
                        ? `Restore ${n}`
                        : `Restore ${restorable.length} of ${n}`}
            </button>

            
            {confirmando ? (<>
                <span className="mc-selbar-fail mono">
                  Deletes {borrables} for good. This cannot be undone.
                </span>
                <button className="btn" onClick={() => setConfirmando(false)}>
                  Cancel
                </button>
                <button className="btn btn-danger" disabled={busy} onClick={() => {
                        setConfirmando(false);
                        lote('delete', '/api/v1/discarded/delete', {
                            ids: restorable,
                            paths: sinFila,
                        });
                    }}>
                  {busy ? 'Deleting…' : 'Confirm'}
                </button>
              </>) : (<button className="btn btn-danger" disabled={busy || borrables === 0} onClick={() => setConfirmando(true)}>
                Delete forever
              </button>)}
            </>)}

          
          <button className="btn" onClick={() => {
                setAviso(null);
                onClear();
            }}>
            Clear
          </button>
        </div>)}
    </div>);
}

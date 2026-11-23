import { useState, useRef } from 'react';
import { api } from '../api/client';
import { useQuery } from '../api/hooks';
import { Checkbox } from '../components/Checkbox';
import { Placeholder } from '../components/Placeholder';
import { useMoment } from '../hooks/useMoment';
import { href } from '../router';
import { errorText, useAction } from '../hooks/useAction';
import { useEscape, useFocusTrap } from '../hooks/useVeil';
interface EmptyFolderItem {
    id: number;
    path: string;
    detected_at: string;
}
interface EmptyFolders {
    items: EmptyFolderItem[];
    total: number;
    lidarr_will_clean: boolean;
}
interface Outcome {
    removed: number;
    skipped: number;
    reasons?: string[];
}
export function EmptyFolders() {
    const folders = useQuery<EmptyFolders>('/api/v1/empty-folders');
    const moment = useMoment();
    const [chosen, setChosen] = useState<Set<number>>(new Set());
    const [asking, setAsking] = useState(false);
    const [busy, setBusy] = useState<string | null>(null);
    const [outcome, setOutcome] = useState<Outcome | null>(null);
    const { run: accion, failure, clear } = useAction();
    if (!folders.data)
        return <Placeholder query={folders} empty=""/>;
    const { items, total, lidarr_will_clean: lidarrWillClean } = folders.data;
    const todos = items.length > 0 && items.every((item: {
        id: number;
    }) => chosen.has(item.id));
    const toggle = (id: number) => {
        const siguiente = new Set(chosen);
        if (siguiente.has(id))
            siguiente.delete(id);
        else
            siguiente.add(id);
        setChosen(siguiente);
    };
    const done = (resultado: Outcome) => {
        setOutcome(resultado);
        setChosen(new Set());
        setAsking(false);
        folders.reload();
    };
    const removeChosen = async () => {
        setBusy('selected');
        clear();
        let removed = 0;
        let skipped = 0;
        const reasons: string[] = [];
        for (const id of chosen) {
            try {
                await api.delete(`/api/v1/empty-folders/${id}`);
                removed += 1;
            }
            catch (error) {
                skipped += 1;
                const detalle = errorText(error);
                if (!reasons.includes(detalle))
                    reasons.push(detalle);
            }
        }
        setBusy(null);
        done({ removed, skipped, reasons });
    };
    const removeAll = async () => {
        setBusy('all');
        await accion(async () => {
            done(await api.post<Outcome>('/api/v1/empty-folders/remove-all', {}));
        }, 'all');
        setBusy(null);
    };
    const removeAlways = async () => {
        setBusy('always');
        await accion(async () => {
            await api.put('/api/v1/settings', { remove_empty_folders: true });
            done(await api.post<Outcome>('/api/v1/empty-folders/remove-all', {}));
        }, 'always');
        setBusy(null);
    };
    return (<>
      {failure && <div className="note note-err">{failure}</div>}

      {outcome && (<div className="note">
          {outcome.removed} removed
          
          {outcome.skipped > 0 && (<>
              , <strong>{outcome.skipped} could not be</strong> and stay on the list
              
              {outcome.reasons && outcome.reasons.length > 0 && (<>: {outcome.reasons.join('; ')}</>)}
            </>)}
          .
        </div>)}

      
      {lidarrWillClean && total === 0 ? (<div className="note">
          Lidarr has <strong>delete empty folders</strong> on, so it removes the ones in
          its root folders itself. Nothing here for you to do.
        </div>) : total === 0 ? (<div className="note">No empty folders. Nothing to do.</div>) : (<>
          
          <div className="section-head">
            <span className="section-title">Folders with nothing in them</span>
            <span className="section-note mono">
              {total} folder{total === 1 ? '' : 's'}
              {chosen.size > 0 ? ` · ${chosen.size} selected` : ''} · nothing is deleted
              without asking
            </span>
          </div>

          
          <div className="note">
            Folders with no files left in them, usually what an album move leaves behind.
            Removing one uses <code>rmdir</code>, so{' '}
            <strong>nothing inside can be lost</strong> — the folder has to still be empty
            or the removal is refused.
          </div>

          <div className="card">
            
            <table className="tbl-problems">
              <thead className="table-head">
                <tr>
                  <th className="cell-pick">
                    
                    <Checkbox checked={todos} partial={chosen.size > 0 && !todos} onChange={() => setChosen(todos ? new Set() : new Set(items.map((i) => i.id)))} label="select every empty folder"/>
                  </th>
                  <th>Folder</th>
                  <th className="cell-when">Empty since</th>
                  <th className="cell-act">
                    
                    <div className="hyg-th-act">
                      {chosen.size > 0 && (<button className="th-cta" disabled={busy !== null} onClick={removeChosen}>
                          {busy === 'selected'
                    ? 'Removing…'
                    : `Remove ${chosen.size}`}
                        </button>)}
                      <button className="th-cta" disabled={busy !== null} onClick={() => setAsking(true)}>
                        Remove all…
                      </button>
                    </div>
                  </th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (<tr key={item.id} className={`table-row${chosen.has(item.id) ? ' is-picked' : ''}`}>
                    <td className="cell-pick">
                      <Checkbox checked={chosen.has(item.id)} onChange={() => toggle(item.id)} label={`select ${item.path}`}/>
                    </td>
                    <td className="mono cell-path">{item.path}</td>
                    <td className="mono cell-dim cell-when">
                      {moment(item.detected_at)}
                    </td>
                    <td className="cell-act"/>
                  </tr>))}
              </tbody>
            </table>
          </div>
        </>)}

      {asking && (<RemoveAllVeil total={total} busy={busy} onAll={removeAll} onAlways={removeAlways} onClose={() => setAsking(false)}/>)}
    </>);
}
function RemoveAllVeil({ total, busy, onAll, onAlways, onClose, }: {
    total: number;
    busy: string | null;
    onAll: () => void;
    onAlways: () => void;
    onClose: () => void;
}) {
    const caja = useRef<HTMLDivElement>(null);
    useFocusTrap(caja);
    useEscape(onClose);
    return (<div className="veil" onClick={onClose} role="dialog" aria-label="Remove all empty folders">
      <div ref={caja} className="run-card" onClick={(evento) => evento.stopPropagation()}>
        <div className="run-head">
          <span className="run-title">Remove all {total} empty folders?</span>
          <button className="run-close" type="button" onClick={onClose} aria-label="Close">
            ×
          </button>
        </div>

        <p className="view-note">
          Each one is removed with <code>rmdir</code>, so any folder that is not empty
          any more is refused and stays on the list. Nothing inside a folder can be
          lost this way.
        </p>

        <div className="table-actions">
          <button className="btn" disabled={busy !== null} onClick={onAll}>
            {busy === 'all' ? 'Removing…' : 'Remove all'}
          </button>
          
          <button className="btn btn-danger" disabled={busy !== null} onClick={onAlways}>
            {busy === 'always' ? 'Removing…' : 'Always remove them'}
          </button>
          <button className="btn" onClick={onClose}>
            Cancel
          </button>
        </div>

        <p className="view-note cell-dim">
          <strong>Always</strong> turns on <em>Remove empty folders on scan</em>, so
          every scan from now on removes them without asking. You can turn it off in{' '}
          <a href={href('settings', 'library')}>Settings › Library</a>.
          <br />
          Cancel changes nothing — the folders stay on the list.
        </p>
      </div>
    </div>);
}

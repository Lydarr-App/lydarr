import { useState } from 'react';
import { api, downloadFile } from '../api/client';
import { useQuery } from '../api/hooks';
import { ConfirmPanel } from '../components/ConfirmPanel';
import { ErrorPanel } from '../components/ErrorPanel';
import { Placeholder } from '../components/Placeholder';
import { useAction } from '../hooks/useAction';
import { TASK_BACKUP_DATABASE } from '../hooks/useRunningTasks';
import { humanSize } from '../services/tamano';
import { useRestore } from './restauracion';
import { RestoreVeil } from './RestoreVeil';
import { countOf } from '../services/cifras';
interface BackupItem {
    name: string;
    kind: 'backup' | 'before_migration' | 'before_restore';
    version: string | null;
    created: string | null;
    size: number;
}
interface Backups {
    folder: string;
    can_restore: boolean;
    items: BackupItem[];
}
const KIND: Record<BackupItem['kind'], string> = {
    backup: 'Backup',
    before_migration: 'Before an update',
    before_restore: 'Before a restore',
};
function cuando(created: string | null): string {
    return created ? created.replace('T', ' ').slice(0, 16) : '—';
}
export function Backup() {
    const backups = useQuery<Backups>('/api/v1/system/backups');
    const accion = useAction<unknown>();
    const [porBorrar, setPorBorrar] = useState<string | null>(null);
    const [porRestaurar, setPorRestaurar] = useState<BackupItem | null>(null);
    const [haciendo, setHaciendo] = useState(false);
    const restauracion = useRestore();
    if (!backups.data)
        return <Placeholder query={backups} empty=""/>;
    const { folder, can_restore: puedeRestaurar, items } = backups.data;
    const restaurando = restauracion.curso !== null && restauracion.desenlace === null;
    const ocupado = accion.busy || restaurando;
    const hacerUno = async () => {
        setHaciendo(true);
        await accion.run(async () => {
            await api.post(`/api/v1/tasks/${TASK_BACKUP_DATABASE}/run`);
            backups.reload();
        }, 'now');
        setHaciendo(false);
    };
    const borrar = (name: string) => {
        setPorBorrar(null);
        return accion.run(async () => {
            await api.delete(`/api/v1/system/backups/${encodeURIComponent(name)}`);
            backups.reload();
        }, `del-${name}`);
    };
    const enVelo = restauracion.curso ?? porRestaurar;
    const cerrarVelo = () => {
        setPorRestaurar(null);
        if (restauracion.desenlace)
            backups.reload();
        restauracion.cerrar();
    };
    return (<>
      {enVelo && (<RestoreVeil pasos={restauracion.curso?.pasos ?? null} desenlace={restauracion.desenlace} fecha={cuando(enVelo.created)} onRestore={() => void restauracion.empezar(enVelo.name, enVelo.created)} onClose={cerrarVelo}/>)}
      <ErrorPanel error={accion.failure}/>

      <div className="section-head">
        <span className="section-title">Database backups</span>
        <span className="section-note mono">
          {countOf(items.length, 'backup')} · {folder}
        </span>
        <div className="toolbar-spacer"/>
        <button className="btn" onClick={hacerUno} disabled={ocupado}>
          {haciendo ? 'Backing up…' : 'Back up now'}
        </button>
      </div>

      <div className="note">
        Restoring puts back the database from that moment: lyrics, decisions, settings and
        history. <strong>Lydarr restarts to do it</strong>, saves the current database first
        as one more backup, and keeps <code>config.xml</code>, your username and password
        and the recycle bin as they are, so you sign in and reach it exactly as now. To restore a backup from somewhere else, copy it into this
        folder and it appears here.
        {!puedeRestaurar && (<>
            {' '}
            <strong>Nothing would start Lydarr again here</strong>, so restoring from this page is
            off; docs/updating.md explains how to do it by hand.
          </>)}
      </div>

      {items.length === 0 ? (<div className="note">No backups yet.</div>) : (<div className="card">
          <table className="tbl-problems">
            <thead className="table-head">
              <tr>
                <th className="cell-when">Made</th>
                <th>Kind</th>
                <th>Version</th>
                <th className="cell-num">Size</th>
                <th>File</th>
                <th className="cell-act"/>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (<tr key={item.name} className="table-row">
                  <td className="mono cell-when">{cuando(item.created)}</td>
                  <td>{KIND[item.kind]}</td>
                  <td className="mono cell-dim">{item.version ?? '—'}</td>
                  <td className="mono cell-num">{humanSize(item.size)}</td>
                  <td className="mono cell-path cell-dim">{item.name}</td>
                  <td className="cell-act">
                    {porBorrar === item.name ? (<ConfirmPanel warning="This backup is deleted for good." confirmLabel="Delete" onCancel={() => setPorBorrar(null)} onConfirm={() => borrar(item.name)}/>) : (<div className="backup-actions">
                        <button className="btn" disabled={ocupado} onClick={() => accion.run(() => downloadFile(`/api/v1/system/backups/${encodeURIComponent(item.name)}`, item.name), `get-${item.name}`)}>
                          Download
                        </button>
                        {puedeRestaurar && (<button className="btn" disabled={ocupado} onClick={() => setPorRestaurar(item)}>
                            Restore…
                          </button>)}
                        <button className="btn" disabled={ocupado} onClick={() => setPorBorrar(item.name)}>
                          Delete…
                        </button>
                      </div>)}
                  </td>
                </tr>))}
            </tbody>
          </table>
        </div>)}
    </>);
}

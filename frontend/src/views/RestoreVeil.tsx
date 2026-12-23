import { useEffect, useRef, useState } from 'react';
import { Icon } from '../components/Iconos';
import { Modal } from '../components/Modal';
import { ETAPAS, pasosNuevos, type Desenlace, type EstadoEtapa, type Pasos } from './restauracion';
const MARCA: Record<Exclude<EstadoEtapa, 'running'>, string> = {
    waiting: '○',
    done: '✓',
    failed: '✕',
};
const SIN_EMPEZAR = pasosNuevos();
function reloj(ms: number): string {
    const s = Math.max(0, Math.floor(ms / 1000));
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}
export function RestoreVeil({ pasos, desenlace, fecha, onRestore, onClose, }: {
    pasos: Pasos | null;
    desenlace: Desenlace | null;
    fecha: string;
    onRestore: () => void;
    onClose: () => void;
}) {
    const caja = useRef<HTMLDivElement>(null);
    const cerrar = useRef<HTMLButtonElement>(null);
    const corriendo = pasos !== null && desenlace === null;
    const terminado = desenlace !== null;
    useEffect(() => {
        if (corriendo)
            caja.current?.focus();
        else if (terminado)
            cerrar.current?.focus();
    }, [corriendo, terminado]);
    const [, latir] = useState(0);
    useEffect(() => {
        if (!corriendo)
            return;
        const reloj = window.setInterval(() => latir((n) => n + 1), 1000);
        return () => window.clearInterval(reloj);
    }, [corriendo]);
    return (<Modal onClose={onClose} locked={corriendo} boxRef={caja} className="modal modal-narrow" labelledBy="restore-title">
      <div className="modal-head">
        <span className="label" id="restore-title">
          Restore the backup from {fecha}
        </span>
      </div>
      <div className="modal-text">
        {!terminado && (<p className="restore-warning">
            Lydarr restarts and comes back with the database from {fecha}. The current one is
            saved first; <code>config.xml</code> is kept.
          </p>)}
        <ol className={pasos ? 'restore-steps' : 'restore-steps is-off'}>
          {ETAPAS.map(({ id, label }) => {
            const paso = (pasos ?? SIN_EMPEZAR)[id];
            return (<li key={id} className={`restore-step is-${paso.estado}`}>
                <span className="restore-mark" aria-hidden="true">
                  {paso.estado === 'running' ? <Icon name="tasks"/> : MARCA[paso.estado]}
                </span>
                <span>{label}</span>
                <span className="restore-clock mono">
                  {paso.desde !== undefined ? reloj((paso.hasta ?? Date.now()) - paso.desde) : ''}
                </span>
              </li>);
        })}
        </ol>
        {desenlace?.ok === true && (<div className="note restore-ok" role="status">
            <strong>Backup restored.</strong> Lydarr is running on the backup from {fecha}.
            {desenlace.previous && (<> The database it replaced is kept in the list as <em>Before a restore</em>.</>)}
          </div>)}
        {desenlace?.ok === false && (<div className="error-panel" role="alert">
            {desenlace.text}
          </div>)}
      </div>
      <div className="modal-foot">
        {pasos === null ? (<>
            <button className="btn" onClick={onClose}>
              Cancel
            </button>
            <button className="btn btn-primary" onClick={onRestore}>
              Restore
            </button>
          </>) : (<button ref={cerrar} className="btn btn-primary" disabled={corriendo} onClick={onClose}>
            Close
          </button>)}
      </div>
    </Modal>);
}

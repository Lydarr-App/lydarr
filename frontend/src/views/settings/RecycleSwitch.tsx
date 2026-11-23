import { useState } from 'react';
import { api } from '../../api/client';
import { ConfirmPanel } from '../../components/ConfirmPanel';
import { ErrorPanel } from '../../components/ErrorPanel';
import { Toggle } from '../../components/Toggle';
import { useAction } from '../../hooks/useAction';
import { turnOffWarning } from '../../components/papelera';
interface Estado {
    enabled: boolean;
    files: number;
    folders: number;
    unreadable: string[];
    bins: string[];
}
export function RecycleSwitch({ value, onSaved }: {
    value: unknown;
    onSaved?: () => void;
}) {
    const encendida = value !== false;
    const [pendiente, setPendiente] = useState<Estado | null>(null);
    const accion = useAction<void>();
    const guardar = (cuerpo: {
        enabled: boolean;
        items?: number;
    }) => accion.run(async () => {
        await api.put('/api/v1/discarded/switch', cuerpo);
        setPendiente(null);
        onSaved?.();
    }, 'switch');
    const pulsar = () => {
        if (!encendida) {
            void guardar({ enabled: true });
            return;
        }
        void accion.run(async () => {
            setPendiente(await api.get<Estado>('/api/v1/discarded/switch'));
        }, 'switch');
    };
    return (<>
      <div className="toggle-row">
        <Toggle on={encendida} onToggle={pulsar} disabled={accion.busy || pendiente !== null} label="Recycle bin"/>
        <span className="toggle-note mono">
          {encendida ? 'on: Lydarr sets aside' : 'off: Lydarr deletes for good'}
        </span>
      </div>
      {pendiente && pendiente.unreadable.length > 0 && (<div className="confirm-panel">
          <span className="mono">
            Lydarr will not empty {pendiente.unreadable.join('; ')}, so the recycle bin stays
            on.
          </span>
          <button className="btn" onClick={() => setPendiente(null)}>
            OK
          </button>
        </div>)}
      {pendiente && pendiente.unreadable.length === 0 && (<ConfirmPanel warning={turnOffWarning(pendiente)} confirmLabel="Turn off" onCancel={() => setPendiente(null)} onConfirm={() => void guardar({ enabled: false, items: pendiente.files + pendiente.folders })}/>)}
      <ErrorPanel error={accion.failure}/>
    </>);
}

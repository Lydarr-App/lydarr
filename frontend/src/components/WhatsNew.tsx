import { useState } from 'react';
import { api, apiUrl } from '../api/client';
import { useQuery } from '../api/hooks';
import { Modal } from './Modal';
export interface ReleaseNotes {
    version: string;
    date: string | null;
    new: string[];
    fixed: string[];
}
function WhatsNew({ notes, onClose }: {
    notes: ReleaseNotes[];
    onClose: () => void;
}) {
    return (<Modal onClose={onClose} className="modal whats-new" label="What's new">
      <div className="modal-head whats-new-head">
        <img className="whats-new-mark" src={apiUrl('/brand/mark.svg')} alt="" width={28} height={28}/>
        <span className="whats-new-title">Lydarr</span>
        <span className="label">What's new</span>
      </div>
      <div className="whats-new-body">
        {notes.length === 0 && <p className="modal-text">No notes for this version.</p>}
        {notes.map((nota) => (<section key={nota.version} className="whats-new-version">
            <div className="whats-new-release">
              <span className="mono">{nota.version}</span>
              <span className="whats-new-date mono">{nota.date ?? 'not released yet'}</span>
            </div>
            <Lista titulo="New" puntos={nota.new}/>
            <Lista titulo="Fixed" puntos={nota.fixed}/>
          </section>))}
      </div>
      <div className="modal-foot">
        <button className="btn btn-primary" onClick={onClose}>
          Close
        </button>
      </div>
    </Modal>);
}
function Lista({ titulo, puntos }: {
    titulo: string;
    puntos: string[];
}) {
    if (puntos.length === 0)
        return null;
    return (<>
      <div className="whats-new-kind label">{titulo}</div>
      <ul className="whats-new-list">
        {puntos.map((punto) => (<li key={punto}>{punto}</li>))}
      </ul>
    </>);
}
export function WhatsNewOnStart() {
    const pendientes = useQuery<{
        version: string;
        unseen: ReleaseNotes[];
    }>('/api/v1/whats-new');
    const [cerrado, setCerrado] = useState(false);
    const notas = pendientes.data?.unseen ?? [];
    if (cerrado || notas.length === 0)
        return null;
    return (<WhatsNew notes={notas} onClose={() => {
            setCerrado(true);
            api.post('/api/v1/whats-new/seen').catch(() => { });
        }}/>);
}
export function WhatsNewButton() {
    const [abierto, setAbierto] = useState(false);
    const actual = useQuery<{
        version: string;
        notes: ReleaseNotes | null;
    }>(abierto ? '/api/v1/whats-new/current' : null);
    return (<>
      <button className="btn" onClick={() => {
            if (abierto)
                actual.reload();
            setAbierto(true);
        }}>
        What's new
      </button>
      {abierto && actual.error && <span className="about-note mono">Could not load the notes.</span>}
      {abierto && actual.data && (<WhatsNew notes={actual.data.notes ? [actual.data.notes] : []} onClose={() => setAbierto(false)}/>)}
    </>);
}

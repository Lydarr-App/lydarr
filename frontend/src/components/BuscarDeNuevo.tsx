import { useEffect, useState } from 'react';
import { api } from '../api/client';
import { errorText } from '../hooks/useAction';
import { useRecycleBin } from '../hooks/useRecycleBin';
import { Modal } from './Modal';
import { Checkbox } from './Checkbox';
import { replaceMineText, researchText, type ResearchPreview } from './rebusqueda';
export function BuscarDeNuevo({ scope, id, name, onCancel, onConfirm, }: {
    scope: 'artists' | 'albums';
    id: string | number;
    name: string;
    onCancel: () => void;
    onConfirm: (replaceManual: boolean) => void;
}) {
    const papelera = useRecycleBin();
    const [vista, setVista] = useState<ResearchPreview | null>(null);
    const [fallo, setFallo] = useState<string | null>(null);
    const [mias, setMias] = useState(false);
    useEffect(() => {
        let vivo = true;
        api
            .get<ResearchPreview>(`/api/v1/${scope}/${id}/search-lyrics/preview`)
            .then((r) => vivo && setVista(r))
            .catch((error) => vivo && setFallo(errorText(error)));
        return () => {
            vivo = false;
        };
    }, [scope, id]);
    return (<Modal onClose={onCancel} className="modal modal-narrow" label="Search lyrics again">
      <div className="modal-head">
        <span className="label">Search lyrics again</span>
      </div>
      <div className="modal-text">
        {fallo ?? (vista ? researchText(vista, name, papelera) : 'Counting…')}
        {vista && vista.with_manual_lyrics > 0 && (<div className="research-mine">
            <Checkbox checked={mias} onChange={() => setMias((valor) => !valor)} label="Also replace the lyrics you made"/>
            <span>{replaceMineText(vista, papelera)}</span>
          </div>)}
      </div>
      <div className="modal-foot">
        <button className="btn" onClick={onCancel}>
          Cancel
        </button>
        <button className="btn btn-primary" disabled={!vista || vista.total === 0} onClick={() => onConfirm(mias)}>
          Search again
        </button>
      </div>
    </Modal>);
}

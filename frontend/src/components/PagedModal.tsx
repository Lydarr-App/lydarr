import { useEffect, useRef, useState, type ReactNode } from 'react';
import { api } from '../api/client';
import { errorText } from '../hooks/useAction';
import { Pager } from './Pager';
import { useEscape, useFocusTrap } from '../hooks/useVeil';
const PAGINA = 25;
interface Page<T> {
    total: number;
    items: T[];
}
export function PagedModal<T>({ title, count, url, offset, onOffset, head, row, note, width = 760, onClose, }: {
    title: string;
    count: (total: number) => string;
    url: (offset: number, limit: number) => string;
    offset: number;
    onOffset: (offset: number) => void;
    head: string[];
    row: (item: T) => ReactNode;
    note: string;
    width?: number;
    onClose: () => void;
}) {
    const [pagina, setPagina] = useState<Page<T> | null>(null);
    const [fallo, setFallo] = useState<string | null>(null);
    const caja = useRef<HTMLDivElement>(null);
    useEscape(onClose);
    useFocusTrap(caja);
    const ruta = url(offset, PAGINA);
    useEffect(() => {
        let vivo = true;
        api
            .get<Page<T>>(ruta)
            .then((r) => vivo && setPagina(r))
            .catch((e) => vivo && setFallo(errorText(e)));
        return () => {
            vivo = false;
        };
    }, [ruta]);
    const total = pagina?.total ?? 0;
    return (<div className="veil" onClick={onClose}>
      <div ref={caja} tabIndex={-1} className="modal" role="dialog" aria-label={title} onClick={(e) => e.stopPropagation()} style={{ width: `min(${width}px, 94vw)` }}>
        <div className="modal-head">
          <strong>{title}</strong>
          <span className="mono modal-note">{pagina ? count(total) : ''}</span>
        </div>
        <div style={{ maxHeight: '60vh', overflowY: 'auto', padding: '4px 18px' }}>
          {fallo && <div className="note note-warn">{fallo}</div>}
          <table style={{ width: '100%' }}>
            <thead className="table-head">
              <tr>
                {head.map((h) => (<th key={h}>{h}</th>))}
              </tr>
            </thead>
            <tbody>{(pagina?.items ?? []).map(row)}</tbody>
          </table>
        </div>
        <div className="modal-foot" style={{ alignItems: 'center' }}>
          <Pager offset={offset} limit={PAGINA} total={total} onOffset={onOffset}/>
          <span style={{ flex: 1 }}/>
          <span className="modal-note">{note}</span>
          <button className="btn btn-primary" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
    </div>);
}

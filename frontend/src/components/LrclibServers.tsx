import { useRef, useState } from 'react';
import type { Prueba as PruebaDelForm } from '../hooks/useFormulario';
import { useLrclibTest } from '../hooks/usePruebasDeServicio';
import { useEscape, useFocusTrap } from '../hooks/useVeil';
const LRCLIB_MIRRORS_MAX = 2;
interface Fila {
    server: string;
    reachable: boolean;
    error: string | null;
}
export interface LrclibTest {
    reachable: boolean;
    servers: Fila[];
}
export function comoLista(valor: unknown): string[] {
    if (Array.isArray(valor))
        return valor.map((item) => String(item ?? ''));
    return [];
}
export function LrclibServers({ mirrors, official, onChange, test, }: {
    mirrors: unknown;
    official: unknown;
    onChange: (mirrors: string[], official: string) => void;
    test?: PruebaDelForm<LrclibTest>;
}) {
    const propios = comoLista(mirrors);
    const oficial = String(official ?? '');
    const [editando, setEditando] = useState(false);
    const propio = useLrclibTest(mirrors, official);
    const { resultado: prueba, fallo, probando, probar } = test ?? propio;
    const resultado = (indice: number) => {
        const fila = prueba?.servers[indice];
        if (!fila)
            return <span />;
        return fila.reachable ? (<span className="mono setup-ok">answers</span>) : (<span className="mono setup-err" title={fila.error ?? undefined}>
        does not answer
      </span>);
    };
    return (<div className="lrclib-servers-block">
      <div className="lrclib-servers">
        {[...propios, oficial].map((servidor, indice) => (<div className="lrclib-servers-row" key={indice}>
            <span className="mono lrclib-servers-n">{indice + 1}</span>
            
            <span className="mono lrclib-servers-url">{servidor}</span>
            <span className="mono lrclib-servers-tag">
              {indice === propios.length ? 'official' : ''}
            </span>
            {resultado(indice)}
          </div>))}
      </div>

      <div className="lrclib-servers-foot">
        {fallo ? (<span className="mono setup-err">{fallo}</span>) : prueba ? (<span className={`mono ${prueba.reachable ? 'setup-ok' : 'setup-warn'}`}>
            {prueba.reachable
                ? 'Every server answers'
                : `${prueba.servers
                    .filter((fila) => !fila.reachable)
                    .map((fila) => fila.error ?? `${fila.server} does not answer`)
                    .join(' · ')}. Lydarr goes on and asks the next one.`}
          </span>) : (<span className="modal-note">
            Lydarr asks server 1 first. What it lacks, or has only as plain text, goes to the
            next one.
          </span>)}
        <span className="lrclib-servers-buttons">
          <button type="button" className="btn" onClick={() => setEditando(true)}>
            Edit servers…
          </button>
          <button type="button" className="btn btn-primary" onClick={probar} disabled={probando}>
            {probando ? 'Testing…' : prueba ? 'Test again' : 'Test'}
          </button>
        </span>
      </div>

      {editando && (<EditarServidores mirrors={propios} official={oficial} onClose={() => setEditando(false)} onChange={onChange}/>)}
    </div>);
}
function EditarServidores({ mirrors, official, onClose, onChange, }: {
    mirrors: string[];
    official: string;
    onClose: () => void;
    onChange: (mirrors: string[], official: string) => void;
}) {
    const caja = useRef<HTMLDivElement>(null);
    useFocusTrap(caja);
    useEscape(onClose);
    const [propios, setPropios] = useState(mirrors);
    const [oficial, setOficial] = useState(official);
    function cambiar(siguientes: string[]) {
        setPropios(siguientes);
    }
    function mover(indice: number, paso: -1 | 1) {
        const siguientes = [...propios];
        const destino = indice + paso;
        [siguientes[indice], siguientes[destino]] = [siguientes[destino], siguientes[indice]];
        cambiar(siguientes);
    }
    function aplicar() {
        onChange(propios, oficial);
        onClose();
    }
    return (<div className="veil">
      <div ref={caja} className="modal modal-narrow" role="dialog" aria-modal="true" aria-label="LRCLIB servers">
        <div className="modal-head">
          <span className="label">LRCLIB servers</span>
        </div>
        <div className="modal-text">
          <p className="modal-note">
            Lydarr asks them in this order. Up to two of your own, then lrclib.net, which is
            always up to date.
          </p>
          <div className="lrclib-servers-edit">
            {propios.map((servidor, indice) => (<div className="lrclib-servers-row" key={indice}>
                <span className="mono lrclib-servers-n">{indice + 1}</span>
                <input className="input mono" value={servidor} placeholder="http://lrclib:3300" spellCheck={false} aria-label={`LRCLIB server ${indice + 1}`} onChange={(event) => cambiar(propios.map((item, i) => (i === indice ? event.target.value : item)))}/>
                <span className="lrclib-servers-actions">
                  <button type="button" className="btn" disabled={indice === 0} aria-label={`Move server ${indice + 1} up`} onClick={() => mover(indice, -1)}>
                    ↑
                  </button>
                  <button type="button" className="btn" disabled={indice === propios.length - 1} aria-label={`Move server ${indice + 1} down`} onClick={() => mover(indice, 1)}>
                    ↓
                  </button>
                  <button type="button" className="btn" aria-label={`Remove server ${indice + 1}`} onClick={() => cambiar(propios.filter((_, i) => i !== indice))}>
                    ×
                  </button>
                </span>
              </div>))}
            <div className="lrclib-servers-row">
              <span className="mono lrclib-servers-n">{propios.length + 1}</span>
              <input className="input mono" value={oficial} placeholder="https://lrclib.net" spellCheck={false} aria-label="Official LRCLIB server" onChange={(event) => {
            setOficial(event.target.value);
        }}/>
              <span className="mono lrclib-servers-tag">official · always last</span>
            </div>
          </div>
          {propios.length < LRCLIB_MIRRORS_MAX && (<button type="button" className="btn" onClick={() => cambiar([...propios, ''])}>
              + Add a server
            </button>)}
        </div>
        <div className="modal-foot">
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button type="button" className="btn btn-primary" onClick={aplicar}>
            Apply
          </button>
        </div>
      </div>
    </div>);
}

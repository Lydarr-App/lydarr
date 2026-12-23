import { useState } from 'react';
import { useAction } from '../hooks/useAction';
import { aliasSavedText, saveAlias, type AliasSaved } from './alias';
export function AlsoKnownAs({ artist, onDone, }: {
    artist: string;
    onDone: (resultado: string) => void;
}) {
    const [abierto, setAbierto] = useState(false);
    const [texto, setTexto] = useState('');
    const [resultado, setResultado] = useState<string | null>(null);
    const accion = useAction<AliasSaved>();
    const guardar = async () => {
        const r = await accion.run(() => saveAlias(artist, texto), 'alias');
        if (r === undefined)
            return;
        setAbierto(false);
        setTexto('');
        const dicho = aliasSavedText(r);
        setResultado(dicho);
        onDone(dicho);
    };
    if (!abierto) {
        return (<>
        {resultado && <span className="inspector-confirm mono">{resultado}</span>}
        <button className="btn" onClick={() => {
                setResultado(null);
                setAbierto(true);
            }}>
          Also known as…
        </button>
      </>);
    }
    return (<form className="also-known-as" onSubmit={(event) => {
            event.preventDefault();
            void guardar();
        }}>
      <label className="also-known-as-label mono" htmlFor="also-known-as">
        {artist} is also
      </label>
      <input id="also-known-as" className="input" value={texto} autoFocus placeholder="the name LRCLIB uses" onChange={(event) => {
            accion.clear();
            setTexto(event.target.value);
        }}/>
      {accion.failure && <span className="inspector-failure">{accion.failure}</span>}
      <button type="button" className="btn" onClick={() => setAbierto(false)}>
        Cancel
      </button>
      <button type="submit" className="btn btn-primary" disabled={accion.busy || texto.trim() === ''}>
        {accion.busy ? 'Searching…' : 'Save and search'}
      </button>
    </form>);
}

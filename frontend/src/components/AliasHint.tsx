import { useState } from 'react';
import { useAction } from '../hooks/useAction';
import { aliasSavedText, canciones, lookForOtherNames, saveAlias, type AliasSaved, type OtherNames, } from './alias';
import { AlsoKnownAs } from './AlsoKnownAs';
export interface AliasHintData {
    artist: string;
    missing: number;
    searched: number;
}
export function AliasHint({ artistId, hint, onSaved, }: {
    artistId: number;
    hint: AliasHintData | null;
    onSaved: () => void;
}) {
    const [hallado, setHallado] = useState<OtherNames | null>(null);
    const [resultado, setResultado] = useState<string | null>(null);
    const busqueda = useAction<OtherNames>();
    const guardar = useAction<AliasSaved>();
    const [elegido, setElegido] = useState<string | null>(null);
    const [enUso, setEnUso] = useState<AliasHintData | null>(null);
    const ocupado = busqueda.busy || guardar.busy;
    const fallo = busqueda.failure ?? guardar.failure;
    const guardado = (texto: string) => {
        setResultado(texto);
        onSaved();
    };
    if (resultado) {
        return (<div className="note" role="status">
        {resultado}
      </div>);
    }
    const aviso = hint ?? enUso;
    if (!aviso)
        return null;
    const { artist } = aviso;
    const buscar = async () => {
        setHallado(null);
        guardar.clear();
        const r = await busqueda.run(() => lookForOtherNames(artistId));
        if (r)
            setHallado(r);
    };
    const elegir = async (nombre: string) => {
        setElegido(nombre);
        const r = await guardar.run(() => saveAlias(artist, nombre));
        if (r)
            guardado(aliasSavedText(r));
    };
    return (<div className="note" onClickCapture={() => setEnUso(aviso)}>
      <strong>
        {aviso.missing} of {aviso.searched} songs by {artist} were not found.
      </strong>{' '}
      LRCLIB may have this artist under another name, such as an international one.
      {hallado && hallado.names.length === 0 && (<div role="status">
          No other name repeats in the {canciones(hallado.looked_at)} Lydarr asked about. If
          you know one, add it with <em>Also known as…</em>
        </div>)}
      {hallado?.names.map((otro) => (<div key={otro.name} className="alias-hint-name">
          <span title={otro.titles.join('\n')}>
            LRCLIB has {canciones(otro.songs)} of these as <strong>{otro.name}</strong>.
          </span>
          <button className="btn" disabled={ocupado} onClick={() => void elegir(otro.name)}>
            {guardar.busy && elegido === otro.name ? 'Searching…' : 'It’s the same artist'}
          </button>
        </div>))}
      {fallo && <div className="inspector-failure">{fallo}</div>}
      <div className="alias-hint-actions">
        <button className="btn" disabled={ocupado} onClick={() => void buscar()}>
          {busqueda.busy ? 'Looking…' : 'Look for other names'}
        </button>
        <AlsoKnownAs artist={artist} onDone={guardado}/>
      </div>
    </div>);
}

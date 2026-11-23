import { useState } from 'react';
import { api } from '../../api/client';
import { useQuery } from '../../api/hooks';
import { aliasSavedText, saveAlias, sourceLabel, type AliasSaved, type ArtistAlias, } from '../../components/alias';
import { ErrorPanel } from '../../components/ErrorPanel';
import { useAction } from '../../hooks/useAction';
export function ArtistAliases() {
    const lista = useQuery<{
        aliases: ArtistAlias[];
    }>('/api/v1/artist-aliases');
    const [artista, setArtista] = useState('');
    const [alias, setAlias] = useState('');
    const [resultado, setResultado] = useState<string | null>(null);
    const accion = useAction<unknown>();
    const anotar = async () => {
        const r = await accion.run(() => saveAlias(artista, alias), 'add');
        if (r === undefined)
            return;
        setArtista('');
        setAlias('');
        setResultado(aliasSavedText(r as AliasSaved));
        lista.reload();
    };
    const quitar = async (fila: ArtistAlias) => {
        const r = await accion.run(() => api.delete(`/api/v1/artist-aliases/${fila.id}`), `rm-${fila.id}`);
        if (r === undefined)
            return;
        setResultado(null);
        lista.reload();
    };
    const filas = lista.data?.aliases ?? [];
    return (<div className="artist-aliases-block">
      {filas.length > 0 ? (<div className="artist-aliases">
          {filas.map((fila) => (<div className="artist-aliases-row" key={fila.id}>
              <span className="artist-aliases-name">{fila.artist}</span>
              <span className="artist-aliases-name">{fila.alias}</span>
              <span className="mono artist-aliases-tag">{sourceLabel(fila.source)}</span>
              <button type="button" className="btn" disabled={accion.busy} onClick={() => void quitar(fila)} aria-label={`Remove ${fila.alias} as another name of ${fila.artist}`}>
                Remove
              </button>
            </div>))}
        </div>) : (<span className="modal-note">
          {lista.loading ? 'Loading…' : 'No artist has another name yet.'}
        </span>)}

      <form className="artist-aliases-add" onSubmit={(event) => {
            event.preventDefault();
            void anotar();
        }}>
        <input className="input" value={artista} placeholder="artist, as the file tag says" aria-label="Artist" onChange={(event) => {
            accion.clear();
            setArtista(event.target.value);
        }}/>
        <input className="input" value={alias} placeholder="the name LRCLIB uses" aria-label="Also known as" onChange={(event) => {
            accion.clear();
            setAlias(event.target.value);
        }}/>
        <button type="submit" className="btn btn-primary" disabled={accion.busy || artista.trim() === '' || alias.trim() === ''}>
          Add and search
        </button>
      </form>
      {resultado && <span className="mono setup-ok">{resultado}</span>}
      <ErrorPanel error={accion.failure ?? lista.error?.message ?? null}/>
    </div>);
}

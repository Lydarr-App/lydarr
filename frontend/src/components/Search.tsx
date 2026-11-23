import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../api/client';
import type { SearchResults } from '../api/types';
import { useDiferido } from '../hooks/useDiferido';
import { href } from '../router';
const GROUPS = [
    { key: 'artists', label: 'Artists' },
    { key: 'albums', label: 'Albums' },
    { key: 'tracks', label: 'Tracks' },
    { key: 'uncataloged', label: 'Uncataloged files' },
] as const;
export function Search() {
    const [query, setQuery] = useState('');
    const [results, setResults] = useState<SearchResults | null>(null);
    const [open, setOpen] = useState(false);
    const caja = useRef<HTMLDivElement>(null);
    const campo = useRef<HTMLInputElement>(null);
    const cerrar = useCallback(() => {
        setOpen(false);
        setQuery('');
        setResults(null);
    }, []);
    const diferida = useDiferido(query);
    useEffect(() => {
        if (!diferida.trim()) {
            setResults(null);
            return;
        }
        let vigente = true;
        api
            .get<SearchResults>('/api/v1/search', { q: diferida })
            .then((payload) => {
            if (vigente)
                setResults(payload);
        })
            .catch(() => {
            if (vigente)
                setResults(null);
        });
        return () => {
            vigente = false;
        };
    }, [diferida]);
    useEffect(() => {
        if (!open)
            return;
        function fuera(event: MouseEvent) {
            if (!caja.current?.contains(event.target as Node))
                cerrar();
        }
        function tecla(event: KeyboardEvent) {
            if (event.key === 'Escape') {
                cerrar();
                campo.current?.blur();
            }
        }
        document.addEventListener('mousedown', fuera);
        document.addEventListener('keydown', tecla);
        return () => {
            document.removeEventListener('mousedown', fuera);
            document.removeEventListener('keydown', tecla);
        };
    }, [open, cerrar]);
    const vacio = results !== null &&
        !results.too_short &&
        GROUPS.every((grupo) => results[grupo.key].length === 0);
    return (<div className="search" ref={caja}>
      <input ref={campo} className="input search-field" type="search" value={query} placeholder="Search artists, albums, tracks…" spellCheck={false} aria-label="Search the library" onChange={(event) => {
            setQuery(event.target.value);
            setOpen(true);
        }} onFocus={() => setOpen(true)}/>

      {open && results !== null && (<div className="search-panel">
          {results.too_short && (<p className="search-note mono">Keep typing — at least two characters.</p>)}

          {vacio && <p className="search-note mono">Nothing matches “{query}”.</p>}

          {GROUPS.map((grupo) => results[grupo.key].length === 0 ? null : (<div className="search-group" key={grupo.key}>
                <div className="search-label">{grupo.label}</div>
                {grupo.key === 'artists' &&
                    results.artists.map((row) => (<a className="search-hit" key={row.id} href={href('artist', row.id)} onClick={cerrar}>
                      <span className="search-hit-name">{row.name}</span>
                    </a>))}

                {grupo.key === 'albums' &&
                    results.albums.map((row) => (<a className="search-hit" key={row.id} href={href('album', row.id)} onClick={cerrar}>
                      <span className="search-hit-name">{row.title}</span>
                      <span className="search-hit-where mono">
                        {row.artist}
                        {row.year ? ` · ${row.year}` : ''}
                      </span>
                    </a>))}

                
                {grupo.key === 'tracks' &&
                    results.tracks.map((row) => (<a className="search-hit" key={row.id} href={href('album', row.album_id ?? '')} onClick={cerrar}>
                      <span className="search-hit-name">{row.title}</span>
                      <span className="search-hit-where mono">
                        {row.artist}
                        {row.album ? ` · ${row.album}` : ''}
                      </span>
                    </a>))}

                
                {grupo.key === 'uncataloged' &&
                    results.uncataloged.map((row) => (<a className="search-hit" key={row.id} href={href('uncataloged')} onClick={cerrar}>
                      <span className="search-hit-name">
                        {row.tag_title ?? row.path.split('/').pop()}
                      </span>
                      <span className="search-hit-where mono">
                        {row.tag_artist ?? 'no tags'} · not in the catalogue
                      </span>
                    </a>))}
              </div>))}
        </div>)}
    </div>);
}

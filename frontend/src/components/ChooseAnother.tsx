import { useEffect, useMemo, useState } from 'react';
import { api } from '../api/client';
import { errorText } from '../hooks/useAction';
import { useRecycleBin } from '../hooks/useRecycleBin';
import { Modal } from './Modal';
import { goesAway } from './papelera';
import { ErrorPanel } from './ErrorPanel';
import { LyricPreview } from './LyricPreview';
import { MiniPlayer } from './MiniPlayer';
import { mismaLetra, type Letra } from './mismaLetra';
import { clock } from './marcas';
import { countOf } from '../services/cifras';
export interface Candidate {
    lrclib_id: number;
    url: string;
    artist: string;
    title: string;
    album: string | null;
    duration_s: number | null;
    gap_s: number | null;
    synced: string | null;
    plain: string | null;
    instrumental: boolean;
    valid: boolean;
    reason: string | null;
    fits: boolean;
    rejected: boolean;
    current: boolean;
}
const RUTAS = {
    review: (id: number) => ({
        candidates: `/api/v1/review/${id}/candidates`,
        pick: (lrclibId: number) => api.post(`/api/v1/review/${id}`, { decision: 'pick', lrclib_id: lrclibId }),
    }),
    lyrics: (id: number) => ({
        candidates: `/api/v1/lyrics/${id}/candidates`,
        pick: (lrclibId: number) => api.post(`/api/v1/lyrics/${id}/pick`, { lrclib_id: lrclibId }),
    }),
};
interface Candidates {
    duration_s: number;
    duration_suspect: boolean;
    items: Candidate[];
}
function estadoDe(candidato: Candidate): {
    label: string;
    tone: string;
} | null {
    if (!candidato.valid)
        return { label: 'NOT VALID', tone: 'var(--text-dim)' };
    if (candidato.current)
        return { label: 'CURRENT', tone: 'var(--ac-text)' };
    if (candidato.rejected)
        return { label: 'REJECTED', tone: 'var(--text-muted)' };
    if (!candidato.synced)
        return null;
    return candidato.fits
        ? { label: 'FITS', tone: 'var(--ok)' }
        : { label: "DOESN'T FIT", tone: 'var(--warn)' };
}
function tipoDe(candidato: Candidate): string {
    if (candidato.synced)
        return 'SYNCED';
    if (candidato.plain)
        return 'PLAIN';
    return candidato.instrumental ? 'INSTR.' : 'EMPTY';
}
const conLetra = (candidato: Candidate) => Boolean(candidato.synced || candidato.plain);
const eligible = (candidato: Candidate) => candidato.valid && !candidato.current && conLetra(candidato);
function rotuloDe(candidato: Candidate, enUso: Letra | null | undefined): string {
    const partes = [
        `Selected: ${candidato.album ?? 'no album'}`,
        clock(candidato.duration_s),
        `lrclib #${candidato.lrclib_id}`,
    ];
    if (mismaLetra(candidato, enUso))
        partes.push('same lyric as in use');
    return partes.join(' · ');
}
function diferencia(gap: number | null): string {
    if (gap === null)
        return '';
    const redondo = Math.round(gap);
    return redondo === 0 ? '±0 s' : `${redondo > 0 ? '+' : '−'}${Math.abs(redondo)} s`;
}
export function ChooseAnother({ lyricsId, scope = 'review', inUse: dada, fileId, onClose, onChosen, }: {
    lyricsId: number;
    scope?: keyof typeof RUTAS;
    inUse?: {
        synced: string | null;
        plain: string | null;
    } | null;
    fileId?: number | null;
    onClose: () => void;
    onChosen: () => void;
}) {
    const papelera = useRecycleBin();
    const [datos, setDatos] = useState<Candidates | null>(null);
    const [fallo, setFallo] = useState<string | null>(null);
    const [elegido, setElegido] = useState<number | null>(null);
    const [enviando, setEnviando] = useState(false);
    const [suena, setSuena] = useState<number | null>(null);
    const [pedida, setPedida] = useState<{
        synced: string | null;
        plain: string | null;
    } | null>(null);
    const inUse = dada === undefined ? pedida : dada;
    const rutas = RUTAS[scope](lyricsId);
    useEffect(() => {
        if (dada !== undefined)
            return;
        let vivo = true;
        api
            .get<{
            synced: string | null;
            plain: string | null;
        }>(`/api/v1/lyrics/${lyricsId}`)
            .then((letra) => vivo && setPedida({ synced: letra.synced, plain: letra.plain }))
            .catch(() => { });
        return () => {
            vivo = false;
        };
    }, [dada, lyricsId]);
    useEffect(() => {
        let vivo = true;
        api
            .get<Candidates>(rutas.candidates)
            .then((respuesta) => {
            if (!vivo)
                return;
            setDatos(respuesta);
            setElegido(respuesta.items.find(eligible)?.lrclib_id ?? null);
        })
            .catch((error) => vivo && setFallo(errorText(error)));
        return () => {
            vivo = false;
        };
    }, [rutas.candidates]);
    const candidato = datos?.items.find((c) => c.lrclib_id === elegido) ?? null;
    const rotulo = useMemo(() => (candidato ? rotuloDe(candidato, inUse) : ''), [candidato, inUse]);
    const noCuadra = Boolean(candidato?.synced) && !candidato?.fits;
    async function elegir() {
        if (!candidato || !eligible(candidato) || enviando)
            return;
        setEnviando(true);
        setFallo(null);
        try {
            await rutas.pick(candidato.lrclib_id);
            onChosen();
        }
        catch (error) {
            setFallo(errorText(error));
            setEnviando(false);
        }
    }
    return (<Modal onClose={onClose} className="modal choose-modal" label="Choose another lyric">
      <div className="modal-head choose-head">
        <strong>Choose another lyric</strong>
        {datos && (<span className="mono modal-note">
            {countOf(datos.items.length, 'candidate')} · your audio{' '}
            {clock(datos.duration_s)}
            {datos.duration_suspect ? ' · its length is uncertain' : ''}
          </span>)}
      </div>

      <div className="choose-body">
        <div className="choose-list">
          {!datos && !fallo && <div className="placeholder">Asking LRCLIB…</div>}
          {datos?.items.length === 0 && (<div className="placeholder">LRCLIB has nothing for this track right now.</div>)}
          {datos?.items.map((c) => {
            const estado = estadoDe(c);
            return (<button key={c.lrclib_id} type="button" className={`choose-row${c.lrclib_id === elegido ? ' is-active' : ''}${c.valid && conLetra(c) ? '' : ' is-invalid'}`} disabled={!c.valid || !conLetra(c)} onClick={() => setElegido(c.lrclib_id)} title={!c.valid
                    ? `Cannot be chosen: the ${c.reason ?? 'artist or title'} does not match`
                    : !conLetra(c)
                        ? 'Cannot be chosen: this entry has no lyric'
                        : c.rejected
                            ? 'You rejected this one before. You can still choose it.'
                            : undefined}>
                <span className="choose-row-main">
                  <span className={`choose-row-name${c.rejected ? ' is-rejected' : ''}`}>
                    {c.artist} — {c.title}
                  </span>
                  <span className="choose-row-meta">
                    {estado && (<span className="choose-row-state mono" style={{ color: estado.tone }}>
                        {estado.label}
                      </span>)}
                    <span className="chip mono">{tipoDe(c)}</span>
                    <span className="choose-row-album">{c.album ?? '—'}</span>
                  </span>
                </span>
                <span className="choose-row-length mono">
                  <span>{clock(c.duration_s)}</span>{' '}
                  <span style={{ color: noCuadraFila(c) ? 'var(--warn)' : 'var(--text-dim)' }}>
                    {diferencia(c.gap_s)}
                  </span>
                </span>
              </button>);
        })}
          <div className="choose-legend mono">
            Fits: the length of your audio, within the tolerance, and no line after its end.
            Not valid: the artist or the title does not match.
          </div>
        </div>

        <div className="choose-lyrics">
          <LyricPreview text={inUse?.synced || inUse?.plain || null} synced={Boolean(inUse?.synced)} limit={datos?.duration_s ?? null} label="In use now"/>
          {candidato && (<LyricPreview text={candidato.synced || candidato.plain} synced={Boolean(candidato.synced)} limit={datos?.duration_s ?? null} label={rotulo} at={suena}>
              
              {fileId != null && (<MiniPlayer key={fileId} fileId={fileId} duration={datos?.duration_s} onTime={setSuena}/>)}
              <div className="choose-link mono">
                
                <a href={candidato.url} target="_blank" rel="noopener noreferrer">
                  lrclib #{candidato.lrclib_id} ↗
                </a>
              </div>
            </LyricPreview>)}
        </div>
      </div>

      <ErrorPanel error={fallo}/>

      <div className="modal-foot choose-foot">
        
        {candidato && noCuadra ? (<span className="choose-warn">
            This synced lyric is from a {Math.round(candidato.duration_s ?? 0)} s version;
            yours is {Math.round(datos?.duration_s ?? 0)} s. Its timestamps will drift.
          </span>) : (<span className="modal-note choose-note">
            {candidato?.rejected
                ? 'You rejected this one before. Choosing it takes that back.'
                : `It replaces the lyric in use and is written to disk. The current file ${goesAway(papelera)} first.`}
          </span>)}
        <button className="btn" onClick={onClose}>
          Cancel
        </button>
        <button className="btn btn-primary" disabled={!candidato || !eligible(candidato) || enviando} onClick={elegir}>
          {noCuadra ? 'Choose anyway' : 'Choose'}
        </button>
      </div>
    </Modal>);
}
function noCuadraFila(candidato: Candidate): boolean {
    return Boolean(candidato.synced) && !candidato.fits && candidato.valid;
}

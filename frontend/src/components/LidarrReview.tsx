import { useCallback, useEffect, useState } from 'react';
import { api } from '../api/client';
import { ConfirmPanel } from '../components/ConfirmPanel';
import { ErrorPanel } from '../components/ErrorPanel';
import { Toggle } from '../components/Toggle';
import { enTabla } from '../services/tabla';
import { useAction } from '../hooks/useAction';
type Verdict = 'ok' | 'attention' | 'unknown';
export interface Check {
    key: string;
    verdict: Verdict;
    summary: string;
    detail: string;
    fixable: boolean;
    current: string | null;
    if_left?: string | null;
}
export interface Review {
    checks: Check[];
    attention: number;
    unknown: number;
}
export function useReview() {
    const [review, setReview] = useState<Review | null>(null);
    const [failed, setFailed] = useState(false);
    const load = useCallback(() => {
        api
            .get<Review>('/api/v1/lidarr/review')
            .then(setReview)
            .catch(() => setFailed(true));
    }, []);
    useEffect(load, [load]);
    return { review, failed, setReview, reload: load };
}
const ETIQUETA: Record<string, string> = {
    recycle_bin: 'Recycle bin',
    delete_empty_folders: 'Delete empty folders',
    extra_file_extensions: 'Keep your .lrc files when Lidarr downloads',
    scrub_audio_tags: 'Keep the lyrics inside files when Lidarr retags',
    write_audio_tags: 'Keep tags in sync with MusicBrainz',
};
const ARREGLO: Record<string, string> = {
    recycle_bin: '/api/v1/lidarr/review/recycle-bin',
    delete_empty_folders: '/api/v1/lidarr/review/delete-empty-folders',
    extra_file_extensions: '/api/v1/lidarr/review/extra-file-extensions',
    scrub_audio_tags: '/api/v1/lidarr/review/scrub-audio-tags',
    write_audio_tags: '/api/v1/lidarr/review/write-audio-tags',
};
const NACE_APAGADO = new Set(['write_audio_tags']);
const SIN_VUELTA = 'Rewrites the tags of every file Lidarr has. It cannot be undone.';
function pendiente(check: Check): boolean {
    return check.fixable && enTabla(ARREGLO, check.key) != null;
}
export function LidarrReview({ review, onChanged, readOnly = false, }: {
    review: Review;
    onChanged?: (next: Review) => void;
    readOnly?: boolean;
}) {
    const { run, busy, failure } = useAction<Review>();
    const [elegido, setElegido] = useState<Record<string, boolean>>({});
    const [ruta, setRuta] = useState('');
    const [confirmando, setConfirmando] = useState(false);
    const encendido = (check: Check) => pendiente(check) ? (elegido[check.key] ?? !NACE_APAGADO.has(check.key)) : false;
    const aAplicar = review.checks.filter(encendido);
    const faltaRuta = aAplicar.some((check) => check.key === 'recycle_bin') && !ruta.trim();
    const conSinVuelta = aAplicar.some((check) => NACE_APAGADO.has(check.key));
    async function aplicar() {
        setConfirmando(false);
        await run(async () => {
            let siguiente: Review | null = null;
            for (const check of aAplicar) {
                const url = enTabla(ARREGLO, check.key);
                if (!url)
                    continue;
                const cuerpo = check.key === 'recycle_bin'
                    ? { path: ruta }
                    : NACE_APAGADO.has(check.key)
                        ? { confirm: true }
                        : {};
                siguiente = await api.post<Review>(url, cuerpo);
                onChanged?.(siguiente);
            }
            setElegido({});
            return siguiente as Review;
        });
    }
    return (<>
      {review.checks.map((check) => (<AjusteRow key={check.key} check={check} on={check.verdict === 'ok' || (!readOnly && encendido(check))} onToggle={pendiente(check) && !readOnly
                ? () => setElegido((antes) => ({ ...antes, [check.key]: !encendido(check) }))
                : undefined} ruta={ruta} onRuta={setRuta}/>))}

      {!readOnly && (<div className="review-apply">
          {confirmando ? (<ConfirmPanel warning={`Are you sure? ${aAplicar.length} change(s) in Lidarr.` +
                    (conSinVuelta ? ` ${SIN_VUELTA}` : '')} confirmLabel="Apply" onCancel={() => setConfirmando(false)} onConfirm={aplicar}/>) : (<button className="btn btn-primary" disabled={busy || aAplicar.length === 0 || faltaRuta} onClick={() => setConfirmando(true)}>
              {busy ? 'Applying…' : `Apply to Lidarr (${aAplicar.length})`}
            </button>)}
          {faltaRuta && !confirmando && (<span className="review-apply-hint">Write the recycle bin path first.</span>)}
          <ErrorPanel error={failure}/>
        </div>)}
    </>);
}
function AjusteRow({ check, on, onToggle, ruta, onRuta, }: {
    check: Check;
    on: boolean;
    onToggle?: () => void;
    ruta: string;
    onRuta: (ruta: string) => void;
}) {
    const etiqueta = enTabla(ETIQUETA, check.key) ?? check.summary;
    const atencion = check.verdict === 'attention';
    return (<div className="review-check">
      <div className="review-check-head">
        <Toggle on={on} onToggle={onToggle} label={etiqueta} title={onToggle ? undefined : 'Nothing to change here'}/>
        
        <span className="review-check-summary" title={check.detail}>
          {etiqueta}
        </span>
      </div>

      
      <p className="review-check-detail">
        {check.summary}
        {check.current && <span className="mono"> · {check.current}</span>}
      </p>

      {atencion && check.if_left && (<p className="review-check-detail">
          <strong>If off:</strong> {check.if_left}
        </p>)}

      {on && atencion && NACE_APAGADO.has(check.key) && (<p className="review-check-detail review-check-warn">⚠ {SIN_VUELTA}</p>)}

      {on && atencion && check.key === 'recycle_bin' && (<div className="root-fix review-check-indent">
          
          <p className="test-intro">
            The path as <strong>Lidarr</strong> sees it, for example{' '}
            <span className="mono">/music/.recycle</span>. Inside one of Lidarr&apos;s root
            folders, Lydarr creates it; anywhere else, create it on Lidarr&apos;s side first.
          </p>
          <input className="input mono" value={ruta} aria-label="Recycle bin path, as Lidarr sees it" onChange={(event) => onRuta(event.target.value)}/>
        </div>)}
    </div>);
}

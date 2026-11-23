import { useCallback, useState, type ReactNode, useRef } from 'react';
import { api } from '../../api/client';
import { LidarrReview, useReview } from '../../components/LidarrReview';
import type { Settings } from '../../api/types';
import { errorText, useAction } from '../../hooks/useAction';
import { RootFolders } from '../../components/RootFolders';
import { useEscape, useFocusTrap } from '../../hooks/useVeil';
import { destinosParaElTest } from '../../services/borrador';
interface Props {
    settings: Settings & Record<string, unknown>;
    onChange: (key: string, value: unknown) => void;
    destinations: Readonly<Record<number, string>>;
    onDestination: (lidarrId: number, localPath: string | null) => void;
}
interface Sample {
    root: string | null;
    lidarr_path: string;
    local_path: string;
    exists: boolean | null;
}
interface TestResult {
    reachable: boolean;
    authenticated: boolean;
    error: string | null;
    version: string | null;
    instance: string | null;
    samples: Sample[];
    setup_read: boolean | null;
    setup_saved: boolean;
}
export function LidarrPage({ settings, destinations, onDestination }: Props) {
    const [result, setResult] = useState<TestResult | null>(null);
    const { run, busy: testing } = useAction();
    const [vuelta, setVuelta] = useState(0);
    const cerrar = useCallback(() => {
        if (result?.setup_saved)
            setVuelta((anterior) => anterior + 1);
        setResult(null);
    }, [result]);
    async function test() {
        setResult(null);
        await run(async () => {
            try {
                setResult(await api.post<TestResult>('/api/v1/lidarr/test', {
                    lidarr_url: String(settings.lidarr_url ?? ''),
                    lidarr_api_key: String(settings.lidarr_api_key ?? ''),
                    mappings: destinosParaElTest(destinations),
                }));
            }
            catch (error) {
                setResult({
                    reachable: false,
                    authenticated: false,
                    error: errorText(error),
                    version: null,
                    instance: null,
                    samples: [],
                    setup_read: null,
                    setup_saved: false,
                });
            }
        });
    }
    return (<>
      <RootFolders key={`raices-${vuelta}`} part="lidarr" destinations={destinations} onDestination={onDestination} foot={<button className="btn btn-primary" onClick={test} disabled={testing}>
            {testing ? 'Testing…' : 'Test connection and paths'}
          </button>}/>

      <SetupReviewCard key={`revision-${vuelta}`}/>

      {result && <TestModal result={result} onClose={cerrar}/>}
    </>);
}
function resumen(total: number, fallan: number, dudosas: number): string {
    const partes: string[] = [];
    if (fallan > 0) {
        partes.push(`${fallan} of ${total} not found from here. Check where this container mounts it`);
    }
    if (dudosas > 0) {
        partes.push(`${dudosas} of ${total} could not be checked: the path is not valid here`);
    }
    return `${partes.join('. ')}.`;
}
function SetupReviewCard() {
    const { review, failed, setReview } = useReview();
    if (failed || review === null)
        return null;
    if (review.checks.every((check) => check.verdict === 'unknown'))
        return null;
    return (<div className="card">
      <div className="card-head label">How your Lidarr is set up</div>
      <div className="preview-body">
        <p className="test-intro">
          Four Lidarr settings that affect your lyrics. Lydarr can fix the ones that can be
          undone; the rest it only explains.
        </p>
        <LidarrReview review={review} onChanged={setReview}/>
      </div>
    </div>);
}
type Estado = 'ok' | 'fail' | 'none';
const ESTADO: Record<Estado, {
    text: string;
    colour: string;
}> = {
    ok: { text: 'OK', colour: 'var(--ok)' },
    fail: { text: 'Failed', colour: 'var(--err-bright)' },
    none: { text: '—', colour: 'var(--text-dim)' },
};
function Linea({ label, estado, children, }: {
    label: string;
    estado: Estado;
    children?: ReactNode;
}) {
    return (<div className="preview-row">
      <span className="preview-key mono">{label}</span>
      <span className="preview-value">
        <span className="mono" style={{ color: ESTADO[estado].colour }}>
          {ESTADO[estado].text}
        </span>
        {children && <> {children}</>}
      </span>
    </div>);
}
function TestModal({ result, onClose }: {
    result: TestResult;
    onClose: () => void;
}) {
    const caja = useRef<HTMLDivElement>(null);
    useFocusTrap(caja);
    useEscape(onClose);
    const conectado = result.reachable;
    const autenticado = result.authenticated;
    const samples = result.samples;
    const fallan = samples.filter((sample) => sample.exists === false);
    const dudosas = samples.filter((sample) => sample.exists === null);
    return (<div className="veil" onClick={onClose}>
      <div ref={caja} className="modal" role="dialog" aria-label="Test connection and paths" onClick={(event) => event.stopPropagation()}>
        <div className="modal-head">
          <span className="label">Test connection and paths</span>
        </div>

        <div className="preview-body">
          <Linea label="Connection" estado={conectado ? 'ok' : 'fail'}>
            {conectado
            ? `${result.instance ?? 'Lidarr'} ${result.version ?? ''}`.trim()
            : (result.error ?? 'Could not reach Lidarr.')}
          </Linea>

          <Linea label="API key" estado={!conectado ? 'none' : autenticado ? 'ok' : 'fail'}>
            {conectado && !autenticado && (result.error ?? 'Lidarr answered with an error.')}
          </Linea>

          <Linea label="Lidarr folders" estado={samples.length === 0
            ? 'none'
            : fallan.length || dudosas.length
                ? 'fail'
                : 'ok'}>
            {autenticado && samples.length === 0 && (<>Lidarr has no artists yet, so there is no path to check.</>)}
          </Linea>
          {samples.map((sample) => (<div className="test-sample mono" key={sample.lidarr_path}>
                
                <span>{sample.root ?? 'no root folder reported'}</span>
                {' → '}
                <span style={{
                color: sample.exists === null
                    ? 'var(--warn-text)'
                    : sample.exists
                        ? 'var(--ok)'
                        : 'var(--err-bright)',
            }}>
                  {sample.local_path}
                </span>
              </div>))}
          {(fallan.length > 0 || dudosas.length > 0) && (<p className="preview-warn">
              {resumen(samples.length, fallan.length, dudosas.length)}
            </p>)}

          <Linea label="Lidarr setup" estado={!autenticado || result.setup_read === null ? 'none' : result.setup_read ? 'ok' : 'fail'}>
            {autenticado && result.setup_read === true && 'Read'}
            {autenticado && result.setup_read === false && "Could not read Lidarr's settings."}
          </Linea>
        </div>

        <div className="modal-foot">
          
          <span className="modal-note">
            {autenticado &&
            result.setup_read &&
            !result.setup_saved &&
            'Save to load your root folders and Lidarr setup.'}
          </span>
          <button className="btn btn-primary" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
    </div>);
}
export function LidarrIntro() {
    return (<div className="note">
        <strong>Lydarr does not catalogue your music — Lidarr does.</strong> Everything Lydarr
        knows about what you own comes from here: the artists, the albums, the track titles and
        the canonical names already matched against MusicBrainz. Lydarr adds one thing on top,
        the lyrics, and writes them next to your audio files. Without the{' '}
        <strong>Connection</strong> nothing runs, and without the right{' '}
        <strong>Lidarr folders</strong> Lydarr cannot open your files.
    </div>);
}

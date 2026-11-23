import { type ReactNode } from 'react';
import { LidarrReview, useReview, type Review } from '../../components/LidarrReview';
import { LrclibServers, type LrclibTest } from '../../components/LrclibServers';
import { RootFolders } from '../../components/RootFolders';
import type { Prueba } from '../../hooks/useFormulario';
import { ConnectPage, type Sections } from '../settings/ConnectPage';
import { settingRow } from '../settings/definicion';
import { Field } from '../settings/Field';
import { CAMPOS_SEGURIDAD, hostToAdd, withHost, type Ajustes } from './reglas';
import { formatCount } from '../../services/cifras';
type Cambio = (key: string, value: unknown) => void;
export interface PruebaLidarr {
    authenticated: boolean;
    error: string | null;
    version: string | null;
    artists: number | null;
    review: Review | null;
}
export function PasoLidarr({ ajustes, onChange, prueba, guardada, }: {
    ajustes: Ajustes;
    onChange: Cambio;
    prueba: Prueba<PruebaLidarr>;
    guardada: boolean;
}) {
    const resultado = prueba.resultado;
    const fallo = prueba.fallo ?? (resultado && !resultado.authenticated ? resultado.error : null);
    return (<>
      <div className="card">
        <Field row={settingRow('lidarr_url')} value={ajustes.lidarr_url} onChange={onChange}/>
        <Field row={settingRow('lidarr_api_key')} value={ajustes.lidarr_api_key} onChange={onChange} values={ajustes}/>
        <div className="card-foot preview-foot setup-foot-row">
          {fallo !== null ? (<span className="mono setup-err">{fallo || 'Lidarr did not answer.'}</span>) : resultado?.authenticated ? (<span className="mono setup-ok">
              {['Lidarr', resultado.version].filter(Boolean).join(' ')}
              {resultado.artists !== null && ` · ${formatCount(resultado.artists)} artists`}
              {guardada ? ' · saved' : ' · saved when you go on'}
            </span>) : (<span className="modal-note">
              Test checks that Lidarr answers, without saving. Next saves and goes on.
            </span>)}
          <button className="btn btn-primary" onClick={() => void prueba.probar()} disabled={prueba.probando}>
            {prueba.probando ? 'Testing…' : resultado?.authenticated ? 'Test again' : 'Test'}
          </button>
        </div>
      </div>
      
      {guardada ? (<RevisionLidarr />) : (resultado?.authenticated &&
            resultado.review && <RevisionLeida review={resultado.review}/>)}
      {fallo !== null && (<div className="note">
          Fix the address or the key and press <strong>Test</strong> again. Lydarr reads how
          Lidarr is set up once it can connect.
        </div>)}
    </>);
}
export interface RaizLeida {
    lidarrPath: string;
    localPath: string | null;
    readable: boolean;
    file: string | null;
    error: string | null;
}
export function PasoMusica({ prueba, destinos, onDestino, }: {
    prueba: Prueba<{
        roots: RaizLeida[];
    }>;
    destinos: Readonly<Record<number, string>>;
    onDestino: (lidarrId: number, localPath: string | null) => void;
}) {
    const raices = prueba.resultado?.roots ?? null;
    const todas = raices !== null && raices.length > 0 && raices.every((raiz) => raiz.readable);
    let nota: ReactNode = 'Test reads one file from each folder. Next tests them if you have not.';
    if (prueba.fallo)
        nota = <span className="setup-err">{prueba.fallo}</span>;
    else if (raices !== null && raices.length === 0)
        nota = <span className="setup-err">Lidarr has no root folders yet.</span>;
    else if (todas)
        nota = (<span className="mono setup-ok">
        Lydarr can read {raices.length === 1 ? 'the folder' : `all ${raices.length} folders`}.
      </span>);
    else if (raices !== null)
        nota = <span className="setup-err">Every folder has to be readable to go on.</span>;
    return (<>
      <RootFolders part="lidarr" destinations={destinos} onDestination={onDestino} intro={<>
            The folders Lidarr says it manages, and where Lydarr finds each one in this
            container. Test opens each folder and reads one file from it — a few seconds,
            not a scan. What you choose here is saved when you go on.
          </>} foot={<div className="setup-foot-row">
            <span className="modal-note">{nota}</span>
            <button className="btn btn-primary" onClick={() => void prueba.probar()} disabled={prueba.probando}>
              {prueba.probando ? 'Testing…' : raices ? 'Test again' : 'Test folders'}
            </button>
          </div>}>
        {raices && raices.length > 0 && (<div className="setup-roots">
            {raices.map((raiz) => (<div className="setup-root mono" key={raiz.lidarrPath}>
                <span>{raiz.lidarrPath}</span>
                <span className="cell-dim" aria-hidden="true">
                  →
                </span>
                <span>{raiz.localPath ?? '—'}</span>
                <span className={raiz.readable ? 'setup-ok' : 'setup-err'}>
                  {raiz.readable ? 'readable' : raiz.error}
                </span>
              </div>))}
          </div>)}
      </RootFolders>
      <div className="note">
        <strong>The most common mistake:</strong> the music has to be mounted in this
        container, at a path Lydarr can open. If a folder is not found, fix it in its row
        above.
      </div>
    </>);
}
function RevisionLidarr() {
    const { review, failed, setReview } = useReview();
    if (failed) {
        return (<div className="note">
        Lydarr could not read Lidarr's settings. You can review them later in Settings ›
        Lidarr.
      </div>);
    }
    if (review === null)
        return <div className="placeholder">Loading…</div>;
    return (<div className="card">
      <div className="card-head label">How your Lidarr is set up</div>
      <div className="preview-body">
        <p className="test-intro">
          What Lidarr has, and what Lydarr recommends. Lydarr can change the ones that can
          be undone; the rest it only explains.
        </p>
        <LidarrReview review={review} onChanged={setReview}/>
      </div>
    </div>);
}
function RevisionLeida({ review }: {
    review: Review;
}) {
    return (<div className="card">
      <div className="card-head label">How your Lidarr is set up</div>
      <div className="preview-body">
        <p className="test-intro">
          What Lidarr has, and what Lydarr recommends. Once Next saves the connection,
          Lydarr can change the ones that can be undone.
        </p>
        <LidarrReview review={review} readOnly/>
      </div>
    </div>);
}
export function PasoColeccion({ ajustes, onChange, propias, onPropias, onPendientes, }: {
    ajustes: Ajustes;
    onChange: Cambio;
    propias: readonly string[] | undefined;
    onPropias: (carpetas: string[]) => void;
    onPendientes: (carpetas: string[] | null) => void;
}) {
    return (<>
      <RootFolders part="own" ownFolders={propias} onOwnFolders={onPropias} onOwnPending={onPendientes}/>
      <div className="card">
        <Field row={settingRow('search_own_collection')} value={ajustes.search_own_collection} onChange={onChange}/>
        <p className="modal-note">
          Not sure? Leave it off for now: you can turn it on later in Settings › Matching.
        </p>
      </div>
    </>);
}
export function PasoSeguridad({ ajustes, onChange }: {
    ajustes: Ajustes;
    onChange: Cambio;
}) {
    const falta = hostToAdd(window.location.hostname, ajustes.trusted_hosts);
    return (<div className="card">
      {CAMPOS_SEGURIDAD.map((clave) => (<Field key={clave} row={settingRow(clave)} value={ajustes[clave]} onChange={onChange}>
          {clave === 'trusted_hosts' && falta && (<div className="reveal-actions">
              <button className="btn" title={`You opened Lydarr as ${falta}, which is not on the list`} onClick={() => onChange('trusted_hosts', withHost(ajustes.trusted_hosts, falta))}>
                Add {falta}
              </button>
            </div>)}
        </Field>))}
    </div>);
}
export type Eleccion = 'on' | 'off';
const ELECCIONES: {
    value: Eleccion;
    title: string;
    text: string;
}[] = [
    {
        value: 'on',
        title: 'Turn it on',
        text: 'It runs on its schedule — not right now. The first pass is long.',
    },
    {
        value: 'off',
        title: 'Not now',
        text: 'It stays off. Turn it on later in System › Tasks.',
    },
];
export function PasoLetras({ ajustes, onChange, prueba, eleccion, onChoose, }: {
    ajustes: Ajustes;
    onChange: Cambio;
    prueba: Prueba<LrclibTest>;
    eleccion: Eleccion | null;
    onChoose: (eleccion: Eleccion) => void;
}) {
    return (<>
      
      <div className="card">
        <div className="card-head label">LRCLIB</div>
        
        <LrclibServers mirrors={ajustes.lrclib_mirrors} official={ajustes.lrclib_base_url} test={prueba} onChange={(espejos, oficial) => {
            onChange('lrclib_mirrors', espejos);
            onChange('lrclib_base_url', oficial);
        }}/>
      </div>
      <div className="card setup-explain">
        <span className="label">What Find lyrics does</span>
        <span>
          It asks LRCLIB for the lyric of every song that has none, and writes it next to the
          audio: a synced lyric as <span className="mono">.lrc</span>, a plain one as{' '}
          <span className="mono">.txt</span>. Plex and most players read both, each in its
          own way.
        </span>
        <span>
          It takes time: LRCLIB answers one question at a time. 554 files took two to five
          minutes; 40,000 take at least two and a half hours.
        </span>
        <span>
          The first pass is the long one. After that it only looks at what is new and what is
          due for a retry.
        </span>
      </div>
      <div className="setup-choices" role="radiogroup" aria-label="Find lyrics">
        {ELECCIONES.map((opcion) => (<button key={opcion.value} type="button" role="radio" aria-checked={eleccion === opcion.value} className={`setup-choice${eleccion === opcion.value ? ' is-on' : ''}`} onClick={() => onChoose(opcion.value)}>
            <span className="setup-choice-ring" aria-hidden="true">
              <span />
            </span>
            <span className="setup-choice-text">
              <span className="setup-choice-title">{opcion.title}</span>
              <span>{opcion.text}</span>
            </span>
          </button>))}
      </div>
    </>);
}
export function PasoPlex({ ajustes, onChange, prueba, }: {
    ajustes: Ajustes;
    onChange: Cambio;
    prueba: Prueba<Sections>;
}) {
    return <ConnectPage settings={ajustes} onChange={onChange} onboarding test={prueba}/>;
}

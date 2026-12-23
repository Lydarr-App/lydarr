import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../../api/client';
import { useQuery } from '../../api/hooks';
import type { Settings } from '../../api/types';
import { Toggle } from '../../components/Toggle';
import { plexBadge, plexCircuit, plexLast, plexPending, type PlexStatus, } from '../../components/plexEstado';
import { errorText } from '../../hooks/useAction';
import type { Prueba as PruebaDelForm } from '../../hooks/useFormulario';
import { usePlexTest } from '../../hooks/usePruebasDeServicio';
import { useMoment } from '../../hooks/useMoment';
import { href } from '../../router';
import type { Row } from './definicion';
import { Field } from './Field';
import { countOf } from '../../services/cifras';
interface Props {
    settings: Settings & Record<string, unknown>;
    onChange: (key: string, value: unknown) => void;
    onboarding?: boolean;
    test?: PruebaDelForm<Sections>;
}
interface Section {
    id: string;
    title: string | null;
    type: string | null;
    folders: string[];
}
const nombreDe = (seccion: Section) => seccion.title ?? `Library ${seccion.id}`;
interface RootPair {
    local: string;
    plex: string | null;
    state: 'saved' | 'suggested' | 'none';
}
export interface Sections {
    version: string | null;
    items: Section[];
    roots: RootPair[];
}
const DIRECCION: Row = {
    key: 'plex_url',
    label: 'Address',
    note: 'The address Lydarr uses to reach Plex. Inside Docker, the container name and its port: http://plex:32400.',
    control: { kind: 'text', placeholder: 'http://plex:32400' },
};
const TOKEN: Row = {
    key: 'plex_token',
    label: 'Token',
    note: "Your X-Plex-Token. In Plex Web, open a track's ⋯ menu › Get Info › View XML: the address of the page that opens ends in X-Plex-Token=… Or copy PlexOnlineToken from the server's Preferences.xml.",
    control: { kind: 'password' },
    warn: 'credential',
};
const PLAZO: Row = {
    key: 'plex_timeout_s',
    label: 'Timeout',
    note: 'How long to wait for Plex.',
    control: { kind: 'number', min: 1, max: 120, unit: 'seconds' },
};
const PAUSA: Row = {
    key: 'plex_request_delay_ms',
    label: 'Pause between requests',
    note: 'One request per album.',
    control: { kind: 'number', min: 0, max: 10000, unit: 'ms' },
};
const CUANDO: Row = {
    key: 'plex_notify_cron',
    label: 'When',
    note: 'After each writing pass; the Notify Plex task.',
    control: { kind: 'elsewhere', view: 'tasks', text: 'Tasks' },
};
const ESTADO_DEL_PAR = {
    suggested: { text: 'suggested', tone: 'var(--text-muted)' },
    set: { text: 'set by you', tone: 'var(--text-muted)' },
    none: { text: 'nothing to notify', tone: 'var(--text-dimmest)' },
    same: { text: 'same path', tone: 'var(--text-muted)' },
};
type Pares = [
    string,
    string
][];
export function ConnectPage({ settings, onChange, onboarding = false, test }: Props) {
    const estado = useQuery<PlexStatus>('/api/v1/plex');
    const cuando = useMoment();
    const [alAbrir, setSecciones] = useState<Sections | null>(null);
    const [fallo, setFallo] = useState<string | null>(null);
    const [tocadas, setTocadas] = useState<Set<string>>(new Set());
    const url = String(settings.plex_url ?? '');
    const token = String(settings.plex_token ?? '');
    const propio = usePlexTest(url, token);
    const prueba = test ?? propio;
    const probando = prueba.probando;
    const falloDelTest = prueba.fallo;
    const secciones = prueba.resultado ?? (prueba.fallo ? null : alAbrir);
    const encendido = settings.plex_enabled !== false;
    const pares = (settings.plex_path_mappings as Pares | undefined) ?? [];
    const preguntar = useCallback(async () => {
        setFallo(null);
        try {
            setSecciones(await api.get<Sections>('/api/v1/plex/sections'));
            return true;
        }
        catch (error) {
            setSecciones(null);
            setFallo(errorText(error));
            return false;
        }
    }, []);
    const guardado = Boolean(estado.data?.configured);
    useEffect(() => {
        if (guardado)
            void preguntar();
    }, [guardado, preguntar]);
    async function probar() {
        setFallo(null);
        await prueba.probar();
    }
    const respondio = prueba.resultado !== null;
    useEffect(() => {
        if (respondio && !encendido)
            onChange('plex_enabled', true);
    }, [respondio, encendido, onChange]);
    const musica = (secciones?.items ?? []).filter((seccion) => seccion.type === 'artist');
    const carpetas = musica.flatMap((seccion) => seccion.folders);
    const unica = musica.length === 1 ? musica[0] : null;
    useEffect(() => {
        if (unica && settings.plex_section_id !== unica.id)
            onChange('plex_section_id', unica.id);
    }, [unica, settings.plex_section_id, onChange]);
    const mismo = (a: string, b: string) => a.toLowerCase() === b.toLowerCase();
    const raices = useMemo(() => secciones?.roots ?? [], [secciones]);
    const propuestos = useRef<RootPair[] | null>(null);
    useEffect(() => {
        if (propuestos.current === raices)
            return;
        propuestos.current = raices;
        const nuevas = raices.filter((raiz) => raiz.state === 'suggested' &&
            raiz.plex &&
            !pares.some(([origen]) => mismo(origen, raiz.local)));
        if (!nuevas.length)
            return;
        onChange('plex_path_mappings', [
            ...pares,
            ...nuevas.map((raiz): [
                string,
                string
            ] => [raiz.local, raiz.plex as string]),
        ]);
    }, [raices, pares, onChange]);
    function elegir(local: string, plex: string) {
        setTocadas((antes) => new Set(antes).add(local));
        const resto = pares.filter(([origen]) => !mismo(origen, local));
        onChange('plex_path_mappings', [...resto, [local, plex]]);
    }
    const rechazado = (fallo ?? falloDelTest) !== null;
    const conectado = secciones !== null;
    const insignia = estado.data
        ? plexBadge(estado.data, rechazado, conectado)
        : { text: '', tone: 'var(--text-dim)' };
    return (<>
      <div className="note">
        <strong>Lydarr writes the lyrics; your player has to read them.</strong> After each
        writing pass, Lydarr asks the apps here to reread the albums whose lyrics changed, so
        the lyrics show up without waiting for their next scan.
      </div>

      <div className="card">
        <div className="card-head connect-head">
          <span className="label">Plex Media Server</span>
          <span className="connect-badge mono" style={{ color: insignia.tone }}>
            {insignia.text}
          </span>
          <span className="connect-spacer"/>
          <span className="toggle-note mono">Enabled</span>
          <Toggle on={encendido} onToggle={() => onChange('plex_enabled', !encendido)} label="Enabled"/>
        </div>

        <Field row={DIRECCION} value={url} onChange={onChange}/>
        <Field row={TOKEN} value={token} onChange={onChange} values={settings}/>

        <div className="card-foot connect-foot">
          {(fallo ?? falloDelTest) ? (<span className="preview-warn connect-result">{fallo ?? falloDelTest}</span>) : conectado ? (<span className="connect-result connect-ok mono">
              {secciones.version ? `Plex ${secciones.version} · ` : ''}
              {countOf(musica.length, 'music library', 'music libraries')}
            </span>) : (<span className="modal-note connect-result">
              Test asks Plex for its libraries with the address and token above. Testing
              saves nothing.
            </span>)}
          <button className="btn btn-primary" disabled={!url || !token || probando} onClick={probar}>
            {probando ? 'Testing…' : 'Test connection'}
          </button>
        </div>

        {conectado && (<>
            <div className="field">
              <div className="field-label">
                <div className="field-name">Music library</div>
                <div className="field-note">
                  {unica
                ? 'The only music library in Plex, so it was chosen for you.'
                : musica.length
                    ? `Plex has ${musica.length} music libraries. Movies and shows are not listed.`
                    : 'Plex has no music library.'}
                </div>
              </div>
              <div className="field-control">
                {unica ? (<span className="field-value mono">{nombreDe(unica)}</span>) : musica.length ? (<select className="select field-input" aria-label="Music library" value={String(settings.plex_section_id ?? '')} onChange={(event) => onChange('plex_section_id', event.target.value)}>
                    <option value="">Choose one</option>
                    {musica.map((seccion) => (<option key={seccion.id} value={seccion.id}>
                        {nombreDe(seccion)}
                      </option>))}
                  </select>) : null}
              </div>
            </div>

            <div className="preview-body connect-block">
              <div className="label">Where Plex sees your folders</div>
              <p className="test-intro">
                Plex mounts the same disks somewhere else. Lydarr paired them by their last folder
                name; check each one.
              </p>
              <div className="connect-pairs">
                <span className="pan-headline-label">IN LYDARR</span>
                <span />
                <span className="pan-headline-label">IN PLEX</span>
                <span />
                {raices.map((raiz) => {
                const entrada = pares.find(([origen]) => mismo(origen, raiz.local));
                const elegido = entrada?.[1] ?? '';
                const estadoPar = !entrada && !pares.length
                    ? ESTADO_DEL_PAR.same
                    : !elegido
                        ? ESTADO_DEL_PAR.none
                        : tocadas.has(raiz.local) || raiz.state === 'saved'
                            ? ESTADO_DEL_PAR.set
                            : ESTADO_DEL_PAR.suggested;
                return (<PairRow key={raiz.local} local={raiz.local} value={elegido} folders={carpetas} estado={estadoPar} onChange={(plex) => elegir(raiz.local, plex)}/>);
            })}
              </div>
            </div>

            <Field row={PLAZO} value={settings.plex_timeout_s} onChange={onChange}/>
            <Field row={PAUSA} value={settings.plex_request_delay_ms} onChange={onChange}/>
            {!onboarding && (<Field row={CUANDO} value={settings.plex_notify_cron} onChange={onChange}/>)}

            {estado.data && (<div className="preview-body connect-block">
                <div className="label">Status</div>
                <StatusRow label="Plex" linea={plexCircuit(estado.data)}/>
                <StatusRow label="Waiting" linea={plexPending(estado.data)}/>
                <div className="preview-row">
                  <span className="preview-key mono">Last notice</span>
                  <span className="preview-value">
                    <span className="mono">
                      {plexLast(estado.data, (valor) => cuando(valor))}
                    </span>
                    {!onboarding && (<>
                        {' '}
                        <a href={href('history')}>History →</a>
                      </>)}
                  </span>
                </div>
              </div>)}
          </>)}
      </div>
    </>);
}
function PairRow({ local, value, folders, estado, onChange, }: {
    local: string;
    value: string;
    folders: string[];
    estado: {
        text: string;
        tone: string;
    };
    onChange: (plex: string) => void;
}) {
    return (<>
      <span className="mono connect-local" title={local}>
        {local}
      </span>
      <span className="mono connect-arrow">→</span>
      <select className="select mono connect-select" aria-label={`Plex folder for ${local}`} value={value} onChange={(event) => onChange(event.target.value)}>
        {folders.map((carpeta) => (<option key={carpeta} value={carpeta}>
            {carpeta}
          </option>))}
        <option value="">Not in Plex</option>
      </select>
      <span className="mono connect-state" style={{ color: estado.tone }}>
        {estado.text}
      </span>
    </>);
}
function StatusRow({ label, linea }: {
    label: string;
    linea: {
        text: string;
        tone: string;
    };
}) {
    return (<div className="preview-row">
      <span className="preview-key mono">{label}</span>
      <span className="preview-value mono" style={{ color: linea.tone }}>
        {linea.text}
      </span>
    </div>);
}

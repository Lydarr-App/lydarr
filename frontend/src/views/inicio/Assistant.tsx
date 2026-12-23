import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { api } from '../../api/client';
import { useQuery } from '../../api/hooks';
import type { SetupStatus, Task } from '../../api/types';
import { ErrorPanel } from '../../components/ErrorPanel';
import { useReview } from '../../components/LidarrReview';
import { markFirstRun } from '../../components/primeraPartida';
import { UnsavedChanges } from '../../components/UnsavedChanges';
import { useAction } from '../../hooks/useAction';
import { TASK_RETRY_LYRICS } from '../../hooks/useRunningTasks';
import { useAjustes } from '../../hooks/useAjustes';
import { useFormulario, usePrueba, type Veredicto } from '../../hooks/useFormulario';
import { useLrclibTest, usePlexTest } from '../../hooks/usePruebasDeServicio';
import { useUnsavedGuard } from '../../hooks/useUnsavedGuard';
import { navigate } from '../../router';
import { PasoColeccion, PasoLetras, PasoLidarr, PasoMusica, PasoPlex, PasoSeguridad, type Eleccion, type PruebaLidarr, type RaizLeida, } from './pasos';
import { CAMPOS_SEGURIDAD, openToPrivateNetworks, proposedHost, summary, type Ajustes } from './reglas';
import { DESTINOS, PROPIAS, conDestino, carpetasDelBorrador, conPendientes, guardarBorrador, } from '../../services/borrador';
const P = {
    LIDARR: 1,
    MUSICA: 2,
    COLECCION: 3,
    SEGURIDAD: 4,
    LETRAS: 5,
    PLEX: 6,
} as const;
function delPaso(paso: number): (clave: string) => boolean {
    switch (paso) {
        case P.LIDARR:
            return (clave) => clave === 'lidarr_url' || clave === 'lidarr_api_key';
        case P.MUSICA:
            return (clave) => clave === DESTINOS;
        case P.COLECCION:
            return (clave) => clave === 'search_own_collection' || clave === PROPIAS;
        case P.SEGURIDAD:
            return (clave) => (CAMPOS_SEGURIDAD as readonly string[]).includes(clave);
        case P.LETRAS:
            return (clave) => clave === 'lrclib_base_url' || clave === 'lrclib_mirrors';
        case P.PLEX:
            return (clave) => clave.startsWith('plex_');
        default:
            return () => false;
    }
}
const SECURITY_INTRO_CLOSED = 'Who can open Lydarr. What you already saved keeps private addresses from getting in without a password.';
const PASOS: {
    label: string;
    tag: string;
    intro: string;
    required?: boolean;
    optional?: boolean;
}[] = [
    {
        label: 'Lidarr',
        tag: 'required',
        required: true,
        intro: 'Lydarr reads your catalogue from Lidarr: artists, albums and track names. Without this nothing runs.',
    },
    {
        label: 'Where your music is',
        tag: 'required',
        required: true,
        intro: 'Lidarr says where it keeps your music; Lydarr checks it can open the same folders.',
    },
    {
        label: 'Your own collection',
        tag: 'optional',
        optional: true,
        intro: 'Folders with music Lidarr does not catalogue: bootlegs, rips, compilations. Skip it if you have none.',
    },
    {
        label: 'Security',
        tag: 'recommended',
        optional: true,
        intro: 'Who can open Lydarr. These close the doors a fresh install leaves open. Skip leaves them open: any private address gets in without a password.',
    },
    {
        label: 'Lyrics',
        tag: 'your choice',
        required: true,
        intro: 'Where Lydarr asks for lyrics, and whether it looks for them on its own: the only task the setup asks about, because it brings in thousands of lyrics. Read this first, then choose.',
    },
    {
        label: 'Plex',
        tag: 'optional',
        optional: true,
        intro: 'Plex can reread the lyrics as soon as they are written, without waiting for its own scan. Skip leaves the connector off; Plex still finds them on its own scan.',
    },
    {
        label: 'Ready',
        tag: '',
        intro: 'This is what you set up. Anything skipped can be done later in Settings.',
    },
];
export function Assistant({ step: pedido, setup, onFinished, }: {
    step: number;
    setup: SetupStatus | null;
    onFinished: () => void;
}) {
    const paso = Math.min(Math.max(pedido, 1), PASOS.length);
    const ajustes = useAjustes();
    const tareas = useQuery<{
        items: Task[];
    }>('/api/v1/tasks');
    const guardados = ajustes.data as Ajustes | null;
    const form = useFormulario({ guardados, releer: ajustes.reload });
    const { borrador, cambio, descartar, guardadas } = form;
    const actuales = form.valores as Ajustes;
    const [eleccion, setEleccion] = useState<Eleccion | null>(null);
    const [vistos, setVistos] = useState<Set<number>>(() => new Set());
    const [saltados, setSaltados] = useState<Set<number>>(() => new Set());
    const [nota, setNota] = useState<string | null>(null);
    const { run, busy, failure, clear } = useAction();
    const revision = useReview();
    const pendiente = setup?.pending ?? ['lidarr'];
    const findLyrics = tareas.data?.items.find((tarea) => tarea.name === TASK_RETRY_LYRICS);
    const decidida = setup?.find_lyrics_decided ?? false;
    const enBorrador = borrador[DESTINOS] as Record<number, string> | undefined;
    const destinos = useMemo(() => enBorrador ?? {}, [enBorrador]);
    const [pendientes, setPendientes] = useState<string[] | null>(null);
    const propias = borrador[PROPIAS] as string[] | undefined;
    useEffect(() => {
        clear();
        setNota(null);
    }, [paso, clear]);
    const hostsVacios = guardados !== null && !String(guardados.trusted_hosts ?? '').trim();
    useEffect(() => {
        if (paso !== P.SEGURIDAD || !hostsVacios || saltados.has(P.SEGURIDAD))
            return;
        if (!('trusted_hosts' in borrador))
            cambio('trusted_hosts', proposedHost(window.location.hostname));
    }, [paso, hostsVacios, saltados, borrador, cambio]);
    useEffect(() => {
        if (decidida && findLyrics && eleccion === null)
            setEleccion(findLyrics.enabled ? 'on' : 'off');
    }, [decidida, findLyrics, eleccion]);
    const releerAjustes = ajustes.reload;
    const releerRevision = revision.reload;
    useEffect(() => {
        if (paso !== PASOS.length)
            return;
        releerAjustes();
        releerRevision();
    }, [paso, releerAjustes, releerRevision]);
    const hecho = (n: number) => n === P.LIDARR
        ? !pendiente.includes('lidarr')
        : n === P.MUSICA
            ? pendiente.length === 0
            : n === P.LETRAS
                ? decidida
                : vistos.has(n);
    const url = String(actuales.lidarr_url ?? '');
    const clave = String(actuales.lidarr_api_key ?? '');
    const lidarr = usePrueba<PruebaLidarr>({
        huella: JSON.stringify([url, clave]),
        probar: useCallback(() => api.post<PruebaLidarr>('/api/v1/lidarr/test', { lidarr_url: url, lidarr_api_key: clave }), [url, clave]),
        veredicto: (resultado) => (resultado.authenticated ? 'ok' : 'error'),
    });
    const huellaCarpetas = JSON.stringify(carpetasDelBorrador(conPendientes(borrador, pendientes)));
    const musica = usePrueba<{
        roots: RaizLeida[];
    }>({
        huella: huellaCarpetas,
        probar: useCallback(() => api.post<{
            roots: RaizLeida[];
        }>('/api/v1/setup/test-folders', JSON.parse(huellaCarpetas)), [huellaCarpetas]),
        veredicto: ({ roots }) => roots.length > 0 && roots.every((raiz) => raiz.readable) ? 'ok' : 'error',
    });
    const lrclib = useLrclibTest(actuales.lrclib_mirrors, actuales.lrclib_base_url);
    const plex = usePlexTest(String(actuales.plex_url ?? ''), String(actuales.plex_token ?? ''));
    const necesita = (n: number) => {
        if (n === P.PLEX)
            return delPasoTocado(P.PLEX) && Boolean(actuales.plex_url) && Boolean(actuales.plex_token);
        const sinHacer = (n === P.LIDARR || n === P.MUSICA) && !hecho(n);
        return delPasoTocado(n) || (n === paso && sinHacer);
    };
    function delPasoTocado(n: number) {
        return Object.keys(borrador).some(delPaso(n));
    }
    const pruebaDe = { [P.LIDARR]: lidarr, [P.MUSICA]: musica, [P.LETRAS]: lrclib, [P.PLEX]: plex };
    async function probarLoPendiente(): Promise<number | null> {
        for (const n of [P.LIDARR, P.MUSICA, P.LETRAS, P.PLEX]) {
            if (!necesita(n))
                continue;
            const prueba = pruebaDe[n];
            const yaProbado = prueba.veredicto !== null;
            const v: Veredicto = prueba.veredicto ?? (await prueba.probar());
            if (v === 'error')
                return n;
            if (v === 'aviso' && !yaProbado) {
                setNota(`${PASOS[n - 1].label}: not everything answers. Next again goes on anyway.`);
                return n;
            }
        }
        return null;
    }
    async function guardarTodo() {
        await guardarBorrador(conPendientes(borrador, pendientes), (ajustes) => guardadas((k) => k in ajustes));
        descartar((k) => k === DESTINOS || k === PROPIAS);
        setPendientes(null);
    }
    async function probarYGuardar(): Promise<boolean> {
        setNota(null);
        const listo = await run(async () => {
            const bloquea = await probarLoPendiente();
            if (bloquea !== null) {
                if (bloquea !== paso)
                    ir(bloquea);
                return false;
            }
            await guardarTodo();
            return true;
        }, 'save');
        return listo === true;
    }
    const ir = (n: number) => navigate('setup', n);
    async function siguiente() {
        if (paso === P.LETRAS && eleccion === null) {
            setNota('Choose one to go on.');
            return;
        }
        if (!(await probarYGuardar()))
            return;
        if (paso === P.LETRAS && eleccion !== null) {
            const elegida = await run(async () => {
                await api.patch(`/api/v1/tasks/${TASK_RETRY_LYRICS}`, { enabled: eleccion === 'on' });
                tareas.reload();
                return true;
            }, 'choice');
            if (elegida !== true)
                return;
        }
        setVistos((anterior) => new Set(anterior).add(paso));
        ir(paso + 1);
    }
    function saltar() {
        descartar(delPaso(paso));
        if (paso === P.COLECCION)
            setPendientes(null);
        setSaltados((anterior) => new Set(anterior).add(paso));
        setVistos((anterior) => new Set(anterior).add(paso));
        ir(paso + 1);
    }
    async function empezar() {
        const empezado = await run(async () => {
            await api.post('/api/v1/setup/first-run', {});
            markFirstRun();
            await api.post('/api/v1/setup/close', {});
            return true;
        }, 'start');
        if (empezado === true)
            onFinished();
    }
    const salida = useUnsavedGuard({
        dirty: form.dirty,
        origin: `#/setup/${paso}`,
        inside: (hash) => hash.startsWith('#/setup'),
        onDiscard: () => descartar(),
    });
    const actual = PASOS[paso - 1];
    let cuerpo: ReactNode = null;
    if (!guardados)
        cuerpo = <div className="placeholder">Loading…</div>;
    else if (paso === P.LIDARR)
        cuerpo = (<PasoLidarr ajustes={actuales} onChange={cambio} prueba={lidarr} guardada={hecho(P.LIDARR) && !delPasoTocado(P.LIDARR)}/>);
    else if (paso === P.MUSICA)
        cuerpo = (<PasoMusica prueba={musica} destinos={destinos} onDestino={(id, ruta) => {
                const siguientes = conDestino(destinos, id, ruta);
                if (siguientes)
                    cambio(DESTINOS, siguientes);
                else
                    descartar((k) => k === DESTINOS);
            }}/>);
    else if (paso === P.COLECCION)
        cuerpo = (<PasoColeccion ajustes={actuales} onChange={cambio} propias={propias} onPropias={(carpetas) => cambio(PROPIAS, carpetas)} onPendientes={setPendientes}/>);
    else if (paso === P.SEGURIDAD)
        cuerpo = <PasoSeguridad ajustes={actuales} onChange={cambio}/>;
    else if (paso === P.LETRAS)
        cuerpo = (<PasoLetras ajustes={actuales} onChange={cambio} prueba={lrclib} eleccion={eleccion} onChoose={(elegida) => {
                setEleccion(elegida);
                setNota(null);
            }}/>);
    else if (paso === P.PLEX)
        cuerpo = <PasoPlex ajustes={actuales} onChange={cambio} prueba={plex}/>;
    else
        cuerpo = (<>
        <div className="card">
          <div className="preview-body">
            {summary(actuales, pendiente, { decided: decidida, on: Boolean(findLyrics?.enabled) }, revision.review?.attention ?? null).map((linea) => (<div className="preview-row" key={linea.label}>
                <span className="preview-key">{linea.label}</span>
                <span className={`preview-value mono setup-tone-${linea.tone}`}>{linea.value}</span>
              </div>))}
          </div>
        </div>
        <div className="setup-foot-row">
          <button className="btn btn-primary btn-big" onClick={empezar} disabled={busy || pendiente.length > 0}>
            Start the first sync and scan now
          </button>
          <span className="modal-note">
            {pendiente.length > 0
                ? 'Lidarr and your music are needed first: steps 1 and 2.'
                : 'The first scan reads every file and is the longest. You can use Lydarr meanwhile.'}
          </span>
        </div>
      </>);
    return (<div className="setup-wizard">
      <nav className="setup-rail" aria-label="Setup steps">
        {PASOS.map((item, i) => {
            const n = i + 1;
            const esActual = n === paso;
            const marcado = hecho(n) && !esActual;
            return (<button key={item.label} type="button" className={`setup-rail-step${esActual ? ' is-current' : ''}${marcado ? ' is-done' : ''}`} aria-current={esActual ? 'step' : undefined} onClick={() => ir(n)}>
              <span className="setup-rail-mark mono">{marcado ? '✓' : n}</span>
              <span className="setup-rail-text">
                <span className="setup-rail-label">{item.label}</span>
                {item.tag && <span className="setup-rail-tag">{item.tag}</span>}
              </span>
            </button>);
        })}
      </nav>

      <div className="setup-main">
        <div className="setup-content">
          <div className="setup-step-head">
            <span className="mono setup-step-pos">
              Step {paso} of {PASOS.length} · {actual.tag || 'last step'}
            </span>
            <h2>{actual.label}</h2>
            <p>
              {paso === P.SEGURIDAD && guardados && !openToPrivateNetworks(guardados)
            ? SECURITY_INTRO_CLOSED
            : actual.intro}
            </p>
          </div>
          <ErrorPanel error={failure}/>
          {cuerpo}
        </div>

        <div className="setup-footer">
          <button type="button" className="btn" onClick={() => (paso === P.LIDARR ? navigate('welcome') : ir(paso - 1))}>
            Back
          </button>
          <span className="modal-note setup-footer-note">
            {paso === PASOS.length
            ? ''
            : failure
                ?
                    `Not saved: ${failure}`
                : (nota ??
                    (actual.optional
                        ? 'Saved when you go on. Skip leaves it as it is.'
                        : 'Saved when you go on.'))}
          </span>
          {actual.optional && (<button type="button" className="btn" onClick={saltar}>
              Skip
            </button>)}
          {paso < PASOS.length && (<button type="button" className="btn btn-primary" onClick={siguiente} disabled={busy}>
              {busy ? 'Checking…' : 'Next'}
            </button>)}
        </div>
      </div>

      {salida.target && (<UnsavedChanges saving={busy} onStay={salida.stay} onDiscard={salida.discard} onSave={async () => {
                if (await probarYGuardar())
                    salida.proceed();
                else
                    salida.stay();
            }}/>)}
    </div>);
}

import type { CSSProperties } from 'react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, api } from '../api/client';
import { LYRIC_LOCKS, SCAN_LOCKS, anyRunning, useRunningTasks, } from '../hooks/useRunningTasks';
import { useRecycleBin } from '../hooks/useRecycleBin';
import { errorText } from '../hooks/useAction';
import { OUTCOME_MS, useEscape, useFocusTrap } from '../hooks/useVeil';
import { BuscarDeNuevo } from './BuscarDeNuevo';
import { formatCount } from '../services/cifras';
export const PROGRESS_MS = 1000;
interface ActionResult {
    queries?: number;
    synced?: number;
    plain?: number;
    not_found?: number;
    written?: number;
    skipped_existing_lrc?: number;
    albums?: number;
    tracks?: number;
    covers?: number;
    sync?: {
        albums?: number;
        tracks?: number;
        covers?: number;
    };
    scan?: {
        status?: string;
        files_seen?: number;
        files_new?: number;
        files_updated?: number;
        message?: string | null;
    };
    reconcile?: {
        cataloged?: number;
        uncataloged?: number;
        replaced?: number;
        moved?: number;
        lyrics_carried?: number;
        lyrics_adopted?: number;
        lyrics_orphaned?: number;
        lyrics_missing?: number;
        lyrics_rewritten?: number;
        lyrics_still_pending?: number;
        lyrics_set_aside?: number;
    } | null;
}
type StageState = 'pending' | 'running' | 'done' | 'skipped' | 'failed';
interface Stat {
    k: string;
    v: number;
    unit?: string;
    tone?: 'good' | 'warn';
}
interface Action {
    label: string;
    busyLabel?: string;
    othersLabel?: string;
    locks?: string[];
    path: string;
    primary?: boolean;
    summarize: (result: ActionResult) => string;
    stats?: (result: ActionResult) => Stat[];
    stages?: string[];
    phrases?: Record<string, string>;
    progressTask?: string;
    confirm?: boolean;
    soon?: boolean;
    why?: string;
}
export const REFRESH_STAGES = ['catalogue', 'disk', 'reconcile', 'snapshot'];
const REFRESH_PHRASES: Record<string, string> = {
    catalogue: 'reading the catalogue…',
    disk: 'reading the disk…',
    reconcile: 'crossing with the catalogue…',
    snapshot: 'taking the coverage snapshot…',
};
interface Avance {
    fraccion: number;
    current: number;
    total: number;
}
const SEARCH_STAGES = ['search', 'matches', 'disk'];
const SEARCH_PHRASES: Record<string, string> = {
    search: 'asking the lyric sources, one query at a time…',
    matches: 'reusing what we already had for the same recording…',
    disk: 'writing the .lrc files next to their audio…',
};
function cifrasDeBusqueda(r: ActionResult): Stat[] {
    return [
        { k: 'Queries', v: r.queries ?? 0 },
        { k: 'Found', v: (r.synced ?? 0) + (r.plain ?? 0), tone: 'good' },
        { k: 'Written', v: r.written ?? 0, tone: 'good' },
    ];
}
function resumenDeBusqueda(r: ActionResult): string {
    return (`${r.queries ?? 0} queries · ${r.synced ?? 0} synced, ${r.plain ?? 0} plain, ` +
        `${r.not_found ?? 0} not found · ${r.written ?? 0} files written`);
}
export function ActionBar({ scope, id, name, onDone, }: {
    scope: 'artists' | 'albums';
    id: string | number;
    name: string;
    onDone?: () => void;
}) {
    const papelera = useRecycleBin();
    const corriendo = useRunningTasks();
    const [busy, setBusy] = useState<string | null>(null);
    const [hidden, setHidden] = useState(false);
    const [outcome, setOutcome] = useState<{
        text: string;
        failed: boolean;
        stats: Stat[];
        label: string;
    } | null>(null);
    const [step, setStep] = useState(0);
    const [avance, setAvance] = useState<Avance | null>(null);
    const fallos = useRef(0);
    const [final, setFinal] = useState<StageState[] | null>(null);
    const actions: Action[] = [
        {
            label: 'Refresh',
            locks: [...SCAN_LOCKS],
            othersLabel: 'Refresh running',
            busyLabel: 'Refreshing',
            path: 'refresh',
            progressTask: 'refresh',
            primary: true,
            stages: REFRESH_STAGES,
            phrases: REFRESH_PHRASES,
            stats: (r) => [
                { k: 'Read', v: r.scan?.files_seen ?? 0, unit: 'files' },
                { k: 'New', v: r.scan?.files_new ?? 0, tone: 'good' },
                { k: 'Uncatalogued', v: r.reconcile?.uncataloged ?? 0, tone: 'warn' },
            ],
            summarize: (r) => {
                const sync = r.sync ?? {};
                const scan = r.scan ?? {};
                const reconcile = r.reconcile;
                const parts = [
                    `${sync.albums ?? 0} albums, ${sync.tracks ?? 0} tracks`,
                    `${scan.files_seen ?? 0} files read, ${scan.files_new ?? 0} new`,
                ];
                if (!reconcile) {
                    parts.push(`not reconciled: ${scan.message ?? scan.status}`);
                    return parts.join(' · ');
                }
                const replaced = reconcile.replaced
                    ? `, ${reconcile.replaced} replaced`
                    : '';
                const letras = [
                    reconcile.lyrics_carried
                        ? `${reconcile.lyrics_carried} lyrics carried over`
                        : '',
                    reconcile.lyrics_adopted
                        ? `${reconcile.lyrics_adopted} orphan .lrc adopted`
                        : '',
                    reconcile.lyrics_orphaned
                        ? `${reconcile.lyrics_orphaned} .lrc nobody claims`
                        : '',
                    reconcile.lyrics_rewritten
                        ? `${reconcile.lyrics_rewritten} .lrc rewritten`
                        : '',
                    reconcile.lyrics_still_pending
                        ? `${reconcile.lyrics_still_pending} still to write`
                        : '',
                    reconcile.lyrics_set_aside
                        ? `${reconcile.lyrics_set_aside} stray .lrc ${papelera ? 'set aside' : 'deleted'}`
                        : '',
                ].filter(Boolean);
                parts.push(`${reconcile.cataloged ?? 0} catalogued, ` +
                    `${reconcile.uncataloged ?? 0} uncataloged${replaced}`);
                if (letras.length)
                    parts.push(letras.join(', '));
                return parts.join(' · ');
            },
        },
        {
            label: 'Search lyrics',
            locks: [...LYRIC_LOCKS],
            othersLabel: 'Lyrics running',
            busyLabel: 'Searching lyrics in',
            path: 'search-lyrics',
            progressTask: 'resolve_lyrics',
            stages: SEARCH_STAGES,
            phrases: SEARCH_PHRASES,
            stats: (r) => [
                ...cifrasDeBusqueda(r),
                ...(r.skipped_existing_lrc
                    ? [
                        {
                            k: 'Skipped',
                            v: r.skipped_existing_lrc as number,
                            unit: 'had .lrc',
                            tone: 'warn' as const,
                        },
                    ]
                    : []),
            ],
            summarize: (r) => {
                const saltados = r.skipped_existing_lrc
                    ? ` · ${r.skipped_existing_lrc} skipped, they already had an .lrc`
                    : '';
                return resumenDeBusqueda(r) + saltados;
            },
        },
        {
            label: 'Search again…',
            locks: [...LYRIC_LOCKS],
            othersLabel: 'Lyrics running',
            busyLabel: 'Searching lyrics again in',
            path: 'search-lyrics',
            progressTask: 'resolve_lyrics',
            stages: SEARCH_STAGES,
            phrases: SEARCH_PHRASES,
            confirm: true,
            stats: cifrasDeBusqueda,
            summarize: resumenDeBusqueda,
        },
        {
            label: 'Resolve covers via work',
            path: '',
            soon: true,
            why: 'Resolving a cover through its MusicBrainz work is planned for a later version.',
            summarize: () => '',
        },
    ];
    const esconder = useCallback(() => {
        setOutcome(null);
        setHidden(true);
    }, []);
    const ajena = (action: Action) => anyRunning(corriendo, action.locks ?? []);
    const textoBoton = (action: Action) => {
        if (busy === action.label)
            return 'Working…';
        if (!ajena(action))
            return action.label;
        const propia = running?.locks?.some((candado) => action.locks?.includes(candado));
        if (propia)
            return action.label;
        return action.othersLabel ?? 'Busy';
    };
    const running = actions.find((action) => action.label === busy);
    const stages = running?.stages;
    const tarea = running?.progressTask ?? running?.path ?? null;
    useEffect(() => {
        if (!stages)
            return;
        let vivo = true;
        const preguntar = async () => {
            try {
                const payload = await api.get<{
                    items?: {
                        name?: string;
                        progress?: {
                            step?: number;
                            current?: number;
                            total?: number | null;
                            percent?: number | null;
                        } | null;
                    }[];
                }>('/api/v1/tasks');
                if (!vivo)
                    return;
                const fila = payload.items?.find((item) => item.name === tarea);
                const progreso = fila?.progress ?? null;
                const paso = progreso?.step ?? 0;
                setStep(paso);
                const total = progreso?.total ?? 0;
                setAvance(total > 0
                    ? {
                        fraccion: Math.min(1, Math.max(0, (progreso?.percent ?? 0) / 100)),
                        current: progreso?.current ?? 0,
                        total,
                    }
                    : null);
                fallos.current = 0;
            }
            catch {
                fallos.current += 1;
                if (fallos.current > 1)
                    setAvance(null);
            }
        };
        void preguntar();
        const timer = setInterval(preguntar, PROGRESS_MS);
        return () => {
            vivo = false;
            clearInterval(timer);
        };
    }, [stages, tarea]);
    const cerrar = useCallback((action: Action, result: ActionResult | null, failed: boolean): StageState[] | null => {
        const total = action.stages?.length ?? 0;
        if (total === 0)
            return null;
        if (failed) {
            const donde = Math.max(step, 1) - 1;
            return Array.from({ length: total }, (_, i) => i < donde ? 'done' : i === donde ? 'failed' : 'pending');
        }
        const corte = REFRESH_STAGES.indexOf('reconcile');
        const saltada = result?.reconcile === null && corte >= 0;
        return Array.from({ length: total }, (_, i) => saltada && i >= corte ? 'skipped' : 'done');
    }, [step]);
    const [confirmando, setConfirmando] = useState<Action | null>(null);
    async function run(action: Action, body?: Record<string, unknown>) {
        setBusy(action.label);
        setOutcome(null);
        setHidden(false);
        setStep(0);
        setAvance(null);
        setFinal(null);
        let salioBien = false;
        try {
            const result = await api.post<ActionResult>(`/api/v1/${scope}/${id}/${action.path}`, body);
            setOutcome({
                text: action.summarize(result),
                failed: false,
                stats: action.stats?.(result) ?? [],
                label: action.label,
            });
            setFinal(cerrar(action, result, false));
            salioBien = true;
        }
        catch (error) {
            setOutcome({
                text: errorText(error),
                failed: true,
                stats: [],
                label: action.label,
            });
            const plazo = error instanceof ApiError && error.timedOut;
            setFinal(plazo ? null : cerrar(action, null, true));
        }
        finally {
            setBusy(null);
        }
        if (salioBien)
            onDone?.();
    }
    return (<div className="actions">
      {actions.map((action) => action.soon ? (<button key={action.label} className="btn" disabled title={action.why}>
            {action.label}
            <span className="actions-soon">SOON</span>
          </button>) : (<button key={action.label} className={`btn${action.primary ? ' btn-primary' : ''}`} onClick={() => (action.confirm ? setConfirmando(action) : run(action))} disabled={busy !== null || ajena(action)} title={ajena(action) ? MOTIVO_AJENA : action.why}>
            {textoBoton(action)}
          </button>))}

      
      {confirmando && (<BuscarDeNuevo scope={scope} id={id} name={name} onCancel={() => setConfirmando(null)} onConfirm={(replaceManual) => {
                const accion = confirmando;
                setConfirmando(null);
                void run(accion, { again: true, replace_manual: replaceManual });
            }}/>)}

      {(busy || outcome) && !hidden && (<RunOverlay stages={stages ?? (final ? REFRESH_STAGES : null)} phrases={running?.phrases ?? REFRESH_PHRASES} step={step} avance={avance} final={final} outcome={outcome} name={name} busyLabel={running?.busyLabel ?? 'Working on'} onClose={esconder}/>)}
    </div>);
}
const MOTIVO_AJENA = 'Something is already running with this lock — from another view, another tab, or a ' +
    'scheduled task. Follow it in Tasks.';
function RunOverlay({ stages, phrases, step, avance, final, outcome, name, busyLabel, onClose, }: {
    stages: string[] | null;
    phrases: Record<string, string>;
    step: number;
    avance: Avance | null;
    final: StageState[] | null;
    name: string;
    busyLabel: string;
    outcome: {
        text: string;
        failed: boolean;
        stats: Stat[];
        label: string;
    } | null;
    onClose: () => void;
}) {
    const caja = useRef<HTMLDivElement>(null);
    useFocusTrap(caja);
    const terminado = outcome !== null;
    const anomalo = final?.some((estado) => estado === 'skipped' || estado === 'failed');
    useEffect(() => {
        if (!terminado)
            return;
        const reloj = setTimeout(onClose, OUTCOME_MS);
        return () => clearTimeout(reloj);
    }, [terminado, onClose]);
    useEscape(onClose);
    return (<div className="veil" onClick={onClose} role="status" aria-live="polite">
      <div ref={caja} className={`run-card${outcome?.failed ? ' is-failed' : ''}`} onClick={(evento) => evento.stopPropagation()}>
        <div className="run-head">
          <span className={`run-dot${terminado ? '' : ' is-live'}${outcome?.failed ? ' is-failed' : ''}`}/>
          <span className="run-title">
            {terminado ? `${outcome.label} finished` : `${busyLabel} ${name}`}
          </span>
          
          <button className="run-close" type="button" onClick={onClose} aria-label={terminado ? 'Close' : 'Hide, the pass keeps running'} title={terminado ? 'Close' : 'Hide. The pass keeps running; follow it in Tasks.'}>
            ×
          </button>
        </div>

        {!terminado && stages && (<div className="run-stages">
            {stages.map((nombre, i) => {
                const corriendo = i === step - 1;
                const medido = corriendo ? avance : null;
                return (<div key={nombre} className={`run-stage${i < step - 1 ? ' is-done' : corriendo ? ' is-running' : ''}${medido ? ' is-measured' : ''}`} style={medido
                        ? ({ '--run-stage-fill': `${medido.fraccion * 100}%` } as CSSProperties)
                        : undefined}>
                  <div className="run-stage-bar"/>
                  <div className="run-stage-name mono">{nombre}</div>
                </div>);
            })}
          </div>)}

        {terminado ? (<>
            {outcome.stats.length > 0 && !outcome.failed && (<div className="run-stats">
                {outcome.stats.map((stat) => (<div className="run-stat" key={stat.k}>
                    <div className="run-stat-k">{stat.k}</div>
                    <div className={`run-stat-v${stat.v === 0 ? ' is-zero' : tono(stat)}`}>
                      {formatCount(stat.v)}
                      {stat.unit && <small> {stat.unit}</small>}
                    </div>
                  </div>))}
              </div>)}
            
            {anomalo && final && stages && (<StageTrack stages={stages} step={0} final={final}/>)}
            <div className={`run-text mono${outcome.failed ? ' is-failed' : ''}`}>
              {outcome.text}
            </div>
            <div className="run-timer" style={{ '--run-timer-ms': `${OUTCOME_MS}ms` } as CSSProperties}/>
          </>) : (<>
            <div className="run-text mono">
              {stages && step > 0
                ? (phrases[stages[step - 1]] ?? `working on the ${stages[step - 1]}…`)
                : 'Working. Over a network share this can take a while.'}
              
              {avance && (<span className="run-count">
                  {' '}
                  {formatCount(avance.current)} of {formatCount(avance.total)}
                </span>)}
            </div>
            
            <div className="run-hint mono">
              You can close this — the pass keeps running. Follow it in Tasks.
            </div>
          </>)}
      </div>
    </div>);
}
function StageTrack({ stages, step, final, }: {
    stages: string[];
    step: number;
    final?: StageState[];
}) {
    const estados: StageState[] = final ??
        stages.map((_, i) => (i < step - 1 ? 'done' : i === step - 1 ? 'running' : 'pending'));
    const enCurso = step > 0 ? stages[step - 1] : null;
    const saltada = final?.includes('skipped');
    const fallada = final?.includes('failed');
    return (<div className="stages">
      <div className="stages-track">
        {estados.map((estado, i) => (<span key={stages[i]} className={`stages-seg is-${estado}`}/>))}
      </div>
      <div className={`stages-text mono${final ? ' is-quiet' : ''}${saltada ? ' is-skipped' : ''}${fallada ? ' is-failed' : ''}`}>
        {final
            ? saltada
                ? 'stopped before reconciling'
                : fallada
                    ? 'stopped'
                    : 'done'
            : enCurso
                ? `${enCurso}…`
                : 'starting…'}
      </div>
    </div>);
}
function tono(stat: Stat): string {
    if (stat.tone === 'good')
        return ' is-good';
    if (stat.tone === 'warn')
        return ' is-warn';
    return '';
}

import { isValidElement, useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../api/client';
import { useQuery } from '../api/hooks';
import { useMoment } from '../hooks/useMoment';
import type { Reason } from '../views/sinCatalogar';
import { reasonText } from '../views/sinCatalogar';
import { AllTags } from './EtiquetasArchivo';
import { StatusChip } from './StatusChip';
import { useAction } from '../hooks/useAction';
import { useRecycleBin } from '../hooks/useRecycleBin';
import { useEscape, useFocusTrap } from '../hooks/useVeil';
import { LrcCompare } from './LrcCompare';
import { ChooseAnother } from './ChooseAnother';
import { AlsoKnownAs } from './AlsoKnownAs';
import { needsPermission, permissionText, searchAgainText, type SearchAgain } from './rebusqueda';
import { stamp } from './marcas';
import { khz } from '../services/frecuencia';
import { enTabla } from '../services/tabla';
type Tab = 'parsed' | 'raw' | 'validation' | 'tags';
interface Attempt {
    stage: string;
    verdict: string;
    detail: string;
}
interface Line {
    t: number | null;
    text: string | null;
    beyond: boolean;
}
type Row = [
    string,
    unknown
] | [
    string,
    unknown,
    'warn' | 'err' | undefined
] | [
    string,
    unknown,
    'warn' | 'err' | undefined,
    string
];
interface Inspection {
    track: {
        n: string | null;
        title: string;
        duration: number | null;
        state: string | null;
    };
    album: {
        title: string | null;
        artist: string | null;
        trackCount: number;
        folder: string | null;
    };
    file: Record<string, string | number | null>;
    canSearch?: boolean;
    lyricsId?: number | null;
    canChoose?: boolean;
    lidarr: Record<string, string | number | boolean | null>;
    tags: Record<string, string | null>;
    lyric: {
        present: boolean;
        path: string | null;
        bytes?: number;
        encoding?: string;
        lineEndings?: string;
        source?: string | null;
        matchedBy?: string | null;
        lrclibId?: number;
        lrclibUrl?: string;
        lrclibServer?: string | null;
        written?: string | null;
        state?: string | null;
        writtenBy?: string | null;
        writtenByVersion?: string | null;
        headers?: [
            string,
            string
        ][];
        lines?: Line[];
        validation?: {
            id: string;
            ok: boolean;
            noted?: boolean;
            pending?: boolean;
            checkedByYou?: boolean;
        }[];
        acceptedInvalid?: boolean;
        attempts?: number;
        lastAttempt?: string | null;
        placement?: string | null;
    };
    attempts?: Attempt[];
    nextRetry?: string | null;
    uncataloged?: Reason | null;
}
const CHECKS: Record<string, string> = {
    empty: 'The file has at least one usable line',
    unordered_timestamps: 'No verse starts before the one above it',
    exceeds_duration: 'The last timestamp fits inside the audio',
    implausible_density: 'The lines per minute are believable',
    title_mismatch: 'The [ti:] header matches the track title',
    artist_mismatch: 'The [ar:] header matches the artist',
    encoding: 'UTF-8 without a byte order mark',
    line_endings: 'Unix line endings',
    unreadable_file: 'The file can be opened and read at all',
    ends_early: 'The lyric reaches near the end of the audio',
    other_version: 'The lyric matches this version of the song',
};
const NO_LYRIC: Record<string, string> = {
    not_found: 'LRCLIB returned no result. It is queued for the weekly retry, which exists because their coverage keeps growing.',
    no_work: 'No route reached a musical work. This one needs an alternative search title.',
    work_ambiguous: 'Several works share the exact title and none stands out.',
    review: 'The queries were built from a wrong tag. This is our own data being incorrect, not a gap in coverage.',
    no_lyrics_work: 'The work was found, but no recording of it has lyrics on LRCLIB.',
    possible_instrumental: 'The entry has no lyrics and no instrumental flag, so it needs a human to say which it is.',
    medley: 'No source has this as a single piece.',
};
export function TrackInspector({ trackId, fileId, onClose, onChanged, }: {
    trackId?: number;
    fileId?: number;
    onClose: () => void;
    onChanged?: () => void;
}) {
    const data = useQuery<Inspection>(trackId ? `/api/v1/tracks/${trackId}/inspect` : `/api/v1/files/${fileId}/inspect`);
    const [tab, setTab] = useState<Tab>('parsed');
    const moment = useMoment();
    useEffect(() => setTab('parsed'), [trackId, fileId]);
    const [comparando, setComparando] = useState(false);
    const [eligiendo, setEligiendo] = useState(false);
    const encima = comparando || eligiendo;
    const sinEscape = useCallback(() => { }, []);
    useEscape(encima ? sinEscape : onClose);
    const caja = useRef<HTMLDivElement>(null);
    useFocusTrap(caja);
    const detail = data.data;
    const fileKey = fileId ?? (typeof detail?.file.id === 'number' ? detail.file.id : null);
    const comparable = fileKey !== null && detail?.lyric.acceptedInvalid === true;
    return (<>
      
      <div className="veil" onClick={onClose} style={encima ? { display: 'none' } : undefined}>
        <div ref={caja} tabIndex={-1} className="modal inspector" role="dialog" aria-modal="true" aria-labelledby="inspector-title" onClick={(event) => event.stopPropagation()}>
          <div className="inspector-head">
            <div className="inspector-title">
              
              {detail?.track.n != null && (<span className="inspector-n mono">{detail.track.n}</span>)}
              <strong id="inspector-title">{detail?.track.title ?? 'Loading…'}</strong>
              <StatusChip status={detail?.track.state ?? null}/>
            </div>
            <div className="inspector-crumb mono">{detail ? crumb(detail) : ''}</div>
            <div className="inspector-head-right">
              <button className="inspector-x" onClick={onClose} aria-label="Close">
                ✕
              </button>
            </div>
          </div>

          {detail && (<div className="inspector-body">
              <div className="inspector-left">
                <Section title="AUDIO FILE" rows={fileRows(detail, moment)}/>
                <Section title="DURATION" rows={durationRows(detail)}/>
                
                <div className="inspector-section">
                  <div className="inspector-section-head mono">TAGS ON FILE</div>
                  <p className="inspector-pointer mono">
                    Every tag the file carries is in <strong>ALL TAGS</strong>, on the right.
                  </p>
                </div>
                <LidarrSection detail={detail} moment={moment}/>
                <Section title="LYRIC RECORD" rows={lyricRows(detail, moment)}/>
              </div>

              <div className="inspector-right">
                <div className="inspector-tabs">
                  {(['parsed', 'raw', 'validation', 'tags'] as Tab[]).map((name) => (<button key={name} className={`inspector-tab mono${tab === name ? ' is-active' : ''}`} onClick={() => setTab(name)}>
                      {name === 'raw' ? 'RAW .LRC' : name === 'tags' ? 'ALL TAGS' : name.toUpperCase()}
                    </button>))}
                  <span className="inspector-summary mono">{summary(detail)}</span>
                </div>

                <div className="inspector-pane">
                  
                  {tab === 'tags' ? (<AllTags fileKey={fileKey}/>) : !detail.lyric.present ? (<NoLyric detail={detail} moment={moment}/>) : tab === 'validation' ? (<Validation detail={detail}/>) : tab === 'raw' ? (<Raw detail={detail}/>) : (<Parsed detail={detail}/>)}
                </div>
              </div>
            </div>)}

          
          <div className="inspector-foot">
            
            {detail?.uncataloged && (<span className="inspector-reason mono">
                {reasonText(detail.uncataloged)}
              </span>)}
            <div className="inspector-actions">
              {fileKey !== null && detail?.canSearch === true && (<BuscarOtraVez fileId={fileKey} onDone={() => {
                data.reload();
                onChanged?.();
            }}/>)}
              {fileKey !== null && detail?.canSearch === true && conAlias(detail) && (<AlsoKnownAs artist={detail.tags.artist as string} onDone={() => {
                data.reload();
                onChanged?.();
            }}/>)}
              {detail?.canChoose === true && detail.lyricsId != null && (<button className="btn" onClick={() => setEligiendo(true)}>
                  Choose another…
                </button>)}
              {comparable && (<button className="btn" onClick={() => setComparando(true)}>
                  Compare…
                </button>)}
              <button className="btn" onClick={onClose}>
                Close
              </button>
            </div>
          </div>
        </div>
      </div>
      {comparando && fileKey !== null && (<LrcCompare fileId={fileKey} onClose={() => setComparando(false)} onDecided={() => {
                setComparando(false);
                data.reload();
                onChanged?.();
            }}/>)}
      {eligiendo && detail?.lyricsId != null && (<ChooseAnother lyricsId={detail.lyricsId} scope="lyrics" onClose={() => setEligiendo(false)} onChosen={() => {
                setEligiendo(false);
                data.reload();
                onChanged?.();
            }}/>)}
    </>);
}
function crumb(detail: Inspection): string {
    if (detail.album.title) {
        return `${detail.album.artist ?? '—'} · ${detail.album.title} · track ${detail.track.n ?? '?'} of ${detail.album.trackCount}`;
    }
    const path = String(detail.file.path ?? '');
    const carpeta = path.slice(0, path.lastIndexOf('/'));
    const artista = detail.tags.artist;
    if (artista)
        return `${artista} · ${carpeta || 'not in the catalogue'}`;
    return carpeta || 'not in the catalogue';
}
function Section({ title, rows, note, }: {
    title: string;
    rows: Row[];
    note?: string;
}) {
    return (<div className="inspector-section">
      <div className="inspector-section-head mono">
        {title}
        {note && <span className="inspector-section-note">{note}</span>}
      </div>
      {rows.map(([key, value, tone, hint]) => (<div className="inspector-row" key={key}>
          <span className="inspector-key mono">{key}</span>
          <span className={`inspector-value mono${tone ? ` is-${tone}` : ''}${hint ? ' has-hint' : ''}`} title={hint}>
            {isValidElement(value)
                ? value
                : value === null || value === undefined || value === ''
                    ? '—'
                    : String(value)}
          </span>
        </div>))}
    </div>);
}
function LidarrSection({ detail, moment }: {
    detail: Inspection;
    moment: Moment;
}) {
    const deLidarr = detail.lidarr.artistName as string | null;
    const deEtiqueta = detail.tags.artist;
    const difieren = Boolean(deLidarr && deEtiqueta && deLidarr !== deEtiqueta);
    const si = (v: unknown) => (v === null || v === undefined ? null : v ? 'yes' : 'no');
    return (<Section title="LIDARR" rows={[
            difieren
                ? ['artist name', `${deLidarr} · the file tag says ${deEtiqueta}`, 'warn' as const]
                : ['artist name', deLidarr],
            ['catalogued', si(detail.lidarr.catalogued)],
            ['monitored', si(detail.lidarr.monitored)],
            ['track file id', detail.lidarr.trackFileId],
            ['imported', detail.lidarr.imported ? moment(String(detail.lidarr.imported)) : null],
        ]}/>);
}
function Parsed({ detail }: {
    detail: Inspection;
}) {
    return (<>
      {(detail.lyric.headers ?? []).map(([key, value]) => (<div className="lrc-header" key={key}>
          <span className="lrc-tag mono">[{key}:]</span>
          <span className="mono">{value}</span>
        </div>))}
      <div className="lrc-sep"/>
      {(detail.lyric.lines ?? []).map((line, index) => (<div className={`lrc-line${line.beyond ? ' is-beyond' : ''}`} key={index}>
          <span className="lrc-n mono">{index + 1}</span>
          <span className="lrc-time mono">{line.t === null ? '—' : `[${stamp(line.t)}]`}</span>
          
          <span className="mono">{line.text ?? '♪'}</span>
        </div>))}
    </>);
}
function Raw({ detail }: {
    detail: Inspection;
}) {
    const text = [
        ...(detail.lyric.headers ?? []).map(([key, value]) => `[${key}:${value}]`),
        '',
        ...(detail.lyric.lines ?? []).map((line) => `${line.t === null ? '' : `[${stamp(line.t)}]`} ${line.text ?? ''}`.trim()),
    ].join('\n');
    return <pre className="lyric-text mono">{text}</pre>;
}
function Validation({ detail }: {
    detail: Inspection;
}) {
    return (<>
      
      {(detail.lyric.validation ?? []).map((check) => {
            const estado = check.ok ? '' : check.noted ? ' is-noted' : ' is-failed';
            return (<div className={`check${estado}`} key={check.id}>
            <span className="check-mark">{check.ok ? '✓' : check.noted ? '!' : '✕'}</span>
            <span className="check-name mono">{check.id.replace(/_/g, ' ')}</span>
            <span className="check-detail">
              {enTabla(CHECKS, check.id) ?? ''}
              {check.pending
                    ? ' — waiting in Lyrics Review'
                    : check.checkedByYou
                        ? ' — checked by you in Lyrics Review'
                        : !check.ok && check.noted
                            ? ' — noted, the lyric is still valid'
                            : ''}
            </span>
          </div>);
        })}
    </>);
}
function NoLyric({ detail, moment }: {
    detail: Inspection;
    moment: Moment;
}) {
    const state = detail.lyric.state ?? '';
    return (<div className="no-lyric">
      <div className="no-lyric-mark">∅</div>
      <h3>No .lrc on disk</h3>
      <p>{enTabla(NO_LYRIC, state) ?? 'Nothing has been searched for this file yet.'}</p>
      <div className="no-lyric-facts mono">
        <span>queries so far: {detail.lyric.attempts ?? 0}</span>
        <span>last attempt: {detail.lyric.lastAttempt ? moment(detail.lyric.lastAttempt) : 'never'}</span>
        <span>next retry: {detail.nextRetry ? moment(detail.nextRetry) : 'not scheduled'}</span>
      </div>
      <Trace detail={detail}/>
    </div>);
}
function Trace({ detail }: {
    detail: Inspection;
}) {
    const attempts = detail.attempts ?? [];
    if (!attempts.length) {
        return (<>
        
        <p className="trace-none">
          This lyric was resolved before Lydarr kept a trace of its queries.
        </p>
        <p className="trace-none">
          It is old, not broken — the next retry will record one.
        </p>
      </>);
    }
    return (<div className="trace">
      {attempts.map((attempt, index) => (<div className={`trace-row is-${attempt.verdict}`} key={index}>
          <span className="trace-stage mono">{attempt.stage}</span>
          <span className="trace-detail mono">{attempt.detail}</span>
        </div>))}
    </div>);
}
type Moment = (value: string | null | undefined) => string;
const PROFILE_LABEL: Record<string, string> = {
    hi_res: 'Hi-Res',
    studio: 'Studio',
    cd: 'CD quality',
};
function fileRows(detail: Inspection, moment: Moment): Row[] {
    const file = detail.file;
    return [
        ...(file.folder
            ? ([['folder', file.folder]] as Row[])
            : ([
                ['artist folder', file.artistFolder],
                ['album folder', file.albumFolder],
                ...(file.mediaFolder ? [['media folder', file.mediaFolder]] : []),
            ] as Row[])),
        ['filename', file.fileName],
        ['size', file.bytes ? `${(Number(file.bytes) / 1048576).toFixed(1)} MB` : null],
        [
            'format',
            [
                file.format && String(file.format).toUpperCase(),
                file.bitDepth && `${file.bitDepth} bit`,
                file.sampleRate && `${khz(Number(file.sampleRate))} kHz`,
                file.profile && PROFILE_LABEL[String(file.profile)],
            ]
                .filter(Boolean)
                .join(' · '),
        ],
        file.lowBitrate
            ? ([
                'bitrate',
                `${Math.round(Number(file.bitrate) / 1000)} kbps`,
                'err',
            ] as Row)
            : ['bitrate', file.bitrate ? `${Math.round(Number(file.bitrate) / 1000)} kbps` : null],
        ['audio hash', file.audioHash],
        ['file date', file.mtime ? moment(new Date(Number(file.mtime) * 1000).toISOString()) : null],
    ];
}
function durationRows(detail: Inspection): [
    string,
    unknown
][] {
    const file = detail.track.duration;
    const lidarr = detail.lidarr.duration as number | null;
    const diff = file !== null && lidarr ? lidarr - file : null;
    return [
        ['file', file !== null ? `${stamp(file)} (${Math.round(file)} s) — authoritative` : null],
        ['Lidarr', lidarr ? `${stamp(lidarr)} (${Math.round(lidarr)} s)` : null],
        ['difference', diff === null ? null : `${diff > 0 ? '+' : ''}${Math.round(diff)} s`],
        ['tolerance', '±2 s — LRCLIB’s own window'],
        ['queried with', file !== null ? `${Math.round(file)} s to LRCLIB` : null],
    ];
}
const PLACEMENT: Record<string, [
    string,
    'err' | undefined,
    string
]> = {
    beside: [
        'matches the audio file',
        undefined,
        'Same folder and same name as the audio file — where players look for it.',
    ],
    elsewhere: [
        'wrong folder',
        'err',
        'Players look for the .lrc in the same folder as the audio file, so this one will not be found.',
    ],
    renamed: [
        'name differs',
        'err',
        'Players look for a .lrc named like the audio file, so this one will not be found.',
    ],
};
function entradaDeLrclib(lyric: Inspection['lyric']): Row[] {
    if (!lyric.lrclibId || !lyric.lrclibUrl)
        return [];
    const filas: Row[] = [
        [
            'lrclib id',
            <a key="lrclib" href={lyric.lrclibUrl} target="_blank" rel="noopener noreferrer" title="Open this exact entry on the LRCLIB server that gave it">
        {lyric.lrclibId} ↗
      </a>,
        ],
    ];
    if (lyric.lrclibServer)
        filas.push(['from', lyric.lrclibServer]);
    return filas;
}
function lyricRows(detail: Inspection, moment: Moment): Row[] {
    const lyric = detail.lyric;
    if (!lyric.present) {
        return [
            ['source', lyric.source],
            ['state', lyric.state],
            ...entradaDeLrclib(lyric),
            ['queries so far', lyric.attempts ?? 0],
            ['last attempt', lyric.lastAttempt ? moment(lyric.lastAttempt) : 'never'],
            ['file path', 'none on disk'],
        ];
    }
    const [texto, tono, detalle] = enTabla(PLACEMENT, String(lyric.placement)) ?? ['—', undefined, ''];
    return [
        ['source', lyric.source],
        ['state', lyric.state],
        ['matched by', (lyric.matchedBy ?? '').replace(/ — [^—]+ — [^—]+$/, '') || null],
        ...entradaDeLrclib(lyric),
        ['written', lyric.written ? moment(lyric.written) : null],
        [
            'written by',
            lyric.writtenBy
                ? `${lyric.writtenBy} ${lyric.writtenByVersion ?? ''}`
                : 'no signature',
        ],
        ['file path', texto, tono, detalle],
        ['filename', lyric.path ? String(lyric.path).split('/').pop() : null],
        ['size', lyric.bytes ? `${lyric.bytes} bytes` : null],
        ['encoding', [lyric.encoding, lyric.lineEndings].filter(Boolean).join(' · ') || null],
    ];
}
function summary(detail: Inspection): string {
    if (!detail.lyric.present)
        return 'nothing on disk for this file';
    const lines = detail.lyric.lines ?? [];
    const timed = lines.filter((line) => line.t !== null);
    if (!timed.length)
        return `${lines.length} lines · no timestamps`;
    const last = timed[timed.length - 1].t ?? 0;
    return `${lines.length} lines · last ${stamp(last)}`;
}
const SIN_HALLAZGO = new Set(['not_found', 'review', 'medley']);
function conAlias(detail: Inspection): boolean {
    const estado = detail.track.state;
    return Boolean(detail.tags.artist) && (estado === null || SIN_HALLAZGO.has(estado));
}
function BuscarOtraVez({ fileId, onDone }: {
    fileId: number;
    onDone: () => void;
}) {
    const papelera = useRecycleBin();
    const [busy, setBusy] = useState(false);
    const [permiso, setPermiso] = useState<SearchAgain | null>(null);
    const [resultado, setResultado] = useState<string | null>(null);
    const { run, failure } = useAction<SearchAgain>();
    const buscar = async (reemplazar: boolean) => {
        setBusy(true);
        setResultado(null);
        const r = await run(async () => ((await api.post(`/api/v1/files/${fileId}/search-lyric`, {
            replace_manual: reemplazar,
        })) ?? {}) as SearchAgain, 'search');
        setBusy(false);
        if (r === undefined)
            return;
        if (!reemplazar && needsPermission(r)) {
            setPermiso(r);
            return;
        }
        setPermiso(null);
        setResultado(searchAgainText(r));
        onDone();
    };
    if (failure)
        return <span className="inspector-failure">{failure}</span>;
    if (permiso) {
        return (<>
        <span className="inspector-confirm mono">{permissionText(permiso, papelera)}</span>
        <button className="btn" onClick={() => setPermiso(null)}>
          Cancel
        </button>
        <button className="btn" disabled={busy} onClick={() => buscar(true)}>
          {busy ? 'Searching…' : 'Replace mine'}
        </button>
      </>);
    }
    return (<>
      {resultado && <span className="inspector-confirm mono">{resultado}</span>}
      <button className="btn" disabled={busy} onClick={() => buscar(false)}>
        {busy ? 'Searching…' : 'Search again'}
      </button>
    </>);
}

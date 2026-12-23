import { KeyValue } from '../components/KeyValue';
import { useState } from 'react';
import { api } from '../api/client';
import { useQuery } from '../api/hooks';
import type { Page, Settings } from '../api/types';
import { ChooseAnother } from '../components/ChooseAnother';
import { LyricPreview } from '../components/LyricPreview';
import { MiniPlayer } from '../components/MiniPlayer';
import { PageTabs, type PageTab } from '../components/PageTabs';
import { Pager } from '../components/Pager';
import { Placeholder } from '../components/Placeholder';
import { StatusChip, statusLabel } from '../components/StatusChip';
import { useDiferido } from '../hooks/useDiferido';
import { useMoment } from '../hooks/useMoment';
import { ErrorPanel } from '../components/ErrorPanel';
import { useAction } from '../hooks/useAction';
import { useRecycleBin } from '../hooks/useRecycleBin';
import { goesAway } from '../components/papelera';
import { countOf } from '../services/cifras';
import { normalizar } from '../services/filtro';
import { enTabla } from '../services/tabla';
import { qualityLong } from '../services/calidadAudio';
import { clock } from '../components/marcas';
import { REASON_TAGS } from '../components/motivosLrc';
interface ReviewFile {
    id: number;
    path: string;
    duration_s: number | null;
    audio_hash: string | null;
    codec: string | null;
    bitrate: number | null;
    sample_rate: number | null;
    bit_depth: number | null;
}
interface ReviewCase {
    id: number;
    artist: string;
    title: string;
    album: string | null;
    duration_s: number | null;
    status: string;
    kind: string;
    source: string | null;
    original_artist: string | null;
    lrclib_id: number | null;
    lrclib_duration_s: number | null;
    provenance_doubt?: string[] | null;
    checked_at: string | null;
    attempts: number;
    files: ReviewFile[];
}
interface MisalignedPage {
    total: number;
    limit: number;
    offset: number;
    items: MisalignedPair[];
}
interface MisalignedPair {
    file_id: number;
    file_duration_s: number | null;
    lyrics_id: number;
    duration_gap_s: number;
    artist: string;
    title: string;
    lyrics_duration_s: number;
}
interface ReviewQueue extends Page<ReviewCase> {
    by_kind?: Record<string, number>;
}
const TAB_ORDER = [
    'review',
    'provenance_doubt',
    'synced_available',
    'possible_instrumental',
    'medley',
    'other_version',
    'ends_early',
    'work_ambiguous',
    'no_work',
];
const TAB_HINT: Record<string, string> = {
    all: 'Every case',
    review: 'Found by a search Lydarr does not trust enough to write',
    possible_instrumental: 'LRCLIB has an empty entry',
    medley: 'Several songs in one track',
    other_version: 'Synced lyric from a version of another length',
    synced_available: 'LRCLIB has a synced version of a plain lyric you made',
    provenance_doubt: 'A lyric file signed as yours that does not fit its track',
};
function tabHint(kind: string, corte: unknown): string | undefined {
    if (kind !== 'ends_early')
        return TAB_HINT[kind];
    return typeof corte === 'number'
        ? `Last line before ${corte}% of the audio`
        : 'Last line well before the end of the audio';
}
const TODA_LA_PESTANA = Number.MAX_SAFE_INTEGER;
function agrupar(items: ReviewCase[]): {
    artist: string;
    items: ReviewCase[];
}[] {
    const porArtista = new Map<string, {
        artist: string;
        items: ReviewCase[];
    }>();
    for (const item of items) {
        const clave = normalizar(item.artist);
        const grupo = porArtista.get(clave) ?? { artist: item.artist, items: [] };
        grupo.items.push(item);
        porArtista.set(clave, grupo);
    }
    const grupos = [...porArtista.values()].sort((a, b) => b.items.length - a.items.length || a.artist.localeCompare(b.artist));
    for (const grupo of grupos) {
        grupo.items.sort((a, b) => (a.checked_at ?? '').localeCompare(b.checked_at ?? ''));
    }
    return grupos;
}
const EVIDENCE_LABEL: Record<string, string> = {
    review: 'LRCLIB response',
    other_version: 'Stored lyric',
    ends_early: 'Stored lyric',
    synced_available: 'Your lyric',
    provenance_doubt: 'Recovered lyric',
    possible_instrumental: 'What would resolve it',
    medley: 'Suggested search title',
    work_ambiguous: 'Candidate works',
    no_work: 'Candidate works',
};
interface Decision {
    value: string;
    label: string;
    primary?: boolean;
    consequence: string | ((papelera: boolean) => string);
}
function consequenceOf(decision: Decision | undefined, papelera: boolean): string | undefined {
    const c = decision?.consequence;
    return typeof c === 'function' ? c(papelera) : c;
}
const ACTIONS = {
    accept: {
        value: 'accept',
        label: 'Accept this lyric',
        consequence: (papelera: boolean) => `It is written to disk. Any existing .lrc ${goesAway(papelera)} first.`,
    },
    reject: {
        value: 'reject',
        label: 'None of these',
        consequence: 'This candidate is never offered again, and the case leaves the queue.',
    },
    instrumental: {
        value: 'instrumental',
        label: 'It is instrumental',
        consequence: (papelera: boolean) => `Settled for good. It is never retried again, and any lyric file ${goesAway(papelera)}.`,
    },
    not_a_cover: {
        value: 'not_a_cover',
        label: 'It is an original',
        consequence: 'It stops being searched through works.',
    },
    search_now: {
        value: 'search_now',
        label: 'Search now',
        consequence: 'Asks LRCLIB again right now, instead of waiting for the next retry.',
    },
    choose: {
        value: 'choose',
        label: 'Choose another…',
        consequence: 'Lists what LRCLIB has for this track now, so you can pick a different one.',
    },
    keep: {
        value: 'keep',
        label: 'Keep it',
        consequence: 'The synced lyric stays as it is, and it does not come back here.',
    },
    use_plain: {
        value: 'use_plain',
        label: 'Use the plain one',
        consequence: (papelera: boolean) => `The timestamps go: the .lrc ${goesAway(papelera)} and the text is written to a .txt.`,
    },
    remove: {
        value: 'remove',
        label: 'Remove this lyric',
        consequence: (papelera: boolean) => `It is not the right one: the lyric file ${goesAway(papelera)}, this candidate is never offered again, and the next retry looks for another.`,
    },
    use_synced: {
        value: 'use_synced',
        label: 'Use the synced one',
        consequence: (papelera: boolean) => `It is written as a .lrc and your plain file ${goesAway(papelera)}. Your text stays in Lydarr.`,
    },
    keep_mine: {
        value: 'keep_mine',
        label: 'Keep mine',
        consequence: 'Your plain lyric stays, and Lydarr never offers a synced one for it again.',
    },
    its_mine: {
        value: 'its_mine',
        label: 'It’s mine',
        consequence: 'It stays yours and protected, and this is settled. If the file changes later, Lydarr checks it against the track again.',
    },
    not_mine: {
        value: 'not_mine',
        label: 'Not mine',
        consequence: 'It is no longer protected. If it is another song, Lydarr drops it and searches the track again; if it is only timed for another version, it stays as a recovered lyric that may be replaced.',
    },
    pending: {
        value: 'pending',
        label: 'Leave it pending',
        consequence: 'Nothing changes. It stays in the queue for later.',
    },
} satisfies Record<string, Decision>;
const con = (accion: Decision, primary = false): Decision => ({ ...accion, primary });
const EXPLANATIONS: Record<string, {
    label: string;
    why: string[];
    decisions: Decision[];
}> = {
    review: {
        label: 'Needs review',
        why: [
            'A candidate was found, but not by a search Lydarr trusts enough to write on its own.',
            'Searching by title alone has an 87% measured error rate, so its results only ever reach this queue — accepting is a human decision, not an automatic one.',
        ],
        decisions: [
            con(ACTIONS.accept, true),
            con(ACTIONS.choose),
            con(ACTIONS.instrumental),
            con(ACTIONS.reject),
            con(ACTIONS.pending),
        ],
    },
    other_version: {
        label: 'Synced from another version',
        why: [
            'This synced lyric was timed for a recording of a different length — its LRCLIB entry lasts another length, or its last line comes after your file ends.',
            'LRCLIB has no synced lyric that fits your file, so its timestamps may drift. Listen to it and decide.',
        ],
        decisions: [
            con(ACTIONS.keep, true),
            con(ACTIONS.use_plain),
            con(ACTIONS.choose),
            con(ACTIONS.remove),
            con(ACTIONS.pending),
        ],
    },
    ends_early: {
        label: 'Ends early',
        why: [
            'The last sung line of this synced lyric comes early in your file, and the rest has no lyric at all.',
            'That can be a lyric from a shorter version, or a mix with a long instrumental ending: no length tells them apart. Listen to it and decide.',
        ],
        decisions: [
            con(ACTIONS.keep, true),
            con(ACTIONS.use_plain),
            con(ACTIONS.choose),
            con(ACTIONS.remove),
            con(ACTIONS.pending),
        ],
    },
    synced_available: {
        label: 'Synced version available',
        why: [
            'You made this plain lyric — in Lydarr or with another editor — so Lydarr never replaces it on its own.',
            'LRCLIB now has a synced lyric that fits your file. The preview shows it: listen to it and decide. Either way, it is settled.',
        ],
        decisions: [con(ACTIONS.use_synced, true), con(ACTIONS.keep_mine), con(ACTIONS.pending)],
    },
    provenance_doubt: {
        label: 'Signed as yours',
        why: [
            'Lydarr recovered this lyric from the file on disk, which is marked as one you made in Lydarr — so it came back protected.',
            'But it does not fit this track, and anyone can write that mark. Until you say whether it is yours, it stays protected.',
        ],
        decisions: [con(ACTIONS.its_mine, true), con(ACTIONS.not_mine), con(ACTIONS.pending)],
    },
    possible_instrumental: {
        label: 'Possibly instrumental',
        why: [
            'LRCLIB has an entry for this track, but it carries no lyrics and no instrumental flag either.',
            'That is an incomplete record, not a confirmed instrumental — which is why it keeps being retried instead of being settled.',
        ],
        decisions: [con(ACTIONS.instrumental, true), con(ACTIONS.search_now), con(ACTIONS.pending)],
    },
    medley: {
        label: 'Medley',
        why: [
            'The title looks like a medley, and no source holds a medley as a single piece.',
            'Lydarr only calls it a medley after the whole search ran: stopping at the title would leave unresolved the medleys LRCLIB does have.',
        ],
        decisions: [
            con(ACTIONS.search_now),
            con(ACTIONS.choose),
            con(ACTIONS.instrumental),
            con(ACTIONS.pending),
        ],
    },
    work_ambiguous: {
        label: 'Ambiguous work',
        why: [
            'More than one MusicBrainz work matches, and picking the wrong one would attach a different song’s lyric.',
            'Cover resolution is a later version, so for now this only records that the ambiguity exists.',
        ],
        decisions: [con(ACTIONS.not_a_cover, true), con(ACTIONS.pending)],
    },
    no_work: {
        label: 'No work found',
        why: [
            'MusicBrainz has no work linked to this recording, so there is nothing to resolve a cover through.',
            'This is a gap in the community data, not a problem with your library — nothing here can fix it.',
        ],
        decisions: [con(ACTIONS.not_a_cover, true), con(ACTIONS.pending)],
    },
};
const FALLBACK: {
    label: string;
    why: string[];
    decisions: Decision[];
} = {
    label: 'Needs a decision',
    why: ['Lydarr could not settle this one on its own.'],
    decisions: [con(ACTIONS.search_now), con(ACTIONS.pending)],
};
export function Review() {
    const moment = useMoment();
    const papelera = useRecycleBin();
    const ajustes = useQuery<Settings>('/api/v1/settings');
    const [offset, setOffset] = useState(0);
    const [tab, setTab] = useState('review');
    const [filtro, setFiltro] = useState('');
    const buscado = useDiferido(filtro.trim());
    const queue = useQuery<ReviewQueue>('/api/v1/review', {
        offset,
        limit: TODA_LA_PESTANA,
        kind: tab === 'all' ? undefined : tab,
        q: buscado || undefined,
    });
    const [offsetPares, setOffsetPares] = useState(0);
    const pares = useQuery<MisalignedPage>('/api/v1/review/misaligned', {
        offset: offsetPares,
    });
    const [selected, setSelected] = useState<number | null>(null);
    const [desplegados, setDesplegados] = useState<string[] | null>(null);
    const { run, busy, failure } = useAction();
    const [aviso, setAviso] = useState<{
        texto: string;
        cuando: string;
    } | null>(null);
    const [encima, setEncima] = useState<string | null>(null);
    const [eligiendo, setEligiendo] = useState(false);
    const [suena, setSuena] = useState<number | null>(null);
    const abierto = selected ?? agrupar(queue.data?.items ?? []).flatMap((g) => g.items)[0]?.id;
    const contenido = useQuery<{
        synced: string | null;
        plain: string | null;
        synced_offer?: string | null;
    }>(abierto === undefined ? null : `/api/v1/lyrics/${abierto}`);
    if (!queue.data)
        return <Placeholder query={queue} empty=""/>;
    const misaligned = pares.data ?? null;
    const porTipo = queue.data.by_kind ?? {};
    const enCola = Object.values(porTipo).reduce((suma, n) => suma + n, 0);
    if (enCola === 0 && !misaligned?.total) {
        return (<div className="placeholder">
        Nothing needs a decision. Cases land here when Lydarr cannot settle them on its own —
        an incomplete LRCLIB entry, a medley, or a candidate found by a search that is not
        trustworthy enough to write automatically.
      </div>);
    }
    if (enCola === 0) {
        return <MisalignedCard misaligned={misaligned} onOffset={setOffsetPares}/>;
    }
    const grupos = agrupar(queue.data.items);
    const visibles = grupos.flatMap((g) => g.items);
    const active = visibles.find((item) => item.id === selected) ?? visibles[0];
    const audible = active?.files[0];
    const reproductor = audible && (<MiniPlayer key={audible.id} fileId={audible.id} duration={audible.duration_s} onTime={setSuena}/>);
    const tipos = [
        ...TAB_ORDER,
        ...Object.keys(porTipo).filter((kind) => !TAB_ORDER.includes(kind)),
    ].filter((kind) => kind === 'review' || (porTipo[kind] ?? 0) > 0);
    const pestanas: PageTab[] = ['all', ...tipos].map((kind) => ({
        key: kind,
        label: kind === 'all' ? 'All' : statusLabel(kind),
        title: tabHint(kind, ajustes.data?.lyrics_ends_early_pct),
        extra: (<span className="page-tab-count mono">
        {kind === 'all' ? enCola : (porTipo[kind] ?? 0)}
      </span>),
    }));
    function elegirPestana(kind: string) {
        setTab(kind);
        setOffset(0);
        setSelected(null);
        setDesplegados(null);
    }
    function filtrar(texto: string) {
        setFiltro(texto);
        setOffset(0);
        setDesplegados(null);
    }
    const abiertos = desplegados ?? (buscado ? grupos.map((g) => g.artist) : active ? [active.artist] : []);
    function alternar(artist: string) {
        setDesplegados(abiertos.includes(artist) ? abiertos.filter((a) => a !== artist) : [...abiertos, artist]);
    }
    async function resolve(decision: string) {
        if (!active)
            return;
        if (decision === ACTIONS.choose.value) {
            setEligiendo(true);
            return;
        }
        if (decision === ACTIONS.pending.value) {
            const indice = visibles.findIndex((item) => item.id === active.id);
            setSelected(visibles[indice + 1]?.id ?? visibles[0]?.id ?? null);
            return;
        }
        await run(async () => {
            const respuesta = await api.post<{
                search?: {
                    written?: number;
                };
            }>(`/api/v1/review/${active.id}`, { decision });
            if (decision === ACTIONS.search_now.value) {
                const escritas = respuesta?.search?.written ?? 0;
                setAviso({
                    texto: escritas > 0
                        ? `${countOf(escritas, 'lyric file')} written.`
                        : 'LRCLIB had nothing new for this case.',
                    cuando: new Date().toISOString(),
                });
            }
            else {
                setAviso(null);
            }
            setSelected(null);
            queue.reload();
        });
    }
    const explanation = (active && enTabla(EXPLANATIONS, active.kind)) ?? FALLBACK;
    return (<>
    <PageTabs label="Review by type" tabs={pestanas} active={tab} onSelect={elegirPestana}/>
    <div className="review-layout">
      <div className="card review-queue">
        <div className="card-head review-queue-head">
          <span className="label">
            {countOf(queue.data.total, 'case')} · by artist
          </span>
          <input className="input" type="search" value={filtro} onChange={(event) => filtrar(event.target.value)} placeholder="Filter by artist or title" aria-label="Filter the queue by artist or title" spellCheck={false}/>
        </div>
        <div className="review-queue-list">
          {grupos.map((grupo) => {
            const abierto = abiertos.includes(grupo.artist);
            return (<div key={grupo.artist}>
                
                <button type="button" className="review-group" onClick={() => alternar(grupo.artist)} aria-expanded={abierto}>
                  <span className="review-group-caret mono">{abierto ? '▾' : '▸'}</span>
                  <span className="review-group-name">{grupo.artist}</span>
                  <span className="review-group-count mono">{grupo.items.length}</span>
                </button>
                {abierto &&
                    grupo.items.map((item) => (<button key={item.id} className={`review-item${item.id === active?.id ? ' is-active' : ''}`} onClick={() => setSelected(item.id)}>
                      <div className="review-item-head">
                        <div className="review-item-title">{item.title}</div>
                        
                        <span className="review-item-age mono">{moment(item.checked_at)}</span>
                      </div>
                      <div className="review-item-meta mono">
                        
                        {tab === 'all' && <StatusChip status={item.kind}/>}
                        <span>{item.album ?? '—'}</span>
                      </div>
                    </button>))}
              </div>);
        })}
          {grupos.length === 0 && (<div className="placeholder">
              {buscado ? 'Nothing matches the filter.' : 'Nothing of this kind to review.'}
            </div>)}
        </div>
        
        <Pager offset={offset} limit={queue.data.limit} total={queue.data.total} onOffset={setOffset}/>
        
        <div className="review-queue-note mono">
          A <strong>work</strong> is the song itself, apart from whoever recorded it. That
          is how a cover&apos;s lyric is found — through the original. Lydarr does not
          read works yet.
        </div>
      </div>

      {active && (<div className="card review-panel">
        <div className="review-panel-head">
          <StatusChip status={active.kind}/>
          <span className="review-case mono">
            
            lyric #{active.id} · last checked {moment(active.checked_at)}
          </span>
          <h2 className="review-title">{active.title}</h2>
          
          {explanation.why.map((linea) => (<p className="review-why" key={linea}>
              {linea}
            </p>))}
          
          {active.provenance_doubt && active.provenance_doubt.length > 0 && (<p className="review-why">
              What does not fit:{' '}
              {active.provenance_doubt
                    .map((motivo) => enTabla(REASON_TAGS, motivo) ?? 'a check it failed')
                    .join(', ')}
              .
            </p>)}
        </div>

        <div className="review-columns">
          <div className="review-column">
            
            <div className="label">Music Track</div>
            {active.files.length === 0 && (<div className="review-empty mono">No file is linked to this lyric.</div>)}
            {active.files.map((file) => (<div key={file.id}>
                
                <KeyValue family="review" label="path" value={folderOf(file.path)}/>
                <KeyValue family="review" label="file" value={fileNameOf(file.path)}/>
                <KeyValue family="review" label="duration" value={clock(file.duration_s)}/>
                <KeyValue family="review" label="quality" value={quality(file)}/>
                <KeyValue family="review" label="hash" value={file.audio_hash ?? '—'}/>
              </div>))}
          </div>

          <div className="review-column">
            <div className="label">{enTabla(EVIDENCE_LABEL, active.kind) ?? 'Lyric record'}</div>
            <KeyValue family="review" label="artist" value={active.artist}/>
            <KeyValue family="review" label="title" value={active.title}/>
            <KeyValue family="review" label="album" value={active.album ?? '—'}/>
            <KeyValue family="review" label="duration" value={clock(active.duration_s)}/>
            <KeyValue family="review" label="source" value={active.source ?? '—'}/>
            <KeyValue family="review" label="lrclib id" value={active.lrclib_id ? String(active.lrclib_id) : '—'}/>
            {active.lrclib_duration_s != null && (<KeyValue family="review" label="lrclib length" value={clock(active.lrclib_duration_s)}/>)}
            {active.original_artist && (<KeyValue family="review" label="original by" value={active.original_artist}/>)}
          </div>
        </div>

        
        {!(contenido.data?.synced_offer || contenido.data?.synced || contenido.data?.plain) &&
                reproductor}
        <LyricPreview text={contenido.data?.synced_offer ||
                contenido.data?.synced ||
                contenido.data?.plain ||
                null} synced={Boolean(contenido.data?.synced_offer || contenido.data?.synced)} limit={active.files[0]?.duration_s ?? active.duration_s} at={suena}>
          {reproductor}
          <DondeAcaba kind={active.kind} synced={contenido.data?.synced ?? null} audio={active.files[0]?.duration_s ?? active.duration_s}/>
        </LyricPreview>

        {aviso && (<div className="review-result mono">
            <span className="review-result-head">Search now · {moment(aviso.cuando)}</span>
            <span>{aviso.texto}</span>
          </div>)}

        <ErrorPanel error={failure}/>

        <div className="card-foot review-actions">
          {explanation.decisions.map((decision) => (<button key={decision.value} className={`btn${decision.primary ? ' btn-primary' : ''}`} disabled={busy} onClick={() => resolve(decision.value)} onMouseEnter={() => setEncima(decision.value)} onMouseLeave={() => setEncima(null)} onFocus={() => setEncima(decision.value)} onBlur={() => setEncima(null)} title={consequenceOf(decision, papelera)}>
              {decision.label}
            </button>))}
          <div className="toolbar-spacer"/>
          
          <span className="review-consequence mono">
            {consequenceOf(explanation.decisions.find((d) => d.value === encima) ?? explanation.decisions[0], papelera)}
          </span>
        </div>
      </div>)}
    </div>
    <MisalignedCard misaligned={misaligned} onOffset={setOffsetPares}/>
    {eligiendo && active && (<ChooseAnother lyricsId={active.id} inUse={contenido.data} fileId={audible?.id} onClose={() => setEligiendo(false)} onChosen={() => {
                setEligiendo(false);
                setAviso(null);
                setSelected(null);
                queue.reload();
            }}/>)}
    </>);
}
function DondeAcaba({ kind, synced, audio, }: {
    kind: string;
    synced: string | null;
    audio: number | null;
}) {
    if ((kind !== 'other_version' && kind !== 'ends_early') || !synced || !audio)
        return null;
    const cantadas = synced
        .split(/\r\n|\r|\n/)
        .map((linea) => /^\[(\d{1,3}):(\d{2}(?:[.:]\d{1,3})?)\]\s*(.*)$/.exec(linea))
        .filter((m): m is RegExpExecArray => m !== null && m[3].trim() !== '')
        .map((m) => Number(m[1]) * 60 + Number(m[2].replace(':', '.')));
    if (cantadas.length === 0)
        return null;
    const ultima = Math.max(...cantadas);
    const texto = ultima > audio
        ? `Last line at ${clock(ultima)} · your audio ends at ${clock(audio)}`
        : kind === 'ends_early'
            ? `Last line at ${clock(ultima)} · the audio continues ${clock(audio - ultima)} after it`
            : `Last line at ${clock(ultima)} · your audio runs to ${clock(audio)}`;
    return <div className="review-lrc-tail mono">{texto}</div>;
}
function MisalignedCard({ misaligned, onOffset, }: {
    misaligned: MisalignedPage | null;
    onOffset: (offset: number) => void;
}) {
    if (!misaligned || misaligned.items.length === 0)
        return null;
    const pairs = misaligned.items;
    return (<div className="card">
      <div className="card-head label">
        {countOf(misaligned.total, 'inherited lyric')} to check
      </div>
      <p className="card-note">
        These files took the lyric of another version of the same track, because LRCLIB had
        nothing for their own duration. Nothing was lost — the lyric is here, and if it is
        evenly shifted it takes one global offset to fix.
      </p>
      {pairs.map((pair) => (<div key={pair.file_id} className="review-row">
          <span className="review-key mono">
            {pair.artist} — {pair.title}
          </span>
          <span className="review-value mono">
            {gapText(pair.duration_gap_s)} · file {clock(pair.file_duration_s)} · lyric{' '}
            {clock(pair.lyrics_duration_s)}
          </span>
        </div>))}
      <Pager offset={misaligned.offset} limit={misaligned.limit} total={misaligned.total} onOffset={onOffset}/>
    </div>);
}
function gapText(gap: number): string {
    const size = Math.abs(gap).toFixed(1);
    return gap < 0 ? `lyric is ${size} s shorter` : `lyric is ${size} s longer`;
}
function folderOf(path: string): string {
    const corte = path.lastIndexOf('/');
    return corte <= 0 ? path : path.slice(0, corte);
}
function fileNameOf(path: string): string {
    return path.slice(path.lastIndexOf('/') + 1);
}
function quality(file: ReviewFile): string {
    return qualityLong(file);
}

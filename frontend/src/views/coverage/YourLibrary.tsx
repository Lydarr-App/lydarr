import { WorldLabel } from '../../components/WorldLabel';
import { useCallback, useState } from 'react';
import { useQuery } from '../../api/hooks';
import { BarRows, Legend, StackBar, type Segment } from '../../components/CoverageBars';
import type { DeltaCard } from '../../components/PanelDeltas';
import { PanelDeltas } from '../../components/PanelDeltas';
import type { Freshness } from '../../components/PanelFreshness';
import { PagedModal } from '../../components/PagedModal';
import { useRelativeMoment } from '../../hooks/useMoment';
import { useReloadWhenDone } from '../../hooks/useReloadWhenDone';
import { COVERAGE_LOCKS } from '../../hooks/useRunningTasks';
import { humanSize } from '../../services/tamano';
import { countOf, formatCount } from '../../services/cifras';
const f = (n: number) => formatCount(n);
const pct = (n: number, d: number) => (d ? `${((n / d) * 100).toFixed(1)}%` : '—');
export interface LibraryTotals {
    catalogued: number;
    on_disk: number;
    missing: number;
    files_by_world: {
        lidarr: number;
        own: number;
        loose: number;
    };
}
interface Completeness {
    albums: number;
    complete: number;
    some_tracks: number;
    none_yet: number;
}
interface Followed {
    tracks_on_disk: number;
    followed_tracks_on_disk: number;
    not_followed: Record<'album' | 'artist' | 'neither', {
        albums: number;
        tracks_on_disk: number;
    }>;
    not_followed_albums: number;
}
interface Card {
    now: number | null;
    change: number | null;
    series: (number | null)[];
    counted_differently_before?: string;
}
interface LibraryStats {
    completeness: Completeness;
    followed: Followed;
    by_genre: {
        items: {
            genre: string;
            artists: number;
            tracks_on_disk: number;
        }[];
        artists_without_genre: number;
    };
    by_decade: {
        items: {
            decade: number | null;
            albums: number;
            lidarr_tracks: number;
            own_tracks: number;
        }[];
        own_year_not_read_yet: number;
    };
    imported_per_month: {
        items: {
            month: string;
            files: number;
            with_lyrics: number;
            instrumental: number;
        }[];
    };
    since_previous: {
        against: string;
        cards: Record<string, Card>;
    } | null;
}
interface ReleaseTypes {
    items: {
        release_type: string;
        files: number;
    }[];
    uncataloged_by_world: {
        own: number;
        loose: number;
    };
}
interface DiskRoot {
    path: string;
    own: boolean;
    unavailable: string | null;
    lidarr: {
        free: number | null;
        total: number | null;
        same_disk: boolean;
    } | null;
}
interface DiskSpace {
    timed_out: boolean;
    audited: boolean;
    disks: {
        free: number;
        total: number;
        roots: DiskRoot[];
        music_lidarr: number;
        music_own: number;
    }[];
    unavailable: DiskRoot[];
    music_by_world: {
        lidarr: number;
        own: number;
    };
}
const GENEROS_A_LA_VISTA = 5;
export function YourLibrary({ library, freshness, onNeedsYou, }: {
    library: LibraryTotals;
    freshness: Freshness;
    onNeedsYou: () => void;
}) {
    const stats = useQuery<LibraryStats>('/api/v1/coverage/library');
    const tipos = useQuery<ReleaseTypes>('/api/v1/coverage/by-release-type');
    const disco = useQuery<DiskSpace>('/api/v1/coverage/disk-space');
    const { reload: r1 } = stats;
    const { reload: r2 } = tipos;
    const { reload: r3 } = disco;
    const recargar = useCallback(() => (r1(), r2(), r3()), [r1, r2, r3]);
    useReloadWhenDone(COVERAGE_LOCKS, recargar);
    const hace = useRelativeMoment();
    const [modal, setModal] = useState(false);
    const fuente = {
        lidarr: `From Lidarr's catalogue · last sync ${hace(freshness.sync.at)}`,
        files: `Read from the files · last scan ${hace(freshness.disk_scan.at)}`,
        snapshots: 'From the daily snapshots',
    };
    const mundos = library.files_by_world;
    const enDisco = mundos.lidarr + mundos.own + mundos.loose;
    const cabecera: Segment[] = [
        { n: mundos.lidarr, bg: 'var(--cov-lidarr)', label: 'from Lidarr' },
        { n: mundos.own, bg: 'var(--cov-own)', label: 'your own collection' },
    ];
    return (<>
      <section className="pan-section quaver">
        <div className="pan-section-head">
          <span className="pan-section-title">Your library</span>
          <span className="pan-section-note">the whole disk, then each world on its own</span>
        </div>
        <div className="cov-body cov-body-wide">
          <div className="cov-body" style={{ padding: 0, gap: 8 }}>
            <div className="cov-hero">
              <span className="cov-hero-n" title={fuente.files}>
                {f(enDisco)}
              </span>
              <span className="cov-hero-label">tracks on your disk</span>
            </div>
            <StackBar segments={cabecera}/>
            <Legend segments={cabecera}/>
            {mundos.loose > 0 && (<div className="cov-note">
                The other <span className="mono">{f(mundos.loose)}</span> are in Lidarr's
                folders and not matched to any album:{' '}
                <a href="#needs" onClick={(e) => (e.preventDefault(), onNeedsYou())}>
                  Needs you →
                </a>
              </div>)}
          </div>
          <div className="cov-worlds">
            <div className="cov-world">
              <span className="pan-headline-label">LIDARR</span>
              <div className="cov-hero">
                <span className="cov-world-n is-lidarr" title={fuente.lidarr}>
                  {pct(library.on_disk, library.catalogued)}
                </span>
                <span className="cov-hero-label is-sm">of its catalogue is on your disk</span>
              </div>
              <StackBar size="mid" segments={[
            { n: library.on_disk, bg: 'var(--cov-lidarr)' },
            { n: library.missing, bg: 'var(--cov-hatch)' },
        ]}/>
              <div className="cov-note">
                <span className="mono">{f(library.on_disk)}</span> of{' '}
                <span className="mono">{f(library.catalogued)}</span> ·{' '}
                <span className="mono">{f(library.missing)}</span> still looking
              </div>
            </div>
            <div className="cov-world">
              <span className="pan-headline-label">YOUR OWN COLLECTION</span>
              <div className="cov-hero">
                <span className="cov-world-n is-own" title={fuente.files}>
                  {f(mundos.own)}
                </span>
                <span className="cov-hero-label is-sm">tracks</span>
              </div>
              <div className="cov-note">
                Kept outside Lidarr, on purpose. Nothing is expected here, so there is
                nothing missing.
              </div>
            </div>
          </div>
        </div>
        <DesdeLaFotoAnterior data={stats.data?.since_previous ?? null}/>
      </section>

      <div className="cov-grid">
        <section className="pan-section quaver">
          <div className="pan-section-head">
            <span className="pan-section-title">By release type</span>
            <span className="pan-section-note">
              tracks on your disk, by what Lidarr says each release is
            </span>
          </div>
          <div className="cov-body">
            <BarRows rows={[
            ...(tipos.data?.items ?? []).map((t) => ({
                label: t.release_type,
                n: t.files,
                bg: 'var(--cov-lidarr)',
                title: fuente.lidarr,
            })),
            {
                label: 'Own collection',
                n: tipos.data?.uncataloged_by_world.own ?? 0,
                bg: 'var(--cov-own)',
                title: fuente.files,
            },
        ]}/>
            {mundos.loose > 0 && (<div className="pan-foot" style={{ marginTop: 0 }}>
                The other <span className="mono">{f(mundos.loose)}</span> have no release
                type: Lidarr has not matched them to any album.{' '}
                <a href="#needs" onClick={(e) => (e.preventDefault(), onNeedsYou())}>
                  Needs you →
                </a>
              </div>)}
          </div>
        </section>

        <PorGenero data={stats.data?.by_genre} fuente={fuente.lidarr}/>

        <AlbumesYArtistas completeness={stats.data?.completeness} followed={stats.data?.followed} fuente={fuente.lidarr} onOpen={() => setModal(true)}/>

        <PorDecada data={stats.data?.by_decade}/>

        <ImportadosPorMes items={stats.data?.imported_per_month.items ?? []}/>

        <EspacioEnDisco data={disco.data ?? undefined} loading={disco.loading}/>
      </div>

      {modal && (<NoVigilados tracks={stats.data
                ? stats.data.followed.tracks_on_disk -
                    stats.data.followed.followed_tracks_on_disk
                : 0} onClose={() => setModal(false)}/>)}
    </>);
}
function DesdeLaFotoAnterior({ data }: {
    data: LibraryStats['since_previous'];
}) {
    if (!data) {
        return (<PanelDeltas cards={[]} note="no earlier snapshot to compare against yet"/>);
    }
    const tarjeta = (clave: string, label: string, color: string, note: string): DeltaCard => {
        const c = data.cards[clave];
        const distinto = c.counted_differently_before;
        return {
            label,
            now: c.now,
            change: distinto ? null : c.change,
            series: c.series,
            color,
            note: distinto
                ? `${note} Snapshots before ${distinto} also counted what Lidarr no longer has, so the change against them is not shown.`
                : note,
        };
    };
    return (<PanelDeltas note={`against ${data.against} · last ${data.cards.artists.series.length} snapshots`} cards={[
            tarjeta('artists', 'Artists', 'var(--ac)', 'In the Lidarr catalogue.'),
            tarjeta('albums', 'Albums', 'var(--ac)', 'With at least one track in the Lidarr catalogue.'),
            tarjeta('tracks_on_disk', 'Tracks on disk', 'var(--ac)', 'Tracks Lidarr catalogues that have their file.'),
            tarjeta('quality_upgrades', 'Quality upgrades', 'var(--ac)', 'Files that arrived in a better quality than the one they replaced, also within the same format.'),
            tarjeta('lyric_upgrades', 'Lyric upgrades', 'var(--ac)', 'Tracks that got a lyric where there was none, or a synced one where there was only plain.'),
            tarjeta('own_collection', 'Own collection', 'var(--warn)', 'Tracks in your own folders, outside Lidarr.'),
        ]}/>);
}
function PorGenero({ data, fuente, }: {
    data: LibraryStats['by_genre'] | undefined;
    fuente: string;
}) {
    const items = data?.items ?? [];
    const vistos = items.slice(0, GENEROS_A_LA_VISTA);
    const resto = items.slice(GENEROS_A_LA_VISTA).reduce((a, i) => a + i.artists, 0);
    const artistas = items.reduce((a, i) => a + i.artists, 0) + (data?.artists_without_genre ?? 0);
    return (<section className="pan-section quaver">
      <div className="pan-section-head">
        <span className="pan-section-title">By genre</span>
        <span className="pan-section-note">artists, by their main genre in MusicBrainz</span>
      </div>
      <div className="cov-body">
        <BarRows rows={[
            ...vistos.map((g) => ({
                label: g.genre,
                n: g.artists,
                bg: 'var(--cov-lidarr)',
                title: `${countOf(g.artists, 'artist')} · ${countOf(g.tracks_on_disk, 'track')} on disk · ${fuente}`,
            })),
            ...(resto ? [{ label: 'Other', n: resto, bg: 'var(--cov-lidarr)' }] : []),
            ...(data?.artists_without_genre
                ? [{ label: 'No genre', n: data.artists_without_genre, bg: 'var(--cov-hatch)' }]
                : []),
        ]}/>
        <div className="pan-foot" style={{ marginTop: 0 }}>
          {countOf(artistas, 'artist')}. One genre each, the first MusicBrainz gives.
        </div>
      </div>
    </section>);
}
function AlbumesYArtistas({ completeness, followed, fuente, onOpen, }: {
    completeness: Completeness | undefined;
    followed: Followed | undefined;
    fuente: string;
    onOpen: () => void;
}) {
    const c = completeness ?? { albums: 0, complete: 0, some_tracks: 0, none_yet: 0 };
    const tramos: Segment[] = [
        { n: c.complete, bg: 'var(--cov-lidarr)', label: 'complete' },
        { n: c.some_tracks, bg: 'var(--cov-partial)', label: 'some tracks' },
        { n: c.none_yet, bg: 'var(--cov-hatch)', label: 'none yet', swatch: 'var(--border-strong)' },
    ];
    const no = followed?.not_followed;
    const noVigiladas = followed ? followed.tracks_on_disk - followed.followed_tracks_on_disk : 0;
    return (<section className="pan-section quaver">
      <div className="pan-section-head">
        <span className="pan-section-title">Albums and artists in Lidarr</span>
        <span className="pan-section-note">
          how complete they are, and what Lidarr keeps following
        </span>
      </div>
      <div className="cov-body">
        <div className="cov-hero">
          <span className="cov-hero-n is-md" title={fuente}>
            {f(c.complete)} of {f(c.albums)}
          </span>
          <span className="cov-hero-label is-sm">albums complete</span>
        </div>
        <StackBar size="tall" segments={tramos}/>
        <Legend segments={tramos}/>
        {followed && no && (<div className="cov-split">
            <div className="cov-hero">
              <span className="cov-hero-n is-sm" title={fuente}>
                {f(followed.followed_tracks_on_disk)} of {f(followed.tracks_on_disk)}
              </span>
              <span className="cov-hero-label is-sm">tracks on disk that Lidarr follows</span>
            </div>
            <StackBar size="thin" segments={[
                {
                    n: followed.followed_tracks_on_disk,
                    bg: 'var(--cov-lidarr)',
                    title: `${f(followed.followed_tracks_on_disk)} followed`,
                },
                {
                    n: noVigiladas,
                    bg: 'var(--cov-lidarr-faint)',
                    title: `${f(noVigiladas)} not followed`,
                },
            ]}/>
            <div className="cov-table3">
              <span className="pan-headline-label">NOT FOLLOWED</span>
              <span className="pan-headline-label is-num">ALBUMS</span>
              <span className="pan-headline-label is-num">TRACKS</span>
              {([
                ['the album', no.album],
                ['the artist', no.artist],
                ['neither', no.neither],
            ] as const).map(([etiqueta, fila]) => (<Fila3 key={etiqueta} label={etiqueta} a={fila.albums} b={fila.tracks_on_disk}/>))}
            </div>
            {followed.not_followed_albums > 0 && (<div>
                <a href="#unfollowed" onClick={(e) => (e.preventDefault(), onOpen())}>
                  See the {countOf(followed.not_followed_albums, 'album')} →
                </a>
              </div>)}
          </div>)}
        <div className="pan-foot" style={{ marginTop: 0 }}>
          Complete means every track Lidarr lists for the album is on your disk. Followed
          means the artist and the album are both monitored: only then does Lidarr look
          for missing tracks and upgrades. Every number here counts everything, followed
          or not. Change it in Lidarr.
        </div>
      </div>
    </section>);
}
function Fila3({ label, a, b }: {
    label: string;
    a: number;
    b: number;
}) {
    return (<>
      <span>{label}</span>
      <span className="mono is-num" style={a ? undefined : { color: 'var(--text-dimmest)' }}>
        {f(a)}
      </span>
      <span className="mono is-num" style={b ? undefined : { color: 'var(--text-dimmest)' }}>
        {f(b)}
      </span>
    </>);
}
function PorDecada({ data }: {
    data: LibraryStats['by_decade'] | undefined;
}) {
    const items = data?.items ?? [];
    const mayor = Math.max(1, ...items.map((d) => d.lidarr_tracks + d.own_tracks));
    const lidarr = items.reduce((a, d) => a + d.lidarr_tracks, 0);
    const propios = items.reduce((a, d) => a + d.own_tracks, 0);
    const etiqueta = (d: number | null) => d === null ? 'no date' : `${String(d % 100).padStart(2, '0')}s`;
    return (<section className="pan-section quaver">
      <div className="pan-section-head">
        <span className="pan-section-title">By decade</span>
        <span className="pan-section-note">when the music on your disk came out</span>
      </div>
      <div className="cov-body">
        <div className="cov-cols">
          {items.map((d) => (<div className="cov-col" key={String(d.decade)} title={`${etiqueta(d.decade)}: ${f(d.lidarr_tracks)} from Lidarr, ${f(d.own_tracks)} from your own collection`}>
              <span className="cov-col-total">{f(d.lidarr_tracks + d.own_tracks)}</span>
              <span className="cov-col-bar" style={{ height: `${((d.lidarr_tracks + d.own_tracks) / mayor) * 86}%` }}>
                <span style={{ flex: `${d.own_tracks} 1 0`, background: 'var(--cov-own)' }}/>
                <span style={{
                flex: `${d.lidarr_tracks} 1 0`,
                background: d.decade === null ? 'var(--cov-hatch)' : 'var(--cov-lidarr)',
            }}/>
              </span>
            </div>))}
        </div>
        <div className="cov-axis">
          {items.map((d) => (<span key={String(d.decade)}>{etiqueta(d.decade)}</span>))}
        </div>
        <Legend segments={[
            { n: lidarr, bg: 'var(--cov-lidarr)', label: 'from Lidarr' },
            {
                n: propios,
                bg: 'var(--cov-own)',
                label: "your own collection, year from the file's tags",
            },
        ]}/>
        {(data?.own_year_not_read_yet ?? 0) > 0 && (<div className="pan-foot" style={{ marginTop: 0 }}>
            The year of {countOf(data!.own_year_not_read_yet, 'file')} in your own collection has
            not been read yet: the next scan reads it.
          </div>)}
      </div>
    </section>);
}
const PERIODOS = [
    { meses: 12, label: '1 y' },
    { meses: 24, label: '2 y' },
    { meses: 0, label: 'All' },
] as const;
function ImportadosPorMes({ items, }: {
    items: {
        month: string;
        files: number;
        with_lyrics: number;
        instrumental: number;
    }[];
}) {
    const [meses, setMeses] = useState<number>(24);
    const vista = meses ? items.slice(-meses) : items;
    const mayor = Math.max(1, ...vista.map((m) => m.files));
    const con = vista.reduce((a, m) => a + m.with_lyrics, 0);
    const inst = vista.reduce((a, m) => a + m.instrumental, 0);
    const total = vista.reduce((a, m) => a + m.files, 0);
    return (<section className="pan-section quaver">
      <div className="pan-section-head">
        <span className="pan-section-title">Imported per month</span>
        <span className="pan-section-note">
          what Lidarr brought in, and how much of it has its lyric
        </span>
      </div>
      <div className="cov-body">
        <div className="pill-row">
          {PERIODOS.map((p) => (<button key={p.label} type="button" className={`pill${p.meses === meses ? ' is-active' : ''}`} onClick={() => setMeses(p.meses)}>
              {p.label}
            </button>))}
        </div>
        <div className="cov-months">
          {vista.map((m) => (<div key={m.month} title={`${m.month}: ${f(m.files)} imported, ${f(m.with_lyrics)} with their lyric${m.instrumental ? `, ${f(m.instrumental)} instrumental` : ''}`} style={{ height: `${(m.files / mayor) * 100}%` }}>
              <span style={{
                flex: `${m.files - m.with_lyrics - m.instrumental} 1 0`,
                background: 'color-mix(in oklch, var(--ac) 24%, var(--bg-panel))',
            }}/>
              <span style={{ flex: `${m.instrumental} 1 0`, background: 'var(--inst)' }}/>
              <span style={{ flex: `${m.with_lyrics} 1 0`, background: 'var(--cov-lidarr)' }}/>
            </div>))}
        </div>
        <div className="cov-range">
          <span>{vista[0]?.month ?? ''}</span>
          <span>{vista[vista.length - 1]?.month ?? ''}</span>
        </div>
        <Legend segments={[
            { n: con, bg: 'var(--cov-lidarr)', label: 'with lyric' },
            ...(inst ? [{ n: inst, bg: 'var(--inst)', label: 'instrumental' }] : []),
            {
                n: total - con - inst,
                bg: 'color-mix(in oklch, var(--ac) 24%, var(--bg-panel))',
                label: 'without',
            },
        ]} extra={<span className="mono" style={{ marginLeft: 'auto', color: 'var(--text-2)' }}>
              {f(total)} imported
            </span>}/>
        <div className="pan-foot" style={{ marginTop: 0 }}>
          Lidarr's world only: your own collection has no import date.
        </div>
      </div>
    </section>);
}
function EspacioEnDisco({ data, loading }: {
    data: DiskSpace | undefined;
    loading: boolean;
}) {
    const raices = (data?.disks ?? []).flatMap((d) => d.roots);
    const carpetas = (propia: boolean) => {
        const n = raices.filter((r) => r.own === propia).length;
        return countOf(n, 'folder');
    };
    return (<section className="pan-section quaver">
      <div className="pan-section-head">
        <span className="pan-section-title">Disk space</span>
        <span className="pan-section-note">what your music takes, and how much room is left</span>
      </div>
      <div className="cov-body" style={{ gap: 12 }}>
        {loading && !data && <div className="cov-note">Measuring…</div>}
        {data?.timed_out && (<div className="cov-note">
            A disk did not answer in time, so the space could not be measured. Try again
            in a moment.
          </div>)}
        {data && !data.timed_out && (<>
            <div className="cov-worlds" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 160px), 1fr))' }}>
              {([
                ['LIDARR', data.music_by_world.lidarr, 'var(--cov-lidarr)', carpetas(false)],
                ['YOUR OWN COLLECTION', data.music_by_world.own, 'var(--cov-own)', carpetas(true)],
            ] as const).map(([label, bytes, bg, folders]) => (<div key={label} style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
                  <WorldLabel label={label} color={bg}/>
                  <div className="cov-hero">
                    <span className="cov-hero-n is-sm" title="Read from the files">
                      {humanSize(bytes)}
                    </span>
                    <span className="cov-note">{folders}</span>
                  </div>
                </div>))}
            </div>
            <div className="cov-split" style={{ gap: 12 }}>
              {data.disks.map((d, i) => {
                const otros = Math.max(0, d.total - d.free - d.music_lidarr - d.music_own);
                const rutas = d.roots.map((r) => r.path);
                const otroDisco = d.roots.filter((r) => r.lidarr && !r.lidarr.same_disk);
                return (<div className="cov-disk" key={i}>
                    <div className="cov-hero">
                      <span className="cov-hero-label is-sm" style={{ color: 'var(--text)' }}>
                        Disk {i + 1}
                      </span>
                      <span className="mono cov-note">
                        {humanSize(d.free)} free of {humanSize(d.total)}
                      </span>
                    </div>
                    <StackBar segments={[
                        { n: d.music_lidarr, bg: 'var(--cov-lidarr)', title: `${humanSize(d.music_lidarr)} Lidarr music` },
                        { n: d.music_own, bg: 'var(--cov-own)', title: `${humanSize(d.music_own)} your own collection` },
                        { n: otros, bg: 'var(--text-dimmest)', title: `${humanSize(otros)} other files` },
                        {
                            n: d.free,
                            bg: 'var(--bg-inset)',
                            outline: true,
                            title: `${humanSize(d.free)} free`,
                        },
                    ]}/>
                    <span className="cov-disk-paths" title={rutas.join(' · ')}>
                      {rutas.length > 4
                        ? `${rutas.slice(0, 3).join(' · ')} · +${rutas.length - 3} more`
                        : rutas.join(' · ')}
                    </span>
                    
                    {otroDisco.map((r) => (<span key={r.path} className="cov-audit">
                        Lidarr sees {r.path} on a disk of{' '}
                        {r.lidarr?.total ? humanSize(r.lidarr.total) : 'another size'}, not
                        this one. Check that both mount the same folder.
                      </span>))}
                  </div>);
            })}
              {data.unavailable.map((r) => (<span key={r.path} className="cov-audit" title={r.unavailable ?? undefined}>
                  {r.path} could not be measured.
                </span>))}
            </div>
            <div className="cov-legend">
              <span className="cov-legend-item">
                <span className="pan-swatch" style={{ background: 'var(--text-dimmest)' }}/>
                other files on the disk
              </span>
              <span className="cov-legend-item">
                <span className="pan-swatch is-outline" style={{ background: 'var(--bg-inset)' }}/>
                free
              </span>
            </div>
            <div className="pan-foot" style={{ marginTop: 0 }}>
              One bar per disk, so free space is counted once even when several folders
              share it.
              {data.audited ? ' Checked against what Lidarr sees.' : ''}
            </div>
          </>)}
      </div>
    </section>);
}
interface NotFollowed {
    album_id: number;
    album: string;
    artist: string;
    not_monitored: string;
    tracks_on_disk: number;
}
function NoVigilados({ tracks, onClose }: {
    tracks: number;
    onClose: () => void;
}) {
    const [desde, setDesde] = useState(0);
    return (<PagedModal<NotFollowed> title="Albums Lidarr does not follow" count={(total) => `${countOf(total, 'album')} · ${countOf(tracks, 'track')} on disk`} url={(offset, limit) => `/api/v1/coverage/not-followed?offset=${offset}&limit=${limit}`} offset={desde} onOffset={setDesde} head={['Album', 'Artist', 'Not monitored', 'On disk']} row={(r) => (<tr className="table-row" key={r.album_id}>
          <td>{r.album}</td>
          <td className="cell-data">{r.artist}</td>
          <td className="cell-data">{r.not_monitored}</td>
          <td className="mono cell-data is-key">{f(r.tracks_on_disk)}</td>
        </tr>)} note="Change it in Lidarr." onClose={onClose}/>);
}

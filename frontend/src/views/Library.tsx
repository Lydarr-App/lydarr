import type { CSSProperties } from 'react';
import { useState } from 'react';
import type { ArtistSummary, Page } from '../api/types';
import { Cover } from '../components/Cover';
import { LyricBar, spreadTitle } from '../components/LyricBar';
import { Initials } from '../components/Initials';
import { Pager } from '../components/Pager';
import { Placeholder } from '../components/Placeholder';
import { Search } from '../components/Search';
import { useConfigured } from '../hooks/useConfigured';
import { DENSITIES, useDensity } from '../hooks/useDensity';
import { href } from '../router';
import { firstRunState } from '../components/primeraPartida';
import { useDetailQuery } from '../hooks/useDetailQuery';
import { anyRunning, SCAN_LOCKS, useRunningTasks } from '../hooks/useRunningTasks';
import { enTabla } from '../services/tabla';
import { countOf, formatCount } from '../services/cifras';
const FILTERS: {
    key: string;
    label: string;
    keep: (artist: ArtistSummary) => boolean;
}[] = [
    { key: 'all', label: 'All', keep: () => true },
    {
        key: 'incomplete',
        label: 'Incomplete coverage',
        keep: (artist) => artist.files_total > artist.instrumental && artist.coverage_pct < 100,
    },
    { key: 'review', label: 'Needs review', keep: (artist) => artist.needs_review > 0 },
];
export function Library() {
    const [pill, setPill] = useState('all');
    const [density, setDensity] = useDensity();
    const [offset, setOffset] = useState(0);
    const [initial, setInitial] = useState<string | null>(null);
    const artists = useDetailQuery<Page<ArtistSummary> & {
        initials?: string[];
    }>('/api/v1/artists', initial === null ? { offset } : { offset, initial });
    if (!artists.data) {
        return <Placeholder query={artists} empty=""/>;
    }
    if (artists.data.total === 0 && initial === null) {
        return <EmptyLibrary />;
    }
    const chosen = FILTERS.find((entry) => entry.key === pill) ?? FILTERS[0];
    const shown = artists.data.items.filter(chosen.keep);
    const files = artists.data.items.reduce((sum, artist) => sum + artist.files_total, 0);
    const cargados = artists.data.items.length;
    const incompleta = cargados < artists.data.total;
    return (<>
      
      <div className="toolbar">
        
        <Search />
        <div className="pill-row">
          {FILTERS.map((entry) => (<button key={entry.key} type="button" className={`pill${entry.key === pill ? ' is-active' : ''}`} onClick={() => setPill(entry.key)} aria-pressed={entry.key === pill}>
              {entry.label}
            </button>))}
        </div>
        <div className="toolbar-spacer"/>
        
        <div className="pill-row" role="group" aria-label="Cards per row">
          {DENSITIES.map((value) => (<button key={value} type="button" className={`pill pill-density${value === density ? ' is-active' : ''}`} onClick={() => setDensity(value)} aria-pressed={value === density} title={`${value} artists per row`}>
              {value}
            </button>))}
        </div>
        
        <span className="toolbar-count mono">
          {shown.length < cargados
            ? `${formatCount(shown.length)} of ${formatCount(cargados)} artists`
            : `${formatCount(cargados)} artists`}{' '}
          · {formatCount(files)} files{incompleta ? ' on this page' : ''}
        </span>
      </div>

      <Initials value={initial} available={artists.data.initials} onPick={(letra) => {
            setInitial(letra);
            setOffset(0);
        }}/>

      
      {pill === 'review' && shown.length > 0 && (<div className="toolbar-note mono">
          These artists have cases waiting for a decision. Resolve them in{' '}
          <a href={href('review')}>Review →</a>
        </div>)}

      {incompleta && (<div className="toolbar-note mono">
          {formatCount(artists.data.total)} artists, a page at a time. The pills
          only look at this page — the search box at the top looks at everything.
        </div>)}

      <div className="artist-grid" style={{
            '--cols': density,
            '--card-scale': enTabla(CARD_SCALE, String(density)) ?? 1,
        } as CSSProperties}>
        {shown.map((artist) => (<ArtistCard key={artist.id} artist={artist} cover={Math.round(COVER_BASE * (enTabla(CARD_SCALE, String(density)) ?? 1))}/>))}
      </div>

      {shown.length === 0 && (<div className="placeholder">
          {chosen.key === 'all'
                ? 'No artist here yet.'
                : `No artist matches ${chosen.label.toLowerCase()}.`}
        </div>)}

      <Pager offset={offset} limit={artists.data.limit} total={artists.data.total} onOffset={setOffset}/>
    </>);
}
const CARD_SCALE: Record<number, number> = { 3: 1.3, 4: 1 };
const COVER_BASE = 58;
function ArtistCard({ artist, cover, }: {
    artist: ArtistSummary;
    cover: number;
}) {
    return (<a className="artist-card card" href={href('artist', artist.id)} title={`completeness ${artist.completeness_pct.toFixed(0)}% · ${spreadTitle(artist)}`}>
      <div className="artist-card-head">
        <Cover images={artist.images} prefer={['poster', 'fanart', 'banner']} name={artist.name} size={cover} className="artist-cover"/>
        <div className="artist-card-id">
          <div className="artist-card-name">{artist.name}</div>
          <div className="artist-card-meta mono">
            {countOf(artist.files_total, 'file')} · {countOf(artist.albums_total, 'album')}
          </div>
        </div>
        
        {artist.files_total > 0 && artist.files_total === artist.instrumental ? (<div className="artist-card-pct is-absent" title="All of this artist's files are instrumentals: none can have a lyric">
            —<span className="artist-card-pct-unit mono">instrumental</span>
          </div>) : artist.files_total > 0 ? (<div className="artist-card-pct" style={{ color: coverageColor(artist) }} title={`${formatCount(artist.files_with_lyrics)} of ${countOf(artist.files_total - artist.instrumental, 'file')} that can have a lyric have one`}>
            {artist.coverage_pct.toFixed(0)}%
            <span className="artist-card-pct-unit mono">lyrics</span>
          </div>) : (<div className="artist-card-pct is-absent" title="Nothing to search: none of this artist's albums are on disk">
            —<span className="artist-card-pct-unit mono">no files</span>
          </div>)}
      </div>

      
      {artist.lyrics_expected_on_disk > artist.lyrics_written && (<div className="artist-card-pending mono" title={`${formatCount(artist.lyrics_written)} of ${countOf(artist.lyrics_expected_on_disk, 'lyric')} are in the folder next to their audio`}>
          {formatCount(artist.lyrics_expected_on_disk - artist.lyrics_written)} not
          written to disk
        </div>)}

      
      <LyricBar data={artist} className="artist-bar"/>

      <div className="artist-card-foot mono" title={`${formatCount(artist.catalog_tracks_with_file)} of ${countOf(artist.catalog_tracks_total, 'track')} in the Lidarr catalogue have a file on disk`}>
        completeness {artist.completeness_pct.toFixed(0)}%
      </div>
    </a>);
}
function coverageColor(artist: ArtistSummary): string {
    if (artist.coverage_pct >= 90)
        return 'var(--ac)';
    if (artist.coverage_pct >= 60)
        return 'var(--text-2)';
    if (artist.coverage_pct > 0)
        return 'var(--warn)';
    return 'var(--err-bright)';
}
function EmptyLibrary() {
    const configured = useConfigured();
    const running = useRunningTasks();
    if (!configured) {
        return <Welcome />;
    }
    if (firstRunState(running) !== null || anyRunning(running, SCAN_LOCKS)) {
        return (<div className="empty" role="status">
        <div className="empty-glyph" aria-hidden="true">
          ♪
        </div>
        <h2 className="empty-title">The first sync is running</h2>
        <p className="empty-text">
          Lydarr is reading your catalogue from Lidarr, then the scan reads every file. Your
          artists appear here as they are read.
        </p>
        <div className="empty-actions">
          <a className="btn" href={href('tasks')}>
            Follow it in Tasks
          </a>
        </div>
      </div>);
    }
    return (<div className="empty">
      <div className="empty-glyph" aria-hidden="true">
        ♪
      </div>
      <h2 className="empty-title">Nothing here yet</h2>
      <p className="empty-text">
        Lydarr has not synced with Lidarr yet, so it does not know which artists exist. The first
        sync also schedules a full disk scan, which reads every file to compute its audio hash —
        over a network share that first pass takes a while.
      </p>
      <div className="empty-actions">
        <a className="btn btn-primary" href={href('tasks')}>
          Run first sync
        </a>
        <a className="btn" href={href('settings', 'lidarr')}>
          Check connection
        </a>
      </div>
    </div>);
}
function Welcome() {
    return (<div className="empty">
      <div className="empty-glyph" aria-hidden="true">
        ♪
      </div>
      <h2 className="empty-title">Your artists appear here</h2>
      <p className="empty-text">
        Once Lydarr can read your catalogue from Lidarr. The band above says what is
        missing, and the <a href={href('welcome')}>welcome screen</a> explains how Lydarr
        works.
      </p>
    </div>);
}

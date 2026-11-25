import { Fragment, useState } from 'react';
import { useQuery } from '../api/hooks';
import { DETAIL_LOCKS, anyRunning, useRunningTasks } from '../hooks/useRunningTasks';
import type { ArtistSummary } from '../api/types';
import { ActionBar } from '../components/ActionBar';
import { Mbid } from '../components/Mbid';
import { Cover } from '../components/Cover';
import { DetailKpi } from '../components/DetailKpi';
import { LyricBar, spreadTitle } from '../components/LyricBar';
import { GroupHead } from '../components/GroupHead';
import { Placeholder } from '../components/Placeholder';
import { href, navigate } from '../router';
import { groupByType, toggle } from './agrupado';
import { DETAIL_REFRESH_MS } from '../services/sondeo';
export interface AlbumSummary {
    id: number;
    title: string;
    year: number | null;
    album_type: string | null;
    monitored: boolean;
    images: unknown;
    files_total: number;
    files_with_lyrics: number;
    coverage_pct: number;
    synced: number;
    plain: number;
    instrumental: number;
    lyrics_expected_on_disk: number;
    lyrics_written: number;
    lyrics_possible: number;
    written_pct: number;
    lyrics_note: string;
    catalog_tracks_total: number;
    catalog_tracks_with_file: number;
    completeness_pct: number;
}
type ArtistDetailData = ArtistSummary & {
    mbid: string | null;
    path: string | null;
    genres: string[] | null;
    overview: string | null;
    albums: AlbumSummary[];
};
export function ArtistDetail({ id }: {
    id: string;
}) {
    const corriendo = useRunningTasks();
    const artist = useQuery<ArtistDetailData>(`/api/v1/artists/${encodeURIComponent(id)}`, undefined, anyRunning(corriendo, DETAIL_LOCKS) ? DETAIL_REFRESH_MS : undefined);
    const [onlyDownloaded, setOnlyDownloaded] = useState(false);
    const [open, setOpen] = useState<ReadonlySet<string>>(new Set());
    if (!artist.data)
        return <Placeholder query={artist} empty=""/>;
    const data = artist.data;
    const pending = data.catalog_tracks_total - data.catalog_tracks_with_file;
    const withoutFiles = data.albums.filter((album) => album.files_total === 0).length;
    const albums = onlyDownloaded
        ? data.albums.filter((album) => album.files_total > 0)
        : data.albums;
    const grouped = groupByType(albums);
    return (<>
      <nav className="crumbs mono">
        <a href={href('artists')}>Library</a>
        <span className="crumbs-sep">/</span>
        <span className="crumbs-current">{data.name}</span>
      </nav>

      <div className="card detail-head">
        <Cover images={data.images} prefer={['poster', 'fanart', 'banner']} name={data.name} size={92} className="detail-cover"/>
        <div className="detail-id">
          <h2 className="detail-name">{data.name}</h2>
          {data.genres && data.genres.length > 0 && (<div className="detail-genres">{data.genres.join(' · ')}</div>)}
          {data.path && (<div className="detail-path mono" title={data.path}>
              {data.path}
            </div>)}
          <div className="detail-ids">
            <Mbid label="Artist" entity="artist" value={data.mbid}/>
          </div>
        </div>
        <div className="detail-kpis">
          
          <DetailKpi label="Albums" value={String(data.albums.length)} sub="in the catalogue"/>
          <DetailKpi label="Audio files" value={<>
                {data.catalog_tracks_with_file}
                <span className="detail-kpi-of"> / {data.catalog_tracks_total}</span>
              </>} sub="have an audio file" detail={`${data.catalog_tracks_with_file} of ${data.catalog_tracks_total} tracks in the Lidarr catalogue have a file on disk · ${data.albums.length} albums`}/>
          
          <DetailKpi label="Lyrics on disk" value={<>
                {data.lyrics_written}
                <span className="detail-kpi-of"> / {data.lyrics_possible}</span>
              </>} sub={data.lyrics_note} detail={data.lyrics_detail} waiting={data.lyrics_expected_on_disk > data.lyrics_written} bar={{
            written: data.lyrics_written,
            waiting: data.lyrics_expected_on_disk - data.lyrics_written,
            total: data.lyrics_possible,
        }}/>
        </div>
        <ActionBar scope="artists" id={id} name={data.name} onDone={artist.reload}/>
      </div>

      <div className="toolbar">
        <span className="toolbar-count mono">
          {data.albums.length} albums · {withoutFiles} with nothing downloaded
        </span>
        <div className="toolbar-spacer"/>
        {withoutFiles > 0 && (<button className="btn" onClick={() => setOnlyDownloaded(!onlyDownloaded)}>
            {onlyDownloaded ? 'Show all albums' : 'Hide what I do not have'}
          </button>)}
      </div>

      <div className="card">
        <table>
          <thead className="table-head">
            <tr>
              <th />
              <th>Album</th>
              <th>Year</th>
              <th>Type</th>
              <th>Files</th>
              <th>Lyrics</th>
              <th>Completeness</th>
            </tr>
          </thead>
          <tbody>
            {grouped.map(([type, rows]) => (<Fragment key={type}>
                
                {grouped.length > 1 && (<GroupHead columns={7} label={type.toUpperCase()} count={`${rows.length}`} open={open.has(type)} onToggle={() => setOpen(toggle(open, type))}/>)}
                {(grouped.length === 1 || open.has(type)) &&
                rows.map((album) => (<tr className="table-row is-clickable" key={album.id} onClick={() => navigate('album', album.id)}>
                <td className="cell-cover">
                  <Cover images={album.images} prefer={['cover', 'disc']} name={album.title} size={30}/>
                </td>
                <td>
                  
                  <a href={href('album', album.id)}>{album.title}</a>
                </td>
                <td className="mono cell-data">{album.year ?? '—'}</td>
                <td className="cell-data">{album.album_type ?? '—'}</td>
                <td className="mono cell-data is-key">{album.files_total || '—'}</td>
                <td>
                  
                  {album.files_total > 0 ? (<div className="metric" title={`${album.files_with_lyrics} of ${album.files_total} files have a lyric · ${spreadTitle(album)}`}>
                      <LyricBar data={album} className="album-bar"/>
                      <span className="mono metric-value">
                        {album.coverage_pct.toFixed(0)}%
                      </span>
                    </div>) : (<span className="mono cell-data metric-absent" title="Nothing to search: this album has no files on disk">
                      no files
                    </span>)}
                </td>
                <td>
                  <Metric value={album.completeness_pct} known={album.catalog_tracks_total > 0} color="var(--catalog)" absent="—" title={`${album.catalog_tracks_with_file} of ${album.catalog_tracks_total} catalogued tracks have a file`}/>
                </td>
              </tr>))}
              </Fragment>))}
          </tbody>
        </table>
        {data.albums.length === 0 && (<div className="placeholder">This artist has no albums in the catalogue.</div>)}
      </div>

      {pending > 0 && (<div className="note">
          <strong>
            {pending} catalogued {pending === 1 ? 'track has' : 'tracks have'} no file on disk.
          </strong>{' '}
          {pending === 1 ? 'It is' : 'They are'} pending in Lidarr, not missing lyrics — nothing is
          searched for {pending === 1 ? 'it' : 'them'}, because without the file the real duration
          is unknown and Lidarr’s value could pull the wrong version.
        </div>)}
    </>);
}
function Metric({ value, known, color, absent, title, }: {
    value: number;
    known: boolean;
    color: string;
    absent: string;
    title: string;
}) {
    if (!known) {
        return (<span className="mono cell-data metric-absent" title={title}>
        {absent}
      </span>);
    }
    return (<div className="metric" title={title}>
      <div className="metric-bar">
        <span style={{ width: `${Math.min(100, value)}%`, background: color }}/>
      </div>
      <span className="mono metric-value">{value.toFixed(0)}%</span>
    </div>);
}

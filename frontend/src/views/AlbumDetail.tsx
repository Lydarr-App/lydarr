import { Fragment, useState } from 'react';
import { useQuery } from '../api/hooks';
import { DETAIL_LOCKS, anyRunning, useRunningTasks } from '../hooks/useRunningTasks';
import { ActionBar } from '../components/ActionBar';
import { Cover } from '../components/Cover';
import { DetailKpi } from '../components/DetailKpi';
import { AcceptedLrcMark } from '../components/AcceptedLrcMark';
import { TrackInspector } from '../components/TrackInspector';
import { Mbid } from '../components/Mbid';
import { Placeholder } from '../components/Placeholder';
import { GroupHead } from '../components/GroupHead';
import { StatusChip } from '../components/StatusChip';
import { href } from '../router';
import { discName, groupByDisc, toggle } from './agrupado';
import { QualityBadge, badgeTip } from '../components/QualityBadge';
import { isLossyClass, qualityCompact, qualityLong } from '../services/calidadAudio';
import { DETAIL_REFRESH_MS } from '../services/sondeo';
import { clock } from '../components/marcas';
export interface Track {
    id: number;
    title: string;
    track_number: number | null;
    medium_number: number | null;
    status: string | null;
    duration_s: number | null;
    catalog_duration_ms: number | null;
    duration_mismatch?: boolean;
    lyrics_status: string | null;
    lyrics_source: string | null;
    file_id: number | null;
    has_lrc: boolean;
    lrc_valid: boolean | null;
    lrc_issues: string[] | null;
    lrc_noted?: string[] | null;
    lrc_accepted_invalid?: boolean;
    codec: string | null;
    bit_depth: number | null;
    sample_rate: number | null;
    bitrate: number | null;
    channels: number | null;
    extension: string | null;
    quality_class?: string | null;
    elsewhere?: string | null;
}
export interface Medium {
    number: number;
    format: string | null;
    name: string | null;
}
interface AlbumTracks {
    artist: {
        id: number;
        name: string;
    } | null;
    album: {
        id: number;
        title: string;
        year: number | null;
        album_type: string | null;
        images: unknown;
        media: Medium[] | null;
        mbid: string | null;
        release_mbid: string | null;
        path: string | null;
        files_total: number;
        files_with_lyrics: number;
        coverage_pct: number;
        catalog_tracks_total: number;
        catalog_tracks_with_file: number;
        discs?: number;
        lyrics_expected_on_disk: number;
        lyrics_written: number;
        lyrics_possible: number;
        written_pct: number;
        lyrics_note: string;
        lyrics_detail: string;
    };
    tracks: Track[];
}
export function AlbumDetail({ id }: {
    id: string;
}) {
    const corriendo = useRunningTasks();
    const refresco = anyRunning(corriendo, DETAIL_LOCKS) ? DETAIL_REFRESH_MS : undefined;
    const album = useQuery<AlbumTracks>(`/api/v1/albums/${encodeURIComponent(id)}/tracks`, undefined, refresco);
    const enDisco = useQuery<{
        items: {
            file_id: number;
            on_disk: boolean | null;
        }[];
    }>(`/api/v1/albums/${encodeURIComponent(id)}/lrc-on-disk`, undefined, refresco);
    const lrcEnDisco = new Map((enDisco.data?.items ?? []).map((item) => [item.file_id, item.on_disk]));
    const [open, setOpen] = useState<ReadonlySet<string>>(new Set());
    if (!album.data)
        return <Placeholder query={album} empty=""/>;
    const { album: info, artist, tracks } = album.data;
    const grupos = groupByDisc(tracks);
    return (<>
      
      <nav className="crumbs mono">
        <a href={href('artists')}>Library</a>
        {artist && (<>
            <span className="crumbs-sep">/</span>
            <a href={href('artist', artist.id)}>{artist.name}</a>
          </>)}
        <span className="crumbs-sep">/</span>
        <span className="crumbs-current">{info.title}</span>
      </nav>

      <div className="card detail-head">
        <Cover images={info.images} prefer={['cover', 'disc']} name={info.title} size={92} className="detail-cover"/>
        <div className="detail-id">
          <h2 className="detail-name">{info.title}</h2>
          <div className="detail-meta mono">
            {info.year ?? '—'} · {info.album_type ?? 'unknown type'}
          </div>
          
          {info.path && (<div className="detail-path mono" title={info.path}>
              {info.path}
            </div>)}
          <div className="detail-ids">
            <Mbid label="Release group" entity="release-group" value={info.mbid}/>
            <Mbid label="Release" entity="release" value={info.release_mbid}/>
          </div>
        </div>
        <div className="detail-kpis">
          
          
          <DetailKpi label="Discs" value={String(info.discs ?? grupos.length)} sub={(info.discs ?? grupos.length) > 1 ? 'one folder each' : 'single disc'}/>
          
          <DetailKpi label="Audio files" value={<>
                {info.catalog_tracks_with_file}
                <span className="detail-kpi-of"> / {info.catalog_tracks_total}</span>
              </>} sub="have an audio file" detail={`${info.catalog_tracks_with_file} of ${info.catalog_tracks_total} catalogued tracks have a file on disk`}/>
          
          <DetailKpi label="Lyrics on disk" value={<>
                {info.lyrics_written}
                <span className="detail-kpi-of"> / {info.lyrics_possible}</span>
              </>} sub={info.lyrics_note} detail={info.lyrics_detail} waiting={info.lyrics_expected_on_disk > info.lyrics_written} bar={{
            written: info.lyrics_written,
            waiting: info.lyrics_expected_on_disk - info.lyrics_written,
            total: info.lyrics_possible,
        }}/>
        </div>
        
        <ActionBar scope="albums" id={id} name={info.title} onDone={() => (album.reload(), enDisco.reload())}/>
      </div>

      <div className="card">
        <table>
          <thead className="table-head">
            <tr>
              <th className="col-number">#</th>
              <th>Title</th>
              <th>Codec</th>
              <th>Quality</th>
              <th>Class</th>
              <th>File</th>
              <th>Lidarr</th>
              <th>Status</th>
              <th>Source</th>
              <th>.lrc</th>
            </tr>
          </thead>
          <tbody>
            {grupos.map(([disc, rows]) => (<Fragment key={disc}>
                
                {grupos.length > 1 && (<GroupHead columns={10} label={discName(info.media, disc)} count={`${rows.length} tracks`} open={open.has(String(disc))} onToggle={() => setOpen(toggle(open, String(disc)))}/>)}
                {(grupos.length === 1 || open.has(String(disc))) &&
                rows.map((track) => (<TrackRow key={track.id} track={track} onChanged={() => (album.reload(), enDisco.reload())} lrcOnDisk={track.file_id === null ? undefined : lrcEnDisco.get(track.file_id)}/>))}
              </Fragment>))}
          </tbody>
        </table>
        {tracks.length === 0 && (<div className="placeholder">This album has no catalogued tracks.</div>)}
      </div>
    </>);
}
function TrackRow({ track, lrcOnDisk, onChanged, }: {
    track: Track;
    onChanged: () => void;
    lrcOnDisk?: boolean | null;
}) {
    const [showing, setShowing] = useState(false);
    const catalog = track.catalog_duration_ms ? track.catalog_duration_ms / 1000 : null;
    const mismatch = track.duration_mismatch;
    const accepted = track.lrc_accepted_invalid === true;
    const failedValidation = track.has_lrc && track.lrc_valid === false && !accepted;
    const elsewhere = track.elsewhere ?? null;
    return (<tr className={`table-row is-clickable${failedValidation || elsewhere ? ' row-attention' : ''}`} onClick={() => setShowing(true)} title="Inspect this track">
      {showing && (<td style={{ display: 'contents' }}>
          <TrackInspector trackId={track.id} onClose={() => setShowing(false)} onChanged={onChanged}/>
        </td>)}
      <td className="mono cell-data col-number">{track.track_number ?? '—'}</td>
      <td>
        <div>{track.title}</div>
        {mismatch && (<div className="cell-sub">
            The file is {clock(track.duration_s)} and Lidarr says {clock(catalog)}. The file is
            authoritative — this is usually the single edit against the album version.
          </div>)}
        {elsewhere && (<div className="cell-sub" style={{ color: 'var(--err-text)' }}>
            This file lives in <span className="mono">{elsewhere}</span>, away from the rest of the
            album. Lidarr knows where it is, so nothing is lost — but the album is split. Renaming
            it in Lidarr brings the files back together.
          </div>)}
        {failedValidation && track.lrc_issues && (<div className="cell-sub">
            <span style={{ color: 'var(--err-text)' }}>
              {track.lrc_issues.filter((i) => !track.lrc_noted?.includes(i)).join(' · ')} — kept,
              not deleted. Listed in Problem files.
            </span>
            {(track.lrc_noted ?? []).length > 0 && (<span style={{ color: 'var(--warn-text)' }}>
                {' '}
                Also noted: {track.lrc_noted!.join(' · ')}.
              </span>)}
          </div>)}
      </td>
      <td className="mono cell-data">{track.codec ?? track.extension ?? '—'}</td>
      <QualityCell track={track}/>
      <td className="cell-class" title={badgeTip(track.quality_class) ?? undefined}>
        <QualityBadge clase={track.quality_class}/>
      </td>
      <td className="mono cell-data is-key">{clock(track.duration_s)}</td>
      <td className="mono cell-data" style={mismatch ? { color: 'var(--warn)' } : undefined}>
        {clock(catalog)}
      </td>
      <td>
        <StatusChip status={track.lyrics_status}/>
        {accepted && <AcceptedLrcMark />}
      </td>
      <td className="mono cell-data">{track.lyrics_source ?? '—'}</td>
      <LrcCell recorded={track.has_lrc} onDisk={lrcOnDisk}/>
    </tr>);
}
function LrcCell({ recorded, onDisk }: {
    recorded: boolean;
    onDisk?: boolean | null;
}) {
    if (onDisk === false && recorded) {
        return (<td className="mono cell-data lrc-missing" title="Lydarr has this lyric as written, but the .lrc is not on disk. Refresh the album to write it again.">
        missing
      </td>);
    }
    const hay = onDisk === true || onDisk === false ? onDisk : recorded;
    return <td className="mono cell-data">{hay ? 'yes' : '—'}</td>;
}
function QualityCell({ track }: {
    track: Track;
}) {
    const q = quality(track);
    return (<td className="mono cell-data is-key cell-quality" title={q.title}>
      {q.text}
    </td>);
}
function quality(track: Track): {
    text: string;
    title: string;
} {
    const lossy = isLossyClass(track.quality_class);
    const partes = { ...track, format: track.extension, lossy };
    const largo = qualityLong({ ...partes, codec: null });
    const detail: string[] = largo === '—' ? [] : [largo];
    if (track.bitrate && !lossy)
        detail.push(`${Math.round(track.bitrate / 1000)} kbps`);
    if (track.channels)
        detail.push(track.channels === 2 ? 'stereo' : `${track.channels} ch`);
    return {
        text: qualityCompact(partes),
        title: detail.join(' · ') || 'Not read yet',
    };
}

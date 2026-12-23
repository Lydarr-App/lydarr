import { useEffect, useRef, useState } from 'react';
import { api, ApiError } from '../api/client';
import { useQuery } from '../api/hooks';
import { Checkbox } from '../components/Checkbox';
import { ConfirmPanel } from '../components/ConfirmPanel';
import { decisionResult, extensionOf } from '../components/compararLrc';
import { FOR_GOOD_BIN_OFF, goesAway, wentAway } from '../components/papelera';
import { LrcCompare } from '../components/LrcCompare';
import { clock } from '../components/marcas';
import { Placeholder } from '../components/Placeholder';
import { useMoment } from '../hooks/useMoment';
import { useAction } from '../hooks/useAction';
import { useRecycleBin } from '../hooks/useRecycleBin';
import { countOf, formatCount } from '../services/cifras';
import { enTabla } from '../services/tabla';
const RETRY_BATCH_MAX = 500;
interface Unreadable {
    id: number;
    path: string;
    reason: string | null;
    kind: string;
    can_set_aside: boolean;
    last_seen: string | null;
}
interface InvalidLrc {
    id: number;
    path: string;
    lrc_path: string;
    lrc_issues: string[] | null;
    source: string | null;
    duration_s: number | null;
}
interface Copy {
    id: number;
    path: string;
    extension: string | null;
    bitrate: number | null;
    duration_s: number | null;
    size: number | null;
    has_lrc: boolean;
    place: string | null;
    spare: boolean;
    can_set_aside: boolean;
    cataloged: boolean;
    release: {
        artist: string;
        album: string;
        track: string;
    } | null;
}
interface Duplicate {
    audio_hash: string;
    extra: number;
    finding: string | null;
    copies: Copy[];
}
interface ForeignFile {
    id: number;
    name: string;
    extension: string;
    size: number | null;
    detected_at: string;
}
interface Shelf {
    folder: string;
    state: 'no_music' | 'music_gone' | 'alongside_music';
    audio: {
        present: number;
        missing: number;
    };
    files: ForeignFile[];
}
interface Scattered {
    album_id: number;
    album: string;
    artist: string;
    artist_folder: string | null;
    misplaced: {
        track: number | null;
        title: string;
        path: string;
    }[];
    total: number;
}
interface UnusedLyric {
    id: number;
    kind: 'foreign_txt' | 'not_captured';
    lyric_path: string;
    blocks_lyric: boolean;
    issues: string[] | null;
    has_lydarr_lyric: boolean;
    lydarr_says_instrumental: boolean;
}
interface Problems {
    unreadable: Unreadable[];
    length_unreadable: {
        id: number;
        path: string;
    }[];
    invalid_lrc: InvalidLrc[];
    unused_lyrics: UnusedLyric[];
    duplicates: Duplicate[];
    hygiene: Shelf[];
    hygiene_kept_by_lidarr: number;
    hygiene_kept_by_name: number;
    scattered: Scattered[];
}
const SHELF_STATES: Record<Shelf['state'], {
    title: string;
    note: string;
    audio: {
        head: string;
        of: (shelf: Shelf) => number;
    } | null;
}> = {
    no_music: {
        title: 'These folders have no music',
        note: 'Not one audio file that Lydarr knows of. Whatever lived here is gone, and this is what stayed.',
        audio: null,
    },
    music_gone: {
        title: 'These folders lost their music',
        note: 'Lydarr knew audio here and it is no longer on disk. These files stayed behind.',
        audio: { head: 'Gone', of: (shelf) => shelf.audio.missing },
    },
    alongside_music: {
        title: 'These folders still have their music',
        note: 'Artwork, notes and whatever else sits next to audio that is still there. What Lidarr keeps itself is left out.',
        audio: { head: 'Audio', of: (shelf) => shelf.audio.present },
    },
};
const FINDINGS: Record<string, string> = {
    cataloged_copy_out_of_place: 'Lidarr has catalogued the copy that lives outside its album folder, and not the one that sits in it. The .lrc will be written next to the catalogued one, so the album folder stays without lyrics. Renaming the files from Lidarr moves it back.',
};
const PLACES: Record<string, string> = {
    album_folder: 'in an album folder',
    loose_in_artist: 'loose in the artist folder, with no album',
    outside_library: 'outside every artist folder',
};
const ISSUES: Record<string, string> = {
    exceeds_duration: 'The last line lands past the end of this track, so this lyric is from a longer version.',
    implausible_density: 'Far more lines per minute than any song has. This is not a lyric.',
    empty: 'No usable lines. A write was probably interrupted.',
    unordered_timestamps: 'The timestamps are out of order. The file is corrupt.',
    title_mismatch: 'The title in the header is not this track.',
    artist_mismatch: 'The artist in the header is not this track.',
    encoding: 'Not UTF-8, so some characters may be wrong.',
    line_endings: 'Windows line endings. Harmless — Lydarr rewrites it with Unix ones.',
    unreadable_file: 'It is there but cannot be read: a link to another file, not a regular file, or far larger than any lyric.',
};
function issueText(issue: string): string {
    return (enTabla(ISSUES, issue) ??
        'This lyric did not pass one of the checks. Open it to read it and decide — the file was flagged, never deleted.');
}
const RECHAZOS_AL_APARTAR: Record<string, string> = {
    is_audio: 'Lydarr refused to move them because they are audio. Your extension list does not ' +
        'include that format, so they are not being catalogued either — add it in Settings, ' +
        'Library.',
    is_a_file_lydarr_knows: 'Lydarr refused to move them because they are files it has catalogued. The entry was ' +
        'stale: something changed since the scan that listed them here.',
    is_a_lyric_lydarr_wrote: 'Lydarr refused to move them because they are lyrics it wrote: it wrote them after ' +
        'the scan that listed them here. The next scan drops them from this list on its own.',
    kept_next_to_music: 'Lydarr did not move them because they are now kept next to the music: Lidarr ' +
        'manages them, or you chose Keep for that name since this list was loaded.',
    lidarr_manages_it: 'Lydarr refused to move them because Lidarr lists them as its own files — most likely ' +
        'it imported them after the last scan. They are Lidarr\'s to move or delete.',
    move_failed: 'They may be gone already, or the folder they go to may not be writable.',
    recycle_root_down: 'The folder that holds your recycle bin is not available right now, so ' +
        'nothing was moved. Check that the drive is mounted, then try again.',
};
function explicarRechazos(refused: {
    path: string;
    refused: string;
}[], total: number): string {
    const motivos = [...new Set(refused.map((item) => item.refused))];
    const dicho = motivos
        .map((motivo) => enTabla(RECHAZOS_AL_APARTAR, motivo) ??
        'Lydarr refused to move them, and this screen has no wording for the reason yet.')
        .join(' ');
    return `${refused.length} of ${total} were not moved. ${dicho}`;
}
type SetAside = {
    folders: string[];
    discarded: unknown[];
    refused: {
        path: string;
        refused: string;
    }[];
};
function ShelfRow({ shelf, columna, picked, onPicked, onDone, }: {
    shelf: Shelf;
    columna: {
        head: string;
        of: (shelf: Shelf) => number;
    } | null;
    picked: boolean;
    onPicked: () => void;
    onDone: () => void;
}) {
    const papelera = useRecycleBin();
    const { run, busy, failure } = useAction();
    return (<tr className={picked ? 'table-row is-picked' : 'table-row'}>
      <td className="cell-pick">
        <Checkbox checked={picked} onChange={onPicked} label={`select ${shelf.folder}`}/>
      </td>
      <td className="mono cell-path">{shelf.folder}</td>
      
      <td className="mono hyg-files">
        {shelf.files.map((file, indice) => (<span key={file.id}>
            {indice > 0 && ' · '}
            {file.name}
            
            {shelf.state === 'alongside_music' && (<button className="btn btn-inline" disabled={busy} onClick={() => run(async () => {
                    await api.post('/api/v1/hygiene/keep', { id: file.id });
                    onDone();
                }, `keep:${file.id}`)} title={`Files named ${file.name} next to music stop showing here, in every folder. Undo it in Settings › Library.`}>
                Keep
              </button>)}
          </span>))}
        {failure && <div className="hyg-fail">{failure}</div>}
      </td>
      
      {columna && <td className="mono cell-data is-key cell-when">{columna.of(shelf)}</td>}
      <td className="cell-act">
        
        <button className="btn" disabled={busy} onClick={() => run(async () => {
            const hecho = await api.post<SetAside>('/api/v1/hygiene/set-aside', {
                files: shelf.files.map((file) => file.id),
            });
            if (hecho.refused?.length) {
                throw new Error(explicarRechazos(hecho.refused, shelf.files.length));
            }
            onDone();
        }, `shelf:${shelf.folder}`)} title={papelera
            ? 'Moves these files to the recycle bin, where they can be restored. The audio is not touched.'
            : `Deletes these files ${FOR_GOOD_BIN_OFF}. The audio is not touched.`}>
          {busy
            ? papelera
                ? 'Setting aside…'
                : 'Deleting…'
            : `${papelera ? 'Set aside' : 'Delete'} ${shelf.files.length}`}
        </button>
      </td>
    </tr>);
}
function SetAsidePicked({ items, group, picked, onPicked, onDone, }: {
    items: Shelf[];
    group: string;
    picked: Set<string>;
    onPicked: (folders: Set<string>) => void;
    onDone: () => void;
}) {
    const papelera = useRecycleBin();
    const [asking, setAsking] = useState(false);
    const { run, busy, failure } = useAction();
    const elegidos = items.filter((shelf) => picked.has(shelf.folder));
    const archivos = elegidos.reduce((n, shelf) => n + shelf.files.length, 0);
    const todos = items.every((shelf) => picked.has(shelf.folder));
    return (<div className="hyg-th-act">
      <Checkbox checked={todos} partial={elegidos.length > 0 && !todos} onChange={() => {
            const next = new Set(picked);
            for (const shelf of items) {
                if (todos)
                    next.delete(shelf.folder);
                else
                    next.add(shelf.folder);
            }
            onPicked(next);
        }} label={`select every folder under "${group}"`}/>
      
      {failure && <span className="hyg-fail mono">{failure}</span>}
      {elegidos.length === 0 ? null : asking ? (<>
          <button className="th-cta th-cta-danger" disabled={busy} onClick={() => run(async () => {
                const hecho = await api.post<SetAside>('/api/v1/hygiene/set-aside', {
                    files: elegidos.flatMap((shelf) => shelf.files.map((file) => file.id)),
                });
                setAsking(false);
                onPicked(new Set());
                onDone();
                if (hecho.refused?.length) {
                    throw new Error(explicarRechazos(hecho.refused, archivos));
                }
            }, `hyg-picked:${elegidos[0].folder}`)}>
            {busy
                ? papelera
                    ? 'Setting aside…'
                    : 'Deleting…'
                : `Yes, ${countOf(archivos, 'file')}`}
          </button>
          <button className="th-cta" disabled={busy} onClick={() => setAsking(false)}>
            Cancel
          </button>
        </>) : (<button className="th-cta" onClick={() => setAsking(true)} title={papelera
                ? `Moves ${countOf(archivos, 'file')} from ${countOf(elegidos.length, 'folder')} ` +
                    `to the recycle bin in My Own Collection, ` +
                    `where they can be restored. No audio is touched and no folder is removed.`
                : `Deletes ${countOf(archivos, 'file')} from ${countOf(elegidos.length, 'folder')} ` +
                    `${FOR_GOOD_BIN_OFF}. ` +
                    `No audio is touched and no folder is removed.`}>
          {papelera ? 'Set aside' : 'Delete'} {countOf(archivos, 'file')}
        </button>)}
    </div>);
}
function Hygiene({ shelves, keptByLidarr, keptByName, onDone, }: {
    shelves: Shelf[];
    keptByLidarr: number;
    keptByName: number;
    onDone: () => void;
}) {
    const [open, setOpen] = useState<Shelf['state'][]>(['no_music']);
    const [picked, setPicked] = useState<Set<string>>(new Set());
    const archivos = shelves.reduce((total, shelf) => total + shelf.files.length, 0);
    const groups = (Object.keys(SHELF_STATES) as Shelf['state'][])
        .map((state) => [state, shelves.filter((shelf) => shelf.state === state)] as const)
        .filter(([, items]) => items.length > 0);
    return (<>
      <div className="section-head">
        <span className="section-title">Library hygiene</span>
        
        <span className="section-note mono">
          {countOf(shelves.length, 'folder')} · {countOf(archivos, 'file')} neither audio nor lyrics
          {keptByLidarr > 0 && ` · ${formatCount(keptByLidarr)} more that Lidarr keeps`}
          {keptByName > 0 && ` · ${formatCount(keptByName)} kept by name`}
        </span>
      </div>

      <div className="note">
        These live in folders Lidarr manages. Next to music, what Lidarr keeps itself —
        the files its Metadata writers or Import Extra Files bring — is{' '}
        <strong>left out</strong>: set aside, Lidarr would put it back. So is what you
        keep by name with <strong>Keep</strong>. Everything else is
        listed, and <strong>whether there is music in the folder</strong> is what turns
        “there is a jpg” into “an album used to live here”.{' '}
        
        Every folder is in exactly one group.
      </div>

      {groups.map(([state, items]) => {
            const shown = open.includes(state);
            const { title, note, audio } = SHELF_STATES[state];
            return (<div className="card" key={state}>
            <button className="hyg-head" aria-expanded={shown} onClick={() => {
                    if (shown) {
                        const next = new Set(picked);
                        for (const shelf of items)
                            next.delete(shelf.folder);
                        setPicked(next);
                    }
                    setOpen(shown ? open.filter((s) => s !== state) : [...open, state]);
                }}>
              <span className="hyg-caret mono">{shown ? '▾' : '▸'}</span>
              <span className="hyg-title">{title}</span>
              <span className="hyg-note mono">{note}</span>
              <span className="hyg-count mono">{items.length}</span>
            </button>
            {shown && (<>
                <table className="tbl-problems tbl-hygiene">
                  <thead className="table-head">
                    <tr>
                      <th className="cell-pick"/>
                      <th>Folder</th>
                      <th>What is in it</th>
                      {audio && <th className="cell-when">{audio.head}</th>}
                      <th className="cell-act">
                        <SetAsidePicked items={items} group={title} picked={picked} onPicked={setPicked} onDone={onDone}/>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {items.map((shelf) => (<ShelfRow key={shelf.folder} shelf={shelf} columna={audio} picked={picked.has(shelf.folder)} onPicked={() => {
                            const next = new Set(picked);
                            if (!next.delete(shelf.folder))
                                next.add(shelf.folder);
                            setPicked(next);
                        }} onDone={onDone}/>))}
                  </tbody>
                </table>
              </>)}
          </div>);
        })}
    </>);
}
const OWNED_BY_LIDARR = 'Lidarr owns this file. Delete and re-download it there — Lydarr will not move a ' +
    'file Lidarr manages, because that would leave the two out of sync.';
function UnreadableNote({ files }: {
    files: Unreadable[];
}) {
    const papelera = useRecycleBin();
    const hay = (kind: string) => files.some((file) => file.kind === kind);
    return (<div className="note">
      {hay('timeout') && (<p>
          Some of these <strong>timed out</strong>, which usually means the drive was
          busy and not that the file is damaged. Over a network share several readers at
          once saturate the link. <strong>Try again</strong> when the library is idle.
        </p>)}
      {hay('file') && (<p>
          The rest <strong>could not be decoded</strong>. Retrying will not change that:
          the file is damaged, is not audio, or cannot be opened. Replace it — and
          anything Lydarr does not manage can be {papelera ? 'set aside' : 'deleted'} from
          here.
        </p>)}
      {hay('setup') && (<p>
          At least one row says <strong>ffmpeg or ffprobe was not found</strong>. That is
          an installation problem, not a problem with your files: check the tool paths in
          Settings.
        </p>)}
    </div>);
}
function UnreadableRow({ file, moment, picked, onPicked, onDone, }: {
    file: Unreadable;
    moment: (value: string | null | undefined) => string;
    picked: boolean;
    onPicked: () => void;
    onDone: () => void;
}) {
    const papelera = useRecycleBin();
    const { run, busy, failure } = useAction();
    const [confirmando, setConfirmando] = useState(false);
    const borrar = () => run(async () => {
        setConfirmando(false);
        await api.post('/api/v1/collection/delete', { ids: [file.id], confirm: !papelera });
        onDone();
    }, `aside:${file.id}`);
    return (<tr className={`table-row${picked ? ' is-picked' : ''}`}>
      <td className="cell-pick">
        <Checkbox checked={picked} onChange={onPicked} label={`select ${file.path}`}/>
      </td>
      <td className="mono cell-path" title={file.path}>
        {file.path}
      </td>
      <td className="cell-detail">
        {failure ?? file.reason ?? 'not recorded'}
      </td>
      <td className="mono cell-data cell-when">{moment(file.last_seen)}</td>
      <td className="cell-act">
        {file.kind === 'file' && !file.can_set_aside && (<span className="cell-owned" title={OWNED_BY_LIDARR}>
            Lidarr owns it
          </span>)}
        {file.kind === 'file' && file.can_set_aside && confirmando && (<ConfirmPanel warning={`It is deleted ${FOR_GOOD_BIN_OFF}.`} confirmLabel="Delete" onCancel={() => setConfirmando(false)} onConfirm={() => void borrar()}/>)}
        {file.kind === 'file' && file.can_set_aside && !confirmando && (<button className="th-action" disabled={busy} title={papelera
                ? 'Moves it to the recycle bin, with its original path. Nothing is deleted.'
                : `Deletes it ${FOR_GOOD_BIN_OFF}.`} onClick={() => (papelera ? void borrar() : setConfirmando(true))}>
            {papelera ? 'Set aside' : 'Delete…'}
          </button>)}
        <button className="th-action" disabled={busy} onClick={() => run(async () => {
            await api.post(`/api/v1/files/${file.id}/rescan`);
            onDone();
        }, `retry:${file.id}`)} title="Reads the folder again. If the file opens now, it leaves this list on its own.">
          {busy ? '…' : 'Try again'}
        </button>
      </td>
    </tr>);
}
function RetryAll({ files, picked, onPicked, loading, onDone, onResult, }: {
    files: Unreadable[];
    picked: Set<number>;
    onPicked: (ids: Set<number>) => void;
    loading: boolean;
    onDone: () => void;
    onResult: (texto: string) => void;
}) {
    const count = files.length;
    const { run, busy, failure } = useAction();
    const antes = useRef<{
        pedidos: number;
        habia: number;
    } | null>(null);
    useEffect(() => {
        if (loading || antes.current === null)
            return;
        const { pedidos, habia } = antes.current;
        antes.current = null;
        const recuperados = habia - count;
        onResult(recuperados > 0
            ? `${recuperados} of ${pedidos} could be read now. ${count} still cannot.`
            : `None of the ${pedidos} could be read this time. Nothing changed, and ` +
                `nothing was assumed about them.`);
    }, [loading, count, onResult]);
    if (count < 2)
        return null;
    const alcanzables = files.slice(0, RETRY_BATCH_MAX);
    const todos = alcanzables.every((file) => picked.has(file.id));
    const fuera = files.length - alcanzables.length;
    return (<div className="hyg-th-act">
      <Checkbox checked={todos} partial={picked.size > 0 && !todos} onChange={() => onPicked(todos ? new Set() : new Set(alcanzables.map((file) => file.id)))} label="select every file that could not be read"/>
      {fuera > 0 && (<span className="hyg-ask mono">
          {RETRY_BATCH_MAX} at a time — {fuera} more after this pass.
        </span>)}
      {picked.size > 0 && (<button className="th-cta" disabled={busy} title={failure ??
                `Reads ${picked.size} of these files again, right now. Any that opens ` +
                    `leaves this list.`} onClick={() => run(async () => {
                antes.current = { pedidos: picked.size, habia: count };
                await api.post('/api/v1/files/retry-unreadable', {
                    file_ids: [...picked],
                });
                onPicked(new Set());
                onDone();
            }, 'retry:all')}>
          {busy ? 'Reading…' : `Try ${picked.size}`}
        </button>)}
    </div>);
}
type Group = 'unreadable' | 'length' | 'invalid' | 'unused' | 'duplicates' | 'scattered' | 'hygiene';
const GROUP_LABELS: Record<Group, string> = {
    unreadable: 'COULD NOT BE READ',
    length: 'LENGTH UNREADABLE',
    invalid: 'INVALID LYRIC',
    unused: 'LYRIC NOT USED',
    duplicates: 'DUPLICATES',
    scattered: 'SCATTERED ALBUMS',
    hygiene: 'LIBRARY HYGIENE',
};
export function Problems() {
    const papelera = useRecycleBin();
    const moment = useMoment();
    const [resultado, setResultado] = useState<string | null>(null);
    const [ilegiblesMarcados, setIlegiblesMarcados] = useState<Set<number>>(new Set());
    const problems = useQuery<Problems>('/api/v1/problems');
    const [group, setGroup] = useState<Group | null>(null);
    useEffect(() => setResultado(null), [group]);
    if (!problems.data)
        return <Placeholder query={problems} empty=""/>;
    const { unreadable, invalid_lrc: invalid, duplicates, hygiene, unused_lyrics: unused, scattered, length_unreadable: length, } = problems.data;
    const counts: Record<Group, number> = {
        unreadable: unreadable.length,
        length: length.length,
        invalid: invalid.length,
        unused: unused.length,
        duplicates: duplicates.length,
        scattered: scattered.length,
        hygiene: hygiene.length,
    };
    const order: Group[] = [
        'unreadable',
        'length',
        'invalid',
        'unused',
        'duplicates',
        'scattered',
        'hygiene',
    ];
    const shown = group && counts[group] > 0 ? group : (order.find((key) => counts[key] > 0) ?? null);
    if (shown === null) {
        return (<div className="placeholder">
        Nothing needs looking at. Files that cannot be read, and lyrics that fail validation,
        would show up here.
      </div>);
    }
    return (<>
      
      <div className="prob-strip">
        {order.map((key) => (<button key={key} className={`prob-cell${shown === key ? ' is-on' : ''}${counts[key] === 0 ? ' is-empty' : ''}`} disabled={counts[key] === 0} aria-pressed={shown === key} onClick={() => setGroup(key)}>
            <span className="prob-cell-n mono">{counts[key]}</span>
            <span className="prob-cell-label mono">{GROUP_LABELS[key]}</span>
          </button>))}
      </div>

      
      {shown === 'length' && (<>
          <div className="section-head">
            <span className="section-title">Length unreadable</span>
            <span className="section-note mono">{countOf(length.length, 'file')}</span>
          </div>
          <div className="note">
            The length of these files could not be read, so{' '}
            <strong>no synced lyric can be checked against it</strong>. Their plain lyric
            is not retried for a synced one while that lasts, and once a scan reads the
            length the lyric is looked up again.
          </div>
          <div className="card">
            <table className="tbl-problems">
              <thead className="table-head">
                <tr>
                  <th>Path</th>
                </tr>
              </thead>
              <tbody>
                {length.map((file) => (<tr key={file.id}>
                    <td className="mono" title={file.path}>
                      {file.path}
                    </td>
                  </tr>))}
              </tbody>
            </table>
          </div>
        </>)}

      {shown === 'unreadable' && (<>
          <div className="section-head">
            <span className="section-title">Could not be read</span>
            <span className="section-note mono">
              {countOf(unreadable.length, 'file')} · nothing was assumed about them
            </span>
          </div>

          <UnreadableNote files={unreadable}/>

          <div className="card">
            <table className="tbl-problems">
              <thead className="table-head">
                <tr>
                  <th className="cell-pick"/>
                  <th>Path</th>
                  <th>Why</th>
                  <th className="cell-when">Last tried</th>
                  <th className="cell-act">
                    <RetryAll files={unreadable} picked={ilegiblesMarcados} onPicked={setIlegiblesMarcados} loading={problems.loading} onDone={() => problems.reload()} onResult={setResultado}/>
                  </th>
                </tr>
              </thead>
              <tbody>
                {unreadable.map((file) => (<UnreadableRow key={file.id} file={file} moment={moment} picked={ilegiblesMarcados.has(file.id)} onPicked={() => {
                    const next = new Set(ilegiblesMarcados);
                    if (!next.delete(file.id))
                        next.add(file.id);
                    setIlegiblesMarcados(next);
                }} onDone={() => problems.reload()}/>))}
              </tbody>
            </table>
          </div>

          {resultado && <p className="prob-result mono">{resultado}</p>}
        </>)}

      {shown === 'duplicates' && (<>
          <div className="section-head">
            <span className="section-title">The same audio in more than one place</span>
            <span className="section-note mono">
              {countOf(duplicates.length, 'recording')} ·{' '}
              {countOf(duplicates.reduce((count, group) => count + group.copies.length, 0), 'file')}
            </span>
          </div>

          <div className="note">
            These are matched by the <strong>hash of the audio stream</strong>, so they are the
            same recording even where the filename, the tags or the container differ. That is
            often perfectly normal — a track on its album and again on a compilation — so{' '}
            <strong>nothing is deleted and nothing is chosen for you</strong>. Each one that
            already has a lyric keeps its own <code>.lrc</code> next to it.
          </div>

          <div className="card">
            {duplicates.map((group) => (<DuplicateGroup key={group.audio_hash} group={group} onDone={() => problems.reload()}/>))}
          </div>
        </>)}

      {shown === 'invalid' && (<>
          <div className="section-head">
            <span className="section-title">Lyrics that failed validation</span>
            <span className="section-note mono">
              {countOf(invalid.length, 'file')} · flagged, never deleted
            </span>
          </div>

          <div className="note note-warn">
            <strong>Nothing here was deleted.</strong> The check is not infallible, and you may
            have corrected one of these by hand. Compare one with its tags and with Lydarr's lyric,
            then keep the file's, use Lydarr's or search again —{' '}
            {papelera
                ? 'whatever you choose, the file on disk is only ever replaced by way of the recycle bin in My Own Collection, where the previous one stays until you decide.'
                : `whatever you choose replaces the file on disk ${FOR_GOOD_BIN_OFF}.`}
          </div>

          
          {resultado && <p className="prob-result mono">{resultado}</p>}

          <div className="card">
            <table className="tbl-problems tbl-invalid">
              <thead className="table-head">
                <tr>
                  <th>Lyric file</th>
                  <th>What is wrong</th>
                  <th className="cell-act"/>
                </tr>
              </thead>
              <tbody>
                {invalid.map((file) => (<InvalidRow key={file.id} file={file} onDone={() => problems.reload()} onResult={setResultado}/>))}
              </tbody>
            </table>
          </div>
        </>)}

      {shown === 'unused' && (<>
          <div className="section-head">
            <span className="section-title">Lyric files Lydarr does not use</span>
            <span className="section-note mono">
              {countOf(unused.length, 'file')} · nothing was touched
            </span>
          </div>

          <div className="note">
            A <code>.txt</code> next to a track counts as Lydarr's only if Lydarr wrote it, so{' '}
            <strong>one it does not know is never written over</strong>: it may be your notes.
            And an edit made with another editor is not kept as yours when it does not fit the
            audio. Each one waits here for you to decide.
          </div>

          {resultado && <p className="prob-result mono">{resultado}</p>}

          <div className="card">
            <table className="tbl-problems tbl-invalid">
              <thead className="table-head">
                <tr>
                  <th>Lyric file</th>
                  <th>What is going on</th>
                  <th className="cell-act"/>
                </tr>
              </thead>
              <tbody>
                {unused.map((file) => (<UnusedRow key={`${file.kind}:${file.id}`} file={file} onDone={() => problems.reload()} onResult={setResultado}/>))}
              </tbody>
            </table>
          </div>
        </>)}

      
      {shown === 'scattered' && (<>
          <div className="section-head">
            <span className="section-title">Albums split across folders</span>
            <span className="section-note mono">
              {countOf(scattered.length, 'album')} · nothing here was moved by Lydarr
            </span>
          </div>

          
          <div className="note">
            Tracks that <strong>Lidarr keeps outside their artist's folder</strong>.
            Nothing is missing and nothing is broken — Lidarr stores every path — but it
            is rarely what you meant. <strong>Lydarr does not move them</strong>: fix it
            in Lidarr and the entry clears itself.
          </div>

          <div className="card">
            {scattered.map((album) => (<div className="dup-group" key={album.album_id}>
                <div className="sc-head">
                  <span className="sc-title">
                    {album.artist} · {album.album}
                  </span>
                </div>

                
                <div className="sc-count">
                  {album.misplaced.length} of {album.total} tracks are somewhere else
                </div>

                <div className="sc-list">
                  
                  <div className="sc-track sc-home">
                    <span />
                    <span className="sc-name">should be under</span>
                    <span className="mono sc-where" title={album.artist_folder ?? undefined}>
                      {album.artist_folder ?? 'no folder declared'}
                    </span>
                  </div>
                  {album.misplaced.map((pista) => (<div className="sc-track" key={pista.path}>
                      <span className="mono sc-num">
                        {pista.track === null ? '—' : String(pista.track).padStart(2, '0')}
                      </span>
                      <span className="sc-name">{pista.title}</span>
                      <span className="mono sc-where" title={pista.path}>
                        {pista.path.slice(0, pista.path.lastIndexOf('/'))}
                      </span>
                    </div>))}
                </div>

                
                <p className="sc-fix">
                  In Lidarr: <strong>rescan this artist</strong>, then{' '}
                  <strong>Rename tracks</strong> — Lidarr moves them back under its
                  folder, and this entry clears itself.
                </p>
              </div>))}
          </div>
        </>)}

      {shown === 'hygiene' && (<Hygiene shelves={hygiene} keptByLidarr={problems.data.hygiene_kept_by_lidarr} keptByName={problems.data.hygiene_kept_by_name} onDone={() => problems.reload()}/>)}
    </>);
}
const MINE_TEXT: Record<string, string> = {
    manual: 'You edited this lyric in Lydarr.',
    manual_external: 'You edited this lyric with another editor, and Lydarr adopted it.',
};
function MineChip({ source }: {
    source: string;
}) {
    return (<span className="chip-mine" title={MINE_TEXT[source]}>
      Yours
    </span>);
}
function DuplicateGroup({ group, onDone }: {
    group: Duplicate;
    onDone: () => void;
}) {
    return (<div className="dup-group">
      <div className="dup-head">
        <span className="lbl">Audio</span>
        <span className="mono dup-hash" title="MD5 of the audio stream — the same one ffmpeg prints">
          {group.audio_hash}
          {group.copies[0]?.duration_s ? ` · ${clock(group.copies[0].duration_s)}` : ''}
          {group.copies[0]?.bitrate
            ? ` · ${Math.round(group.copies[0].bitrate / 1000)} kbps`
            : ''}
        </span>
        <span className="dup-count mono">
          {countOf(group.copies.length, 'copy', 'copies')}
          {group.extra > 0 ? ` · ${formatCount(group.extra)} spare` : ''}
        </span>
      </div>

      {group.finding && FINDINGS[group.finding] && (<p className="dup-finding">{FINDINGS[group.finding]}</p>)}

      <div className="dup-cards">
        {group.copies.map((copy) => (<DuplicateCopy key={copy.id} copy={copy} onDone={onDone}/>))}
      </div>
    </div>);
}
function DuplicateCopy({ copy, onDone }: {
    copy: Copy;
    onDone: () => void;
}) {
    const papelera = useRecycleBin();
    const { run, busy } = useAction();
    const [confirmando, setConfirmando] = useState(false);
    const borrar = () => run(async () => {
        setConfirmando(false);
        await api.post('/api/v1/collection/delete', { ids: [copy.id], confirm: !papelera });
        onDone();
    }, `aside:${copy.id}`);
    const dir = copy.path.slice(0, copy.path.lastIndexOf('/') + 1);
    const name = copy.path.slice(copy.path.lastIndexOf('/') + 1);
    return (<div className={`dup-card${copy.spare ? ' is-spare' : ''}`}>
      <span className={`dup-verdict${copy.spare ? ' is-spare' : ''}`}>
        {copy.spare
            ? `${enTabla(PLACES, copy.place) ?? 'somewhere unexpected'} · spare`
            : enTabla(PLACES, copy.place) ?? 'somewhere unexpected'}
      </span>
      <div className="dup-fields">
        <span className="lbl">Path</span>
        <span className="mono dup-val" title={dir}>
          {dir}
        </span>
        <span className="lbl">File</span>
        <span className="mono dup-val" title={name}>
          {name}
        </span>
        <span className="lbl">Info</span>
        <span className="mono dup-info">
          {copy.extension ?? '—'}
          {copy.size ? ` · ${Math.round(copy.size / 1024 / 1024)} MB` : ''}
          {copy.has_lrc ? ' · has .lrc' : ''}
        </span>
        <span className="lbl">Lidarr</span>
        <span className="dup-info">
          {copy.release
            ? `${copy.release.artist} — ${copy.release.album}, ${copy.release.track}`
            : copy.cataloged
                ? 'in the catalogue, but its track is gone'
                : 'not in the catalogue'}
        </span>
      </div>
      
      {copy.spare && (<span className="dup-act">
          {copy.can_set_aside && confirmando ? (<ConfirmPanel warning={`It is deleted ${FOR_GOOD_BIN_OFF}.`} confirmLabel="Delete" onCancel={() => setConfirmando(false)} onConfirm={() => void borrar()}/>) : copy.can_set_aside ? (<button className="th-action" disabled={busy} title={papelera
                    ? 'Moves it to the recycle bin in My Own Collection, with its original path. Nothing is deleted, and Lidarr is not touched.'
                    : `Deletes it ${FOR_GOOD_BIN_OFF}. Lidarr is not touched.`} onClick={() => (papelera ? void borrar() : setConfirmando(true))}>
              {papelera ? 'Set aside' : 'Delete…'}
            </button>) : (<span className="cell-owned" title="Lidarr has this file in its catalogue, so it is Lidarr's to move. Delete it there and let Lidarr re-import.">
              Lidarr has it
            </span>)}
        </span>)}
    </div>);
}
function InvalidRow({ file, onDone, onResult, }: {
    file: InvalidLrc;
    onDone: () => void;
    onResult: (texto: string) => void;
}) {
    const papelera = useRecycleBin();
    const [comparing, setComparing] = useState(false);
    const mine = file.source !== null && file.source in MINE_TEXT;
    const detalle = (file.lrc_issues ?? []).map(issueText).join(' · ');
    return (<tr className="table-row">
      {comparing && (<td style={{ display: 'contents' }}>
          <LrcCompare fileId={file.id} onClose={() => setComparing(false)} onDecided={(decision, respuesta) => {
                setComparing(false);
                onResult(decisionResult(decision, respuesta, papelera, '.lrc'));
                onDone();
            }}/>
        </td>)}
      <td className="mono cell-path" title={file.lrc_path}>
        {file.lrc_path}
      </td>
      
      <td className="cell-detail" title={detalle}>
        {mine && <MineChip source={file.source as string}/>}
        {detalle}
      </td>
      
      <td className="cell-act">
        <button className="th-action" title="Puts this .lrc next to the audio tags and Lydarr's lyric, so you can decide which one stays." onClick={() => setComparing(true)}>
          Compare…
        </button>
      </td>
    </tr>);
}
function unusedText(file: UnusedLyric): string {
    if (file.kind === 'not_captured' && file.issues?.includes('differs_from_lydarr'))
        return !file.has_lydarr_lyric
            ? 'This file has a lyric, and Lydarr has none for this song. Compare them to choose which one stays.'
            : "This file says something different from Lydarr's lyric for this song. Compare them to choose which one stays.";
    if (file.kind === 'not_captured')
        return `Your edit was not kept as your lyric: ${(file.issues ?? []).map(issueText).join(' · ')}.`;
    if (file.lydarr_says_instrumental)
        return "LRCLIB says it's instrumental, but there is a lyric file next to it. Use it as yours, or keep it.";
    if (!file.has_lydarr_lyric)
        return 'Lydarr has no lyric for this file, and this .txt next to it may be one. Use it as yours, or keep it.';
    return file.blocks_lyric
        ? 'Lydarr does not know this .txt, so its plain lyric is not written over it.'
        : 'Lydarr does not know this .txt. The synced lyric is in the .lrc, so this one is spare.';
}
function UnusedRow({ file, onDone, onResult, }: {
    file: UnusedLyric;
    onDone: () => void;
    onResult: (texto: string) => void;
}) {
    const papelera = useRecycleBin();
    const { run, busy, failure } = useAction();
    const [comparing, setComparing] = useState(false);
    const [confirmando, setConfirmando] = useState(false);
    const [aviso, setAviso] = useState<string | null>(null);
    const decidir = (decision: 'replace' | 'keep' | 'use', confirm = false) => run(async () => {
        setConfirmando(false);
        setAviso(null);
        try {
            await api.post(`/api/v1/files/${file.id}/foreign-txt`, { decision, confirm });
        }
        catch (error) {
            if (error instanceof ApiError && error.code === 'density') {
                setAviso(error.message);
                return;
            }
            if (error instanceof ApiError && error.code === 'shared_lyric') {
                setComparing(true);
                return;
            }
            throw error;
        }
        onResult(decision === 'use'
            ? 'It is your lyric now. Lydarr does not replace it on its own.'
            : decision === 'keep'
                ? `Kept ${file.lyric_path}.`
                : `The .txt ${wentAway(papelera)}${file.blocks_lyric ? ", and Lydarr's lyric took its place" : ''}.`);
        onDone();
    }, `${decision}:${file.id}`);
    const sinLetra = file.kind === 'foreign_txt' && !file.has_lydarr_lyric;
    const detalle = unusedText(file);
    return (<tr className="table-row">
      {comparing && (<td style={{ display: 'contents' }}>
          <LrcCompare fileId={file.id} onClose={() => setComparing(false)} onDecided={(decision, respuesta) => {
                setComparing(false);
                onResult(decisionResult(decision, respuesta, papelera, extensionOf(file.lyric_path)));
                onDone();
            }}/>
        </td>)}
      <td className="mono cell-path" title={file.lyric_path}>
        {file.lyric_path}
      </td>
      <td className="cell-detail" title={detalle}>
        {failure ?? detalle}
      </td>
      <td className="cell-act">
        {file.kind === 'not_captured' && (<button className="th-action" title="Puts your edit next to the audio tags and Lydarr's lyric, so you can decide which one stays." onClick={() => setComparing(true)}>
            Compare…
          </button>)}
        {file.kind === 'foreign_txt' && confirmando && (<ConfirmPanel warning={`The .txt is deleted ${FOR_GOOD_BIN_OFF}.`} confirmLabel="Replace" onCancel={() => setConfirmando(false)} onConfirm={() => void decidir('replace')}/>)}
        {sinLetra && aviso && (<ConfirmPanel warning={aviso} confirmLabel="Use it anyway" onCancel={() => setAviso(null)} onConfirm={() => void decidir('use', true)}/>)}
        {sinLetra && !aviso && (<>
            <button className="th-action" disabled={busy} title="Keeps it as your lyric, after checking it fits this audio. Lydarr does not replace it on its own." onClick={() => void decidir('use')}>
              Use it
            </button>
            <button className="th-action" disabled={busy} title="Leaves it as it is. Lydarr asks again only if it changes." onClick={() => void decidir('keep')}>
              Keep
            </button>
          </>)}
        {file.kind === 'foreign_txt' && !sinLetra && !confirmando && (<>
            <button className="th-action" disabled={busy} title={`The .txt ${goesAway(papelera)}${file.blocks_lyric ? ", and Lydarr writes its lyric in its place" : ''}.`} onClick={() => (papelera ? void decidir('replace') : setConfirmando(true))}>
              {papelera ? 'Replace' : 'Replace…'}
            </button>
            <button className="th-action" disabled={busy} title="Leaves the .txt as it is. Lydarr asks again only if it changes." onClick={() => void decidir('keep')}>
              Keep
            </button>
          </>)}
      </td>
    </tr>);
}

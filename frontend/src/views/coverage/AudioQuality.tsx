import { WorldLabel } from '../../components/WorldLabel';
import { WorldName } from '../../components/WorldName';
import { useCallback, useMemo, useState } from 'react';
import { useQuery } from '../../api/hooks';
import { Legend, StackBar, type Segment } from '../../components/CoverageBars';
import type { Freshness } from '../../components/PanelFreshness';
import { PagedModal } from '../../components/PagedModal';
import { PanelQualityMap, type MapRow } from '../../components/PanelQualityMap';
import { TrackInspector } from '../../components/TrackInspector';
import { useRelativeMoment } from '../../hooks/useMoment';
import { useReloadWhenDone } from '../../hooks/useReloadWhenDone';
import { COVERAGE_LOCKS } from '../../hooks/useRunningTasks';
import { khz } from '../../services/frecuencia';
import { humanSize } from '../../services/tamano';
import { escalones, GAMA, peorTramo, ROJO, SIN_SITIO, sueloDeReemplazo, type WorldQuality } from './calidad';
import { type FilaDeMejora, Mejoras } from './Mejoras';
import { corto, MEJORAS_RECIENTES, periodo, TODO, trazar } from './serie';
import { formatCount } from '../../services/cifras';
import { qualityShort } from '../../services/calidadAudio';
const f = (n: number) => formatCount(n);
const plural = (n: number, una: string, varias = `${una}s`) => `${f(n)} ${n === 1 ? una : varias}`;
export interface AudioQuality {
    files_total: number;
    both_worlds: WorldQuality;
    by_world: Record<'lidarr' | 'own' | 'loose', WorldQuality>;
    not_catalogued?: {
        extension: string;
        files: number;
    }[];
}
interface Detalles {
    cutoff: {
        below_cutoff: number;
        lidarr_will_upgrade: number;
        not_followed: number;
    };
    worth_replacing_top: Record<'lidarr' | 'own', {
        artist: string;
        files: number;
        worth_replacing: number;
        pct: number;
    }[]>;
}
export function AudioQuality({ quality, needsYou, freshness, onNeedsYou, onChanged, }: {
    quality: AudioQuality;
    needsYou: Record<'lidarr' | 'own', Partial<Record<string, number>>> | undefined;
    freshness: Freshness;
    onNeedsYou: () => void;
    onChanged: () => void;
}) {
    const detalles = useQuery<Detalles>('/api/v1/coverage/quality-details');
    const { reload } = detalles;
    useReloadWhenDone(COVERAGE_LOCKS, reload);
    const hace = useRelativeMoment();
    const fuente = `Read from the files · last scan ${hace(freshness.disk_scan.at)}`;
    const [celda, setCelda] = useState<{
        fila: MapRow;
        nombre: string;
        rate: number;
        n: number;
        desde: number;
    } | null>(null);
    const [pista, setPista] = useState<number | null>(null);
    const dos = quality.both_worlds;
    const tramos = dos.map.rows.filter((r) => r.kind === 'bitrate');
    const peor = peorTramo(tramos)?.files ?? 0;
    const suelo = sueloDeReemplazo(dos.map);
    const altoConPerdida = tramos.filter((r) => r.floor_kbps !== 0).reduce((a, r) => a + r.files, 0);
    const cabecera: Segment[] = [
        { n: dos.lossless, bg: GAMA[1], label: 'lossless' },
        { n: altoConPerdida, bg: GAMA[4], label: suelo ? `lossy, ${suelo} kbps or more` : 'lossy' },
        { n: peor, bg: ROJO, swatch: 'color-mix(in oklch, var(--err) 75%, var(--bg-panel))', label: 'worth replacing' },
        ...(dos.files_total - dos.lossless - altoConPerdida - peor > 0
            ? [{ n: dos.files_total - dos.lossless - altoConPerdida - peor, bg: SIN_SITIO, label: 'quality not read' }]
            : []),
    ];
    const sueltos = quality.by_world.loose.files_total;
    const ilegibles = (needsYou?.lidarr.read_errors ?? 0) + (needsYou?.own.read_errors ?? 0);
    const sinCatalogar = quality.not_catalogued ?? [];
    return (<>
      <section className="pan-section quaver">
        <div className="pan-section-head">
          <span className="pan-section-title">Audio quality</span>
          <span className="pan-section-note">read from the files themselves, not from what Lidarr says</span>
        </div>
        <div className="cov-body" style={{ padding: 18, gap: 8 }}>
          <div className="cov-hero">
            <span className="cov-hero-n" title={fuente}>
              {dos.files_total ? `${((dos.lossless / dos.files_total) * 100).toFixed(1)}%` : '—'}
            </span>
            <span className="cov-hero-label">of your {f(dos.files_total)} tracks are lossless</span>
          </div>
          <StackBar segments={cabecera}/>
          <Legend segments={cabecera}/>
        </div>
        <div className="cov-by-world cov-aq-worlds">
          <ColumnaDeMundo nombre="LIDARR" color="var(--cov-lidarr)" tono="is-lidarr" w={quality.by_world.lidarr} ilegibles={needsYou?.lidarr.read_errors ?? 0} corte={detalles.data?.cutoff} peores={detalles.data?.worth_replacing_top.lidarr ?? []} fuente={fuente}/>
          <ColumnaDeMundo nombre="YOUR OWN COLLECTION" color="var(--cov-own)" tono="is-own" w={quality.by_world.own} ilegibles={needsYou?.own.read_errors ?? 0} peores={detalles.data?.worth_replacing_top.own ?? []} fuente={fuente}/>
        </div>
        {(sueltos > 0 || ilegibles > 0 || sinCatalogar.length > 0) && (<div className="pan-foot" style={{ margin: 0, padding: '0 18px 14px' }}>
            {(sueltos > 0 || ilegibles > 0) && (<>
                {[
                    sueltos ? `The ${plural(sueltos, 'loose file')}` : '',
                    ilegibles ? `${sueltos ? 'the' : 'The'} ${f(ilegibles)} that could not be read` : '',
                ]
                    .filter(Boolean)
                    .join(' and ')}{' '}
                {sueltos + ilegibles === 1 ? 'is' : 'are'} in{' '}
                <a href="#needs" onClick={(e) => (e.preventDefault(), onNeedsYou())}>
                  Needs you →
                </a>
              </>)}
            
            {sinCatalogar.length > 0 && (<div className="note note-warn" style={{ marginTop: 8 }}>
                <strong>
                  Lidarr manages {f(sinCatalogar.reduce((n, i) => n + i.files, 0))} files Lydarr is not
                  cataloguing
                </strong>{' '}
                ({sinCatalogar.map((i) => `.${i.extension}`).join(', ')}). They get no lyrics and do not
                count anywhere here. Add the extension in Settings, Library.
              </div>)}
          </div>)}
      </section>

      <MejorasDeCalidad floors={tramos.map((r) => r.floor_kbps ?? 0)}/>

      <section className="pan-section quaver">
        <div className="pan-section-head">
          <span className="pan-section-title">Quality map</span>
          <span className="pan-section-note">bit depth or bitrate against sample rate, both worlds</span>
        </div>
        <PanelQualityMap map={dos.map} total={dos.files_total} onCell={(fila, nombre, rate) => setCelda({ fila, nombre, rate, n: fila.cells[dos.map.rates.indexOf(rate)], desde: 0 })}/>
        <div className="pan-foot" style={{ margin: 0, padding: '0 18px 14px' }}>
          Files per cell; click one to see them.
        </div>
      </section>

      
      {celda && pista === null && (<PagedModal<CellFile> title={`${celda.nombre} · ${khz(celda.rate)} kHz`} count={(total) => plural(total, 'file')} url={(offset, limit) => `/api/v1/coverage/quality-cell?row=${encodeURIComponent(celda.fila.key)}&rate=${celda.rate}&offset=${offset}&limit=${limit}`} offset={celda.desde} onOffset={(desde) => setCelda({ ...celda, desde })} head={['Track', 'Artist · album', 'Path']} row={(r) => (<tr className="table-row is-clickable" key={r.file_id} onClick={() => setPista(r.file_id)}>
              <td style={{ whiteSpace: 'nowrap' }}>
                <WorldName world={r.world}>{r.track ?? '—'}</WorldName>
              </td>
              <td className="cell-data" style={{ whiteSpace: 'nowrap' }}>
                {r.artist ?? '—'} · {r.album ?? '—'}
              </td>
              <td className="mono cell-path" style={{ whiteSpace: 'normal', overflowWrap: 'anywhere' }}>
                {r.path}
              </td>
            </tr>)} note="A track opens the inspector." width={860} onClose={() => setCelda(null)}/>)}
      {pista !== null && (<TrackInspector fileId={pista} onClose={() => setPista(null)} onChanged={() => (onChanged(), reload())}/>)}
    </>);
}
interface CellFile {
    file_id: number;
    world: 'lidarr' | 'own';
    track: string | null;
    artist: string | null;
    album: string | null;
    path: string;
}
function ColumnaDeMundo({ nombre, color, tono, w, ilegibles, corte, peores, fuente, }: {
    nombre: string;
    color: string;
    tono: string;
    w: WorldQuality;
    ilegibles: number;
    corte?: Detalles['cutoff'];
    peores: Detalles['worth_replacing_top']['lidarr'];
    fuente: string;
}) {
    const lista = escalones(w);
    const visibles = lista.filter((e) => e.n > 0);
    const tramos = w.map.rows.filter((r) => r.kind === 'bitrate');
    const peor = peorTramo(tramos)?.files ?? 0;
    const suelo = sueloDeReemplazo(w.map);
    const formatos = w.formats ?? [];
    return (<div className="cov-aq-world">
      <div className="cov-hero">
        <WorldLabel label={nombre} color={color}/>
        <span className={`cov-world-n ${tono}`} title={fuente} style={{ fontSize: 18 }}>
          {w.files_total ? `${((w.lossless / w.files_total) * 100).toFixed(1)}%` : '—'}
        </span>
        <span className="cov-hero-label is-sm" style={{ color: 'var(--text-muted)' }}>
          lossless · {f(w.lossless)} of {f(w.files_total)}
        </span>
      </div>

      <div className="cov-aq-block">
        <span className="pan-headline-label">QUALITY</span>
        <StackBar size="mid" segments={visibles.map((e) => ({ n: e.n, bg: e.bg, title: `${f(e.n)} ${e.label}` }))}/>
        <div className="cov-aq-key">
          {visibles.map((e) => (<span key={e.key} style={{ display: 'contents' }}>
              <span className="pan-swatch" style={{ background: e.bg }}/>
              <span className="mono">{f(e.n)}</span>
              <span>{e.label}</span>
            </span>))}
        </div>
      </div>

      <div className="cov-aq-block">
        <span className="pan-headline-label">FORMATS</span>
        <div className="cov-aq-formats">
          {formatos.map((fm) => (<span key={fm.extension} style={{ display: 'contents' }}>
              <span className="mono is-ext" title={fm.codec ?? undefined}>
                {fm.extension.toUpperCase()}
              </span>
              <span className="mono">{f(fm.files)}</span>
              <span className="mono is-size">{humanSize(fm.size_bytes)}</span>
              <span>{fm.quality ?? 'mixed'}</span>
            </span>))}
        </div>
        
        {ilegibles > 0 && (<div className="cov-note">
            Includes {plural(ilegibles, 'file')} that could not be read, so the formats add up to more
            than the {f(w.files_total)} above.
          </div>)}
      </div>

      <div className="cov-aq-block">
        <span className="pan-headline-label">WORTH REPLACING</span>
        <div className="cov-aq-worth">
          <span className="cov-aq-worth-n">{f(peor)}</span>
          <span>lossy files{suelo ? ` below ${suelo} kbps` : ''}</span>
        </div>
        {corte && corte.below_cutoff > 0 && (<div className="cov-aq-worth">
            <span className="cov-aq-cutoff">{f(corte.below_cutoff)}</span>
            <span style={{ color: 'var(--text-muted)' }} title={`${f(corte.lidarr_will_upgrade)} are followed, so Lidarr will look for a better copy; ${f(corte.not_followed)} are not followed and stay as they are.`}>
              below your Lidarr profile ("cutoff unmet") · Lidarr will upgrade {f(corte.lidarr_will_upgrade)}
            </span>
          </div>)}
        {peores.length > 0 && (<div className="cov-aq-worst">
            {peores.map((r) => (<div className="cov-aq-worst-row" key={r.artist} title={`${f(r.worth_replacing)} of ${f(r.files)}${suelo ? ` below ${suelo} kbps` : ''}`}>
                <span>{r.artist}</span>
                <span className="mono">
                  {f(r.worth_replacing)} of {f(r.files)}
                </span>
                <div className="cov-aq-worst-bar">
                  <span style={{ width: `${r.pct}%` }}/>
                </div>
                <span className="mono">{Math.round(r.pct)}%</span>
              </div>))}
          </div>)}
      </div>
    </div>);
}
interface Calidad {
    codec: string | null;
    quality: string;
    bit_depth: number | null;
    sample_rate: number | null;
    bitrate_floor_kbps: number | null;
}
interface Mejora {
    from: Calidad;
    to: Calidad;
    when: string;
}
interface Upgrades {
    since: string | null;
    files_upgraded: number;
    loose: number;
    by_world: {
        lidarr: {
            albums: number;
            tracks: number;
            items: (Mejora & {
                album_id: number;
                album: string;
                artist: string;
                tracks: number;
                mixed: boolean;
            })[];
        };
        own: {
            tracks: number;
            items: (Mejora & {
                file_id: number;
                title: string | null;
                artist: string | null;
            })[];
        };
    };
}
function calidadCorta(c: Calidad, floors: number[]): string {
    const codec = (c.codec ?? '?').toUpperCase();
    if (c.quality === 'lossless')
        return qualityShort({ ...c, lossy: false });
    if (c.bitrate_floor_kbps === null)
        return codec;
    if (c.bitrate_floor_kbps === 0) {
        const encima = floors.filter((x) => x > 0).at(-1);
        return encima ? `${codec} < ${encima}` : codec;
    }
    return `${codec} ${c.bitrate_floor_kbps}+`;
}
function MejorasDeCalidad({ floors }: {
    floors: number[];
}) {
    const [dias, setDias] = useState<number>(30);
    const mejoras = useQuery<Upgrades>(`/api/v1/coverage/upgrades?limit=${MEJORAS_RECIENTES}${dias ? `&days=${dias}` : ''}`);
    const serie = useQuery<{
        points: {
            date: string;
            lossless_pct: number | null;
        }[];
    }>(`/api/v1/coverage/history?days=${dias || TODO}`);
    const { reload: r1 } = mejoras;
    const { reload: r2 } = serie;
    const recargar = useCallback(() => (r1(), r2()), [r1, r2]);
    useReloadWhenDone(COVERAGE_LOCKS, recargar);
    const puntos = useMemo(() => (serie.data?.points ?? []).flatMap((p) => p.lossless_pct === null ? [] : [{ date: p.date, value: p.lossless_pct }]), [serie.data]);
    const dibujo = useMemo(() => trazar(puntos, dias, true), [puntos, dias]);
    const primero = puntos[0];
    const ultimo = puntos[puntos.length - 1];
    const cambio = primero && ultimo ? `${primero.value}% → ${ultimo.value}% ${periodo(primero.date, ultimo.date, dias)}` : '';
    const m = mejoras.data;
    const filas: FilaDeMejora[] = m
        ? [
            ...m.by_world.lidarr.items.map((a) => ({
                key: `a${a.album_id}`,
                que: a.album,
                quien: `${a.artist} · album · ${plural(a.tracks, 'track')}`,
                titulo: a.mixed ? 'Not every track went the same way; this is the most common.' : undefined,
                de: calidadCorta(a.from, floors),
                a: calidadCorta(a.to, floors),
                cuando: a.when,
            })),
            ...m.by_world.own.items.map((t) => ({
                key: `t${t.file_id}`,
                que: t.title ?? '—',
                quien: `${t.artist ?? '—'} · track · your own collection`,
                de: calidadCorta(t.from, floors),
                a: calidadCorta(t.to, floors),
                cuando: t.when,
            })),
        ]
            .sort((x, y) => (x.cuando < y.cuando ? 1 : -1))
            .slice(0, MEJORAS_RECIENTES)
        : [];
    const partes = m
        ? [
            m.by_world.lidarr.albums ? plural(m.by_world.lidarr.albums, 'album') : '',
            m.by_world.own.tracks ? plural(m.by_world.own.tracks, 'track') : '',
            m.loose ? `${f(m.loose)} loose` : '',
        ].filter(Boolean)
        : [];
    return (<Mejoras titulo="Quality upgrades" nota="files swapped for a better copy, both worlds" dias={dias} onDias={setDias} cifra={m ? m.files_upgraded : null} etiqueta="files upgraded" fuente="From the replacements Lydarr recorded" desglose={partes.length > 0 && <span className="cov-note">· {partes.join(', ')}</span>} junto={cambio && (<span className="mono" style={{ fontSize: 11.5, color: 'var(--text-2)' }}>
            lossless {cambio}
          </span>)} filas={filas} vacio={m ? 'No file was upgraded in this period.' : ''} desde={m?.since} antes="Lydarr did not record earlier upgrades.">
      <svg className="cov-chart" viewBox="0 0 600 120" preserveAspectRatio="none" role="img" aria-label={`Lossless share ${cambio}`}>
        <path d={dibujo.area} fill="var(--cov-lidarr)" opacity=".14"/>
        <path d={dibujo.linea} fill="none" stroke="var(--cov-lidarr)" strokeWidth="1.5" strokeLinejoin="round" vectorEffect="non-scaling-stroke"/>
      </svg>
      {primero && ultimo && (<div className="cov-ticks" style={{ position: 'static', display: 'flex', justifyContent: 'space-between' }}>
          <span style={{ position: 'static' }}>{corto(primero.date)}</span>
          <span style={{ position: 'static' }}>{corto(ultimo.date)}</span>
        </div>)}
      <div className="cov-note">
        Share of lossless tracks over time, all files on disk, one snapshot a day.
      </div>
    </Mejoras>);
}

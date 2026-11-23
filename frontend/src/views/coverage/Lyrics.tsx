import { WorldLabel } from '../../components/WorldLabel';
import { WorldName } from '../../components/WorldName';
import { useCallback, useMemo, useState } from 'react';
import { useQuery } from '../../api/hooks';
import { BarRows, FractionRows, Legend, StackBar, type Segment, } from '../../components/CoverageBars';
import type { Freshness } from '../../components/PanelFreshness';
import { Pager } from '../../components/Pager';
import { useRelativeMoment } from '../../hooks/useMoment';
import { useReloadWhenDone } from '../../hooks/useReloadWhenDone';
import { COVERAGE_LOCKS } from '../../hooks/useRunningTasks';
import { href } from '../../router';
import { coincide, palabras } from '../../services/filtro';
import { enTabla } from '../../services/tabla';
import { Mejoras } from './Mejoras';
import { corto, MEJORAS_RECIENTES, periodo, RANGOS, TODO, trazar } from './serie';
import { formatCount } from '../../services/cifras';
const f = (n: number) => formatCount(n);
const D = (c: string) => `color-mix(in oklch, ${c} 68%, var(--bg-panel))`;
const COLOR = {
    synced: D('var(--lyr-synced)'),
    plain: D('var(--plain)'),
    inst: D('var(--inst)'),
    none: D('var(--err)'),
    other: D('var(--text-dim)'),
};
export interface WorldLyrics {
    files_total: number;
    breakdown: {
        synced: number;
        plain: number;
        instrumental: number;
        none: number;
    };
    searched: number;
    possible_instrumental: number;
    out_of_scope: number;
    pipeline: {
        sound: number;
        not_found: number;
        possible_instrumental: number;
        never_searched: number;
    };
    sound_origin: {
        lrclib: number;
        imported: number;
        human: number;
        other: number;
    };
    search_results: {
        searched: number;
        synced: number;
        plain: number;
        instrumental: number;
        not_found: number;
        possible_instrumental: number;
        other: number;
    };
}
export interface ArtistRow {
    world: 'lidarr' | 'own';
    artist_id: number | null;
    name: string;
    files_total: number;
    synced: number;
    plain: number;
    instrumental: number;
    never_searched: number;
    not_found: number;
}
interface ReleaseType {
    release_type: string;
    files: number;
    sound: number;
}
const EN_ESPERA = 5;
const POR_PAGINA = 15;
export function Lyrics({ total, byWorld, ownSearch, freshness, onNeedsYou, }: {
    total: WorldLyrics;
    byWorld: Record<'lidarr' | 'own' | 'loose', WorldLyrics>;
    ownSearch: boolean;
    freshness: Freshness;
    onNeedsYou: () => void;
}) {
    const artistas = useQuery<{
        items: ArtistRow[];
        without_artist: {
            loose: number;
        };
    }>('/api/v1/coverage/by-artist');
    const tipos = useQuery<{
        items: ReleaseType[];
    }>('/api/v1/coverage/by-release-type');
    const { reload: r1 } = artistas;
    const { reload: r2 } = tipos;
    const recargar = useCallback(() => (r1(), r2()), [r1, r2]);
    useReloadWhenDone(COVERAGE_LOCKS, recargar);
    const hace = useRelativeMoment();
    const fuente = `From Lydarr's lyric records · last reconcile ${hace(freshness.reconcile.at)}`;
    const conLetra = (w: WorldLyrics) => w.breakdown.synced + w.breakdown.plain;
    const lidarr = byWorld.lidarr;
    const propia = byWorld.own;
    const cabecera: Segment[] = [
        { n: conLetra(lidarr), bg: 'var(--cov-lidarr)', label: 'from Lidarr' },
        { n: conLetra(propia), bg: 'var(--cov-own)', label: 'your own collection' },
    ];
    const filas = artistas.data?.items ?? [];
    const sueltos = artistas.data?.without_artist.loose ?? byWorld.loose.files_total;
    return (<>
      <section className="pan-section quaver">
        <div className="pan-section-head">
          <span className="pan-section-title">Lyrics</span>
          <span className="pan-section-note">how far each world is, Lidarr's and yours</span>
        </div>
        <div className="cov-body cov-body-wide">
          <div className="cov-body" style={{ padding: 0, gap: 8 }}>
            <div className="cov-hero">
              <span className="cov-hero-n" title={fuente}>
                {f(conLetra(lidarr) + conLetra(propia))}
              </span>
              <span className="cov-hero-label">tracks with their lyric next to them</span>
            </div>
            <StackBar segments={cabecera}/>
            <Legend segments={cabecera}/>
          </div>
          <div className="cov-worlds" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 300px), 1fr))' }}>
            <TarjetaDeMundo nombre="LIDARR" color="var(--cov-lidarr)" tono="is-lidarr" w={lidarr} fuente={fuente}/>
            <TarjetaDeMundo nombre="YOUR OWN COLLECTION" color="var(--cov-own)" tono="is-own" w={propia} fuente={fuente} insignia={<span className={`cov-badge${ownSearch ? ' is-on' : ''}`} title="From Settings › Library">
                  {ownSearch ? 'AUTOMATIC SEARCH ON' : 'AUTOMATIC SEARCH OFF'}
                </span>}/>
          </div>
        </div>
      </section>

      <div className="cov-grid">
        <LoQueDevolvieron total={total}/>
        <DeDondeVinieron total={total}/>
        <section className="pan-section quaver">
          <div className="pan-section-head">
            <span className="pan-section-title">By release type</span>
            <span className="pan-section-note">.lrc written, of the tracks on your disk</span>
          </div>
          <div className="cov-body">
            <FractionRows rows={[
            ...(tipos.data?.items ?? []).map((t) => ({
                label: t.release_type,
                n: t.sound,
                of: t.files,
                bg: 'var(--cov-lidarr)',
                title: `${f(t.sound)} .lrc of ${f(t.files)} tracks`,
            })),
            {
                label: 'Own collection',
                n: propia.pipeline.sound,
                of: propia.files_total,
                bg: 'var(--cov-own)',
                title: `${f(propia.pipeline.sound)} .lrc of ${f(propia.files_total)} tracks`,
            },
        ]}/>
            <div className="pan-foot" style={{ marginTop: 0 }}>
              The striped part is still waiting to be searched or was not found.
            </div>
          </div>
        </section>
        <LosQueMasEsperan filas={filas} esperan={lidarr.pipeline.never_searched + propia.pipeline.never_searched}/>
        <AlLargoDelTiempo />
        <MejorasDeLetra />
        <PorArtista filas={filas} sueltos={sueltos} onNeedsYou={onNeedsYou}/>
      </div>
    </>);
}
function TarjetaDeMundo({ nombre, color, tono, w, fuente, insignia, }: {
    nombre: string;
    color: string;
    tono: string;
    w: WorldLyrics;
    fuente: string;
    insignia?: React.ReactNode;
}) {
    const sinEncontrar = w.pipeline.not_found + w.pipeline.possible_instrumental;
    const espera = w.pipeline.never_searched;
    const otros = Math.max(0, w.files_total -
        w.breakdown.synced -
        w.breakdown.plain -
        w.breakdown.instrumental -
        sinEncontrar -
        espera -
        w.out_of_scope);
    const arriba: Segment[] = [
        { n: w.breakdown.synced, bg: COLOR.synced, label: 'synced' },
        { n: w.breakdown.plain, bg: COLOR.plain, label: 'plain' },
        { n: w.breakdown.instrumental, bg: COLOR.inst, label: 'instrumental' },
        { n: sinEncontrar, bg: COLOR.none, label: 'searched, not found' },
        ...(otros ? [{ n: otros, bg: COLOR.other, label: 'other states' }] : []),
    ];
    const abajo: Segment[] = [
        {
            n: espera,
            bg: 'var(--cov-hatch)',
            swatch: 'var(--border-strong)',
            label: 'waiting to be searched',
        },
        ...(w.out_of_scope
            ? [{ n: w.out_of_scope, bg: 'var(--bg-inset)', outline: true, label: 'not searched' }]
            : []),
    ];
    const base = w.files_total - w.breakdown.instrumental;
    const tiene = w.breakdown.synced + w.breakdown.plain;
    return (<div className="cov-world" style={{ gap: 9 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
        <WorldLabel label={nombre} color={color}/>
        {insignia}
      </div>
      <div className="cov-hero">
        <span className={`cov-world-n ${tono}`} title={fuente}>
          {base ? `${((tiene / base) * 100).toFixed(1)}%` : '—'}
        </span>
        <span className="cov-hero-label is-sm">of the tracks that can have a lyric have one</span>
      </div>
      <StackBar size="mid" segments={[...arriba, ...abajo]}/>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
        <Legend segments={arriba}/>
        <Legend segments={abajo}/>
      </div>
      <div className="cov-note">
        <span className="mono">{f(tiene)}</span> of <span className="mono">{f(base)}</span>
        {w.breakdown.instrumental > 0
            ? `, leaving out ${f(w.breakdown.instrumental)} instrumental${w.breakdown.instrumental === 1 ? '' : 's'}.`
            : '.'}
      </div>
    </div>);
}
function LoQueDevolvieron({ total }: {
    total: WorldLyrics;
}) {
    const b = total.search_results;
    const filas = [
        { label: 'synced', n: b.synced, bg: COLOR.synced },
        { label: 'plain', n: b.plain, bg: COLOR.plain },
        { label: 'instrumental', n: b.instrumental, bg: COLOR.inst },
        { label: 'not found', n: b.not_found, bg: COLOR.none },
        { label: 'maybe instrumental', n: b.possible_instrumental, bg: COLOR.inst },
    ];
    const otros = b.other;
    return (<section className="pan-section quaver">
      <div className="pan-section-head">
        <span className="pan-section-title">What the searches returned</span>
        <span className="pan-section-note">{f(b.searched)} tracks searched at least once</span>
      </div>
      <div className="cov-body">
        <BarRows rows={[...filas, ...(otros ? [{ label: 'other states', n: otros, bg: COLOR.other }] : [])]}/>
        <div className="pan-foot" style={{ marginTop: 0 }}>
          Every track Lydarr has asked LRCLIB about, by what came back.
        </div>
      </div>
    </section>);
}
function DeDondeVinieron({ total }: {
    total: WorldLyrics;
}) {
    const o = total.sound_origin;
    return (<section className="pan-section quaver">
      <div className="pan-section-head">
        <span className="pan-section-title">Where the lyrics came from</span>
        <span className="pan-section-note">the {f(total.pipeline.sound)} .lrc written next to your files</span>
      </div>
      <div className="cov-body">
        <BarRows rows={[
            { label: 'LRCLIB', n: o.lrclib, bg: 'var(--cov-lidarr)' },
            { label: 'imported from the folder', n: o.imported, bg: 'var(--cov-lidarr)' },
            { label: 'written by hand', n: o.human, bg: 'var(--cov-lidarr)' },
            ...(o.other ? [{ label: 'other sources', n: o.other, bg: COLOR.other }] : []),
        ]}/>
        <div className="pan-foot" style={{ marginTop: 0 }}>
          Imported means a .lrc that was already in the folder, checked and kept.
        </div>
      </div>
    </section>);
}
function LosQueMasEsperan({ filas, esperan }: {
    filas: ArtistRow[];
    esperan: number;
}) {
    const top = [...filas]
        .filter((r) => r.never_searched > 0 && r.files_total > 0)
        .sort((a, b) => b.never_searched / b.files_total - a.never_searched / a.files_total ||
        b.never_searched - a.never_searched)
        .slice(0, EN_ESPERA);
    const suma = top.reduce((a, r) => a + r.never_searched, 0);
    return (<section className="pan-section quaver">
      <div className="pan-section-head">
        <span className="pan-section-title">Most waiting</span>
        <span className="pan-section-note">the five artists with the largest share still waiting</span>
      </div>
      <div className="cov-body">
        <FractionRows rows={top.map((r) => ({
            label: r.name,
            n: r.never_searched,
            of: r.files_total,
            bg: r.world === 'own' ? 'var(--cov-own)' : 'var(--cov-lidarr)',
            waiting: true,
            pct: true,
            title: `${f(r.never_searched)} of ${f(r.files_total)} tracks waiting`,
        }))}/>
        <div className="pan-foot" style={{ marginTop: 0 }}>
          {f(esperan)} tracks wait in total; these five hold {f(suma)} of them.
        </div>
      </div>
    </section>);
}
interface Punto {
    date: string;
    sound: number | null;
}
function AlLargoDelTiempo() {
    const [dias, setDias] = useState<number>(90);
    const serie = useQuery<{
        points: Punto[];
    }>(`/api/v1/coverage/history?days=${dias || TODO}`);
    const puntos = useMemo(() => (serie.data?.points ?? []).flatMap((p) => p.sound === null ? [] : [{ date: p.date, value: p.sound }]), [serie.data]);
    const dibujo = useMemo(() => trazar(puntos, dias), [puntos, dias]);
    const primero = puntos[0];
    const ultimo = puntos[puntos.length - 1];
    const diferencia = primero && ultimo ? ultimo.value - primero.value : 0;
    const delta = !primero
        ? ''
        : `${diferencia >= 0 ? '+' : '−'}${f(Math.abs(diferencia))} ${periodo(primero.date, ultimo.date, dias)}`;
    return (<section className="pan-section quaver">
      <div className="pan-section-head">
        <span className="pan-section-title">Over time</span>
        <span className="pan-section-note">.lrc on your disk, one snapshot a day</span>
      </div>
      <div className="cov-body">
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
          <div className="pill-row">
            {RANGOS.map((r) => (<button key={r.label} type="button" className={`pill${r.dias === dias ? ' is-active' : ''}`} onClick={() => setDias(r.dias)}>
                {r.label}
              </button>))}
          </div>
          <span style={{ flex: 1 }}/>
          {ultimo && (<span className="mono" style={{ fontSize: 12, color: 'var(--text)' }}>
              {corto(ultimo.date)} · {f(ultimo.value)}
            </span>)}
          <span className="mono" style={{ fontSize: 11, color: diferencia ? 'var(--ac-text)' : 'var(--text-dimmest)' }}>
            {delta}
          </span>
        </div>
        <svg className="cov-chart" viewBox="0 0 600 120" preserveAspectRatio="none" role="img" aria-label={`.lrc on disk per daily snapshot, ${delta}`}>
          <path d={dibujo.area} fill="var(--cov-lidarr)" opacity=".14"/>
          <path d={dibujo.linea} fill="none" stroke="var(--cov-lidarr)" strokeWidth="1.6" strokeLinejoin="round" vectorEffect="non-scaling-stroke"/>
        </svg>
        <div className="cov-ticks">
          {dibujo.marcas.map((m, i) => (<span key={i} style={{ left: m.x, transform: `translateX(${m.shift})` }}>
              {m.label}
            </span>))}
        </div>
        <div className="pan-foot" style={{ marginTop: 0 }}>
          The total on each day, not what was written that day: it can drop if .lrc files
          are removed. A day without a snapshot is joined across, not drawn as zero.
        </div>
      </div>
    </section>);
}
interface LyricUpgrades {
    since: string | null;
    tracks_upgraded: number;
    found: number;
    synced: number;
    went_down: {
        tracks: number;
        lost: number;
        unsynced: number;
    };
    items: {
        lyrics_id: number;
        title: string;
        artist: string;
        from: string;
        to: string;
        tracks: number;
        when: string;
    }[];
}
const ESTADO: Record<string, string> = {
    synced: 'Synced',
    plain: 'Plain',
    instrumental: 'Instrumental',
    instrumental_confirmed: 'Instrumental',
    possible_instrumental: 'Maybe instrumental',
    not_found: 'Not found',
    review: 'Review',
    medley: 'Medley',
};
function Estado({ estado }: {
    estado: string;
}) {
    const color = estado === 'synced'
        ? COLOR.synced
        : estado === 'plain'
            ? COLOR.plain
            : estado.startsWith('instrumental')
                ? COLOR.inst
                : COLOR.none;
    return (<span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
      <span style={{ width: 7, height: 7, borderRadius: 2, background: color }}/>
      {enTabla(ESTADO, estado) ?? estado.replace(/_/g, ' ')}
    </span>);
}
function MejorasDeLetra() {
    const [dias, setDias] = useState<number>(30);
    const mejoras = useQuery<LyricUpgrades>(`/api/v1/coverage/lyric-upgrades?limit=${MEJORAS_RECIENTES}${dias ? `&days=${dias}` : ''}`);
    useReloadWhenDone(COVERAGE_LOCKS, mejoras.reload);
    const m = mejoras.data;
    const partes = m
        ? [m.found ? `${f(m.found)} found` : '', m.synced ? `${f(m.synced)} synced` : ''].filter(Boolean)
        : [];
    const bajaron = m?.went_down;
    const detalle = bajaron
        ? [
            bajaron.lost ? `${f(bajaron.lost)} lost their lyric` : '',
            bajaron.unsynced ? `${f(bajaron.unsynced)} went from synced to plain` : '',
        ]
            .filter(Boolean)
            .join(', ')
        : '';
    return (<Mejoras titulo="Lyric upgrades" nota="tracks that got a lyric or a synced one, both worlds" dias={dias} onDias={setDias} cifra={m ? m.tracks_upgraded : null} etiqueta={m?.tracks_upgraded === 1 ? 'track upgraded' : 'tracks upgraded'} fuente="From the lyric changes Lydarr recorded" desglose={<>
          {partes.length > 0 && <span className="cov-note">· {partes.join(', ')}</span>}
          {bajaron && bajaron.tracks > 0 && (<span className="cov-note" style={{ color: 'var(--text-dimmest)' }} title={detalle}>
              · {f(bajaron.tracks)} went down
            </span>)}
        </>} filas={(m?.items ?? []).map((u) => ({
            key: `${u.lyrics_id}-${u.when}`,
            que: u.title,
            quien: `${u.artist} · ${f(u.tracks)} ${u.tracks === 1 ? 'track' : 'tracks'}`,
            de: <Estado estado={u.from}/>,
            a: <Estado estado={u.to}/>,
            cuando: u.when,
        }))} vacio={m ? 'No track got a better lyric in this period.' : ''} desde={m?.since} antes="Lydarr did not record earlier lyric changes.">
      <div className="cov-note">
        A lyric found where there was none, or a synced one where there was only plain.
      </div>
    </Mejoras>);
}
type Orden = 'name' | 'tracks' | 'pct' | 'nf' | 'wait';
const COLUMNAS: {
    key: Orden | null;
    label: string;
    num?: boolean;
}[] = [
    { key: 'name', label: 'Artist' },
    { key: 'tracks', label: 'Tracks', num: true },
    { key: null, label: 'Lyrics' },
    { key: 'pct', label: '% with lyric', num: true },
    { key: 'nf', label: 'Not found', num: true },
    { key: 'wait', label: 'Waiting', num: true },
];
function porcentaje(r: ArtistRow): number {
    const base = r.files_total - r.instrumental;
    return base > 0 ? (r.synced + r.plain) / base : 0;
}
function PorArtista({ filas, sueltos, onNeedsYou, }: {
    filas: ArtistRow[];
    sueltos: number;
    onNeedsYou: () => void;
}) {
    const [busca, setBusca] = useState('');
    const [mundo, setMundo] = useState<'all' | 'lidarr' | 'own'>('all');
    const [estado, setEstado] = useState<'all' | 'wait' | 'nf' | 'done'>('all');
    const [orden, setOrden] = useState<Orden>('name');
    const [subida, setSubida] = useState(true);
    const [pagina, setPagina] = useState(0);
    const visibles = useMemo(() => {
        const buscadas = palabras(busca);
        const valor: Record<Orden, (r: ArtistRow) => number | string> = {
            name: (r) => r.name.toLowerCase(),
            tracks: (r) => r.files_total,
            pct: porcentaje,
            nf: (r) => r.not_found,
            wait: (r) => r.never_searched,
        };
        return filas
            .filter((r) => mundo === 'all' || r.world === mundo)
            .filter((r) => estado === 'all'
            ? true
            : estado === 'wait'
                ? r.never_searched > 0
                : estado === 'nf'
                    ? r.not_found > 0
                    : r.never_searched === 0 && r.not_found === 0)
            .filter((r) => coincide(buscadas, r.name))
            .sort((a, b) => {
            const x = valor[orden](a);
            const y = valor[orden](b);
            const c = x < y ? -1 : x > y ? 1 : 0;
            return subida ? c : -c;
        });
    }, [filas, busca, mundo, estado, orden, subida]);
    const paginas = Math.max(1, Math.ceil(visibles.length / POR_PAGINA));
    const actual = Math.min(pagina, paginas - 1);
    const trozo = visibles.slice(actual * POR_PAGINA, (actual + 1) * POR_PAGINA);
    const ordenar = (k: Orden) => {
        if (k === orden)
            setSubida(!subida);
        else {
            setOrden(k);
            setSubida(k === 'name');
        }
        setPagina(0);
    };
    const pastilla = <T extends string>(valor: T, actual: T, set: (v: T) => void, label: string) => (<button key={valor} type="button" className={`pill${valor === actual ? ' is-active' : ''}`} onClick={() => (set(valor), setPagina(0))}>
      {label}
    </button>);
    return (<section className="pan-section quaver" style={{ gridColumn: '1 / -1' }}>
      <div className="pan-section-head">
        <span className="pan-section-title">By artist</span>
        <span className="pan-section-note">look up any artist, Lidarr's or yours</span>
      </div>
      <div className="cov-body">
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <input className="input" type="search" placeholder="Search artists" value={busca} onChange={(e) => (setBusca(e.target.value), setPagina(0))} style={{ width: 200 }}/>
          <div className="pill-row">
            {pastilla('all', mundo, setMundo, 'All')}
            {pastilla('lidarr', mundo, setMundo, 'Lidarr')}
            {pastilla('own', mundo, setMundo, 'Yours')}
          </div>
          <div className="pill-row">
            {pastilla('all', estado, setEstado, 'Any state')}
            {pastilla('wait', estado, setEstado, 'Waiting')}
            {pastilla('nf', estado, setEstado, 'Not found')}
            {pastilla('done', estado, setEstado, 'Done')}
          </div>
          <span style={{ flex: 1 }}/>
          <span className="mono" style={{ fontSize: 11, color: 'var(--text-muted)' }}>
            {f(visibles.length)} artists
          </span>
        </div>
        <div className="cov-table-box">
          <table style={{ width: '100%' }}>
            <thead className="table-head">
              <tr>
                {COLUMNAS.map((c) => (<th key={c.label} className={c.num ? 'cell-num' : undefined}>
                    {c.key ? (<button type="button" className={`cov-sort${orden === c.key ? ' is-active' : ''}`} onClick={() => ordenar(c.key as Orden)}>
                        {c.label}
                        <span className="mono" style={{ marginLeft: 4 }}>
                          {orden === c.key ? (subida ? '↑' : '↓') : ''}
                        </span>
                      </button>) : (c.label)}
                  </th>))}
              </tr>
            </thead>
            <tbody>
              {trozo.map((r) => (<FilaDeArtista key={`${r.world}:${r.artist_id ?? r.name}`} r={r}/>))}
            </tbody>
          </table>
          {visibles.length === 0 && <div className="placeholder">No artist matches.</div>}
        </div>
        <Pager offset={actual * POR_PAGINA} limit={POR_PAGINA} total={visibles.length} onOffset={(offset) => setPagina(Math.floor(offset / POR_PAGINA))}/>
        
        <div className="cov-legend">
          <span className="cov-legend-item">
            <span className="pan-swatch" style={{ background: 'var(--cov-lidarr)' }}/>
            Lidarr
          </span>
          <span className="cov-legend-item">
            <span className="pan-swatch" style={{ background: 'var(--cov-own)' }}/>
            Your own collection, by the artist in its tags
          </span>
        </div>
        <div className="pan-foot" style={{ marginTop: 0 }}>
          % with lyric leaves out instrumentals.
        </div>
        {sueltos > 0 && (<div className="cov-note">
            {f(sueltos)} files in Lidarr's folders have no artist yet:{' '}
            <a href="#needs" onClick={(e) => (e.preventDefault(), onNeedsYou())}>
              Needs you →
            </a>
          </div>)}
      </div>
    </section>);
}
function FilaDeArtista({ r }: {
    r: ArtistRow;
}) {
    const t = r.files_total || 1;
    const w = (n: number) => `${(n / t) * 100}%`;
    const nombre = <WorldName world={r.world}>{r.name}</WorldName>;
    return (<tr className="table-row">
      <td style={{ whiteSpace: 'nowrap' }}>
        
        {r.artist_id === null ? nombre : <a href={href('artist', r.artist_id)}>{nombre}</a>}
      </td>
      <td className="mono cell-data cell-num">{f(r.files_total)}</td>
      <td style={{ width: '26%' }}>
        <div className="cov-dist" title={`${f(r.synced)} synced · ${f(r.plain)} plain · ${f(r.instrumental)} instrumental · ${f(r.not_found)} not found · ${f(r.never_searched)} waiting`}>
          <span style={{ width: w(r.synced), background: COLOR.synced }}/>
          <span style={{ width: w(r.plain), background: COLOR.plain }}/>
          <span style={{ width: w(r.instrumental), background: COLOR.inst }}/>
          <span style={{ width: w(r.not_found), background: COLOR.none }}/>
        </div>
      </td>
      <td className="mono cell-data is-key cell-num">
        {r.files_total - r.instrumental > 0 ? `${Math.round(porcentaje(r) * 100)}%` : '—'}
      </td>
      <td className="mono cell-data cell-num" style={{ color: r.not_found ? 'var(--err-text)' : 'var(--text-dimmest)' }}>
        {f(r.not_found)}
      </td>
      <td className="mono cell-data cell-num" style={{ color: r.never_searched ? undefined : 'var(--text-dimmest)' }}>
        {f(r.never_searched)}
      </td>
    </tr>);
}

export interface MapRow {
    key: string;
    kind: 'depth' | 'bitrate';
    label: string | null;
    depth?: number;
    floor_kbps?: number;
    files: number;
    cells: number[];
    rate_unknown: number;
    rate_other?: number;
    codecs: {
        codec: string;
        files: number;
    }[];
}
export interface MapProfile {
    key: string;
    label: string;
    files: number;
    rows: string[];
    rates: number[];
    labelled?: boolean;
}
import { khz } from '../services/frecuencia';
import { enTabla } from '../services/tabla';
import { formatCount } from '../services/cifras';
export interface QualityMap {
    rates: number[];
    rows: MapRow[];
    profiles: MapProfile[];
    unplaced: {
        depth_unknown: number;
        bitrate_unknown: number;
        dsd: number;
    };
}
const COLOR: Record<string, string> = {
    hi_res: 'var(--hires-1)',
    studio: 'var(--ok)',
    cd: 'var(--plain-text)',
    sub_cd: 'var(--warn)',
    sub_cd_rows: 'var(--warn)',
    worth_replacing: 'var(--err)',
    'bitrate-320': 'var(--plain)',
    'bitrate-192': 'var(--warn)',
};
const MARCO: Record<string, string> = {
    hi_res: 'var(--hires-3)',
};
const NEUTRO = 'var(--none-text)';
function nombreTramo(filas: MapRow[], i: number): string {
    const suelo = filas[i].floor_kbps ?? 0;
    const previa = filas
        .slice(0, i)
        .reverse()
        .find((f) => f.kind === 'bitrate');
    const techo = previa === undefined ? null : (previa.floor_kbps ?? 0) - 1;
    if (suelo === 0)
        return techo === null ? 'any bitrate' : `< ${techo + 1} kbps`;
    if (techo === null)
        return `${suelo} kbps+`;
    return `${suelo}–${techo}`;
}
function perfilDe(map: QualityMap, fila: MapRow, rate: number): MapProfile | null {
    return (map.profiles.find((p) => p.rows.includes(fila.key) && p.rates.includes(rate)) ?? null);
}
export function celdaMayor(rows: {
    cells: number[];
}[]): number {
    return rows.reduce((mayor, f) => f.cells.reduce((m, n) => (n > m ? n : m), mayor), 1);
}
export function PanelQualityMap({ map, total, onCell, }: {
    map: QualityMap;
    total: number;
    onCell?: (fila: MapRow, nombre: string, rate: number) => void;
}) {
    if (!map.rows.length) {
        return (<div className="pan-foot" style={{ margin: '16px 18px' }}>
        Nothing to map yet: no present file has a codec Lydarr could classify.
      </div>);
    }
    const sinPerdida = map.rows
        .filter((f) => f.kind === 'depth')
        .reduce((a, f) => a + f.files, 0);
    const conPerdida = map.rows
        .filter((f) => f.kind === 'bitrate')
        .reduce((a, f) => a + f.files, 0);
    const enElMapa = sinPerdida + conPerdida;
    const llenas = map.rows.reduce((a, f) => a + f.cells.filter((n) => n).length + (f.rate_unknown ? 1 : 0) + (f.rate_other ? 1 : 0), 0);
    const sinSitio = map.unplaced.depth_unknown + map.unplaced.bitrate_unknown;
    const dsd = map.unplaced.dsd;
    const sinClasificar = Math.max(0, total - enElMapa - sinSitio - dsd);
    const tope = celdaMayor(map.rows);
    const renglones: ({
        banda: 'lossless' | 'lossy';
    } | {
        fila: MapRow;
    })[] = [];
    for (const [i, fila] of map.rows.entries()) {
        const primera = i === 0 || map.rows[i - 1].kind !== fila.kind;
        if (primera)
            renglones.push({ banda: fila.kind === 'depth' ? 'lossless' : 'lossy' });
        renglones.push({ fila });
    }
    const filaDe = new Map<string, number>(renglones.map((r, n) => ['banda' in r ? `banda:${r.banda}` : r.fila.key, n + 2]));
    const tinte = (n: number) => `${Math.round(100 * (0.14 + 0.5 * Math.sqrt(n / tope)))}%`;
    const celdaAparte = (key: string, n: number, row: number | undefined, col: number, motivo: string) => (<div key={key} className={`pan-map-cell${n ? '' : ' void'}`} style={{
            gridRow: row,
            gridColumn: col,
            '--cell': n ? NEUTRO : undefined,
            '--cell-tint': n ? tinte(n) : undefined,
            color: n ? NEUTRO : undefined,
        } as React.CSSProperties} title={n ? `${formatCount(n)} files · ${motivo}` : undefined}>
      {n ? formatCount(n) : ''}
    </div>);
    const huerfanas = map.rows.some((f) => f.rate_unknown > 0);
    const otras = map.rows.some((f) => (f.rate_other ?? 0) > 0);
    const colOtras = map.rates.length + 2 + (huerfanas ? 1 : 0);
    const columnas = map.rates.length + (huerfanas ? 1 : 0) + (otras ? 1 : 0);
    const columnaTotal = columnas + 2;
    const cuadricula = { gridTemplateColumns: `92px repeat(${columnas}, 1fr) 64px` };
    return (<div className="pan-map-wrap">
      <div className="pan-map" style={cuadricula}>
        
        {map.rates.map((rate, c) => (<div className="pan-map-col" key={rate} style={{ gridRow: 1, gridColumn: c + 2 }}>
            {khz(rate)}
            <small>kHz</small>
          </div>))}
        <div className="pan-map-col is-total" style={{ gridRow: 1, gridColumn: columnaTotal }}>
          total
        </div>
        {huerfanas && (<div className="pan-map-col" key="rate-unknown" style={{ gridRow: 1, gridColumn: map.rates.length + 2 }}>
            ?<small>not read</small>
          </div>)}
        {otras && (<div className="pan-map-col" key="rate-other" style={{ gridRow: 1, gridColumn: colOtras }}>
            +<small>other</small>
          </div>)}

        
        {map.rows.map((fila, i) => {
            const primera = i === 0 || map.rows[i - 1].kind !== fila.kind;
            const cual = fila.kind === 'depth' ? 'lossless' : 'lossy';
            const banda = primera ? (<div className="pan-map-band" key={`band-${cual}`} style={{ gridRow: filaDe.get(`banda:${cual}`) }}>
              <span>
                {cual === 'lossless' ? 'LOSSLESS · BY BIT DEPTH' : 'LOSSY · BY BITRATE'}
              </span>
              <i />
              <span style={{ color: cual === 'lossless' ? 'var(--text-2)' : 'var(--plain-text)' }}>
                {formatCount(cual === 'lossless' ? sinPerdida : conPerdida)}
              </span>
            </div>) : null;
            const row = filaDe.get(fila.key)!;
            return (<div key={fila.key} style={{ display: 'contents' }}>
              {banda}
              <div className="pan-map-row" style={{ gridRow: row, gridColumn: 1 }} title={fila.codecs.length
                    ? fila.codecs.map((c) => `${c.codec} ${c.files}`).join(' · ')
                    : undefined}>
                {fila.label ?? nombreTramo(map.rows, i)}
                <small>{total ? `${((100 * fila.files) / total).toFixed(1)}%` : '—'}</small>
              </div>
              <div className="pan-map-total" style={{ gridRow: row, gridColumn: columnaTotal }}>
                {formatCount(fila.files)}
              </div>
              {huerfanas &&
                    celdaAparte('rate-unknown', fila.rate_unknown, row, map.rates.length + 2, `${fila.label ?? nombreTramo(map.rows, i)} · sample rate not read, so they fall outside every profile`)}
              {otras &&
                    celdaAparte('rate-other', fila.rate_other ?? 0, row, colOtras, `${fila.label ?? nombreTramo(map.rows, i)} · a less common sample rate, outside every profile`)}
              {fila.cells.map((n, c) => {
                    const perfil = perfilDe(map, fila, map.rates[c]);
                    const color = enTabla(COLOR, perfil?.key ?? fila.key) ?? NEUTRO;
                    const abrir = n && onCell ? () => onCell(fila, fila.label ?? nombreTramo(map.rows, i), map.rates[c]) : undefined;
                    return (<div key={map.rates[c]} className={`pan-map-cell${n ? '' : ' void'}${abrir ? ' is-clickable' : ''}`} role={abrir ? 'button' : undefined} tabIndex={abrir ? 0 : undefined} onClick={abrir} onKeyDown={abrir
                            ? (e) => {
                                if (e.key === 'Enter' || e.key === ' ') {
                                    e.preventDefault();
                                    abrir();
                                }
                            }
                            : undefined} style={{
                            gridRow: row,
                            gridColumn: c + 2,
                            '--cell': n ? color : undefined,
                            '--cell-tint': n ? tinte(n) : undefined,
                            color: n ? color : undefined,
                        } as React.CSSProperties} title={n
                            ? `${formatCount(n)} files · ${fila.label ?? nombreTramo(map.rows, i)} at ${khz(map.rates[c])} kHz${perfil ? ` · ${perfil.label}` : ' · outside every profile'}`
                            : undefined}>
                    {n ? formatCount(n) : ''}
                  </div>);
                })}
            </div>);
        })}

        
        {map.profiles.map((perfil) => {
            const indices = perfil.rows
                .map((k) => map.rows.findIndex((f) => f.key === k))
                .filter((i) => i >= 0);
            const columnas = perfil.rates.map((r) => map.rates.indexOf(r)).filter((i) => i >= 0);
            if (!indices.length || !columnas.length)
                return null;
            const suyas = indices.map((n) => filaDe.get(map.rows[n].key)!);
            const desde = Math.min(...suyas);
            const hasta = Math.max(...suyas) + 1;
            const izq = Math.min(...columnas) + 2;
            const der = Math.max(...columnas) + 3;
            const color = enTabla(COLOR, perfil.key) ?? NEUTRO;
            const trazo = MARCO[perfil.key];
            const aparte = hasta - desde === 1 && der - izq === 1;
            return (<div className={`pan-map-zone${aparte ? ' aside' : ''}${trazo ? ' solid' : ''}`} key={perfil.key} style={{
                    gridRow: `${desde} / ${hasta}`,
                    gridColumn: `${izq} / ${der}`,
                    borderColor: trazo ?? color,
                }}>
              {perfil.labelled !== false && (<b style={{ color }}>
                  {perfil.label.toUpperCase()} · {formatCount(perfil.files)} ·{' '}
                  {total ? `${((100 * perfil.files) / total).toFixed(1)}%` : '—'}
                </b>)}
            </div>);
        })}
      </div>

      
      <div className="pan-foot">
        The {formatCount(llenas)} filled cells add up to {formatCount(enElMapa)} of
        the {formatCount(total)} files read.
        {!!sinSitio && (<>
            {' '}
            Another {formatCount(sinSitio)} have no row: their bit depth or bitrate was
            not read, so there is no quality to place them at.
          </>)}
        {!!dsd && (<>
            {' '}
            {formatCount(dsd)} {dsd === 1 ? 'is' : 'are'} DSD: 1-bit audio has no row on a
            PCM bit-depth axis, and counts as Hi-Res.
          </>)}
        {!!sinClasificar && (<>
            {' '}
            {formatCount(sinClasificar)} more are codecs Lydarr could not classify as
            lossless or lossy, so they have no place on a quality axis.
          </>)}{' '}
        
        Below 16-bit or {khz(44100)} kHz is Sub-CD: an 8 kHz recording is not CD quality no
        matter its bit depth.
      </div>
    </div>);
}

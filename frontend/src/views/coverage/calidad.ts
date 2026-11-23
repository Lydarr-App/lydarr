import type { MapRow, QualityMap } from '../../components/PanelQualityMap';
export const GAMA = [90, 74, 60, 45, 30, 22, 16].map((p) => `color-mix(in oklch, var(--ac) ${p}%, var(--bg-panel))`);
export const ROJO = 'var(--cov-worth)';
export const SIN_SITIO = 'var(--border-strong)';
export interface Format {
    extension: string;
    codec: string | null;
    files: number;
    size_bytes: number;
    quality: string | null;
}
export interface WorldQuality {
    files_total: number;
    lossless: number;
    lossy: number;
    unknown: number;
    map: QualityMap;
    formats?: Format[];
}
interface Escalon {
    key: string;
    label: string;
    n: number;
    bg: string;
}
export function escalones(w: WorldQuality): Escalon[] {
    const perfiles = new Map<string, number>();
    for (const p of w.map.profiles) {
        if (p.key !== 'worth_replacing' && !perfiles.has(p.label))
            perfiles.set(p.label, p.files);
    }
    const tramos = w.map.rows.filter((r) => r.kind === 'bitrate');
    const conTramo = tramos.reduce((a, r) => a + r.files, 0);
    const conPerfil = [...perfiles.values()].reduce((a, n) => a + n, 0);
    const lista: Omit<Escalon, 'bg'>[] = [...perfiles].map(([label, n]) => ({ key: label, label, n }));
    if (w.lossless - conPerfil > 0) {
        lista.push({ key: 'lossless-other', label: 'lossless, quality not read', n: w.lossless - conPerfil });
    }
    tramos.forEach((r, i) => {
        lista.push({ key: r.key, label: nombreDeTramo(tramos, i), n: r.files });
    });
    const salida: Escalon[] = lista.map((e, i) => ({
        ...e,
        bg: e.key === peorTramo(tramos)?.key ? ROJO : GAMA[Math.min(i, GAMA.length - 1)],
    }));
    if (w.lossy - conTramo > 0) {
        salida.push({ key: 'lossy-other', label: 'lossy, bitrate not read', n: w.lossy - conTramo, bg: SIN_SITIO });
    }
    if (w.unknown > 0) {
        salida.push({ key: 'unknown', label: 'codec Lydarr cannot classify', n: w.unknown, bg: SIN_SITIO });
    }
    return salida;
}
export function peorTramo(tramos: MapRow[]): MapRow | undefined {
    return tramos.find((r) => r.floor_kbps === 0);
}
function nombreDeTramo(tramos: MapRow[], i: number): string {
    const suelo = tramos[i].floor_kbps ?? 0;
    if (suelo === 0)
        return 'worth replacing';
    if (i === 0)
        return `${suelo} kbps or more`;
    return `${suelo}–${(tramos[i - 1].floor_kbps ?? 0) - 1} kbps`;
}
export function sueloDeReemplazo(map: QualityMap): number | null {
    const tramos = map.rows.filter((r) => r.kind === 'bitrate');
    const i = tramos.findIndex((r) => r.floor_kbps === 0);
    return i > 0 ? (tramos[i - 1].floor_kbps ?? null) : null;
}

import { khz } from './frecuencia';
interface PartesDeCalidad {
    codec?: string | null;
    format?: string | null;
    bit_depth?: number | null;
    sample_rate?: number | null;
    bitrate?: number | null;
    lossy?: boolean;
}
const kbps = (bitrate: number) => Math.round(bitrate / 1000);
const CLASES_CON_PERDIDA = new Set(['lossy_high', 'lossy', 'lossy_low']);
export function isLossyClass(clase: string | null | undefined): boolean {
    return CLASES_CON_PERDIDA.has(clase ?? '');
}
function conPerdida(partes: PartesDeCalidad): boolean {
    return partes.lossy ?? !partes.bit_depth;
}
const SERIES_DSD = [64, 128, 256, 512, 1024];
function esDsd(partes: PartesDeCalidad): boolean {
    const codec = (partes.codec ?? '').toLowerCase();
    const formato = (partes.format ?? '').toLowerCase();
    return codec.startsWith('dsd') || formato === 'dsf' || formato === 'dff' || partes.bit_depth === 1;
}
function dsd(sampleRate: number): string {
    const hz = sampleRate * 8;
    for (const [base, familia] of [
        [44100, ''],
        [48000, ' (48k)'],
    ] as const) {
        const serie = hz / base;
        if (SERIES_DSD.includes(serie))
            return `DSD${serie}${familia}`;
    }
    return `DSD ${Number((hz / 1000000).toFixed(3))} MHz`;
}
export function qualityCompact(partes: PartesDeCalidad): string {
    if (esDsd(partes) && partes.sample_rate)
        return dsd(partes.sample_rate);
    if (!conPerdida(partes) && partes.bit_depth && partes.sample_rate) {
        return `${partes.bit_depth}/${khz(partes.sample_rate)}`;
    }
    if (conPerdida(partes) && partes.bitrate)
        return `${kbps(partes.bitrate)}k`;
    if (partes.sample_rate)
        return `${khz(partes.sample_rate)} kHz`;
    return '—';
}
export function qualityShort(partes: PartesDeCalidad): string {
    const codec = (partes.codec ?? '').toUpperCase();
    const resto = qualityCompact(partes);
    return [codec, resto === '—' ? '' : resto].filter(Boolean).join(' ') || '—';
}
export function qualityLong(partes: PartesDeCalidad): string {
    const lista = [(partes.codec ?? '').toUpperCase()];
    if (esDsd(partes) && partes.sample_rate)
        return [...lista, dsd(partes.sample_rate)].filter(Boolean).join(' · ');
    if (conPerdida(partes) && partes.bitrate)
        lista.push(`${kbps(partes.bitrate)} kbps`);
    if (partes.bit_depth)
        lista.push(`${partes.bit_depth}-bit`);
    if (partes.sample_rate)
        lista.push(`${khz(partes.sample_rate)} kHz`);
    return lista.filter(Boolean).join(' · ') || '—';
}

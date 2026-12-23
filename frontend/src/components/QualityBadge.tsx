import { enTabla } from '../services/tabla';
const BADGE: Record<string, {
    label: string;
    tip: string;
}> = {
    hi_res: { label: 'Hi·Res', tip: 'Hi-Res — lossless, 24-bit at 88.2 kHz or more, or DSD' },
    studio: { label: 'STUDIO', tip: 'Studio — lossless, 24-bit at 44.1 or 48 kHz' },
    cd: { label: 'CD', tip: 'CD — lossless, 16-bit at 44.1 or 48 kHz' },
    sub_cd: { label: 'SUB-CD', tip: 'Sub-CD — lossless, below 16-bit or 44.1 kHz' },
    lossy_high: {
        label: 'LOSSY',
        tip: 'Lossy — 320 kbps or more, the top of lossy, still below CD',
    },
    lossy: { label: 'LOSSY', tip: 'Lossy — could be better' },
    lossy_low: { label: 'LOSSY', tip: 'Worth replacing — lossy under 192 kbps' },
};
function entrada(clase: string | null | undefined) {
    return enTabla(BADGE, clase);
}
export function badgeTip(clase: string | null | undefined): string | null {
    return entrada(clase)?.tip ?? null;
}
export function QualityBadge({ clase }: {
    clase: string | null | undefined;
}) {
    const badge = entrada(clase);
    return (<span className={`q-badge ${badge ? `q-${clase}` : 'q-none'}`}>{badge?.label ?? ''}</span>);
}

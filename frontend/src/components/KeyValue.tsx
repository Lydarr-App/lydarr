import type { ReactNode } from 'react';
const FAMILIAS = {
    about: ['about-row', 'about-key mono', 'about-value mono'],
    review: ['review-row', 'review-key mono', 'review-value mono'],
    coleccion: ['mc-kv', 'mc-k mono', 'mc-v mono'],
} as const;
export function KeyValue({ family, label, value, tone, color, }: {
    family: keyof typeof FAMILIAS;
    label: string;
    value: ReactNode;
    tone?: string;
    color?: string;
}) {
    const [fila, clave, valor] = FAMILIAS[family];
    return (<div className={fila}>
      <span className={clave}>{label}</span>
      <span className={tone ? `${valor} ${tone}` : valor} style={color ? { color } : undefined}>
        {value}
      </span>
    </div>);
}

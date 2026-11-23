const W = 118;
const H = 28;
const TOP = 4;
const BOTTOM = 24;
export function Sparkline({ values, color, label, }: {
    values: (number | null)[];
    color: string;
    label: string;
}) {
    const medidos: number[] = [];
    for (const v of values) {
        if (v === null || v === undefined)
            medidos.length = 0;
        else
            medidos.push(v);
    }
    if (medidos.length < 2) {
        return (<div className="pan-spark-none">
        {medidos.length ? 'no trend yet' : 'not measured'}
      </div>);
    }
    const lo = Math.min(...medidos);
    const hi = Math.max(...medidos);
    const rango = hi - lo || 1;
    const puntos = medidos.map((v, i) => [
        +((i * W) / (medidos.length - 1)).toFixed(1),
        +(BOTTOM - ((v - lo) / rango) * (BOTTOM - TOP)).toFixed(1),
    ]);
    const linea = puntos.map((p, i) => `${i ? 'L' : 'M'}${p[0]} ${p[1]}`).join(' ');
    const area = `${linea} L${W} ${H} L0 ${H} Z`;
    const ultimo = puntos[puntos.length - 1];
    return (<svg className="pan-spark" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label={`${label}: ${medidos.length} snapshots, from ${lo} to ${hi}`}>
      <path d={area} fill={color} opacity=".1"/>
      <path d={linea} fill="none" stroke={color} strokeWidth="1.4" strokeLinejoin="round" strokeLinecap="round"/>
      <circle cx={ultimo[0]} cy={ultimo[1]} r="2.2" fill={color}/>
    </svg>);
}

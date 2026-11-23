export const RANGOS = [
    { dias: 30, label: '30 d' },
    { dias: 90, label: '90 d' },
    { dias: 365, label: '1 y' },
    { dias: 0, label: 'All' },
] as const;
export const TODO = 3650;
interface PuntoDeSerie {
    date: string;
    value: number;
}
export function trazar(puntos: PuntoDeSerie[], dias: number, ajustada = false) {
    if (puntos.length === 0)
        return { linea: '', area: '', marcas: [] as {
                x: string;
                shift: string;
                label: string;
            }[] };
    const inicio = Date.parse(puntos[0].date);
    const fin = Date.parse(puntos[puntos.length - 1].date);
    const ancho = Math.max(1, fin - inicio);
    const valores = puntos.map((p) => p.value);
    const menor = Math.min(...valores);
    const mayor = Math.max(...valores);
    const holgura = Math.max((mayor - menor) * 0.15, 0.3);
    const minimo = ajustada ? menor - holgura : menor * 0.96;
    const maximo = ajustada ? mayor + holgura : mayor * 1.02 || 1;
    const tramo = ajustada ? maximo - minimo : Math.max(1, maximo - minimo);
    const X = (fecha: string) => ((Date.parse(fecha) - inicio) / ancho) * 600;
    const Y = (v: number) => 114 - ((v - minimo) / tramo) * 104;
    const linea = puntos.map((p, i) => `${i ? 'L' : 'M'}${X(p.date).toFixed(1)} ${Y(p.value).toFixed(1)}`).join(' ');
    const area = `${linea} L${X(puntos[puntos.length - 1].date).toFixed(1)} 120 L0 120 Z`;
    const MESES = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    const etiqueta = (t: number) => {
        const d = new Date(t);
        return dias && dias <= 90
            ? `${String(d.getUTCDate()).padStart(2, '0')}.${String(d.getUTCMonth() + 1).padStart(2, '0')}`
            : `${MESES[d.getUTCMonth()]} ${String(d.getUTCFullYear()).slice(2)}`;
    };
    const marcas = [0, 1, 2, 3].map((k) => ({
        x: `${(k / 3) * 100}%`,
        shift: k === 0 ? '0' : k === 3 ? '-100%' : '-50%',
        label: etiqueta(inicio + (k / 3) * ancho),
    }));
    return { linea, area, marcas };
}
export function corto(fecha: string): string {
    const [a, m, d] = fecha.split('-');
    return `${d}.${m}.${a.slice(2)}`;
}
export function periodo(primera: string, ultima: string, dias: number): string {
    const medidos = Math.round((Date.parse(ultima) - Date.parse(primera)) / 86400000) + 1;
    if (!dias || medidos < dias)
        return `since ${corto(primera)}`;
    return `in ${dias === 365 ? '1 y' : `${dias} d`}`;
}
export const MEJORAS_RECIENTES = 6;

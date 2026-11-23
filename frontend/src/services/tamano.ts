const UNIDADES = ['KB', 'MB', 'GB', 'TB', 'PB'] as const;
export function humanSize(bytes: number): string {
    if (bytes < 1024)
        return `${bytes} B`;
    let valor = bytes / 1024;
    let unidad = 0;
    while (valor >= 1024 && unidad < UNIDADES.length - 1) {
        valor /= 1024;
        unidad += 1;
    }
    return unidad === 0 ? `${Math.round(valor)} KB` : `${valor.toFixed(1)} ${UNIDADES[unidad]}`;
}

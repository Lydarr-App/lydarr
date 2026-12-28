export interface Letra {
    synced: string | null;
    plain: string | null;
}
function lineas(texto: string): string {
    return texto
        .split(/\r?\n|\r/)
        .map((linea) => linea.replace(/\s+/g, ' ').trim())
        .filter(Boolean)
        .join('\n');
}
const soloTexto = (letra: Letra) => lineas((letra.plain ?? letra.synced ?? '').replace(/\[[^[\]]*\]|<[^<>]*>/g, ''));
export function mismaLetra(a: Letra, b: Letra | null | undefined): boolean {
    if (!b)
        return false;
    if (a.synced && b.synced)
        return lineas(a.synced) === lineas(b.synced);
    const texto = soloTexto(a);
    return texto !== '' && texto === soloTexto(b);
}

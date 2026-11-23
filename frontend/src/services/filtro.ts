import { enTabla } from './tabla';
const LIGADURAS: Record<string, string> = { œ: 'oe', Œ: 'OE', æ: 'ae', Æ: 'AE', ß: 'ss' };
export function normalizar(texto: string): string {
    return texto
        .replace(/[œŒæÆß]/g, (letra) => enTabla(LIGADURAS, letra) ?? letra)
        .normalize('NFKD')
        .replace(/\p{M}/gu, '')
        .toLowerCase()
        .replace(/[^\p{L}\p{N}]+/gu, ' ')
        .trim();
}
export function palabras(escrito: string): string[] {
    return normalizar(escrito).split(' ').filter(Boolean);
}
export function coincide(buscadas: string[], ...campos: (string | null | undefined)[]): boolean {
    if (buscadas.length === 0)
        return true;
    const texto = ` ${campos.map((campo) => normalizar(campo ?? '')).join(' ')}`;
    return buscadas.every((palabra) => texto.includes(` ${palabra}`));
}

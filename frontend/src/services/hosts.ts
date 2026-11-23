const IPV4 = /^\d{1,3}(\.\d{1,3}){3}(\/\d{1,2})?$/;
const IPV6 = /^\[?[0-9a-f]*:[0-9a-f:]*:[0-9a-f.]*\]?(\/\d{1,3})?$/i;
export function notHostNames(value: unknown): string[] {
    return entradas(value).filter((entrada) => IPV4.test(entrada) || IPV6.test(entrada));
}
export function hostNamesWarning(value: unknown): string | null {
    const ajenas = notHostNames(value);
    if (!ajenas.length)
        return null;
    const cuales = ajenas.join(', ');
    const verbo = ajenas.length === 1 ? 'looks' : 'look';
    return (`${cuales} ${verbo} like an IP address or a network. This field is for names: ` +
        'IP addresses always work without being listed, and networks go in Your networks.');
}
export function hostListed(hostname: string, value: unknown): boolean {
    const nombre = hostname.trim().toLowerCase();
    return entradas(value).some((entrada) => {
        const declarado = entrada.toLowerCase();
        return declarado.startsWith('*.') ? nombre.endsWith(declarado.slice(1)) : nombre === declarado;
    });
}
export function alwaysAllowed(hostname: string): boolean {
    return hostname === 'localhost' || IPV4.test(hostname) || IPV6.test(hostname);
}
function entradas(value: unknown): string[] {
    const texto = Array.isArray(value) ? value.join(',') : String(value ?? '');
    return texto
        .split(/[,;]/)
        .map((entrada) => entrada.trim())
        .filter(Boolean);
}

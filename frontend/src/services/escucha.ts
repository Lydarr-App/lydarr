const LOOPBACK_V4 = /^127(\.\d{1,3}){3}$/;
export function isLoopback(value: unknown): boolean {
    const texto = String(value ?? '').trim().toLowerCase();
    return (LOOPBACK_V4.test(texto) || texto === '::1' || texto === '[::1]' || texto === 'localhost');
}
export function bindAddressWarning(value: unknown): string | null {
    return isLoopback(value)
        ? 'After a restart, Lydarr will only answer from inside its own machine or container: ' +
            'your browser, Lidarr and anything else outside will not reach it.'
        : null;
}

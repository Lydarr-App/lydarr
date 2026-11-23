import { api } from '../api/client';
import { comoLista, type LrclibTest } from '../components/LrclibServers';
import type { Sections } from '../views/settings/ConnectPage';
import { usePrueba, type Prueba as PruebaDelForm } from './useFormulario';
export function useLrclibTest(mirrors: unknown, official: unknown): PruebaDelForm<LrclibTest> {
    const propios = comoLista(mirrors);
    const oficial = String(official ?? '');
    return usePrueba<LrclibTest>({
        huella: JSON.stringify([propios, oficial]),
        probar: () => api.post<LrclibTest>('/api/v1/lrclib/test', { mirrors: propios, official: oficial }),
        veredicto: (resultado) => (resultado.reachable ? 'ok' : 'aviso'),
        sinRespuesta: 'aviso',
    });
}
export function usePlexTest(url: string, token: string): PruebaDelForm<Sections> {
    return usePrueba<Sections>({
        huella: JSON.stringify([url, token]),
        probar: () => api.post<Sections>('/api/v1/plex/test', { url, token }),
        veredicto: () => 'ok',
        sinRespuesta: 'aviso',
    });
}

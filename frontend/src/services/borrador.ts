import { api } from '../api/client';
import { enConfigXml } from './configXml';
export const DESTINOS = '__destinos';
export const PROPIAS = 'own_root_folders';
type Borrador = Readonly<Record<string, unknown>>;
function ajustesDelBorrador(borrador: Borrador): Record<string, unknown> {
    return Object.fromEntries(Object.entries(borrador).filter(([clave]) => clave !== DESTINOS && clave !== PROPIAS && !enConfigXml(clave)));
}
function hostDelBorrador(borrador: Borrador): Record<string, unknown> {
    return Object.fromEntries(Object.entries(borrador).filter(([clave]) => enConfigXml(clave)));
}
export function destinosDelBorrador(borrador: Borrador): Record<number, string> {
    return (borrador[DESTINOS] as Record<number, string> | undefined) ?? {};
}
export function conDestino(destinos: Readonly<Record<number, string>>, lidarrId: number, ruta: string | null): Record<number, string> | null {
    const siguientes = { ...destinos };
    if (ruta === null)
        delete siguientes[lidarrId];
    else
        siguientes[lidarrId] = ruta;
    return Object.keys(siguientes).length ? siguientes : null;
}
export function destinosParaElTest(destinos: Readonly<Record<number, string>>) {
    return Object.entries(destinos).map(([id, localPath]) => ({ lidarrId: Number(id), localPath }));
}
export function conPendientes(borrador: Borrador, pendientes: string[] | null): Borrador {
    return pendientes ? { ...borrador, [PROPIAS]: pendientes } : borrador;
}
export async function guardarBorrador(borrador: Borrador, alGuardarAjustes?: (ajustes: Record<string, unknown>) => void): Promise<void> {
    const ajustes = ajustesDelBorrador(borrador);
    if (Object.keys(ajustes).length > 0) {
        await api.put('/api/v1/settings', ajustes);
        alGuardarAjustes?.(ajustes);
    }
    const host = hostDelBorrador(borrador);
    if (Object.keys(host).length > 0) {
        await api.put('/api/v1/config/host', host);
        alGuardarAjustes?.(host);
    }
    await guardarRaices(borrador);
}
async function guardarRaices(borrador: Borrador): Promise<void> {
    for (const [id, localPath] of Object.entries(destinosDelBorrador(borrador))) {
        await api.put(`/api/v1/lidarr/root-folders/${id}/mapping`, { localPath });
    }
    if (PROPIAS in borrador) {
        await api.put('/api/v1/lidarr/own-folders', { folders: borrador[PROPIAS] });
    }
}

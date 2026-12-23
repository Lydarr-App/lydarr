import { useSyncExternalStore } from 'react';
const STORAGE_KEY = 'lydarr.playerHeadroom';
export const HEADROOMS = [0, -1, -2, -3, -6] as const;
export type Headroom = (typeof HEADROOMS)[number];
function leer(): Headroom {
    const guardado = Number(localStorage.getItem(STORAGE_KEY) ?? 0);
    return (HEADROOMS as readonly number[]).includes(guardado) ? (guardado as Headroom) : 0;
}
let actual: Headroom = leer();
const oyentes = new Set<() => void>();
function suscribir(oyente: () => void): () => void {
    oyentes.add(oyente);
    return () => oyentes.delete(oyente);
}
export function setHeadroom(value: Headroom): void {
    actual = value;
    localStorage.setItem(STORAGE_KEY, String(value));
    oyentes.forEach((oyente) => oyente());
}
export function useHeadroom(): Headroom {
    return useSyncExternalStore(suscribir, () => actual);
}
export function gainOf(headroom: Headroom): number {
    return 10 ** (headroom / 20);
}

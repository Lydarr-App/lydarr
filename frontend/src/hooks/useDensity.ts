import { useCallback, useEffect, useState } from 'react';
const STORAGE_KEY = 'lydarr.artistColumns';
export const DENSITIES = [3, 4] as const;
type Density = (typeof DENSITIES)[number];
const POR_OMISION: Density = 4;
function leer(): Density {
    const guardado = Number(localStorage.getItem(STORAGE_KEY));
    return (DENSITIES as readonly number[]).includes(guardado)
        ? (guardado as Density)
        : POR_OMISION;
}
export function useDensity(): [
    Density,
    (value: Density) => void
] {
    const [density, setDensity] = useState<Density>(leer);
    useEffect(() => {
        localStorage.setItem(STORAGE_KEY, String(density));
    }, [density]);
    return [density, useCallback((value: Density) => setDensity(value), [])];
}

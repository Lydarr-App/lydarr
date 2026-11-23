import { useEffect, useState } from 'react';
export const DEBOUNCE_MS = 250;
export function useDiferido<T>(valor: T, espera: number = DEBOUNCE_MS): T {
    const [diferido, setDiferido] = useState(valor);
    useEffect(() => {
        const timer = setTimeout(() => setDiferido(valor), espera);
        return () => clearTimeout(timer);
    }, [valor, espera]);
    return diferido;
}

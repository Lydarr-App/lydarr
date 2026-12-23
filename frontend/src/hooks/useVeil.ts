import { useEffect, useRef, type RefObject } from 'react';
const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), ' +
    'textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
export const OUTCOME_MS = 5000;
export function useEscape(onClose: () => void, activo = true): void {
    useEffect(() => {
        if (!activo)
            return;
        const onKey = (evento: KeyboardEvent) => evento.key === 'Escape' && onClose();
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    }, [onClose, activo]);
}
export function useFocusTrap(caja: RefObject<HTMLElement | null>, enPausa = false): void {
    const pausa = useRef(enPausa);
    useEffect(() => {
        pausa.current = enPausa;
    }, [enPausa]);
    useEffect(() => {
        const previo = document.activeElement as HTMLElement | null;
        const nodo = caja.current;
        if (!nodo)
            return;
        const primero = nodo.querySelector<HTMLElement>(FOCUSABLE);
        (primero ?? nodo).focus();
        function atrapa(evento: KeyboardEvent) {
            if (evento.key !== 'Tab' || !nodo || pausa.current)
                return;
            const dentro = [...nodo.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((el) => el.offsetParent !== null);
            if (dentro.length === 0) {
                evento.preventDefault();
                return;
            }
            const primero = dentro[0];
            const ultimo = dentro[dentro.length - 1];
            const activo = document.activeElement;
            if (evento.shiftKey && (activo === primero || !nodo.contains(activo))) {
                evento.preventDefault();
                ultimo.focus();
            }
            else if (!evento.shiftKey && activo === ultimo) {
                evento.preventDefault();
                primero.focus();
            }
        }
        document.addEventListener('keydown', atrapa);
        return () => {
            document.removeEventListener('keydown', atrapa);
            if (previo && document.contains(previo))
                previo.focus();
        };
    }, [caja]);
}

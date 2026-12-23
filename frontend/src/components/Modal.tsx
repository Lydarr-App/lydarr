import { useRef, type CSSProperties, type MouseEvent, type ReactNode, type RefObject } from 'react';
import { useEscape, useFocusTrap } from '../hooks/useVeil';
type Nombre = {
    label: string;
    labelledBy?: never;
} | {
    label?: never;
    labelledBy: string;
};
type Papel = (Nombre & {
    live?: false;
}) | {
    live: true;
    label?: never;
    labelledBy?: never;
};
type Props = Papel & {
    onClose: () => void;
    className?: string;
    style?: CSSProperties;
    outside?: boolean;
    locked?: boolean;
    hidden?: boolean;
    boxRef?: RefObject<HTMLDivElement | null>;
    children: ReactNode;
};
export function Modal({ onClose, className = 'modal', style, outside = true, locked = false, hidden = false, live = false, label, labelledBy, boxRef, children, }: Props) {
    const propia = useRef<HTMLDivElement>(null);
    const caja = boxRef ?? propia;
    useEscape(onClose, !locked && !hidden);
    useFocusTrap(caja, hidden);
    const tocoLaCaja = useRef(false);
    const enElVelo = (evento: MouseEvent) => evento.target === evento.currentTarget;
    return (<div className="veil" style={hidden ? { display: 'none' } : undefined} onMouseDown={(evento) => {
            tocoLaCaja.current = !enElVelo(evento);
        }} onMouseUp={(evento) => {
            if (!enElVelo(evento))
                tocoLaCaja.current = true;
        }} onClick={(evento) => {
            evento.stopPropagation();
            if (enElVelo(evento) && !tocoLaCaja.current && outside && !locked)
                onClose();
        }}>
      <div ref={caja} tabIndex={-1} className={className} style={style} {...(live
        ? { role: 'status', 'aria-live': 'polite' as const }
        : {
            role: 'dialog',
            'aria-modal': true,
            'aria-label': label,
            'aria-labelledby': labelledBy,
        })}>
        {children}
      </div>
    </div>);
}

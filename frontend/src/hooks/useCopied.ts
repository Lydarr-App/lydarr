import { useCallback, useEffect, useRef, useState } from 'react';
import { copyText } from '../components/portapapeles';
export const COPIED_MS = 2000;
export function useCopied(): {
    copied: boolean;
    copy: (value: string) => Promise<boolean>;
} {
    const [copied, setCopied] = useState(false);
    const reloj = useRef<ReturnType<typeof setTimeout> | null>(null);
    useEffect(() => () => {
        if (reloj.current)
            clearTimeout(reloj.current);
    }, []);
    const copy = useCallback(async (value: string) => {
        const pudo = await copyText(value);
        if (pudo) {
            setCopied(true);
            if (reloj.current)
                clearTimeout(reloj.current);
            reloj.current = setTimeout(() => setCopied(false), COPIED_MS);
        }
        return pudo;
    }, []);
    return { copied, copy };
}

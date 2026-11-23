import { useEffect, useState } from 'react';
export interface Route {
    segments: string[];
    view: string;
}
function parse(hash: string): Route {
    const segments = hash.replace(/^#\/?/, '').split('/').filter(Boolean).map(decodeURIComponent);
    return { segments, view: segments[0] ?? '' };
}
export function useRoute(): Route {
    const [route, setRoute] = useState(() => parse(window.location.hash));
    useEffect(() => {
        const update = () => setRoute(parse(window.location.hash));
        window.addEventListener('hashchange', update);
        return () => window.removeEventListener('hashchange', update);
    }, []);
    return route;
}
export function navigate(...segments: (string | number)[]): void {
    window.location.hash = '#/' + segments.map((part) => encodeURIComponent(String(part))).join('/');
}
export function href(...segments: (string | number)[]): string {
    return '#/' + segments.map((part) => encodeURIComponent(String(part))).join('/');
}

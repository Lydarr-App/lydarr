export function khz(hz: number): string {
    return String(+(hz / 1000).toFixed(3));
}

export function stamp(seconds: number): string {
    const centesimas = Math.round(seconds * 100);
    const whole = Math.floor(centesimas / 100);
    const cents = centesimas % 100;
    return `${String(Math.floor(whole / 60)).padStart(2, '0')}:${String(whole % 60).padStart(2, '0')}.${String(cents).padStart(2, '0')}`;
}
export function playingClock(seconds: number | null | undefined): string {
    if (seconds === null || seconds === undefined || Number.isNaN(seconds))
        return '—';
    const decimas = Math.floor(seconds * 10);
    const whole = Math.floor(decimas / 10);
    return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}.${decimas % 10}`;
}
export function clock(seconds: number | null | undefined): string {
    if (seconds === null || seconds === undefined || Number.isNaN(seconds))
        return '—';
    const total = Math.round(seconds);
    return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`;
}

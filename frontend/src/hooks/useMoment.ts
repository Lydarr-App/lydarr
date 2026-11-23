import { createContext, use } from 'react';
export const TimezoneContext = createContext<string | undefined>(undefined);
interface DateFormat {
    hour12: boolean;
    relative: boolean;
}
export const DateFormatContext = createContext<DateFormat>({ hour12: false, relative: false });
export function dateFormatFrom(health: {
    time_format?: '24h' | '12h';
    relative_dates?: boolean;
} | null | undefined): DateFormat {
    return { hour12: health?.time_format === '12h', relative: health?.relative_dates ?? false };
}
export function useMoment(): (value: string | null | undefined) => string {
    const timeZone = use(TimezoneContext);
    const { hour12, relative } = use(DateFormatContext);
    return (value) => relative
        ? formatRelativeMoment(value, timeZone, new Date(), hour12)
        : formatMoment(value, timeZone, hour12);
}
export function useExactMoment(): (value: string | null | undefined) => string {
    const timeZone = use(TimezoneContext);
    const { hour12 } = use(DateFormatContext);
    return (value) => formatMoment(value, timeZone, hour12);
}
export function useRelativeMoment(): (value: string | null | undefined) => string {
    const timeZone = use(TimezoneContext);
    const { hour12 } = use(DateFormatContext);
    return (value) => formatRelativeMoment(value, timeZone, new Date(), hour12);
}
function parseMoment(value: string): Date | null {
    const parsed = new Date(/[Z+]|-\d\d:\d\d$/.test(value) ? value : `${value}Z`);
    return Number.isNaN(parsed.getTime()) ? null : parsed;
}
export function formatMoment(value: string | null | undefined, timeZone: string | undefined, hour12 = false): string {
    if (!value)
        return '—';
    const parsed = parseMoment(value);
    if (parsed === null)
        return value;
    try {
        return assemble(parsed, timeZone, hour12);
    }
    catch {
        return assemble(parsed, undefined, hour12);
    }
}
export function formatRelativeMoment(value: string | null | undefined, timeZone: string | undefined, now: Date = new Date(), hour12 = false): string {
    if (!value)
        return '—';
    const parsed = parseMoment(value);
    if (parsed === null)
        return value;
    const minutos = (now.getTime() - parsed.getTime()) / 60000;
    if (Math.abs(minutos) < 1)
        return 'just now';
    if (minutos > 0 && minutos < 60)
        return `${Math.floor(minutos)} min ago`;
    if (minutos < 0 && minutos > -60)
        return `in ${Math.ceil(-minutos)} min`;
    try {
        const dia = (d: Date) => partes(d, timeZone).fecha;
        const hoy = dia(now);
        const ayer = dia(new Date(now.getTime() - 86400000));
        const suyo = partes(parsed, timeZone);
        const hora = hour12 ? aDoce(suyo.hora) : suyo.hora;
        const manana = dia(new Date(now.getTime() + 86400000));
        if (suyo.fecha === hoy)
            return `${hora} today`;
        if (suyo.fecha === ayer)
            return `${hora} yesterday`;
        if (suyo.fecha === manana)
            return `${hora} tomorrow`;
        return `${suyo.fecha} ${hora}`;
    }
    catch {
        return assemble(parsed, undefined, hour12);
    }
}
function partes(moment: Date, timeZone: string | undefined): {
    fecha: string;
    hora: string;
} {
    const completo = assemble(moment, timeZone);
    const [fecha, hora] = completo.split(' ');
    return { fecha, hora: hora.slice(0, 5) };
}
function assemble(moment: Date, timeZone: string | undefined, hour12 = false): string {
    const parts = new Intl.DateTimeFormat('en-CA', {
        timeZone,
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
        hour12: false,
    }).formatToParts(moment);
    const get = (type: Intl.DateTimeFormatPartTypes) => parts.find((part) => part.type === type)?.value ?? '00';
    const hour = get('hour') === '24' ? '00' : get('hour');
    const fecha = `${get('year')}-${get('month')}-${get('day')}`;
    const hora = `${hour}:${get('minute')}:${get('second')}`;
    return `${fecha} ${hour12 ? aDoce(hora) : hora}`;
}
function aDoce(hora: string): string {
    const [hh, ...resto] = hora.split(':');
    const h = Number(hh);
    const sufijo = h < 12 ? 'AM' : 'PM';
    return `${h % 12 === 0 ? 12 : h % 12}:${resto.join(':')} ${sufijo}`;
}

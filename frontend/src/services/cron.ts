const WEEKDAYS = [
    'Sundays',
    'Mondays',
    'Tuesdays',
    'Wednesdays',
    'Thursdays',
    'Fridays',
    'Saturdays',
];
export function describeSchedule(cron: string | null | undefined, intervalSeconds?: number | null): string {
    if (cron)
        return describeCron(cron);
    if (intervalSeconds)
        return describeInterval(intervalSeconds);
    return 'Not scheduled';
}
export function describeCron(cron: string): string {
    const fields = cron.trim().split(/\s+/);
    if (fields.length !== 5)
        return cron;
    const [minute, hour, dayOfMonth, month, dayOfWeek] = fields;
    const everyMinutes = /^\*\/(\d+)$/.exec(minute);
    if (everyMinutes &&
        60 % Number(everyMinutes[1]) === 0 &&
        hour === '*' &&
        dayOfMonth === '*' &&
        month === '*' &&
        dayOfWeek === '*') {
        return describeInterval(Number(everyMinutes[1]) * 60);
    }
    const hours = everyHours(hour);
    if (hours && isNumber(minute) && dayOfMonth === '*' && month === '*' && dayOfWeek === '*') {
        const base = hours === 1 ? 'Every hour' : `Every ${hours} hours`;
        return Number(minute) === 0 ? base : `${base} at :${pad(minute)}`;
    }
    if (!isNumber(minute) || !isNumber(hour))
        return cron;
    const at = `${pad(hour)}:${pad(minute)}`;
    if (month !== '*')
        return cron;
    if (dayOfWeek !== '*' && dayOfMonth === '*') {
        if (!isNumber(dayOfWeek))
            return cron;
        const name = WEEKDAYS[Number(dayOfWeek) % 7];
        return `${name} at ${at}`;
    }
    if (dayOfMonth !== '*' && dayOfWeek === '*') {
        if (dayOfMonth === LAST_DAY)
            return `Monthly on the last day at ${at}`;
        if (!isNumber(dayOfMonth))
            return cron;
        return `Monthly on the ${ordinal(Number(dayOfMonth))} at ${at}`;
    }
    if (dayOfMonth === '*' && dayOfWeek === '*') {
        return `Daily at ${at}`;
    }
    return cron;
}
function describeInterval(seconds: number): string {
    if (seconds % 86400 === 0) {
        const days = seconds / 86400;
        return days === 1 ? 'Every day' : `Every ${days} days`;
    }
    if (seconds % 3600 === 0) {
        const hours = seconds / 3600;
        return hours === 1 ? 'Every hour' : `Every ${hours} hours`;
    }
    if (seconds % 60 === 0) {
        const minutes = seconds / 60;
        return minutes === 1 ? 'Every minute' : `Every ${minutes} minutes`;
    }
    return `Every ${seconds} seconds`;
}
export const HOUR_STEPS = [1, 2, 3, 4, 6, 8, 12] as const;
export const LAST_DAY = 'last';
function everyHours(field: string): number | null {
    if (field === '*')
        return 1;
    const match = /^\*\/(\d+)$/.exec(field);
    if (!match)
        return null;
    const hours = Number(match[1]);
    return (HOUR_STEPS as readonly number[]).includes(hours) ? hours : null;
}
function isNumber(field: string): boolean {
    return /^\d+$/.test(field);
}
function pad(field: string): string {
    return field.padStart(2, '0');
}
function ordinal(day: number): string {
    if (day % 100 >= 11 && day % 100 <= 13)
        return `${day}th`;
    const suffix = { 1: 'st', 2: 'nd', 3: 'rd' }[day % 10] ?? 'th';
    return `${day}${suffix}`;
}
export type Frequency = 'hourly' | 'daily' | 'weekly' | 'monthly' | 'custom';
export interface Schedule {
    frequency: Frequency;
    every: number;
    hour: number;
    minute: number;
    weekday: number;
    day: number | typeof LAST_DAY;
}
const DEFAULT: Schedule = {
    frequency: 'daily',
    every: 1,
    hour: 3,
    minute: 0,
    weekday: 0,
    day: 1,
};
export function parseSchedule(cron: string): Schedule {
    const fields = cron.trim().split(/\s+/);
    if (fields.length !== 5)
        return { ...DEFAULT, frequency: 'custom' };
    const [minute, hour, dayOfMonth, month, dayOfWeek] = fields;
    if (!isNumber(minute) || month !== '*')
        return { ...DEFAULT, frequency: 'custom' };
    const hours = everyHours(hour);
    if (hours && dayOfMonth === '*' && dayOfWeek === '*') {
        return {
            ...DEFAULT,
            frequency: 'hourly',
            every: hours,
            minute: Number(minute),
        };
    }
    if (!isNumber(hour))
        return { ...DEFAULT, frequency: 'custom' };
    const base = { ...DEFAULT, hour: Number(hour), minute: Number(minute) };
    if (dayOfMonth === '*' && dayOfWeek === '*')
        return { ...base, frequency: 'daily' };
    if (dayOfMonth === '*' && isNumber(dayOfWeek)) {
        return { ...base, frequency: 'weekly', weekday: Number(dayOfWeek) % 7 };
    }
    if (dayOfWeek === '*' && dayOfMonth === LAST_DAY) {
        return { ...base, frequency: 'monthly', day: LAST_DAY };
    }
    if (dayOfWeek === '*' && isNumber(dayOfMonth) && Number(dayOfMonth) <= 28) {
        return { ...base, frequency: 'monthly', day: Number(dayOfMonth) };
    }
    return { ...base, frequency: 'custom' };
}
export function buildCron(schedule: Schedule, original: string): string {
    const { frequency, every, hour, minute, weekday, day } = schedule;
    switch (frequency) {
        case 'hourly':
            return `${minute} ${every === 1 ? '*' : `*/${every}`} * * *`;
        case 'daily':
            return `${minute} ${hour} * * *`;
        case 'weekly':
            return `${minute} ${hour} * * ${weekday}`;
        case 'monthly':
            return `${minute} ${hour} ${day} * *`;
        default:
            return original;
    }
}

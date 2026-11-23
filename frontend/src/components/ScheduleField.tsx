import { buildCron, describeCron, HOUR_STEPS, LAST_DAY, parseSchedule, type Schedule, } from '../services/cron';
const WEEKDAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
const FREQUENCIES: {
    key: string;
    label: string;
    patch: Partial<Schedule>;
}[] = [
    ...HOUR_STEPS.map((every) => ({
        key: `hourly-${every}`,
        label: every === 1 ? 'Every hour' : `Every ${every} hours`,
        patch: { frequency: 'hourly' as const, every },
    })),
    { key: 'daily', label: 'Every day', patch: { frequency: 'daily' } },
    { key: 'weekly', label: 'Every week', patch: { frequency: 'weekly' } },
    { key: 'monthly', label: 'Every month', patch: { frequency: 'monthly' } },
];
const MINUTES = Array.from({ length: 60 }, (_, minute) => minute);
export function ScheduleField({ value, onChange, }: {
    value: string;
    onChange: (cron: string) => void;
}) {
    const schedule = parseSchedule(value);
    const frequencyKey = schedule.frequency === 'hourly' ? `hourly-${schedule.every}` : schedule.frequency;
    function update(patch: Partial<typeof schedule>) {
        onChange(buildCron({ ...schedule, ...patch }, value));
    }
    if (schedule.frequency === 'custom') {
        return (<div className="schedule">
        <div className="schedule-custom mono">{describeCron(value)}</div>
        <button className="btn schedule-reset" onClick={() => update({ frequency: 'daily' })}>
          Replace with a simple schedule
        </button>
      </div>);
    }
    return (<div className="schedule">
      <select className="select schedule-part" value={frequencyKey} onChange={(event) => {
            const option = FREQUENCIES.find((item) => item.key === event.target.value);
            if (option)
                update(option.patch);
        }} aria-label="Frequency">
        {FREQUENCIES.map((option) => (<option key={option.key} value={option.key}>
            {option.label}
          </option>))}
      </select>

      {schedule.frequency === 'weekly' && (<select className="select schedule-part" value={schedule.weekday} onChange={(event) => update({ weekday: Number(event.target.value) })} aria-label="Day of the week">
          {WEEKDAYS.map((name, index) => (<option key={name} value={index}>
              {name}
            </option>))}
        </select>)}

      {schedule.frequency === 'monthly' && (<select className="select schedule-part" value={schedule.day} onChange={(event) => {
                const day = event.target.value;
                update({ day: day === LAST_DAY ? LAST_DAY : Number(day) });
            }} aria-label="Day of the month">
          
          {Array.from({ length: 28 }, (_, index) => index + 1).map((day) => (<option key={day} value={day}>
              Day {day}
            </option>))}
          <option value={LAST_DAY}>Last day</option>
        </select>)}

      <span className="schedule-at mono">at</span>
      {schedule.frequency === 'hourly' ? (<select className="select schedule-part" value={schedule.minute} onChange={(event) => update({ minute: Number(event.target.value) })} aria-label="Minute past the hour">
          {MINUTES.map((minute) => (<option key={minute} value={minute}>
              :{pad(minute)}
            </option>))}
        </select>) : (<input className="input schedule-time" type="time" value={`${pad(schedule.hour)}:${pad(schedule.minute)}`} onChange={(event) => {
                const [hour, minute] = event.target.value.split(':').map(Number);
                if (!Number.isNaN(hour) && !Number.isNaN(minute))
                    update({ hour, minute });
            }} aria-label="Time"/>)}
    </div>);
}
function pad(value: number): string {
    return String(value).padStart(2, '0');
}

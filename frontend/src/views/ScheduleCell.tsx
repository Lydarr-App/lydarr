import { useState } from 'react';
import { api } from '../api/client';
import type { Task } from '../api/types';
import { IntervalField } from '../components/IntervalField';
import { ScheduleField } from '../components/ScheduleField';
import { describeSchedule } from '../services/cron';
import { useAction } from '../hooks/useAction';
function describeEveryDays(days: number): string {
    if (!Number.isFinite(days) || days <= 1)
        return 'every pass';
    return `every ${days} days`;
}
export function ScheduleCell({ task, onSaved }: {
    task: Task;
    onSaved: () => void;
}) {
    const esSub = task.parent !== null;
    const current = esSub
        ? String(task.every_days ?? 1)
        : (task.cron ?? String(task.interval_seconds ?? ''));
    const [editing, setEditing] = useState(false);
    const [value, setValue] = useState(current);
    const { run, busy: saving, failure, clear } = useAction();
    if (task.manual_only) {
        return <span className="cell-dim">Only when you ask</span>;
    }
    if (!editing) {
        return (<button className="schedule-show" onClick={() => {
                setValue(current);
                clear();
                setEditing(true);
            }} title={esSub
                ? 'How many days apart this subtask runs, inside its parent pass'
                : (task.cron ?? 'Click to change')}>
        {esSub
                ? describeEveryDays(task.every_days ?? 1)
                : describeSchedule(task.cron, task.interval_seconds)}
      </button>);
    }
    async function save() {
        await run(async () => {
            await api.patch(`/api/v1/tasks/${encodeURIComponent(task.name)}`, {
                schedule: !esSub && task.cron ? value : Number(value),
            });
            setEditing(false);
            onSaved();
        });
    }
    return (<div className="schedule-edit">
      <div className="schedule-row">
        {esSub ? (<input className="field" type="number" min={1} max={365} value={value} onChange={(e) => setValue(e.target.value)} aria-label="Days between runs"/>) : task.cron ? (<ScheduleField value={value} onChange={setValue}/>) : (<IntervalField value={Number(value)} onChange={(seconds) => setValue(String(seconds))}/>)}
        <button className="btn btn-primary" onClick={save} disabled={saving}>
          {saving ? '…' : 'Save'}
        </button>
        <button className="btn" onClick={() => setEditing(false)} disabled={saving}>
          Cancel
        </button>
      </div>
      
      <div className="schedule-preview mono">
        {failure ??
            (esSub
                ? describeEveryDays(Number(value))
                : task.cron
                    ? describeSchedule(value, null)
                    : describeSchedule(null, Number(value)))}
      </div>
    </div>);
}

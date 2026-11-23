const CHOICES = [
    { seconds: 60, label: 'Every minute' },
    { seconds: 300, label: 'Every 5 minutes' },
    { seconds: 600, label: 'Every 10 minutes' },
    { seconds: 900, label: 'Every 15 minutes' },
    { seconds: 1800, label: 'Every 30 minutes' },
    { seconds: 3600, label: 'Every hour' },
    { seconds: 7200, label: 'Every 2 hours' },
    { seconds: 21600, label: 'Every 6 hours' },
    { seconds: 43200, label: 'Every 12 hours' },
];
export function IntervalField({ value, onChange, }: {
    value: number;
    onChange: (seconds: number) => void;
}) {
    const known = CHOICES.some((choice) => choice.seconds === value);
    return (<select className="select schedule-part" value={value} onChange={(event) => onChange(Number(event.target.value))} aria-label="How often it runs">
      {!known && (<option value={value}>{`Every ${value} seconds`}</option>)}
      {CHOICES.map((choice) => (<option key={choice.seconds} value={choice.seconds}>
          {choice.label}
        </option>))}
    </select>);
}

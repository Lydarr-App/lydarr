const LETRAS = [...'abcdefghijklmnopqrstuvwxyz', '#'];
export function Initials({ value, available, onPick, }: {
    value: string | null;
    available?: string[];
    onPick: (initial: string | null) => void;
}) {
    return (<div className="initials mono" role="group" aria-label="First letter">
      {LETRAS.map((letra) => {
            const activa = letra === value;
            const vacia = available !== undefined && !available.includes(letra);
            return (<button key={letra} type="button" className={`initial${activa ? ' is-on' : ''}`} aria-pressed={activa} disabled={vacia && !activa} onClick={() => onPick(activa ? null : letra)}>
            {letra.toUpperCase()}
          </button>);
        })}
    </div>);
}

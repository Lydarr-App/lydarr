export function KeptNames({ value, onChange, }: {
    value: unknown;
    onChange: (names: string[]) => void;
}) {
    const nombres = Array.isArray(value) ? value.map(String) : [];
    if (nombres.length === 0) {
        return (<span className="modal-note">
        Nothing kept yet. Use Keep on a file in Problem files › Library hygiene.
      </span>);
    }
    return (<div className="kept-names">
      {nombres.map((nombre) => (<div className="kept-names-row" key={nombre}>
          <span className="mono kept-names-name">{nombre}</span>
          <button type="button" className="btn" onClick={() => onChange(nombres.filter((otro) => otro !== nombre))} aria-label={`Stop keeping files named ${nombre}`}>
            Remove
          </button>
        </div>))}
    </div>);
}

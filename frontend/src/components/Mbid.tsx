const BASE = 'https://musicbrainz.org';
type MbidEntity = 'artist' | 'release-group' | 'release';
export function Mbid({ label, entity, value, }: {
    label: string;
    entity: MbidEntity;
    value: string | null;
}) {
    return (<div className="detail-id-row mono">
      <span className="detail-id-label">{label}</span>
      {value ? (<a className="detail-id-value" href={`${BASE}/${entity}/${value}`} target="_blank" rel="noreferrer noopener">
          {value}
        </a>) : (<span className="detail-id-value is-empty">not in the catalogue</span>)}
    </div>);
}

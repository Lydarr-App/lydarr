export const REASON_TAGS: Record<string, string> = {
    title_mismatch: 'title does not match',
    artist_mismatch: 'artist does not match',
    exceeds_duration: 'longer than the track',
    unordered_timestamps: 'timestamps out of order',
    implausible_density: 'too many lines',
    empty: 'no usable lines',
    encoding: 'not UTF-8',
    line_endings: 'Windows line endings',
    unreadable_file: 'cannot be read',
    incomplete_signature: 'signature incomplete',
    ends_early: 'ends long before the track',
};

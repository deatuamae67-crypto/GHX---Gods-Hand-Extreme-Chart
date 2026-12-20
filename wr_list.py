"""Offline mechanical checks for FNF Note World Record List v1.0.

This verifier covers Psych JSON and the individually indexed GHXO/GHXS
subset of custom formats. It does not award records, fetch URLs or infer
the origin of notes from how well a file compresses.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

import ghx
import ordinal_index_research as old

RULEBOOK = 'FNF Note World Record List v1.0'
LARGE = 100_000_000
COUNT_COMMANDS = frozenset({
    'cs', 'compressedspam', 'nm', 'notemultiplier', 'notemultipliers',
    'changenotemultiplier', 'setnotemultiplier', 'repeatnote', 'repeatnotes',
    'multiplynotes', 'noterepeat', 'generatepattern', 'repeatpattern', 'loopthesong',
})
GENERATION = COUNT_COMMANDS | {
    'patterns', 'patterncount', 'notepatterns', 'patternrepeats', 'noterepeats', 'notemultiplication',
}
EDITS = {'combo', 'addcombo', 'setcombo', 'changecombo', 'increasecombo', 'multiplycombo',
         'combomultiplier', 'addtocombo', 'sethits', 'addhits'}
STATS = {'combo', 'maxcombo', 'songscore', 'songmisses', 'songhits', 'playstatecombo', 'gamecombo'}
_KEY = re.compile('[^a-z0-9]')


def require(ok, message):
    if not ok:
        raise ValueError('WR list: ' + message)


def key(value):
    return _KEY.sub('', value.lower()) if isinstance(value, str) else ''


def check_path(path):
    name = re.sub(r'#[0-9]+$', '', str(path).lower())
    require(not name.endswith(('.bin.zst', '.iutk')), 'BIN.ZST and IUTK are forbidden')


def check_source(path):
    check_path(path)
    check_path(Path(path).resolve())
    with open(path, 'rb') as f:
        require(f.read(4) != b'FNC1', 'IUTK/FNC1 data are forbidden')
    require(Path(path).suffix.lower() == '.json', 'provide the original Psych JSON file')


def file_digest(path):
    before = old.signature_path(path)
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
        require(before == old.signature_fd(f.fileno()) == old.signature_path(path), 'file changed')
    return h.hexdigest()


def read_document(path, limit):
    with open(path, 'rb') as f:
        before = old.signature_fd(f.fileno())
        data = f.read(limit + 1)
        require(before == old.signature_fd(f.fileno()) == old.signature_path(path), 'document changed')
    require(0 < len(data) <= limit, 'document byte budget')
    return ghx.decode_json(data), hashlib.sha256(data).hexdigest()


def check_event(name, first=None):
    k = key(name)
    require(k, 'unnamed or unsupported event')
    if k == 'initstate':
        return
    if isinstance(first, dict):
        first = first.get('property', first.get('path', first.get('name')))
    if isinstance(first, list):
        first = first[0] if first else None
    blocked = (k in COUNT_COMMANDS or k in EDITS or
               (k in ('setproperty', 'setgameproperty', 'addproperty') and key(first) in STATS))
    require(not blocked, f'forbidden event {name!r}')


def check_events(events):
    require(isinstance(events, list), 'expected an events array')
    count = 0
    for entry in events:
        if isinstance(entry, dict):
            if 'events' in entry:
                count += check_events(entry['events'])
                if not any(k in entry for k in ('e', 'name', 'event')):
                    continue
            name = entry.get('e', entry.get('name', entry.get('event')))
            first = entry.get('values', entry.get('v', entry.get('value1', entry.get('v1', entry.get('property')))))
            check_event(name, first)
            count += 1
            continue
        require(isinstance(entry, list) and len(entry) >= 2, 'invalid event entry')
        if isinstance(entry[0], str):
            triples = [entry]
        elif isinstance(entry[1], str):
            triples = [entry[1:]]
        else:
            triples = entry[1]
        require(isinstance(triples, list), 'invalid event group')
        for action in triples:
            require(isinstance(action, list) and action, 'invalid event')
            check_event(action[0], action[1] if len(action) > 1 else None)
            count += 1
    return count


def metadata(doc):
    require(isinstance(doc, dict), 'invalid song metadata')
    events = 0
    for field, value in doc.items():
        name = key(field)
        if name == 'events' and value is not None:
            events += check_events(value)
        if name in GENERATION:
            require(value in (None, False, 0, []), 'unsupported generation field ' + field)
    return events


def chart_events(doc):
    total = metadata(doc)
    song = doc.get('song')
    if not isinstance(song, dict):
        song = doc
    else:
        total += metadata(song)
    sections = song.get('notes', [])
    require(isinstance(sections, list), 'invalid section metadata')
    for section in sections:
        total += metadata(section)
        # In a source skeleton all note arrays are empty. In external
        # events.json only legacy event rows may be present.
        rows = section.get('sectionNotes', [])
        require(isinstance(rows, list), 'invalid event rows')
        for row in rows:
            require(isinstance(row, list) and len(row) >= 3 and type(row[1]) is int and row[1] < 0,
                    'extra gameplay record in events.json')
            check_event(row[2], row[3] if len(row) > 3 else None)
            total += 1
    return total


def check_url(value, *, chart=False):
    require(isinstance(value, str) and value and not any(c.isspace() or ord(c) < 32 for c in value),
            'expected an HTTP(S) URL')
    parsed = urlsplit(value)
    require(parsed.scheme in ('http', 'https') and parsed.hostname and not parsed.username
            and not parsed.password and '\\' not in value, 'expected an HTTP(S) URL')
    if parsed.port is not None:
        require(0 < parsed.port <= 65535, 'invalid URL port')
    if chart:
        check_path(unquote(parsed.path).rstrip('/'))


def check_submission(doc, count, sha256):
    require(isinstance(doc, dict), 'submission must be a JSON object')
    for field in ('chart_name', 'creator_username', 'engine_name', 'engine_version'):
        require(isinstance(doc.get(field), str) and doc[field].strip(), 'missing ' + field)
    require(type(doc.get('total_individual_notes')) is int and doc['total_individual_notes'] == count
            and count > 0, 'submission total differs from the verified note count')
    if count > LARGE:
        require(doc.get('chart_download_url'), 'rule 3.1 requires a download above 100 million notes')
    # Rule 7 also requires a link for every smaller submission.
    check_url(doc.get('chart_download_url'), chart=True)
    check_url(doc.get('gameplay_recording_url'))
    require(doc.get('counter_visible_throughout') is True, 'continuous visible counter not attested')
    if 'chart_sha256' in doc:
        require(doc['chart_sha256'] == sha256, 'chart SHA-256 mismatch')


def individual_note(note):
    # ghx.parse_chart has checked the required numeric fields already.
    require(3 <= len(note) <= 4 and note[1] >= 0 and note[2] >= 0 and
            math.isfinite(note[0]) and math.isfinite(note[2]), 'invalid individual note or legacy event')
    if len(note) == 4:
        kind = note[3]
        require(kind is None or isinstance(kind, (str, bool)), 'unsupported note payload')
        require(key(kind) not in COUNT_COMMANDS, 'forbidden note type')


class Review:
    """One bounded streaming pass in lockstep with the independent slot scan."""

    def __init__(self, source):
        check_source(source)
        self.source = Path(source)
        self.signature = old.signature_path(source)
        self.count = 0
        self.last = None
        self.ordered = True

    def note(self, section, note):
        individual_note(note)
        if self.last is not None and note[0] < self.last:
            self.ordered = False
        self.last = note[0]
        self.count += 1

    def finish(self, root, census, artifact, *, submission=None, events_json=None, custom=True,
               output_dir=None, downloaded_chart=None):
        check_path(artifact)
        check_path(Path(artifact).resolve())
        require(self.count > 0, 'at least one note is required')
        require(census['source_match'] and census['source_occurrences_compared'] == self.count,
                'incomplete ordered source comparison')
        if custom:
            require(census['explicit_occurrences'] == self.count and census['logical_id_bits'] >= self.count,
                    'one explicit slot per occurrence required')
        source_hash = file_digest(self.source)
        chart_hash = file_digest(artifact) if custom else source_hash
        result = dict(rulebook=RULEBOOK, total_individual_notes=self.count,
                      source_sha256=source_hash, record_sha256=census['record_sha256'],
                      chart_sha256=chart_hash, chronological=self.ordered,
                      rule_3_1_over_100m=self.count > LARGE, events_checked=chart_events(root),
                      format='custom GHXO/GHXS' if custom else 'Psych JSON',
                      submission_fields_checked=False, staff_decision='pending',
                      manual_review=['origin and individual authorship', 'scripts and event behaviour',
                                     'download availability and hash', 'recording and continuous note counter',
                                     'leaderboard staff decision'])
        require(self.signature == old.signature_path(self.source), 'source changed during review')
        # Include sidecars found beside either file. Also support an explicit
        # path when the eventual game directory differs from the build directory.
        files = set()
        parents = {self.source.resolve().parent, Path(artifact).resolve().parent}
        if output_dir is not None:
            parents.add(Path(output_dir).resolve())
        for parent in parents:
            for path in parent.iterdir():
                if path.name.lower() == 'events.json':
                    files.add(path.resolve())
        if events_json is not None:
            files.add(Path(events_json).resolve())
        result['events_sha256'] = []
        for path in sorted(files):
            obj, digest = read_document(path, ghx.MAX_META)
            result['events_checked'] += chart_events(obj)
            result['events_sha256'].append(digest)
        if downloaded_chart is not None:
            # Hash a second local file. Its origin and accessibility still need review.
            copy = Path(downloaded_chart)
            check_path(copy)
            check_path(copy.resolve())
            require(not copy.samefile(artifact), 'choose a separate downloaded chart copy')
            require(file_digest(copy) == chart_hash, 'downloaded chart SHA-256 mismatch')
            result.update(downloaded_copy_matches=True, downloaded_sha256=chart_hash)
            result['manual_review'].remove('download availability and hash')
            result['manual_review'].append('download origin and public availability')
        if submission is not None:
            doc, digest = read_document(submission, 1 << 20)
            check_submission(doc, self.count, result['chart_sha256'])
            result.update(submission_fields_checked=True, submission_sha256=digest,
                          counter_visibility='declared by submitter, requires video review')
        return result


def review_json(path, max_notes=ghx.DEFAULT_LIMIT, *, submission=None, events_json=None, downloaded_chart=None):
    review = Review(path)
    ordered = hashlib.sha256()

    def emit(section, row, original):
        require(review.count < max_notes, 'note budget')
        review.note(section, row)
        data = original.encode('utf-8')
        ordered.update(ghx.RECORD.pack(section, len(data)))
        ordered.update(data)

    with open(path, encoding='utf-8', newline='') as f:
        root = ghx.parse_chart(f, emit, raw_notes=True)
    census = dict(source_match=True, source_occurrences_compared=review.count, record_sha256=ordered.hexdigest())
    return review.finish(root, census, path, custom=False, submission=submission, events_json=events_json,
                         downloaded_chart=downloaded_chart)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', help='original Psych JSON chart')
    parser.add_argument('--max-notes', type=int, default=ghx.DEFAULT_LIMIT)
    parser.add_argument('--submission', help='optional rule 7 submission JSON')
    parser.add_argument('--events-json', help='additional gameplay events.json')
    parser.add_argument('--downloaded-chart', help='verify the SHA-256 of a separate local download')
    args = parser.parse_args()
    try:
        print(json.dumps(review_json(args.source, args.max_notes, submission=args.submission,
                                     events_json=args.events_json, downloaded_chart=args.downloaded_chart),
                         indent=2, sort_keys=True))
    except (ValueError, OSError, OverflowError) as exc:
        parser.error(str(exc))

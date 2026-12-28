#!/usr/bin/env python3
import argparse
import html
import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

DECK_LABELS = {
    'en': '雅思英语',
    'ko': '韩语词汇',
    'ja': '日语JLPT',
    'ko_sentence': '韩语句子',
}
NOTETYPE_DECK = {
    'Korean Vocab': 'ko',
    'Korean Sentence': 'ko_sentence',
    'Class_ielts': 'en',
    'eggrolls-JLPT10k-v3.5': 'ja',
    'eggrolls-JLPT10k': 'ja',
}
BR_RE = re.compile(r'<br\s*/?>', re.I)
BLOCK_END_RE = re.compile(r'</(?:div|p|li|tr|h[1-6]|section|article)>', re.I)
TAG_RE = re.compile(r'<[^>]+>')
SPACE_RE = re.compile(r'[ \t\r\f\v]+')
NL_RE = re.compile(r' *\n *')
MULTI_NL_RE = re.compile(r'\n{3,}')
SOUND_RE = re.compile(r'\[sound:([^\]]+)\]', re.I)
CJK_RE = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff]')
POS_TOKEN = r'(?:interj|modal|abbr|prep|conj|pron|adj|adv|aux|num|art|int|vt|vi|v|n)\.?'
POS_GROUP = POS_TOKEN + r'(?:\s*(?:&|/|,|，)\s*' + POS_TOKEN + r')*'
POS_RE = re.compile(r'(?<![A-Za-z])(' + POS_GROUP + r')(?![A-Za-z])', re.I)


def clean_text(value):
    if value is None:
        return ''
    s = str(value)
    s = BR_RE.sub('\n', s)
    s = BLOCK_END_RE.sub('\n', s)
    s = TAG_RE.sub('', s)
    s = html.unescape(s)
    s = s.replace('\xa0', ' ')
    s = SPACE_RE.sub(' ', s)
    s = NL_RE.sub('\n', s)
    s = MULTI_NL_RE.sub('\n\n', s)
    return s.strip()


def extract_audio(value):
    if value is None:
        return ''
    s = str(value)
    m = SOUND_RE.search(s)
    if m:
        return clean_text(m.group(1))
    s = clean_text(s)
    s = re.sub(r'^\[sound:(.*)\]$', r'\1', s, flags=re.I).strip()
    return s


def strip_trailing_period(s):
    return re.sub(r'[.。]\s*$', '', s).strip()


def parse_ielts_jianmin(raw):
    text = clean_text(raw)
    if not text:
        return '', ''
    cjk_m = CJK_RE.search(text)
    cjk_idx = cjk_m.start() if cjk_m else None
    search_region = text[:cjk_idx] if cjk_idx is not None else text
    matches = list(POS_RE.finditer(search_region))
    pos = ''
    if matches:
        m = matches[-1]
        pos = m.group(1).strip()
        meaning = text[m.start():].strip()
    elif cjk_idx is not None:
        meaning = text[cjk_idx:].strip()
    else:
        meaning = text
    meaning = re.sub(r'^[\s:：\-—–]+', '', meaning).strip()
    return (meaning or text), pos


def extract_first_english_sentence(raw):
    text = clean_text(raw)
    if not text:
        return ''
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for line in lines + [text]:
        cjk_m = CJK_RE.search(line)
        candidate = line[:cjk_m.start()] if cjk_m else line
        candidate = candidate.strip(' \t\r\n-–—:：')
        if not re.search(r'[A-Za-z]', candidate):
            continue
        m = re.match(r'(.+?[.!?])(?:\s|$)', candidate)
        if m:
            return m.group(1).strip()
        return candidate.strip()
    cjk_m = CJK_RE.search(text)
    candidate = text[:cjk_m.start()] if cjk_m else text
    candidate = candidate.strip()
    m = re.match(r'(.+?[.!?])(?:\s|$)', candidate)
    return (m.group(1) if m else candidate).strip()


def table_exists(conn, name):
    cur = conn.execute('SELECT name FROM sqlite_master WHERE type=? AND name=?', ('table', name))
    return cur.fetchone() is not None


def load_new_schema(conn):
    nt_rows = conn.execute('SELECT id, name FROM notetypes').fetchall()
    names = {int(row[0]): str(row[1]) for row in nt_rows}
    field_rows = conn.execute('SELECT ntid, ord, name FROM fields ORDER BY ntid, ord').fetchall()
    fields = {}
    for ntid, ord_, name in field_rows:
        fields.setdefault(int(ntid), []).append((int(ord_), str(name)))
    result = {}
    for ntid, name in names.items():
        flds = [n for _, n in sorted(fields.get(ntid, []))]
        result[ntid] = (name, flds)
    return result


def load_old_schema(conn):
    if not table_exists(conn, 'col'):
        return {}
    row = conn.execute('SELECT models FROM col LIMIT 1').fetchone()
    if not row or not row[0]:
        return {}
    raw = row[0]
    if isinstance(raw, bytes):
        raw = raw.decode('utf-8', 'replace')
    models = json.loads(raw)
    result = {}
    for key, model in models.items():
        name = str(model.get('name', ''))
        flds_raw = model.get('flds', [])
        flds_sorted = sorted(flds_raw, key=lambda x: int(x.get('ord', 0)))
        flds = [str(f.get('name', '')) for f in flds_sorted]
        try:
            mid = int(model.get('id', key))
        except Exception:
            mid = key
        result[mid] = (name, flds)
        result[str(mid)] = (name, flds)
    return result


def load_schema(conn):
    if table_exists(conn, 'notetypes') and table_exists(conn, 'fields'):
        return load_new_schema(conn)
    return load_old_schema(conn)


def get_schema_entry(schema, mid):
    if mid in schema:
        return schema[mid]
    try:
        imid = int(mid)
        if imid in schema:
            return schema[imid]
        if str(imid) in schema:
            return schema[str(imid)]
    except Exception:
        pass
    if str(mid) in schema:
        return schema[str(mid)]
    return None


def build_card(deck_key, f, note_id):
    if deck_key == 'ko':
        word = clean_text(f.get('Korean', ''))
        meaning = clean_text(f.get('English', ''))
        if not word or not meaning:
            return None
        return {
            'id': str(note_id),
            'word': word,
            'meaning': meaning,
            'phonetic': clean_text(f.get('Hanja', '')), 'hint': clean_text(f.get('Hanja', '')),
            'example': clean_text(f.get('Example Sentence', '')),
            'audio': extract_audio(f.get('Audio', '')),
        }
    if deck_key == 'ko_sentence':
        word = strip_trailing_period(clean_text(f.get('Korean', '')))
        meaning = clean_text(f.get('Translation', ''))
        if not word or not meaning:
            return None
        return {
            'id': str(note_id),
            'word': word,
            'meaning': meaning,
            'example': clean_text(f.get('Notes', '')),
            'audio': extract_audio(f.get('Audio', '')),
        }
    if deck_key == 'en':
        word = clean_text(f.get('Word', ''))
        meaning, pos = parse_ielts_jianmin(f.get('JianMin', ''))
        if not word or not meaning:
            return None
        return {
            'id': str(note_id),
            'word': word,
            'meaning': meaning,
            'pos': pos,
            'phonetic': clean_text(f.get('UK', '')),
            'example': extract_first_english_sentence(f.get('LiJu', '')),
            'audio': extract_audio(f.get('Audio', '')),
        }
    if deck_key == 'ja':
        word = clean_text(f.get('VocabKanji', ''))
        meaning = clean_text(f.get('VocabDefSC', ''))
        if not word or not meaning:
            return None
        furigana = clean_text(f.get('VocabFurigana', ''))
        alt = [furigana] if furigana else []
        return {
            'id': str(note_id),
            'word': word,
            'alt': alt,
            'meaning': meaning,
            'pos': clean_text(f.get('VocabPoS', '')),
            'phonetic': furigana, 'reading': furigana,
            'example': clean_text(f.get('SentKanji1', '')),
            'audio': extract_audio(f.get('VocabAudio', '')),
        }
    return None


def process_notes(conn, schema):
    decks = {k: {'label': DECK_LABELS[k], 'cards': []} for k in ('en', 'ko', 'ja', 'ko_sentence')}
    skipped = 0
    rows = conn.execute('SELECT id, mid, flds FROM notes').fetchall()
    for note_id, mid, flds_raw in rows:
        entry = get_schema_entry(schema, mid)
        if not entry:
            skipped += 1
            continue
        nt_name, field_names = entry
        deck_key = NOTETYPE_DECK.get(nt_name)
        if not deck_key:
            continue
        if flds_raw is None:
            skipped += 1
            continue
        if isinstance(flds_raw, bytes):
            flds_raw = flds_raw.decode('utf-8', 'replace')
        parts = str(flds_raw).split('\x1f')
        values = {}
        for idx, fname in enumerate(field_names):
            values[fname] = parts[idx] if idx < len(parts) else ''
        card = build_card(deck_key, values, note_id)
        if card is None:
            skipped += 1
        else:
            decks[deck_key]['cards'].append(card)
    return decks, skipped


def open_readonly(path):
    p = Path(path).expanduser().resolve()
    uri = p.as_uri() + '?mode=ro'
    conn = sqlite3.connect(uri, uri=True)
    conn.execute('PRAGMA query_only = ON')
    return conn


def print_counts(decks):
    for key in ('en', 'ko', 'ja', 'ko_sentence'):
        print(key, decks[key]['label'], len(decks[key]['cards']), sep='\t')
    total = sum(len(decks[k]['cards']) for k in ('en', 'ko', 'ja', 'ko_sentence'))
    print('total', total, sep='\t')


def main(argv=None):
    parser = argparse.ArgumentParser(description='只读导出 Anki collection 为 cards.json')
    parser.add_argument('--collection', default=os.environ.get('ANKI_COLLECTION', './collection.anki2'), help='Anki collection 路径（默认环境变量 ANKI_COLLECTION 或 ./collection.anki2）')
    parser.add_argument('--out', default='cards.json', help='输出 JSON 路径')
    parser.add_argument('--media-dir', default=None, help='可选：媒体目录；仅记录音频文件名，不复制文件')
    args = parser.parse_args(argv)
    _ = args.media_dir
    if os.path.realpath(args.collection) == os.path.realpath(args.out) or (
        os.path.exists(args.collection) and os.path.exists(args.out)
        and os.path.samefile(args.collection, args.out)):
        print('拒绝：--out 不能指向 collection 本身', file=sys.stderr)
        return 2
    if not os.path.isfile(args.collection):
        print('找不到 collection:', args.collection, file=sys.stderr)
        return 1
    try:
        conn = open_readonly(args.collection)
    except Exception as exc:
        print('无法只读打开 collection:', exc, file=sys.stderr)
        return 1
    try:
        if not table_exists(conn, 'notes'):
            print('collection 缺少 notes 表', file=sys.stderr)
            return 1
        schema = load_schema(conn)
        if not schema:
            print('无法读取 notetype/字段定义', file=sys.stderr)
            return 1
        decks, skipped = process_notes(conn, schema)
    finally:
        conn.close()
    out_data = {
        'generated_at': datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z'),
        'decks': decks,
    }
    out_path = args.out
    parent = os.path.dirname(os.path.abspath(out_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp_path = out_path + '.tmp'
    with open(tmp_path, 'w', encoding='utf-8') as f:
        json.dump(out_data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, out_path)
    print_counts(decks)
    if skipped:
        print('skipped', skipped, sep='\t')
    print('wrote', out_path, sep='\t')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

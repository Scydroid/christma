"""Build data/story.json and data/endings.json VERBATIM from docs/canon/event_guide.txt.

Only whitespace changes: hard wraps are joined and a few line breaks re-inserted.
Run from the project root:  python tools/extract_canon.py
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINES = (ROOT / 'docs' / 'canon' / 'event_guide.txt').read_text(encoding='utf-8').split('\n')
ACROSTIC = r'(?=Only the living|Every bell carries|Let the silence)'


def block(first, last, start_at=None, breaks=()):
    raw = '\n'.join(LINES[first - 1:last])
    if start_at:
        raw = raw[raw.index(start_at):]
    paragraphs = []
    for para in re.split(r'\n\s*\n', raw):
        text = ' '.join(x.strip() for x in para.split('\n') if x.strip())
        for pattern in breaks:
            text = '\n'.join(x.strip() for x in re.split(pattern, text) if x.strip())
        if text:
            paragraphs.append(text)
    return '\n\n'.join(paragraphs)


def story():
    def post(pid, mission, channel, text, npc=None):
        return {'id': pid, 'mission': mission, 'channel': channel, 'text': text, 'npc': npc}
    return {'posts': [
        post('d1_resident', 'd1_resident', 'emergency-broadcast',
             '**MARA VALE**\n' + block(191, 210, 'You found him.', [ACROSTIC]), 'Mara Vale'),
        post('d1_memory', 'd1_memory', 'emergency-broadcast',
             block(275, 283) + '\n\n' + block(285, 307, '# ')),
        post('d1_noel', 'd1_noel', 'archive-01', block(217, 239, breaks=[r'(?=ACCESS LEVEL:)'])),
        post('d2_open', 'd2_open', 'archive-02',
             block(366, 388, breaks=[r'(?=AGE AT INCIDENT)', r'(?=MEMORY CONDITION)'])),
        post('d2_caroler', 'd2_caroler', 'emergency-broadcast',
             '**THE CAROLER**\n' + block(437, 457), 'The Caroler'),
        post('d2_clock_prompt', 'd2_caroler', 'puzzle-terminal',
             '**MR. FINCH**\n' + block(473, 482), 'Mr. Finch'),
        post('d2_clock', 'd2_clock', 'puzzle-terminal', block(489, 497)),
        post('d2_anna', 'd2_anna', 'emergency-broadcast',
             '**MARA VALE**\n' + block(514, 534, 'I lied.'), 'Mara Vale'),
        post('d3_name', 'd3_name', 'final-terminal',
             block(628, 658, 'PROJECT NOEL CONFIDENTIAL', [r'(?=EXPERIMENT STATUS)'])),
        post('d3_sentence', 'd3_sentence', 'emergency-broadcast',
             '**DR. SILAS WREN**\n' + block(681, 709), 'Dr. Silas Wren'),
    ]}


def endings():
    return {'A': [block(740, 783, 'The twelfth bell'), block(785, 820, '# ')],
            'B': [block(826, 860), block(862, 893, '# ')],
            'caroler_wrong': block(459, 469, 'Interesting theory.')}


def main():
    for name, data in (('story.json', story()), ('endings.json', endings())):
        (ROOT / 'data' / name).write_text(json.dumps(data, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        print('wrote', name)


if __name__ == '__main__':
    main()

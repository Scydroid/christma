import json
from pathlib import Path
from config import ROOT

def load(name):
    with (ROOT/'data'/name).open(encoding='utf-8') as f: return json.load(f)

MISSIONS = load('missions.json')
ANNOUNCEMENTS = load('announcements.json')
CLUES = load('clues.json')
NPCS = load('npc_dialogue.json')

def normalize(value, punctuation=True):
    value=' '.join(value.casefold().strip().split())
    if punctuation:
        import re
        value=re.sub(r'[^\w\s-]','',value)
        value=' '.join(value.split())
    return value

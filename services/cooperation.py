def collection_complete(db, mission, user_id):
    required=mission.get('required_clues',[])
    if not required: return True, None
    scope=mission.get('collection_scope','individual')
    if scope=='team':
        team=db.one('SELECT team_id FROM team_members WHERE user_id=?',(str(user_id),))
        if not team: return False, 'This mission is cooperative. Create or join a team before submitting.'
        tid=team['team_id']
        placeholders=','.join('?' for _ in required)
        rows=db.all(f'SELECT DISTINCT clue_id,user_id FROM discoveries WHERE clue_id IN ({placeholders}) AND user_id IN (SELECT user_id FROM team_members WHERE team_id=?)',( *required, tid))
        clues={r['clue_id'] for r in rows}; discoverers={r['user_id'] for r in rows}
        min_people=int(mission.get('min_distinct_discoverers',2))
        if len(clues)<len(required): return False, f'The team has discovered {len(clues)}/{len(required)} required fragments.'
        if len(discoverers)<min_people: return False, f'At least {min_people} distinct team members must discover fragments; currently {len(discoverers)}.'
        return True, None
    rows=db.all('SELECT DISTINCT clue_id FROM discoveries WHERE user_id=? AND clue_id IN ('+','.join('?' for _ in required)+')',(str(user_id),*required))
    if len(rows)<len(required): return False, f'You have discovered {len(rows)}/{len(required)} required evidence fragments.'
    return True, None

"""Vue d'historique lisible par la version de retour 4.0.65.

La version courante conserve l'historique complet. La projection en dérive un
instantané borné, sans jamais modifier la source. La réconciliation réintègre
ensuite les messages écrits par la version de retour derrière le préfixe masqué.
"""

import json

# La 4.0.65 accepte 1 000 messages par conversation et 9 Mio au total.
# Les marges laissent de la place à ses propres ajouts pendant le retour.
FALLBACK_MESSAGES = 900
FALLBACK_BYTES = 8 * 1024 * 1024


def _encoded(value):
    return len(json.dumps(value, ensure_ascii=False).encode('utf-8'))


def projection(full):
    """Instantané borné de l'historique complet, ou `full` s'il tient déjà."""
    rows = full['conversations']
    if (all(len(row['messages']) <= FALLBACK_MESSAGES for row in rows)
            and _encoded(full) <= FALLBACK_BYTES):
        return full

    # Métadonnées et ordre conservés ; les messages sont remplacés par un suffixe.
    view = [{key: value for key, value in row.items() if key != 'messages'} for row in rows]
    for row in view:
        row['messages'] = []
    result = {'conversations': view, 'currentId': full['currentId']}
    budget = FALLBACK_BYTES - _encoded(result)
    kept = [0] * len(rows)
    current = next((index for index, row in enumerate(rows)
                    if row['id'] == full.get('currentId')), 0)

    def take(index):
        """Ajoute le message le plus ancien encore disponible, sans le découper."""
        nonlocal budget
        count = kept[index]
        position = len(rows[index]['messages']) - count - 1
        if count >= FALLBACK_MESSAGES or position < 0:
            return False
        cost = _encoded(rows[index]['messages'][position]) + 2
        if cost > budget:
            return False
        budget -= cost
        kept[index] += 1
        return True

    # Garder au moins le dernier message de chaque conversation, la courante d'abord.
    take(current)
    for index in range(len(rows)):
        if index != current:
            take(index)
    # La courante dépense ensuite son budget en priorité, jusqu'à son plafond.
    while kept[current] < FALLBACK_MESSAGES and take(current):
        pass
    # Les autres se partagent le reste, un message à la fois du plus récent à l'ancien.
    pending = [index for index in range(len(rows)) if index != current]
    while pending:
        pending = [index for index in pending
                   if kept[index] < FALLBACK_MESSAGES and take(index)]

    for index, row in enumerate(rows):
        if kept[index]:
            view[index]['messages'] = row['messages'][-kept[index]:]

    return result


def split(full):
    view = projection(full)
    prefixes = {}
    if view is not full:
        for original, visible in zip(full['conversations'], view['conversations'], strict=True):
            count = len(original['messages']) - len(visible['messages'])
            if count:
                prefixes[original['id']] = original['messages'][:count]
    return view, prefixes


def join(view, prefixes):
    if not prefixes or view is None:
        return view
    return {**view, 'conversations': [
        {**row, 'messages': [*prefixes[row['id']], *row['messages']]} if row['id'] in prefixes else row
        for row in view['conversations']]}

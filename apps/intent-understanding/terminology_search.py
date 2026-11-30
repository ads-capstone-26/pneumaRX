"""Local lexical discovery; candidate discovery never establishes equivalence.

Original spans precede expanded synonyms. Search all dictionary rows before
bounding results so common or numerically early codes cannot hide exact names.
"""
import re
import unicodedata

STOP_WORDS = frozenset('a an the of for in on at by with and or to from patient patients value values measurement measurements reading readings recorded result results output input intake event events total maximum minimum first last count number time'.split())

def normalized(value):
    return ' '.join(unicodedata.normalize('NFKC', str(value)).casefold().split())

def literal_in(label, text):
    return bool(label and re.search(r'(?<!\w)' + re.escape(normalized(label)) + r'(?!\w)', normalized(text)))

def tokens(text):
    return set(re.findall(r'[\w]+', normalized(text))) - STOP_WORDS

def rank_dictionary(rows, concept, question, limit=40):
    term = str(concept.get('term') or '').strip()
    source = str(concept.get('source_text') or '').strip()
    if source and not literal_in(source, question):
        source = ''
    terms = list(dict.fromkeys(normalized(t) for t in [source, term, *(concept.get('lookup_terms') or [])]
                               if isinstance(t, str) and t.strip()))[:12]
    exact = []
    for row in rows:
        label = normalized(row.get('label') or '')
        if not label or not tokens(label):
            continue
        # An exact candidate must be grounded in the original request, not a synonym invented by interpretation.
        if literal_in(label, question) and (label in {normalized(term), normalized(source)}
                or (len(label) >= 3 and literal_in(label, source or term))):
            exact.append(row)
    if exact:
        labels = {normalized(r['label']) for r in exact}
        longest = {x for x in labels if not any(x != y and literal_in(x, y) for y in labels)}
        matches = [dict(r, exact_name_match=True) for r in exact if normalized(r['label']) in longest]
        return matches, 'exact', False, terms
    token_sets = [tokens(t) for t in terms]
    ranked = []
    for row in rows:
        label = normalized(row.get('label') or '')
        code = normalized(row.get('code') or '')
        label_tokens = tokens(label)
        score = max((len(ts & label_tokens) / max(len(ts), 1) for ts in token_sets), default=0)
        phrase = any(t in label or t == code for t in terms)
        if phrase or score:
            ranked.append((float(phrase) + score, row))
    ranked.sort(key=lambda pair: (-pair[0], str(pair[1]['code']), str(pair[1].get('label'))))
    return [r for _, r in ranked[:limit]], 'semantic', len(ranked) > limit, terms

"""ICU dictionary grounding using literal question spans and actual event tables.

Dictionary discovery is independent of patient counts. A known code with zero
events is resolved; a failed lexical search is unresolved, never a zero cohort.
"""
import re


GENERIC_INTAKES = {
    'intake', 'intakes', 'intake records', 'intake events', 'intake time',
    'fluid intake', 'fluid intakes', 'fluid input', 'fluid inputs',
    'input events', 'input records', 'intake item', 'intake items',
}


def normalized(text):
    return ' '.join(str(text).strip().casefold().split())


def literal_in(label, text):
    return bool(re.search(r'(?<![a-z0-9])' + re.escape(normalized(label)) + r'(?![a-z0-9])', normalized(text)))


def lookup_icu_items(owner, dataset, system, concept, available, question):
    # Import here to keep the candidate contract in the existing public module.
    from .code_lookup import CodeCandidates
    term = str(concept.get('term') or '').strip()
    source = str(concept.get('source_text') or '').strip()
    if source and not literal_in(source, question):
        source = ''  # Interpreter-proposed spans are not trusted as verbatim evidence.
    tables = [t for t in system.event_tables if t in available and 'itemid' in owner._columns(dataset, t)]
    generic = normalized(term) in GENERIC_INTAKES and (not source or normalized(source) in GENERIC_INTAKES)
    if generic:
        inputs = [t for t in tables if t.startswith('inputevents_')]
        return [CodeCandidates(term=term, code_system=system.name, event_table=t,
                               code_columns=(), available=bool(inputs),
                               lookup_status='event_scope' if inputs else 'unavailable',
                               meaning='All recorded intake events in this loaded source; no item-name filter.')
                for t in (inputs or ['inputevents_cv'])]

    if system.dictionary not in available:
        return [CodeCandidates(term=term, code_system=system.name,
                               event_table=(tables or system.event_tables)[0],
                               code_columns=system.event_code_columns, available=bool(tables),
                               lookup_status='unresolved' if tables else 'unavailable')]
    cache = getattr(owner, '_icu_dictionary_cache', {})
    if dataset not in cache:
        cache[dataset] = owner._execute(
            f'SELECT itemid AS code, label, linksto FROM {dataset}."{system.dictionary}" ORDER BY itemid', [])
        owner._icu_dictionary_cache = cache
    dictionary = cache[dataset]
    # Search labels verbatim within the original concept/question before expanding synonyms.
    # Longest labels suppress nested generic fragments; no arbitrary LIMIT before matching.
    literal_rows = [r for r in dictionary if r.get('label') and
                    normalized(r['label']) not in GENERIC_INTAKES and
                    (normalized(r['label']) in {normalized(term), normalized(source)} or
                     (len(normalized(r['label'])) >= 3 and literal_in(r['label'], question)
                      and literal_in(r['label'], source or term)))]
    labels = {normalized(r['label']) for r in literal_rows}
    longest = {label for label in labels if not any(label != other and literal_in(label, other) for other in labels)}
    literal_rows = [r for r in literal_rows if normalized(r['label']) in longest]
    terms = list(dict.fromkeys(normalized(t) for t in [source, term, *(concept.get('lookup_terms') or [])]
                              if isinstance(t, str) and t.strip()))
    rows = literal_rows or [r for r in dictionary if r.get('label') and
                           any(t in normalized(r['label']) for t in terms)]
    if not rows:
        return [CodeCandidates(term=term, code_system=system.name,
                               event_table=(tables or system.event_tables)[0],
                               code_columns=system.event_code_columns, available=bool(tables),
                               lookup_status='unresolved' if tables else 'unavailable', search_terms=terms)]
    output = []
    # Partition by actual event table; a code must never be assigned to a different source.
    for table in system.event_tables:
        linked = [r for r in rows if normalized(r.get('linksto', '')) == table]
        if not linked:
            continue
        matches = [dict(r, exact_name_match=True) if literal_rows else dict(r) for r in linked]
        # Exact matches are dictionary facts, including codes with no observed events.
        # Keep all exact equivalents; bound broad lexical candidates deterministically.
        truncated = not literal_rows and len(matches) > owner.max_matches
        if truncated:
            matches = matches[:owner.max_matches]
        output.append(CodeCandidates(term=term, code_system=system.name, event_table=table,
                      code_columns=system.event_code_columns, available=table in tables,
                      lookup_status='resolved' if table in tables else 'unavailable',
                      match_mode='exact' if literal_rows else 'semantic', truncated=truncated,
                      meaning=system.description, matches=matches, search_terms=terms))
    return output or [CodeCandidates(term=term, code_system=system.name,
                     event_table=(tables or system.event_tables)[0], code_columns=system.event_code_columns,
                     available=bool(tables), lookup_status='unresolved', search_terms=terms)]

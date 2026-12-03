"""Question-derived contracts and conservative SQL checks; no dataset answers."""
import json
import re
import unicodedata
from pneumarx.contracts.request import RequestContract, RankingContract

WORDS = {'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6,
         'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10}
NUMBER = r'(\d+|' + '|'.join(WORDS) + r')'


def request_contract(question):
    q = question.casefold()
    contract = RequestContract()
    match = re.search(r'\btop\s+' + NUMBER + r'\b', q)
    if not match:
        match = re.search(r'\b' + NUMBER + r'\s+most\s+(?:commonly|frequently|common|frequent)\b', q)
    if match and re.search(r'\b(?:frequen\w*|common\w*)\b', q):
        token = match[1]
        n = WORDS[token] if token in WORDS else int(token)
        exact = bool(re.search(r'\b(?:exactly|at most|only)\s+' + NUMBER + r'\b|\b(?:break|breaking|exclude)\s+(?:the\s+)?ties\b', q))
        contract.ranking = RankingContract(n=n, method='exact_rows' if exact else 'dense_rank',
            policy_origin='explicit' if exact else 'default_frequency_levels')
        contract.notes.append('Frequency-ranking default: return all items in the requested number of distinct frequency levels, including ties. This is a disclosed policy, not the only possible reading of top-N. Explicit exact-row limits override it.')
    if re.search(r'\b(?:at the same time|simultaneously)\b', q):
        contract.simultaneity = 'same_start'
        contract.include_anchor = not bool(re.search(r'\b(?:other|different)\s+(?:drugs|medications|items|events)\b', q))
        contract.notes.append('Default event simultaneity means equal recorded start timestamps; do not silently replace it with interval overlap or exclude the anchor item. Disclose this interpretation.')
    if re.search(r'\b(?:overlap\w*|concurrently)\b', q):
        contract.simultaneity = 'interval_overlap'
        contract.include_anchor = not bool(re.search(r'\b(?:other|different)\s+(?:drugs|medications|items|events)\b', q))
        contract.notes = [note for note in contract.notes if not note.startswith('Default event simultaneity')]
        contract.notes.append('Explicit overlap/concurrency requests compare event intervals, not equal start timestamps.')
    grouped = re.search(r'\b(?:daily|weekly|monthly|yearly|annually|hourly|per (?:day|week|month|year)|by (?:day|week|month|year))\b', q)
    aggregate = re.search(r'\b(?:average|mean|maximum|minimum|sum|total)\b', q)
    keys = re.search(r'\b(?:include|show|return|list)\s+(?:the\s+)?(?:dates?|years?|months?|group keys)\b|\b(?:dates?|years?|months?)\s+(?:and|with)\b|\b(?:with|alongside)\s+(?:the\s+)?(?:dates?|years?|months?)\b', q)
    contract.grouped_values_only = bool(grouped and aggregate and not keys)
    contract.dose_values = bool(re.search(r'\b(?:dose|dosage)\b', q) and re.search(r'\bprescri\w*\b', q)
                                and not re.search(r'\b(?:total|sum|average|mean|maximum|minimum|first|last|latest|earliest|count|how many)\b', q))
    return contract


REQUEST_RULES = '''
Explicit request_contract rules (shared across interpretation, SQL and review):
- Frequency top-N defaults to DENSE_RANK by frequency descending, keeping the first N
  distinct frequency levels and all ties. Document this default. Do not put a name/code
  tie-breaker INSIDE the ranking window; use it only for final display ordering. An
  explicitly requested exact/at-most N rows instead uses a deterministic row limit.
- For event co-occurrence 'at the same time', default to equal event start timestamps.
  Interval-overlap requests use overlap instead. Keep the named anchor item in the
  candidate set unless the user explicitly asks for OTHER items. Apply a globally
  specified year/window to both anchor and target event timestamps. Describe the counting
  unit; do not silently switch between records, patients and matching event pairs.
- Same-encounter membership does NOT imply after the anchor or an extra clock-time bound.
  Require before/after only when explicitly requested. Do not invent missing predicates.
- For grouped_values_only, grouping keys order/partition rows but are not requested output
  columns. Return one measure column as a list. Include group labels only when explicitly
  requested; preserve all groups and row multiplicity, including duplicate values.
- For dose_values, return distinct recorded dose magnitudes, without an arbitrary LIMIT 1,
  first row, or unrequested SUM. Put compatible dose units in output_spec.unit and
  explanations, never concatenate units into answer cells. Keep stored nonnumeric dose
  expressions intact; do not parse ranges into invented single doses or silently drop them.
  Explicit total/average/first/last requests retain their own requested operation.
- Do not call an answer unanswerable just because a declared conditional event link is
  unfamiliar. Respect its discriminator and provenance; record ID is not a clinical code.
  Unknown or conflicting links still require evidence; matching numbers alone prove nothing.
'''.strip()


def nodes(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from nodes(child)
    elif isinstance(value, list):
        for child in value:
            yield from nodes(child)


def sql_tree(sql, db=None):
    import duckdb
    owned = db is None
    if owned:
        db = duckdb.connect()
    try:
        parsed = json.loads(db.execute('SELECT json_serialize_sql(?)', [sql]).fetchone()[0])
    finally:
        if owned:
            db.close()
    return None if parsed.get('error') else parsed['statements'][0]['node']


def contract_sql_issues(sql, contract=None, tables=None, db=None, join_paths=None, parameters=None):
    """Detect known violations. Not a proof of complete SQL semantics or lineage."""
    root = sql_tree(sql, db)
    if root is None:
        return []  # The normal parser reports invalid SQL.
    problems = []
    all_nodes = list(nodes(root))
    if tables:
        ctes = {entry['key'] for node in all_nodes for entry in node.get('cte_map', {}).get('map', [])}
        allowed = {t['name']: t['path'] for t in tables}
        for node in all_nodes:
            if node.get('type') != 'BASE_TABLE':
                continue
            name, schema = node['table_name'], node.get('schema_name', '')
            if name in ctes and not schema:
                continue
            path = allowed.get(name)
            normalized_path = path.replace('"', '') if path else ''
            if not path or (schema and not normalized_path.endswith(schema + '.' + name)):
                problems.append('Unknown physical table identifier ' + ascii((schema, name)) +
                                '; copy an exact supplied path: ' + ', '.join(allowed.values()))
            if any(unicodedata.category(c) == 'Cf' for c in schema + name):
                problems.append('Invisible format character in SQL identifier; use the exact supplied physical path')
    bases = [node for node in all_nodes if node.get('type') == 'BASE_TABLE']
    present = {node['table_name'] for node in bases}
    for link in join_paths or []:
        if not link.get('discriminator_column') or not {link['left_table'], link['right_table']} <= present:
            continue
        aliases = {node.get('alias') or node['table_name'] for node in bases if node['table_name'] == link['left_table']}
        def column(expr):
            names = expr.get('column_names', [])
            return names and names[-1] == link['discriminator_column'] and (len(names) == 1 or names[-2] in aliases)
        def value(expr):
            if expr.get('class') == 'CONSTANT':
                return expr.get('value', {}).get('value')
            if expr.get('class') == 'PARAMETER':
                index = expr.get('identifier')
                if str(index).isdigit() and 0 < int(index) <= len(parameters or []):
                    return parameters[int(index)-1]
            return None
        equalities = [node for node in all_nodes if node.get('type') == 'COMPARE_EQUAL']
        if not any((column(node['left']) and value(node['right']) == link['discriminator_value']) or
                   (column(node['right']) and value(node['left']) == link['discriminator_value']) for node in equalities):
            problems.append('Conditional event link requires discriminator equality: ' + str(link.get('condition')))
    contract = contract or {}
    ranking = contract.get('ranking')
    if ranking and ranking['method'] == 'dense_rank':
        dense = [node for node in all_nodes if node.get('class') == 'WINDOW' and node.get('function_name') == 'dense_rank']
        if not dense:
            problems.append('Frequency-level ranking contract requires DENSE_RANK, not RANK/ROW_NUMBER/fixed LIMIT; filter dense rank <= ' + str(ranking['n']))
        if any(node.get('type') == 'LIMIT_MODIFIER' for node in root.get('modifiers', [])):
            problems.append('A final row LIMIT can truncate required frequency ties; filter the dense rank instead')
        if any(len(node.get('orders', [])) != 1 for node in dense):
            problems.append('Rank by frequency only; adding names/codes to the window breaks equal-frequency ties')
    if contract.get('dose_values'):
        if any(node.get('type') == 'LIMIT_MODIFIER' for node in root.get('modifiers', [])):
            problems.append('Unqualified dose lookup must not arbitrarily choose one order; return distinct dose values')
        if any(node.get('function_name') in {'||', 'concat', 'concat_ws', 'string_agg'}
               for expr in root.get('select_list', []) for node in nodes(expr)):
            problems.append('Return recorded dose values, not dose-plus-unit text; keep units in metadata')
    return list(dict.fromkeys(problems))

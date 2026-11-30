"""Duration semantics shared by interpretation, execution and independent review."""
import json
import re

SECONDS_PER_UNIT={'seconds':1,'minutes':60,'hours':3600,'days':86400,'weeks':604800}
DURATION_RULES='''
Duration contract:
- "How long", "elapsed", or "how many days/hours have passed since" asks for continuous
  elapsed time by default, including fractional units. A unit named days does NOT request
  calendar-day boundaries, integer truncation or rounding. Preserve full timestamp precision.
- Use calendar boundaries only when the user explicitly says calendar days/dates; use whole
  completed units only when explicitly requested. Relative windows such as "last 3 days"
  are filters, not duration measures. Preserve explicit rounding requests separately.
- For elapsed durations, compute (epoch(end_timestamp)-epoch(start_timestamp)) / seconds_per_unit,
  or a microsecond difference divided by the matching conversion factor. Never cast the
  timestamps to DATE or use date_diff('day'/'hour') to compute continuous elapsed time.
- A first/last timestamp used in a duration is an intermediate source observation. Apply
  its null eligibility and ordering BEFORE computing the duration. The final scalar output
  column is answer, including when the intermediate timestamp has a different alias.
- duration_spec is an explicit requirement derived from the original request and takes
  precedence over a contradictory free-text description or assumption. Do not invent a
  different current-encounter meaning to simplify time arithmetic.
'''.strip()


def requested_duration(question):
    q=question.casefold()
    if not re.search(r'\b(how long|elapsed|duration|(?:days?|hours?|minutes?|seconds?|weeks?)\s+(?:have|has)\s+(?:passed|elapsed)|how many\s+(?:(?:calendar|whole|complete|completed)\s+)?(?:days?|hours?|minutes?|seconds?|weeks?).*\bsince\b)',q):
        return None
    match=re.search(r'\bhow many\s+(?:(?:calendar|whole|complete|completed|full)\s+)?(seconds?|minutes?|hours?|days?|weeks?)\b',q)
    if not match:
        match=re.search(r'\b(?:how long|elapsed|duration).*?\bin\s+(seconds?|minutes?|hours?|days?|weeks?)\b',q)
    if not match:
        match=re.search(r'\b(seconds?|minutes?|hours?|days?|weeks?)\s+(?:have|has)\s+(?:passed|elapsed)\b',q)
    if not match:return None
    unit=match[1].rstrip('s')+'s'
    mode='calendar' if re.search(r'\bcalendar\s+(?:days?|dates?|hours?|weeks?)\b',q) else 'completed' if re.search(r'\b(?:whole|complete|completed|full)\s+(?:seconds?|minutes?|hours?|days?|weeks?)\b',q) else 'elapsed'
    return {'mode':mode,'unit':unit}


def duration_sql_issues(sql,duration,parameters=None,db=None):
    """Detect known precision loss in output expressions, not unrelated date filters.

    Uses DuckDB's installed parser; does not execute the submitted query. Alias
    tracing is intentionally conservative: only uniquely defined unqualified aliases.
    This is not a proof of correct endpoints, conversion factor or complete SQL semantics.
    """
    if not duration or duration.get('mode')!='elapsed':return []
    import duckdb
    owned=db is None
    if owned:db=duckdb.connect()
    try:parsed=json.loads(db.execute('SELECT json_serialize_sql(?)',[sql]).fetchone()[0])
    finally:
        if owned:db.close()
    if parsed.get('error'):return [] # Standard parser/SQL execution reports syntax errors.
    root=parsed['statements'][0]['node'];aliases={}
    def definitions(node):
        if isinstance(node,dict):
            for expression in node.get('select_list',[]):
                if expression.get('alias'):aliases.setdefault(expression['alias'],[]).append(expression)
            for v in node.values():definitions(v)
        elif isinstance(node,list):
            for v in node:definitions(v)
    definitions(root);issues=[]
    def visit(expr,seen):
        if not isinstance(expr,dict):return
        if expr.get('class')=='COLUMN_REF':
            names=expr.get('column_names',[])
            if len(names)==1 and names[0] not in seen and len(aliases.get(names[0],[]))==1:
                visit(aliases[names[0]][0],seen|{names[0]})
        if expr.get('class')=='CAST' and expr.get('cast_type',{}).get('id')=='DATE':
            issues.append('Elapsed duration output discards timestamp precision by casting to DATE')
        fn=expr.get('function_name','').casefold();children=expr.get('children',[])
        if fn in {'date_diff','datediff','date_sub','datesub'} and children:
            unit=str(children[0].get('value',{}).get('value','')).casefold()
            if unit and unit not in {'microsecond','microseconds','us'}:
                issues.append('Elapsed duration output uses boundary-counting '+fn+'('+unit+'); use epoch difference or microseconds with the proper unit conversion')
        for k,value in expr.items():
            if k in {'where_clause','having','filter','order_bys'}:continue
            if isinstance(value,dict):visit(value,seen)
            elif isinstance(value,list):
                for v in value:visit(v,seen)
    for expr in root.get('select_list',[]):visit(expr,set())
    return list(dict.fromkeys(issues))

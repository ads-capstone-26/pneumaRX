"""Scalar cardinality and temporal types shared by execution and review."""
from datetime import date, datetime

OPTIONAL_SCALAR_TYPES = frozenset({'string', 'date', 'timestamp'})
SCALAR_TYPES = OPTIONAL_SCALAR_TYPES | {'number', 'boolean'}
ANSWER_TYPES = SCALAR_TYPES | {'list', 'table'}


def output_cardinality(answer_type, cardinality=None):
    if cardinality is not None:
        if cardinality not in {'exactly_one', 'zero_or_one', 'many'}:
            raise ValueError('Unsupported output cardinality')
        if answer_type in SCALAR_TYPES and cardinality == 'many':
            raise ValueError('Scalar output cannot have many rows')
        return cardinality
    if answer_type in OPTIONAL_SCALAR_TYPES:
        return 'zero_or_one'
    return 'exactly_one' if answer_type in SCALAR_TYPES else 'many'


def row_count_valid(answer_type, rows, cardinality=None):
    shape = output_cardinality(answer_type, cardinality)
    return shape == 'many' or (rows in (0, 1) if shape == 'zero_or_one' else rows == 1)


def scalar_shape_valid(answer_type, columns, rows, cardinality=None):
    return columns == 1 and row_count_valid(answer_type, rows, cardinality)


def selection_result_issues(selection, column_names, records):
    if not selection:
        return []
    name = selection['output_column']
    if name not in column_names:
        return ['Observation selection output_column is absent from the result schema']
    if selection['mode'] == 'known_value' and any(row.get(name) is None for row in records):
        return ['known_value selection returned NULL; qualify target observations before ordering, do not select a NULL placeholder or convert it after execution']
    return []


def temporal_value_valid(answer_type, sql_type, value, *, serialized=False):
    """Reject prose and VARCHAR timestamps even when the result has zero rows."""
    sql_type = sql_type.upper()
    if answer_type == 'date':
        schema_ok = sql_type == 'DATE'
    elif answer_type == 'timestamp':
        schema_ok = sql_type.startswith('TIMESTAMP')
    else:
        raise ValueError('Expected a temporal answer type')
    if not schema_ok or value is None:
        return schema_ok
    if serialized:
        if not isinstance(value, str):
            return False
        try:
            if answer_type == 'date':
                date.fromisoformat(value)
            else:
                if 'T' not in value and ' ' not in value:
                    return False
                datetime.fromisoformat(value.replace('Z', '+00:00'))
            return True
        except ValueError:
            return False
    return (isinstance(value, date) and not isinstance(value, datetime)
            if answer_type == 'date' else isinstance(value, datetime))


OUTPUT_VALUE_RULES = """
Machine-readable answer contract:
- Choose timestamp for a single date-and-time, date for a calendar date, and string for a
  single name/label. Preserve the source's precision; do not cast timestamps into prose.
- Scalar results have one column named answer. output_spec.cardinality governs row count
  independently of value type: exactly_one for counts/EXISTS/aggregate scalars, zero_or_one
  for a single stored-value lookup (including numeric IDs), many for lists/tables.
  No matching records in a zero_or_one lookup means zero rows
  with the correct column type. A matching record with a missing value is a NULL cell,
  not an empty result. Counts over empty inputs remain numeric zero and EXISTS remains false.
- Return only the requested value in a result cell. Do not concatenate names or timestamps
  with explanations, units, source coverage, tie counts, or 'no matching records' messages.
  Do not add explanatory columns unless the user requested them. Lists remain one column
  of values; use table for genuinely multi-field questions, not to bypass scalar types.
- Put selection policies and source limitations in assumptions/plan steps. The final reviewer
  explains observed results separately in result_explanation/limitations. State only evidence-
  supported ties or missingness; do not claim an uncomputed count. Preserve semantic uncertainty.
- For earliest/latest value lookups, select the source value from matching rows ordered by
  the requested boundary. An aggregate MIN/MAX over no matches emits one NULL row, which
  is not the same as no records: preserve the correct cardinality (e.g. using HAVING COUNT(*) > 0).
  Never fabricate a sentinel string or remove NULL after selecting a record merely to change
  output shape. For a known_value observation, exclude NULL target values BEFORE boundary
  selection; for record mode preserve NULL from that specific record. These are different queries.
- output_spec.cardinality and observation_selection are authoritative structured constraints;
  free-text assumptions must not contradict them. Do not infer cardinality from number/string alone.
- Dictionary names use output_spec.dictionary_name_style: canonical defaults to short_title
  where the dictionary has short_title and long_title, otherwise its available name/label.
  Use long_title only for an explicitly requested long/full description. Keep code identity and
  full row multiplicity. These are source columns, never an answer-dependent alias replacement.
""".strip()


OUTPUT_VALUE_RULES += "\n- observation_selection.output_column names the FINAL output, not an intermediate CTE field. For a scalar it is always answer. Intermediate timestamp aliases can differ; preserve source eligibility and ordering, then alias the final derived value as answer. Never add an intermediate source timestamp to a scalar result just to satisfy an alias check."

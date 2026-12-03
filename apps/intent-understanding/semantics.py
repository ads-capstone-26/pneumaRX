"""Schema-based semantic contracts, independent of questions or reference answers."""
from copy import deepcopy
from pydantic import ValidationError
from pneumarx.contracts.intent import OutputSpec, ObservationSelection, CapabilityAssessment
from pneumarx.shared.output_contract import output_cardinality


def resolved_output(interpretation, grounding):
    raw = dict(interpretation.get('output_spec') or {'answer_type': 'string'})
    raw.update(grounding.get('output_spec') or {})
    contract = interpretation.get('request_contract') or {}
    if contract.get('grouped_values_only') or contract.get('dose_values'):
        raw.update(answer_type='list', cardinality='many')
    output = OutputSpec.model_validate(raw)
    if output.cardinality is None:
        cardinality = ('zero_or_one' if interpretation.get('intent_type') == 'lookup'
                       and output.answer_type not in {'list', 'table'} else output_cardinality(output.answer_type))
        output = output.model_copy(update={'cardinality': cardinality})
    return output


def semantic_issues(interpretation, grounding, tables):
    issues = []
    try:
        output = resolved_output(interpretation, grounding)
        duration = interpretation.get('duration_spec')
        if duration:
            if output.answer_type != 'number' or output.unit != duration['unit']:
                issues.append('Duration output must be numeric with unit ' + duration['unit'])
            if duration['mode'] == 'elapsed' and 'calendar' in output.description.casefold():
                issues.append('Elapsed duration cannot be described as calendar-boundary counting')
        cap = grounding.get('capability_assessment')
        if cap: CapabilityAssessment.model_validate(cap)
        raw = grounding.get('observation_selection')
        if raw:
            selection = ObservationSelection.model_validate(raw)
            table = next((t for t in tables if t.name == selection.table), None)
            if table is None or not {selection.column, selection.order_column} <= {c.name for c in table.columns}:
                issues.append('Observation selection target/order column must exist in retrieved schema')
    except (ValidationError, ValueError, TypeError) as exc:
        issues.append('Invalid structured output/selection/capability contract: ' + str(exc))
    return issues


def canonical_dictionary_outputs(grounding, tables, output):
    """Bind dictionary output names before SQL generation; never edit result values."""
    result = deepcopy(grounding)
    if output.dictionary_name_style == 'long':
        return result
    by_name = {t.name: {c.name for c in t.columns} for t in tables}
    concepts = result.get('concepts') or []
    changed = set()
    for concept in concepts:
        table = concept.get('table')
        if (concept.get('column') == 'long_title' and concept.get('role') in {'metric', 'dimension'}
                and not concept.get('filter_values') and {'short_title', 'long_title'} <= by_name.get(table, set())
                and not any(c.get('table') == table and c.get('column') == 'long_title'
                            and (c.get('role') == 'filter' or c.get('filter_values')) for c in concepts)):
            concept['column'] = 'short_title'
            concept['evidence'] = (concept.get('evidence') or '') + ' Canonical dictionary output is bound to the verified short_title column.'
            changed.add(table)
    if changed:
        for table, mapping in (result.get('schema_mapping') or {}).items():
            if table in changed:
                for key, value in mapping.items():
                    if value == 'long_title':mapping[key] = 'short_title'
        result.setdefault('assumptions', {})['dictionary_output_columns'] = [
            {'table': table, 'column': 'short_title', 'rule': 'Use this source column for the canonical output name; preserve code identity.'}
            for table in sorted(changed)]
    return result


def canonical_source_formats(grounding, tables):
    """Source format is grounded metadata, independent of requested output rendering."""
    import re
    result = deepcopy(grounding)
    by_column = {(t.name, c.name): c.description for t in tables for c in t.columns}
    reconciled = []
    for concept in result.get('concepts') or []:
        description = by_column.get((concept.get('table'), concept.get('column')), '')
        match = re.search(r'Loaded-snapshot text case verified across all cased values: (uppercase|lowercase|mixed)', description)
        old = concept.get('value_format')
        if match and old and re.search(r'\b(?:upper[ -]?case|lower[ -]?case)\b', old, re.I):
            corrected = re.sub(r'\b(?:upper[ -]?case|lower[ -]?case)\b', match[1], old, flags=re.I)
            if corrected != old:
                concept['value_format'] = corrected
                reconciled.append({'table': concept['table'], 'column': concept['column'], 'verified_case': match[1]})
    if reconciled:
        result.setdefault('assumptions', {})['source_case_reconciliation'] = reconciled
    return result

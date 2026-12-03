"""Opt-in structural/result checks. Passing these is not semantic validation."""
import math
from pneumarx.shared.output_contract import SCALAR_TYPES, scalar_shape_valid, temporal_value_valid, row_count_valid, selection_result_issues

from pneumarx.contracts.results import ReviewInput, ReviewResult


class EvidenceReviewer:
    """No gold answers, model calls, SQL rewriting, or clinical inference."""
    def review(self, request: ReviewInput) -> ReviewResult:
        result = request.execution_result
        checks = []

        def record(code, passed, evidence):
            checks.append({'code': code, 'status': 'pass' if passed else 'fail', 'evidence': evidence})

        record('row_count', result.row_count == len(result.rows),
               {'declared': result.row_count, 'materialized': len(result.rows)})
        names = [column['name'] for column in result.result_schema]
        record('row_schema', len(names) == len(set(names)) and all(set(row) == set(names) for row in result.rows),
               {'columns': names})
        output = request.intent_spec.get('output_spec', {})
        if output.get('cardinality') is not None:
            record('output_cardinality', row_count_valid(output.get('answer_type'), result.row_count, output['cardinality']),
                   {'expected': output['cardinality'], 'rows': result.row_count})
        if output.get('answer_type') in SCALAR_TYPES:
            scalar = scalar_shape_valid(output['answer_type'], len(names), result.row_count, output.get('cardinality')) and result.row_count == len(result.rows)
            record('scalar_shape', scalar, {'rows': result.row_count, 'columns': len(names)})
            if scalar and output['answer_type'] in {'date', 'timestamp'}:
                values = [row.get(names[0]) for row in result.rows] or [None]
                record('temporal_type', all(temporal_value_valid(output['answer_type'], result.result_schema[0]['type'], value, serialized=True) for value in values),
                       {'expected': output['answer_type'], 'sql_type': result.result_schema[0]['type']})
            if scalar and result.rows and output['answer_type'] == 'number':
                value = result.rows[0].get(names[0])
                try:
                    valid_number = not isinstance(value, bool) and (value is None or math.isfinite(float(value)))
                except (TypeError, ValueError, OverflowError):
                    valid_number = False
                record('finite_number', valid_number, {'is_null': value is None})
                bounds = request.intent_spec.get('validation_requirements', {}).get('numeric_range')
                if bounds is not None:
                    if not isinstance(bounds, list) or len(bounds) != 2 or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in bounds) or bounds[0] > bounds[1]:
                        raise ValueError('Invalid explicit numeric_range in validation contract')
                    if valid_number and value is not None:
                        record('numeric_range', bounds[0] <= float(value) <= bounds[1], {'range': bounds})
        contract = request.intent_spec.get('request_contract')
        if contract:
            from pneumarx.shared.request_semantics import contract_sql_issues
            problems = contract_sql_issues(request.query_plan.sql, contract, request.intent_spec.get('tables'),
                join_paths=request.intent_spec.get('join_paths'), parameters=request.query_plan.parameters)
            record('request_contract_sql', not problems, {'issues': problems, 'contract': contract})
        duration = request.intent_spec.get('duration_spec')
        if duration:
            from pneumarx.shared.duration import duration_sql_issues
            problems = duration_sql_issues(request.query_plan.sql, duration, request.query_plan.parameters)
            record('duration_precision', not problems, {'issues': problems, 'contract': duration})
        selection = request.intent_spec.get('observation_selection')
        if selection:
            problems = selection_result_issues(selection, names, result.rows)
            record('target_observation', not problems, {'issues': problems, 'selection': selection})
        failures = [c['code'] for c in checks if c['status'] == 'fail']
        return ReviewResult(
            status='error_detected' if failures else 'insufficient_evidence',
            explanation=('Failed deterministic checks: ' + ', '.join(failures)) if failures else
                        'Structural checks passed; clinical scope, filters, joins, grain and denominator are not independently verified.',
            checks=checks)

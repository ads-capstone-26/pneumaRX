"""Shared semantics for interpretation, SQL planning and independent review.

These define scope/precision, never benchmark-specific answers or patient rules.
"""

from pneumarx.shared.output_contract import OUTPUT_VALUE_RULES
from pneumarx.shared.request_semantics import REQUEST_RULES

MICROBIOLOGY_TIME_RULE = (
    "Apply time fallback rules only to columns present in the supplied schema. Do not assume "
    "a date-only companion column or undocumented records exist. Where microbiology charttime "
    "is nullable, it may be missing. Preserve non-NULL charttime precision when ordering "
    "recorded events; do not replace known times with chartdate or declare all same-day events tied. "
    "For a requested recorded timestamp use recorded charttime, NULLS LAST, and disclose missing times. "
    "If chartdate exists in this schema, use it for date-level questions or supported date-only records. A date-only record is an interval "
    "covering that date, not an invented midnight timestamp. If date-only records could change the "
    "earliest/latest event, disclose that uncertainty rather than assert a precise order."
)

QUERY_SEMANTICS = """
Scope and precision rules shared by interpretation, planning, and review:
- Encounter membership and explicit clock-time windows are different constraints. 'During/from/on a
  hospital visit or ICU stay' ordinarily scopes events by the corresponding admission/stay key.
  Select the requested first/last completed encounter by its start time before examining its events.
  This ordering rule does not itself impose event timestamps between encounter start and end.
  Apply additional clock-time bounds only when the user explicitly requests a window (e.g. first
  24 hours, between specified dates, before discharge). Preserve such explicit bounds and units.
  Follow actual configured keys (e.g. hadm_id for admission and icustay_id or stay_id for ICU); do not add a second
  parent key or time-overlap restriction to compensate for documented data inconsistencies.
- A missing documentation source limits the scope of an answer from loaded sources. It does not
  alone invalidate questions answerable within the stated loaded database. Do not claim complete
  real-world coverage, and do not substitute a different measurement for an unavailable one.
- A generic event kind (intake, diagnosis, prescription, microbiology test) names a table's records,
  not a named clinical item. Do not require dictionary-code enumeration or impose an item filter
  unless a specific item/category is requested. Generic rankings group all eligible stored codes.
- A failed code lookup is unresolved grounding, not zero observations. A verified dictionary code
  with zero matching events can yield a valid zero/false/empty result. These states are distinct.
- Preserve typed answers: booleans remain booleans, counts remain numbers, lists remain rows.
  Record tie-selection policies/limitations separately in assumptions and the final explanation;
  a possible tie does not make a boolean query impossible or require changing it into a table.
  Where any tied boundary is permitted, choose deterministically and state the selection policy;
  do not assert that no tie exists without evidence. Report actual ties when available.
- Care-unit category/name and physical ward identifier are different fields. When the phrase
  'care unit ID' is ambiguous, expose the care-unit label and ward ID with clear names instead of
  silently substituting one. NULL category on a movement is not a named care-unit observation.
""".strip() + "\n- " + MICROBIOLOGY_TIME_RULE + "\n\n" + OUTPUT_VALUE_RULES


QUERY_SEMANTICS += """

Observation and capability rules:
- First/last named values (a location, category, identifier, measurement) select the first/last
  eligible observation of that target, not an arbitrary first/last row of its table. Use
  observation_selection mode known_value and require the target column IS NOT NULL before
  ordering. Select the encounter first, then qualify its target observations. If the question
  explicitly asks for the first/last record itself or its missingness, use mode record and
  preserve that row's NULL. Secondary output fields do not broaden eligibility: requesting
  a care-unit label plus its ward ID does not make a row without a label eligible.
- An attribute OF a selected first/last encounter is a separate case: select that encounter by
  its start time, then read its attribute, preserving NULL rather than moving to a different
  encounter to find a known value. This supports mode record for encounter attributes, even
  when the attribute is a name or category. In contrast, first/last known observations WITHIN
  that selected encounter still require known_value. Do not treat the mode name alone as a
  contradiction; check the requested selection level, SQL, and supplied result evidence.
- Assess data capability before time parameters. Historical observations cannot establish
  scheduled future events, forecasts, contact details, or measurements absent from loaded
  sources. Missing such a source is missing_data, not missing_parameter; do not repeatedly
  request a timestamp, substitute a past event, or reinterpret a forecast as a historical lookup.
  A relative-time historical query is answerable when a compatible explicit reference exists;
  otherwise missing_parameter requires clarification. Do not invent current_time on a shifted
  patient timeline. A supplied parameter cannot manufacture missing observations or schedules.
- For medication counts, casual 'given/received/taken' without an explicit administration
  requirement can be ambiguous. Inspect verified named-item candidates across the available
  order and administration/input sources before settling on a source. A failed order-name lookup
  does not establish that a named intake item is absent. Prefer the source that actually supports
  the requested item and event; never require both sources or substitute a different formulation.
  When prescription orders support the query, adopt and label
  the prescription-order interpretation, preserving exact formulation matching; state that
  orders do not prove administration. If the user explicitly requests actual administered doses,
  observed receipt, or an administration time, require administration evidence; never substitute
  prescriptions. Do not add a requirement for confirmed administration to a generic order count.
""".strip()


from pneumarx.shared.duration import DURATION_RULES
QUERY_SEMANTICS += "\n\n" + DURATION_RULES + "\nMetadata provenance: use loaded-snapshot verified text case where supplied. Inherited examples from another dataset are not a storage constraint. Preserve original stored case unless a user explicitly requests a transformation. A documented metadata conflict should be disclosed; it does not itself invalidate an otherwise correct source value. Keep checking actual filters, code identity and explicit output requirements."

QUERY_SEMANTICS += "\n\n" + REQUEST_RULES

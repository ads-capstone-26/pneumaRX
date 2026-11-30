"""Optional i2-inspired, evidence-updated hypotheses inside existing model calls.

This is an adaptation of a conceptual demonstration, not a reproduction of a
published inference algorithm. Benchmark items never share dialogue or state.
"""
import json
from pneumarx.contracts.intent_belief import IntentBeliefState
from .code_lookup import format_candidates

INTERPRETATION_RULES = '''
Intent Intelligence experiment: maintain competing interpretations until evidence resolves them.
In addition to the usual fields, return intent_hypotheses: one to three objects with
id, reading, weight, evidence. Each evidence item is {"source":"question" or "history",
"quote":"an exact excerpt"}. Weights are relative subjective weights summing to 1,
not calibrated probabilities or answer correctness estimates. Use one hypothesis with
weight 1 for a clear request; do not invent ambiguity to fill a quota. For a genuine
ambiguity, retain the competing literal task readings (such as record source, counting
unit, boundary observation vs encounter attribute). Search queries should cover these
readings. Preserve original item names, temporal conditions and output requirements.
Do not invent a deeper clinical objective or turn a historical query into advice.
Use only the supplied conversation; a different benchmark question is never context.
Do not decide source availability before inspecting schema and dictionary evidence.
'''

GROUNDING_RULES = '''
Update the supplied intent_hypotheses using the actual candidate schema, dictionary
matches and explicit dataset conventions, without changing the original user task.
Return the usual grounded fields plus intent_belief:
{"posterior":[{"id":"same ID as prior","reading":"same task reading, now clarified",
"weight":0.0,"evidence":[{"source":"question|history|schema|dictionary",
"quote":"exact excerpt from that evidence source"}]}],"selected_id":"ID or null",
"selection_reason":"why evidence favors this reading","unresolved_questions":[]}.
Preserve prior candidate identities; posterior weights must sum to 1. A failed search
is not proof a source is absent. Confirm explicit names across the provided sources;
do not select a source merely because the first interpretation proposed it. Distinguish
evidence of a known code with zero events from unresolved terminology. Keep evidence
against a reading visible in selection_reason instead of silently rewriting the task.
The selected interpretation must agree with the normal concepts, schema mapping,
output contract, observation selection and assumptions you return. Weights alone never
authorize a query, refusal or clinical recommendation. If material ambiguity remains,
use the existing clarification policy; if a required source is absent, use the existing
capability assessment. No reference SQL or expected result is available to this stage.
'''


def build_belief(context, history):
    proposed = context.grounding.get('intent_belief') or {}
    belief = IntentBeliefState.model_validate({
        'raw_request': context.question,
        'prior': context.interpretation.get('intent_hypotheses', []),
        'posterior': proposed.get('posterior', []),
        'selected_id': proposed.get('selected_id'),
        'selection_reason': proposed.get('selection_reason', ''),
        'unresolved_questions': proposed.get('unresolved_questions', []),
    })
    # Validate quotes against the exact rendered evidence the model actually saw,
    # rather than a different JSON serialization of the same schema.
    from .prompt_factory import IntentPromptFactory
    formatter = IntentPromptFactory()
    schema = formatter._format_tables([t.model_copy(update={'sample_rows': []}) for t in context.tables],
                                      getattr(context, 'families', {}))
    sources={'question':context.question,'history':formatter._format_history(history),
             'schema':schema,'dictionary':format_candidates(context.code_candidates,show_counts=not context.profile.private)}
    for distribution in [belief.prior, belief.posterior]:
        for h in distribution:
            for e in h.evidence:
                if e.quote not in sources[e.source]:
                    raise ValueError('Hypothesis cites unsupported '+e.source+' evidence')
    return belief

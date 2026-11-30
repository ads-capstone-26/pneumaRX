"""Conservative, evidence-backed whole-interpretation selection (experimental).

Scores are constraint coverage, NOT probabilities. All existing validation and
review gates remain authoritative. No question IDs, reference queries or answers.
"""
from copy import deepcopy
import json
import re

PROPOSAL_PROMPT = '''You audit a proposed interpretation BEFORE SQL planning.
The supplied original question, actual schema/dictionary and baseline interpretation
are the only evidence. Do not solve the query or produce SQL or an answer.
Consider Q answer shape, U analysis unit/event source, C clinical concept/code,
K cohort Boolean logic, T time anchor and selection, M measure/denominator and
A answerability. A complete reading must be compatible across ALL seven facets.
Preserve exact item names, formulation, patient restrictions, temporal scope and
NULL/empty-result semantics. A dictionary-valid code with no events is still valid.
Missing retrieval evidence is not proof that the database lacks a capability.
Prefer an explicit user condition over a dataset default. Do not invent ambiguity.
Return JSON only: {"alternatives": [{"id":"...", "interpretation_patch":{},
"grounding_patch":{}, "evidence":[{"facet":"Q|U|C|K|T|M|A",
"source":"question|schema|dictionary", "quote":"exact excerpt",
"reason":"specific contradiction corrected"}]}], "unresolved":[]}.
Return zero to two coherent alternatives ONLY for a concrete omission or contradiction.
Patches replace top-level fields; if changing concepts, supply the entire corrected
concept list in the normal grounding schema. Keep all unaffected constraints.
Interpretation patch may change intent_type, target_entity, aggregation_level,
output_spec, temporal_constraints. Grounding patch may change concepts, required_tables,
schema_mapping, assumptions, output_spec, observation_selection, capability_assessment,
answerable, missing_concepts, unanswerable_reason, ambiguities, clarification_question.
In assumptions document unresolved defaults, counting unit, source, denominator,
cohort operators, time anchors, tie policy and empty-result meaning where applicable.
Do not propose a change solely to increase a confidence value. Do not treat labels,
row counts or usage frequency as semantic equivalence. Never broaden a named item.
A candidate can correct a specific invalid interpretation even when no data rows exist.
'''

I_KEYS={'intent_type','target_entity','aggregation_level','output_spec','temporal_constraints'}
G_KEYS={'concepts','required_tables','schema_mapping','assumptions','output_spec',
        'observation_selection','capability_assessment','answerable','missing_concepts',
        'unanswerable_reason','ambiguities','clarification_question'}
FACETS=('Q','U','C','K','T','M','A')


def _text(i,g):
    # Exclude question, self-reported confidence and free-form citations.
    concepts=[{k:v for k,v in c.items() if k in {'term','role','table','column','filter_values','candidate_codes','derived_from'}}
              for c in g.get('concepts',[]) if isinstance(c,dict)]
    return json.dumps({'output':g.get('output_spec') or i.get('output_spec'),
        'temporal':i.get('temporal_constraints',{}),'selection':g.get('observation_selection'),
        'assumptions':g.get('assumptions',{}),'concepts':concepts},ensure_ascii=False).casefold()


def assess(question,i,g,tables,code_candidates):
    """Deterministic checks with an explicit not-assessed state; no synthetic certainty."""
    q=question.casefold(); text=_text(i,g); checks=[]
    def add(f,key,ok): checks.append({'facet':f,'check':key,'passed':bool(ok)})
    output=g.get('output_spec') or i.get('output_spec') or {}; shape=output.get('answer_type')
    if re.match(r'\s*(has|have|did|does|do|is|are|was|were)\b',q):
        add('Q','explicit_yes_no_shape',shape=='boolean')
    elif re.search(r'\b(how many|what is the (?:total )?number of)\b',q):
        add('Q','explicit_count_shape',shape=='number' and output.get('cardinality')=='exactly_one')
    elif re.match(r'\s*when\b',q): add('Q','explicit_time_shape',shape in {'date','timestamp'})
    elif re.search(r'\b(top (?:\d+|five|three|ten)|what are the)\b',q):
        add('Q','explicit_collection_shape',shape in {'list','table'})
    concepts=[c for c in g.get('concepts',[]) if isinstance(c,dict)]
    columns={(c.get('table'),c.get('column')) for c in concepts}
    required=set(g.get('required_tables') or [])
    if re.search(r'\b(?:how many|number of) patients\b',q):
        add('U','patient_count_key',any(c=='subject_id' for _,c in columns))
        add('U','patient_count_distinct',bool(re.search(r'\b(distinct|unique)\b',text)))
    # Only exact words with a known schema source trigger a source obligation.
    available={t.name for t in tables}
    for pattern,table in [(r'\bprescri\w*','prescriptions'),(r'\bintake\b','inputevents'),
                          (r'\boutput(?:s| events)?\b','outputevents')]:
        if re.search(pattern,q) and table in available:add('U','explicit_source_'+table,table in required)
    for patient in re.findall(r'\bpatient\s+(\d+)\b',q):
        add('K','patient_scope_'+patient,any(c.get('column')=='subject_id' and patient in {str(x) for x in c.get('filter_values',[])} for c in concepts))
    for block in code_candidates:
        exact={str(m['code']) for m in block.matches if m.get('exact_name_match') or m.get('title_match')}
        if not block.available or not exact:continue
        selected={str(v) for c in concepts if c.get('table')==block.event_table and c.get('column') in block.code_columns
                  for v in (c.get('filter_values') or c.get('candidate_codes') or [])}
        # Alternative sources are advisory: only assess an actually used block.
        if selected:add('C','exact_code_'+block.event_table+'_'+block.term,selected<=exact and bool(selected))
    selection=g.get('observation_selection') or {}
    boundary=re.search(r'\b(first|last|latest|earliest)\b',q)
    if boundary and shape not in {'list','table','boolean'} and not re.search(r'\blast (?:year|month|week)\b',q[boundary.start():]):
        direction='first' if boundary.group() in {'first','earliest'} else 'last'
        add('T','boundary_direction',selection.get('direction')==direction)
        if re.search(r'\b(?:first|last|earliest|latest)\s+(?:hospital\s+(?:encounter|admission|visit)|icu\s+(?:stay|visit))\b',q) and not re.search(r'\b(value|measurement)\b',q):
            add('T','encounter_record_selection',selection.get('mode')=='record')
    if re.search(r'\b(how many|number of)\b',q) and not re.search(r'\b(how many|number of) (?:days|hours|minutes|seconds|weeks|months|years)\b',q):
        add('M','count_operation',bool(re.search(r'\b(count|number|counts)\b',text)))
    if re.search(r'\b(total (?:cost|output|intake)|how much .* dose)\b',q):
        add('M','sum_operation',bool(re.search(r'\b(sum|total|summed)\b',text)))
    cap=g.get('capability_assessment') or {}
    if cap:
        add('A','capability_consistency',(g.get('answerable') is True)==(cap.get('status')=='available'))
        if cap.get('status')!='available':add('A','refusal_has_evidence',bool(cap.get('evidence') and cap.get('missing_concepts')))
    return checks


def select(question,interpretation,grounding,tables,code_candidates,response,sources,validate):
    original=(deepcopy(interpretation),deepcopy(grounding)); candidates=[]; seen=set()
    proposals=[{'id':'baseline','interpretation_patch':{},'grounding_patch':{},'evidence':[]}]
    proposals += (response.get('alternatives') or [])[:2]
    for index,raw in enumerate(proposals):
        cid=raw.get('id'); errors=[]
        if index and (cid=='baseline' or cid in {c['id'] for c in candidates}):
            errors.append('reserved or duplicate candidate ID')
        if cid!='baseline' and (not cid or not raw.get('evidence')):errors.append('missing candidate ID/evidence')
        ip=raw.get('interpretation_patch') or {}; gp=raw.get('grounding_patch') or {}
        if set(ip)-I_KEYS or set(gp)-G_KEYS:errors.append('unsupported patch fields')
        for evidence in raw.get('evidence',[]):
            quote=evidence.get('quote',''); source=evidence.get('source')
            if evidence.get('facet') not in FACETS or not quote or quote not in sources.get(source,''):
                errors.append('unsupported evidence')
        i={**deepcopy(original[0]),**deepcopy(ip)};g={**deepcopy(original[1]),**deepcopy(gp)}
        fingerprint=json.dumps([i,g],sort_keys=True,default=str)
        if fingerprint in seen:continue
        seen.add(fingerprint)
        try: errors+=list(validate(i,g))
        except (ValueError,TypeError,KeyError) as exc:errors.append(type(exc).__name__+': '+str(exc))
        checks=assess(question,i,g,tables,code_candidates)
        candidates.append({'id':cid,'interpretation':i,'grounding':g,'errors':errors,
            'checks':checks,'evidence':raw.get('evidence',[]),
            'violations':sum(not c['passed'] for c in checks)})
    base=candidates[0];chosen=base
    # No switch for a tie, added confidence, or unsupported/malformed evidence.
    base_passed={c['check'] for c in base['checks'] if c['passed']}
    for candidate in candidates[1:]:
        if not base_passed <= {c['check'] for c in candidate['checks'] if c['passed']}:
            candidate['errors'].append('lost a previously satisfied explicit constraint')
        if not candidate['errors'] and (bool(chosen['errors']) or candidate['violations']<chosen['violations']):
            chosen=candidate
    for candidate in candidates:
        n=len(candidate['checks']);passed=n-candidate['violations']
        candidate['support_index']=passed/(n+1) if not candidate['errors'] else 0.0
        # One unit of unresolved evidence keeps a single candidate below certainty.
        candidate['facet_diagnostics']={f:{'assessed':sum(c['facet']==f for c in candidate['checks']),
            'passed':sum(c['facet']==f and c['passed'] for c in candidate['checks'])} for f in FACETS}
    audit={'version':'constraint_joint_v2','calibration':'uncalibrated_support_index',
        'selection_policy':'valid_whole_candidate_fewer_explicit_violations_tie_keep_baseline',
        'selected_id':chosen['id'],'unresolved':response.get('unresolved',[]),
        'candidates':candidates,'other_interpretations_possible':True}
    return chosen['interpretation'],chosen['grounding'],audit

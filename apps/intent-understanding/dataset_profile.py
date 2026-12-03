"""Consume the data-preparation contract without MIMIC-specific naming assumptions."""
from dataclasses import dataclass

from pneumarx.contracts.dataset import DatasetDefinition
from pneumarx.contracts.intent import JoinPath
from .mimic_profile import MimicProfile, CodeSystem
from .code_lookup import CodeLookup, CodeCandidates
from .terminology_search import rank_dictionary, literal_in, normalized


@dataclass(frozen=True)
class ConfiguredProfile(MimicProfile):
    definition: DatasetDefinition | None = None

    def key_join_paths(self, columns_by_table, tables):
        paths = [JoinPath(left_table=r.table, left_column=r.column,
                         right_table=r.parent_table, right_column=r.parent_column, score=1.0)
                for r in self.definition.relationships
                if r.table in tables and r.parent_table in tables
                and r.column in columns_by_table[r.table] and r.parent_column in columns_by_table[r.parent_table]]
        for r in self.definition.conditional_relationships:
            if r.table in tables and r.parent_table in tables:
                paths.append(JoinPath(left_table=r.table, left_column=r.column,
                    right_table=r.parent_table, right_column=r.parent_column, score=1.0,
                    discriminator_column=r.discriminator_column, discriminator_value=r.discriminator_value,
                    condition=f"{r.table}.{r.discriminator_column} = {r.discriminator_value!r}", provenance=r.provenance))
        return paths

    def unavailable_notes(self, available_tables):
        lines = [super().unavailable_notes(available_tables)]
        for name, cap in self.definition.capabilities.items():
            if not cap.supported or not set(cap.tables) <= available_tables:
                lines.append(f'Unavailable capability {name}: {cap.description}. Do not infer it from unrelated tables.')
        return '\n'.join(filter(None, lines))


def make_profile(definition):
    docs = {name: (table.description + (f' Row grain: {table.grain}.' if table.grain else ''),
                   {col: spec.description + (f' Role: {spec.role}.' if spec.role else '') + (f' Unit: {spec.unit}.' if spec.unit else '')
                    for col, spec in table.columns.items()}) for name, table in definition.tables.items()}
    conventions = [{'id': c.id, 'rule': c.rule, 'tables': set(c.tables or definition.tables)} for c in definition.conventions]
    if definition.reference_time:
        conventions.append({'id': 'dataset_reference_time', 'tables': set(definition.tables),
                            'rule': f'For this frozen dataset, current_time/today is {definition.reference_time}; use it instead of system time.'})
    systems = {name: CodeSystem(name, (s.event_table,), (s.code_column,), s.dictionary,
                                (s.dictionary_code_column,) if s.dictionary else (), s.label_column, (), s.description)
               for name, s in definition.terminology.items()}
    return ConfiguredProfile(name=definition.name, code_systems=systems, key_columns=(),
                             domain_notes=definition.domain_notes, private=definition.private, catalog=True,
                             table_docs=docs, conventions=tuple(conventions),
                             knowledge_source='Explicit dataset configuration', definition=definition)


class ConfiguredCodeLookup(CodeLookup):
    """Bounded parameterized lookup against configured code/label columns only."""
    def lookup(self, dataset_name, profile, concepts, available_tables, question=''):
        results = []
        for concept in concepts:
            system = profile.code_systems.get(str(concept.get('code_system') or ''))
            term = str(concept.get('term') or '').strip()
            if not system or not term:
                continue
            candidate = self._candidate(dataset_name, profile, system, concept, available_tables, question)
            alternatives = []
            # Interpretation's source guess is provisional. Literal dictionary evidence
            # may identify a different configured event source (orders vs administrations,
            # labs vs chart observations). No guessed cross-source code reassignment.
            for other in profile.code_systems.values():
                if other.name == system.name:
                    continue
                alternative = self._candidate(dataset_name, profile, other, concept, available_tables, question)
                if alternative.available and alternative.matches and alternative.match_mode == 'exact':
                    alternative.alternative = True
                    alternatives.append(alternative)
            exact_labels = {normalized(r['label']) for c in [candidate, *alternatives]
                            if c.match_mode == 'exact' for r in c.matches}
            longest = {x for x in exact_labels if not any(x != y and literal_in(x, y) for y in exact_labels)}
            for c in [candidate, *alternatives]:
                if c.match_mode == 'exact':
                    c.matches = [r for r in c.matches if normalized(r['label']) in longest]
                    if not c.matches:
                        c.match_mode, c.lookup_status = 'semantic', 'unresolved'
            alternatives = [c for c in alternatives if c.matches]
            if alternatives and candidate.match_mode != 'exact':
                candidate.alternative = True
            results.extend([candidate, *alternatives])
        return results

    def _candidate(self, dataset, profile, system, concept, available, question):
        table = system.dictionary or system.event_tables[0]
        code = (system.dictionary_code_columns or system.event_code_columns)[0]
        candidate = CodeCandidates(term=str(concept['term']), code_system=system.name,
                                   event_table=system.event_tables[0], code_columns=system.event_code_columns,
                                   meaning=system.description)
        if table not in available or candidate.event_table not in available:
            candidate.available = False
            candidate.lookup_status = 'unavailable'
            return candidate
        cache = getattr(self, '_configured_dictionary_cache', {})
        key = (dataset, table, code, system.label_column)
        # linksto, when present, is dictionary metadata, not an event-count heuristic.
        linked = 'linksto' in profile.definition.tables[table].columns
        if key not in cache:
            extra = ', "linksto"' if linked else ''
            cache[key] = self._execute(f'SELECT DISTINCT "{code}" AS code, "{system.label_column}" AS label'
                                       f'{extra} FROM {dataset}."{table}" ORDER BY 1', [])
            self._configured_dictionary_cache = cache
        rows = [r for r in cache[key] if not linked or str(r.get('linksto') or '').casefold() == candidate.event_table.casefold()]
        candidate.matches, candidate.match_mode, candidate.truncated, candidate.search_terms = rank_dictionary(
            rows, concept, question, self.max_matches)
        candidate.lookup_status = 'resolved' if candidate.matches else 'unresolved'
        return candidate

    def _titles(self, dataset, system):
        # Reuse qualifier checks without ICD-9-specific dictionary column names.
        table = system.dictionary or system.event_tables[0]
        code = (system.dictionary_code_columns or system.event_code_columns)[0]
        label = system.label_column
        rows = self._execute(f'SELECT DISTINCT "{code}" AS code, "{label}" AS label FROM {dataset}."{table}"', [])
        return [(str(r['code']), str(r['label'] or ''), str(r['label'] or '')) for r in rows]

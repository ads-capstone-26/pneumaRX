"""Reconcile explicitly documented tagged foreign keys against a read-only snapshot.

Neither column-name similarity nor matching numeric values discovers a relationship.
A link must be declared with provenance before any validation is attempted.
"""
import duckdb
from pneumarx.contracts.dataset import Convention


def reconcile_event_links(definition, db):
    updated = definition.model_copy(deep=True)
    audit, valid = [], []
    def quoted(value):
        return '"' + value.replace('"', '""') + '"'
    def path(table):
        return quoted(definition.dataset) + '.' + quoted(table)
    for link in definition.conditional_relationships:
        item = link.model_dump()
        child, parent = path(link.table), path(link.parent_table)
        key, foreign, tag = map(quoted, [link.parent_column, link.column, link.discriminator_column])
        try:
            total, nonnull, distinct = db.execute(
                f'SELECT count(*),count({key}),count(DISTINCT {key}) FROM {parent}').fetchone()
            selected, missing = db.execute(
                f'SELECT count(*),count(*) FILTER (WHERE c.{foreign} IS NULL OR NOT EXISTS '
                f'(SELECT 1 FROM {parent} p WHERE p.{key}=c.{foreign})) FROM {child} c '
                f'WHERE c.{tag}=?', [link.discriminator_value]).fetchone()
            ok = total == nonnull == distinct and missing == 0
            item.update(parent_unique=total == nonnull == distinct, selected_rows=selected,
                        unmatched_rows=missing, status='verified' if ok else 'conflict')
        except duckdb.Error as exc:
            # Missing optional tables do not fabricate or globally validate a link.
            item.update(status='unavailable', error_type=type(exc).__name__)
            ok = False
        if ok:
            valid.append(link)
            old = updated.tables[link.parent_table].columns[link.parent_column].description
            item['original_parent_description'] = old
            updated.tables[link.parent_table].columns[link.parent_column].description = (
                'Unique stored event-record key in the loaded snapshot; usable for explicitly '
                'declared conditional foreign-key links, not a clinical item code. '
                'Any inherited blanket no-join hint is superseded by the documented verified link.')
            rule = (f'Declared conditional link: {link.table}.{link.column} = '
                    f'{link.parent_table}.{link.parent_column} ONLY WHEN '
                    f'{link.table}.{link.discriminator_column} = {link.discriminator_value!r}. '
                    'Always apply the discriminator; record IDs may collide across event tables. '
                    f'Provenance: {link.provenance}. Snapshot checks: unique non-null target key, '
                    f'{selected} tagged rows, zero unmatched references. '
                    'Zero selected rows, if any, do not invalidate the declared relationship.')
            updated.conventions.append(Convention(id='conditional_link_' + link.table + '_' + link.parent_table,
                rule=rule, tables=[link.table, link.parent_table]))
        audit.append(item)
    updated.conditional_relationships = valid
    return updated, audit

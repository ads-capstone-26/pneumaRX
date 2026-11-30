"""Validate inherited text-case hints against a loaded snapshot, without changing data."""
import re

CASE_HINT=re.compile(r'\b(upper[ -]?case|lower[ -]?case)\b',re.I)


def reconcile_case_metadata(definition,db):
    updated=definition.model_copy(deep=True);audit=[]
    for table,spec in updated.tables.items():
        exists=db.execute('SELECT count(*) FROM information_schema.tables WHERE (table_schema=? OR table_catalog=?) AND table_name=?',[definition.dataset,definition.dataset,table]).fetchone()[0]
        if not exists:continue
        for column,meta in spec.columns.items():
            match=CASE_HINT.search(meta.description)
            if meta.type!='VARCHAR' or not match:continue
            field='"'+column+'"';path='"'+definition.dataset+'"."'+table+'"'
            cased,upper,lower=db.execute(f'''SELECT
                count(*) FILTER (WHERE upper({field})<>lower({field})),
                count(*) FILTER (WHERE upper({field})<>lower({field}) AND {field}=upper({field})),
                count(*) FILTER (WHERE upper({field})<>lower({field}) AND {field}=lower({field})) FROM {path}''').fetchone()
            observed='unverified' if not cased else 'uppercase' if upper==cased else 'lowercase' if lower==cased else 'mixed'
            original=meta.description;claim=match[1].lower().replace('-','').replace(' ','')
            # Keep semantic introduction; quarantine stale case examples in local audit.
            introduction=original[:match.start()].rstrip(' ,:;.') or column.replace('_',' ')+' text values'
            suffix=(f'Loaded-snapshot text case verified across all cased values: {observed}. ' if cased else
                    'No cased values are present; text case is unverified. ')
            meta.description=introduction+'. '+suffix+'Preserve stored spelling unless the user explicitly requests a rendering transformation. Historical case examples are not a constraint on this snapshot.'
            audit.append({'table':table,'column':column,'original_description':original,'claimed':claim,'observed':observed,
                          'conflict':bool(cased and claim!=observed),'scope':'full loaded-column scan, no data mutation'})
    return updated,audit

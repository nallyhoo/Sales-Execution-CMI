"""Validate PBIR using Microsoft's schemas and check report-to-model references."""
import json
import sys
import urllib.request
from urllib.error import HTTPError
from pathlib import Path

from jsonschema import Draft7Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT7

ROOT = Path(__file__).resolve().parent
PROJECT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / 'SalesExecution'
CACHE = ROOT / 'schemas' / 'remote'
CACHE.mkdir(parents=True, exist_ok=True)


def retrieve(uri):
    if not uri.startswith('https://developer.microsoft.com/json-schemas/'):
        raise ValueError('Unexpected schema URL: ' + uri)
    target = CACHE / uri.removeprefix('https://developer.microsoft.com/json-schemas/')
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        # Some published embedded schema $ids use a dot while their URL uses a hyphen.
        download_uri = uri.replace('/schema.embedded.json', '/schema-embedded.json')
        with urllib.request.urlopen(download_uri, timeout=30) as response:
            target.write_bytes(response.read())
    return json.loads(target.read_text(encoding='utf-8-sig'))


def walk(value):
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from walk(item)


def main():
    model = json.loads((PROJECT / 'SalesExecution.SemanticModel/model.bim').read_text(encoding='utf-8'))['model']
    tables = {t['name']: t for t in model['tables']}
    verified, visuals = 0, 0
    for path in PROJECT.rglob('*'):
        if '.pbi' in path.parts:
            continue
        if path.suffix not in ('.json', '.pbip', '.pbir', '.pbism'):
            continue
        data = json.loads(path.read_text(encoding='utf-8'))
        if '$schema' in data:
            uri = data['$schema']
            try:
                schema = retrieve(uri)
            except HTTPError as error:
                if error.code != 404 or '/visualContainer/2.' not in uri:
                    raise
                # Desktop can emit versions not yet published in Microsoft's schema catalog.
                # Check backward-compatible structure without rewriting the actual file/version.
                fallback = 'https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.0.0/schema.json'
                print(f'Compatibility check for {path.parent.name}: published 2.0.0 schema; requested schema unavailable.')
                uri = fallback
                schema = retrieve(uri)
                data = dict(data, **{'$schema': fallback})
            registry = Registry(retrieve=lambda url: Resource.from_contents(retrieve(url), default_specification=DRAFT7))
            registry = registry.with_resource(uri, Resource.from_contents(schema, default_specification=DRAFT7))
            errors = list(Draft7Validator(schema, registry=registry).iter_errors(data))
            if errors:
                for error in errors:
                    print(path.relative_to(PROJECT), list(error.absolute_path), error.message)
                raise SystemExit(1)
            verified += 1
        if path.name == 'visual.json':
            visuals += 1
            if data.get('visual', {}).get('visualType') == 'azureMap':
                roles = data['visual']['query']['queryState']
                assert not {'Category', 'Latitude', 'Longitude'}.intersection(roles), 'Do not geocode IDs or use display labels as roles'
                assert roles['Y']['projections'][0]['field']['Column']['Property'] == 'latitude'
                assert roles['X']['projections'][0]['field']['Column']['Property'] == 'longitude'
            pos = data['position']
            assert pos['x'] >= 0 and pos['y'] >= 0
            assert pos['x'] + pos['width'] <= 1440 and pos['y'] + pos['height'] <= 900
            aliases = {entry['Name']: entry['Entity'] for obj in walk(data)
                       for entry in obj.get('From', []) if 'Name' in entry and 'Entity' in entry}
            for obj in walk(data):
                for kind, collection in [('Column', 'columns'), ('Measure', 'measures')]:
                    if kind not in obj:
                        continue
                    item = obj[kind]
                    source = item['Expression']['SourceRef']
                    entity = source.get('Entity') or aliases[source['Source']]
                    assert item['Property'] in {f['name'] for f in tables[entity].get(collection, [])}, item
    report = json.loads((PROJECT / 'SalesExecution.Report/definition.pbir').read_text())
    assert (PROJECT / 'SalesExecution.Report' / report['datasetReference']['byPath']['path']).is_dir()
    print(f'PASS: {verified} Microsoft-schema documents, {visuals} visuals, model field references and canvas bounds.')
    print('Power BI Desktop rendering, DAX execution and Power Query refresh still require an application check.')


if __name__ == '__main__':
    main()

"""Repair coordinate bindings without rebuilding or resetting other report visuals."""
import json
from pathlib import Path

STATUS = 'Map Coordinate Status'
# Broad reporting-area check, not a legal/administrative country boundary.
STATUS_DAX = '''VAR Lat = Visits[latitude]
VAR Lon = Visits[longitude]
RETURN SWITCH(TRUE(),
    ISBLANK(Lat) || ISBLANK(Lon), "Missing GPS",
    Lat < 9 || Lat > 16 || Lon < 101 || Lon > 109, "Outside reporting area - review",
    "In reporting area")'''


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def projection(name):
    return {'field': {'Column': {'Expression': {'SourceRef': {'Entity': 'Visits'}}, 'Property': name}},
            'queryRef': 'Visits.' + name, 'nativeQueryRef': name, 'displayName': name}


def fix(project):
    model_path = project / 'SalesExecution.SemanticModel/model.bim'
    model = json.loads(model_path.read_text(encoding='utf-8'))
    table = next(t for t in model['model']['tables'] if t['name'] == 'Visits')
    for col in table['columns']:
        if col['name'] in ('latitude', 'longitude'):
            col.update(dataType='double', dataCategory=col['name'].title(), summarizeBy='none')
    column = {'name': STATUS, 'type': 'calculated', 'dataType': 'string',
              'expression': STATUS_DAX, 'summarizeBy': 'none',
              'description': 'Broad Cambodia reporting extent: latitude 9–16, longitude 101–109. Outliers remain in visit totals.'}
    table['columns'] = [c for c in table['columns'] if c['name'] != STATUS] + [column]
    save(model_path, model)

    path = project / 'SalesExecution.Report/definition/pages/overview/visuals/visit_map/visual.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    query = data['visual']['query']['queryState']
    # Azure Maps uses Y and X internally, not the displayed Latitude/Longitude labels.
    # No Location/Category field: a Telegram ID must never be geocoded as an address.
    for role in ('Category', 'Latitude', 'Longitude'):
        query.pop(role, None)
    query['Y'] = {'projections': [projection('latitude')]}
    query['X'] = {'projections': [projection('longitude')]}
    tips = query.setdefault('Tooltips', {'projections': []})['projections']
    for name in ('visit_id', 'latitude', 'longitude', STATUS):
        if not any(p.get('queryRef') == 'Visits.' + name for p in tips):
            tips.append(projection(name))
    data['filterConfig'] = {'filters': [{
        'name': 'map_reporting_area', 'field': projection(STATUS)['field'], 'type': 'Categorical',
        'filter': {'Version': 2, 'From': [{'Name': 'v', 'Entity': 'Visits', 'Type': 0}],
            'Where': [{'Condition': {'In': {
                'Expressions': [{'Column': {'Expression': {'SourceRef': {'Source': 'v'}}, 'Property': STATUS}}],
                'Values': [[{'Literal': {'Value': "'In reporting area'"}}]]}}}]}}]}
    save(path, data)

    path = project / 'SalesExecution.Report/definition/pages/visit_details/visuals/all_visits/visual.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    fields = data['visual']['query']['queryState']['Values']['projections']
    if not any(p.get('queryRef') == 'Visits.' + STATUS for p in fields):
        fields.append(projection(STATUS))
    save(path, data)

    path = project / 'SalesExecution.Report/definition/pages/overview/visuals/explanation/visual.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    data['visual']['objects']['general'][0]['properties']['paragraphs'][0]['textRuns'][0]['value'] = (
        'Map uses Telegram latitude/longitude. Missing GPS and points outside the Cambodia reporting area are excluded from the map; all records remain in totals and Visit Details.')
    save(path, data)


if __name__ == '__main__':
    fix(Path(__file__).resolve().parent / 'SalesExecution')
    print('Updated map coordinate roles, reporting-area filter and detail status.')

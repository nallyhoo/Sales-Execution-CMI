"""Generate an editable local Power BI project from the sales pipeline exports."""
import csv
import json
import re
import shutil
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / 'SalesExecution'
REPORT = OUT / 'SalesExecution.Report'
MODEL = OUT / 'SalesExecution.SemanticModel'
SCHEMA = 'https://developer.microsoft.com/json-schemas/fabric/'


def save(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def schema(kind, version='1.0.0'):
    return SCHEMA + f'item/report/definition/{kind}/{version}/schema.json'


def lit(value):
    if isinstance(value, bool):
        value = 'true' if value else 'false'
    elif isinstance(value, str):
        value = "'" + value.replace("'", "''") + "'"
    else:
        value = str(value) + 'D'
    return {'expr': {'Literal': {'Value': value}}}


def color(value):
    return {'solid': {'color': lit(value)}}


def field(name, measure=False, table='Visits', label=None):
    return {'field': {'Measure' if measure else 'Column': {
        'Expression': {'SourceRef': {'Entity': table}}, 'Property': name}},
        'queryRef': f'{table}.{name}', 'nativeQueryRef': name,
        'displayName': label or name.replace('_', ' ').title()}


counter = 0


def visual(page, name, kind, xywh, title, roles=None, objects=None, sort=None):
    global counter
    counter += 1
    x, y, w, h = xywh
    body = {'visualType': kind, 'drillFilterOtherVisuals': True,
            'visualContainerObjects': {
                'title': [{'properties': {'show': lit(True), 'text': lit(title),
                    'fontSize': lit(12), 'fontColor': color('#263238'), 'bold': lit(True)}}],
                'background': [{'properties': {'show': lit(True), 'color': color('#FFFFFF'), 'transparency': lit(0)}}],
                'border': [{'properties': {'show': lit(True), 'color': color('#DFE7EF'), 'radius': lit(6)}}]
            }}
    if roles:
        body['query'] = {'queryState': {k: {'projections': v} for k, v in roles.items()}}
        if sort:
            body['query']['sortDefinition'] = {'sort': [{'field': sort['field'], 'direction': 'Descending'}]}
    if objects:
        body['objects'] = objects
    save(REPORT / 'definition/pages' / page / 'visuals' / name / 'visual.json', {
        '$schema': schema('visualContainer', '2.0.0'), 'name': name,
        'position': {'x': x, 'y': y, 'width': w, 'height': h, 'z': counter, 'tabOrder': counter},
        'visual': body})


def textbox(page, name, text, xywh, size=12, ink='#65758B'):
    visual(page, name, 'textbox', xywh, '', objects={
        'general': [{'properties': {'paragraphs': [{'textRuns': [{'value': text,
            'textStyle': {'fontFamily': 'Segoe UI', 'fontSize': f'{size}pt', 'color': ink}}]}]}}]})
    p = REPORT / 'definition/pages' / page / 'visuals' / name / 'visual.json'
    d = json.loads(p.read_text(encoding='utf-8'))
    d['visual']['visualContainerObjects']['title'][0]['properties']['show'] = lit(False)
    d['visual']['visualContainerObjects']['border'][0]['properties']['show'] = lit(False)
    save(p, d)


def page(name, title):
    save(REPORT / 'definition/pages' / name / 'page.json', {
        '$schema': schema('page'), 'name': name, 'displayName': title,
        'displayOption': 'FitToPage', 'width': 1440, 'height': 900,
        'objects': {'background': [{'properties': {'color': color('#F3F6FA'), 'transparency': lit(0)}}]}})


def slicer(page, name, column, xywh, title, mode='Dropdown'):
    visual(page, name, 'slicer', xywh, title, {'Values': [field(column)]},
           {'data': [{'properties': {'mode': lit(mode)}}],
            'selection': [{'properties': {'singleSelect': lit(False)}}]})


def make_model():
    tables = []
    datecols = {'visit_date', 'visit_time_local', 'visit_time_utc', 'location_time_local',
                'updated_at_utc', 'last_success_utc', 'window_start_utc', 'window_end_utc'}
    ints = {'region', 'photo_count', 'gps_match_seconds', 'visits_in_window'}
    floats = {'latitude', 'longitude'}
    for name, filename in [('Visits', 'sales_visits.csv'), ('SyncStatus', 'sync_state.csv')]:
        source = ROOT / 'output/powerbi' / filename
        with source.open(encoding='utf-8-sig', newline='') as f:
            headers = next(csv.reader(f))
        columns, transforms = [], []
        for col in headers:
            typ = 'dateTime' if col in datecols else 'int64' if col in ints else 'double' if col in floats else 'string'
            item = {'name': col, 'dataType': typ, 'sourceColumn': col, 'summarizeBy': 'none',
                    'lineageTag': str(uuid.uuid5(uuid.NAMESPACE_URL, f'sales/{name}/{col}'))}
            if col in datecols:
                item['formatString'] = 'yyyy-MM-dd' if col == 'visit_date' else 'yyyy-MM-dd HH:mm:ss'
            if col in floats:
                item.update(dataCategory='Latitude' if col == 'latitude' else 'Longitude', formatString='0.000000')
            columns.append(item)
            mtype = 'type date' if col == 'visit_date' else 'type datetime' if col in datecols else 'Int64.Type' if col in ints else 'type number' if col in floats else 'type text'
            transforms.append('{' + json.dumps(col) + ', ' + mtype + '}')
        expression = [
            'let',
            f'    Source = Csv.Document(File.Contents(SourceFolder & "\\{filename}"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),',
            '    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),',
            '    EmptyToNull = Table.ReplaceValue(Headers, "", null, Replacer.ReplaceValue, Table.ColumnNames(Headers)),',
            '    Types = Table.TransformColumnTypes(EmptyToNull, {' + ', '.join(transforms) + '}, "en-US")',
            'in', '    Types']
        table = {'name': name, 'lineageTag': str(uuid.uuid5(uuid.NAMESPACE_URL, f'sales/{name}')),
                 'columns': columns, 'partitions': [{'name': name, 'mode': 'import',
                     'source': {'type': 'm', 'expression': expression}}]}
        tables.append(table)
        target = OUT / 'Data' / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    text = (HERE / 'measures.dax').read_text(encoding='utf-8')
    text = '\n'.join(line for line in text.splitlines() if not line.startswith('//'))
    measures = []
    for block in re.split(r'\n\s*\n', text.strip()):
        name, expression = block.split('=', 1)
        name = name.strip()
        measures.append({'name': name, 'expression': expression.strip(),
            'formatString': '0.0%' if name == 'GPS Coverage' else 'yyyy-MM-dd HH:mm' if 'Sync (ICT)' in name else '#,0',
            'displayFolder': 'Sales execution'})
    # Text columns treat missing sender IDs as BLANK after Power Query normalization.
    tables[0]['measures'] = measures
    save(MODEL / 'model.bim', {'name': 'SalesExecution', 'compatibilityLevel': 1600,
        'model': {'culture': 'en-US', 'defaultPowerBIDataSourceVersion': 'powerBI_V3',
            'sourceQueryCulture': 'en-US', 'tables': tables,
            'expressions': [{'name': 'SourceFolder', 'kind': 'm',
                'expression': '"' + str(ROOT / 'output/powerbi') + '" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]'}],
            'annotations': [{'name': 'PBI_QueryOrder', 'value': '["SourceFolder","Visits","SyncStatus"]'},
                            {'name': '__PBI_TimeIntelligenceEnabled', 'value': '0'}]}})
    save(MODEL / 'definition.pbism', {'$schema': SCHEMA + 'item/semanticModel/definitionProperties/1.0.0/schema.json',
                                     'version': '1.0', 'settings': {}})


def build():
    save(OUT / 'SalesExecution.pbip', {'$schema': SCHEMA + 'pbip/pbipProperties/1.0.0/schema.json',
        'version': '1.0', 'artifacts': [{'report': {'path': 'SalesExecution.Report'}}],
        'settings': {'enableAutoRecovery': True}})
    save(REPORT / 'definition.pbir', {'$schema': SCHEMA + 'item/report/definitionProperties/2.0.0/schema.json',
        'version': '4.0', 'datasetReference': {'byPath': {'path': '../SalesExecution.SemanticModel'}}})
    save(REPORT / 'definition/version.json', {'$schema': schema('versionMetadata'), 'version': '2.0.0'})
    theme = json.loads((HERE / 'SalesExecution.theme.json').read_text())
    save(REPORT / 'StaticResources/RegisteredResources/SalesExecution.json', theme)
    save(REPORT / 'definition/report.json', {'$schema': schema('report'), 'layoutOptimization': 'None',
        'themeCollection': {'customTheme': {'name': 'SalesExecution', 'type': 'RegisteredResources', 'reportVersionAtImport': '2.0.0'}},
        'resourcePackages': [{'name': 'RegisteredResources', 'type': 'RegisteredResources', 'items': [
            {'name': 'SalesExecution', 'path': 'SalesExecution.json', 'type': 'CustomTheme'}]}]})
    save(REPORT / 'definition/pages/pages.json', {'$schema': schema('pagesMetadata'),
        'pageOrder': ['overview', 'visit_details', 'sync_health'], 'activePageName': 'overview'})
    make_model()

    page('overview', 'Sales Overview')
    textbox('overview', 'heading', 'SALES EXECUTION  |  Cambodia', (20, 12, 920, 48), 24, '#123D68')
    textbox('overview', 'mode', 'LOCAL REPORT • Refresh to load the latest sync', (960, 20, 460, 38), 11)
    for name, col, x, w, title in [('date', 'visit_date', 20, 300, 'Visit date'),
        ('region', 'region', 336, 160, 'Region'), ('sales', 'salesman', 512, 310, 'Salesperson'),
        ('gps', 'gps_status', 838, 300, 'GPS match status'), ('bu', 'bu', 1154, 266, 'Business unit')]:
        slicer('overview', name, col, (x, 76, w, 84), title, 'Between' if col == 'visit_date' else 'Dropdown')
    for i, (name, title) in enumerate([('Total Check-ins', 'Candidate check-ins'), ('Active Salespeople', 'Active Telegram senders'),
        ('Visits with GPS', 'Check-ins with GPS'), ('Missing GPS', 'Missing GPS'), ('GPS Needs Review', 'Shared pins — review')]):
        visual('overview', f'kpi{i}', 'card', (20+i*283, 178, 268, 110), title,
               {'Values': [field(name, True)]}, {'labels': [{'properties': {'color': color('#168BFA'), 'fontSize': lit(32)}}]})
    visual('overview', 'visit_map', 'azureMap', (20, 306, 820, 506), 'Visit locations • GPS time matches', {
        'Y': [field('latitude')], 'X': [field('longitude')],
        'Tooltips': [field('visit_id'), field('salesman'), field('depot'), field('visit_time_local'), field('gps_status')]})
    visual('overview', 'regions', 'clusteredBarChart', (856, 306, 564, 246), 'Check-ins by region',
           {'Category': [field('region')], 'Y': [field('Total Check-ins', True)]}, sort=field('Total Check-ins', True))
    visual('overview', 'sales_table', 'tableEx', (856, 568, 564, 244), 'Salesperson activity', {'Values': [
        field('region'), field('sender_id', label='Sender ID'), field('salesman', label='Salesperson'),
        field('Total Check-ins', True, label='Check-ins'), field('Missing GPS', True)]})
    textbox('overview', 'explanation', 'Each photo or album is a candidate check-in. GPS is matched by sender and time; shared pins need review. Local data only — no publishing required.',
            (20, 830, 1400, 48), 11)

    page('visit_details', 'Visit Details')
    textbox('visit_details', 'heading_details', 'VISIT DETAILS', (20, 12, 1400, 48), 24, '#123D68')
    for name, col, x, width, title in [('date_detail', 'visit_date', 20, 300, 'Visit date'),
        ('region_detail', 'region', 336, 160, 'Region'), ('sales_detail', 'salesman', 512, 310, 'Salesperson'),
        ('gps_detail', 'gps_status', 838, 300, 'GPS status'), ('outlet_detail', 'outlet_type', 1154, 266, 'Outlet classification')]:
        slicer('visit_details', name, col, (x, 76, width, 84), title, 'Between' if col == 'visit_date' else 'Dropdown')
    visual('visit_details', 'all_visits', 'tableEx', (20, 180, 1400, 640), 'Individual Telegram check-ins', {'Values': [
        field(n) for n in ['visit_time_local', 'region', 'salesman', 'depot', 'contact', 'latitude', 'longitude',
                           'gps_status', 'gps_match_seconds', 'photo_count', 'visit_id']]})
    textbox('visit_details', 'details_note', 'Depot/contact values come from captions. Province, district, commune and employee metadata need your reference list.', (20, 838, 1400, 42))

    page('sync_health', 'Sync & Data Quality')
    textbox('sync_health', 'heading_sync', 'SYNC & DATA QUALITY', (20, 12, 1400, 48), 24, '#123D68')
    visual('sync_health', 'sync_card', 'card', (20, 80, 670, 130), 'Oldest successful group sync • Cambodia time',
           {'Values': [field('Oldest Group Sync (ICT)', True)]})
    visual('sync_health', 'groups_card', 'card', (710, 80, 340, 130), 'Groups synced • expected 6',
           {'Values': [field('Groups Synced', True)]})
    visual('sync_health', 'coverage_card', 'card', (1070, 80, 350, 130), 'GPS coverage',
           {'Values': [field('GPS Coverage', True)]})
    visual('sync_health', 'sync_table', 'tableEx', (20, 232, 1400, 290), 'Successful syncs • timestamps below are UTC',
           {'Values': [field(n, table='SyncStatus') for n in ['group_name', 'last_success_utc', 'window_start_utc', 'window_end_utc', 'visits_in_window']]})
    visual('sync_health', 'quality_regions', 'clusteredBarChart', (20, 544, 690, 270), 'Missing GPS by region',
           {'Category': [field('region')], 'Y': [field('Missing GPS', True)]})
    visual('sync_health', 'quality_types', 'clusteredBarChart', (730, 544, 690, 270), 'GPS matching status',
           {'Category': [field('gps_status')], 'Y': [field('Total Check-ins', True)]})
    textbox('sync_health', 'sync_note', 'A failed group retains its previous success timestamp. Re-run the scraper, then Refresh this report. Sync status is independent of visit filters.', (20, 832, 1400, 50))
    from fix_map_coordinates import fix
    fix(OUT)
    print(f'Created {OUT / "SalesExecution.pbip"}')


if __name__ == '__main__':
    build()

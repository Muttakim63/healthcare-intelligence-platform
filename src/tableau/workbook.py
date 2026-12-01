"""Compile native worksheets, datasource bindings and dashboards to Tableau workbook XML."""

import json
import re
from copy import deepcopy
from urllib.parse import quote
from uuid import NAMESPACE_URL, uuid5

from lxml import etree as xml

from .extracts import extract_member
from .layout import PERCENT, Ref, calculations, dashboard_design, parameters

VERSION = "18.1"
SOURCE_BUILD = "2026.3.2 (20263.26.1120.1648)"
PUBLIC_SCHEMA_RELEASE = "2026.3.0"
USER_NAMESPACE = "http://www.tableausoftware.com/xml/user"
XML_NAMESPACE = "http://www.w3.org/XML/1998/namespace"
SCHEMA_NAMESPACE = "http://www.w3.org/2001/XMLSchema"
INK = "#122B3C"
MUTED = "#415969"
BLUE = "#174D72"
TEAL = "#006E67"
CANVAS = "#EAF0F3"
WHITE = "#FFFFFF"
DIVIDER = "#D3DFE5"
FONT = "Arial"
DERIVATION = {"None": "none", "User": "usr", "Sum": "sum", "Avg": "avg", "Min": "min", "Median": "med",
              "Count": "cnt", "Attribute": "attr"}
REMOTE_TYPES = {"integer": "20", "real": "5", "string": "129", "date": "133"}
OBJECT_MODEL = "ObjectModelEncapsulateLegacy"
NATIVE_FEATURES = (
    (OBJECT_MODEL, True), ("ObjectModelTableType", True), ("SchemaViewerObjectModel", True),
    ("ExplainData_AuthorControls", True), ("SheetIdentifierTracking", False), ("SortTagCleanup", False),
    ("WindowsPersistSimpleIdentifiers", False),
)


def _feature(flag, name, enabled=True):
    return f"_.fcp.{flag}.{str(enabled).lower()}...{name}"


def _node(parent, tag, attrs=None, text=None, **attributes):
    child = xml.SubElement(parent, tag, {**(attrs or {}), **attributes})
    if text is not None:
        child.text = str(text)
    return child


def _simple_id(parent, identity):
    identifier = uuid5(NAMESPACE_URL, "healthcare-operations-intelligence/tableau/" + identity)
    return _node(parent, "simple-id", uuid="{" + str(identifier).upper() + "}")


def _source(name):
    return "federated." + name


def _bracket(name):
    return f"[{name}]"


def _field_type(field):
    if not field.dimension:
        return "quantitative"
    return "nominal" if field.kind == "string" else "ordinal"


def _column(parent, field, formula=None):
    attrs = {"datatype": field.kind, "name": _bracket(field.name),
             "role": "dimension" if field.dimension else "measure", "type": _field_type(field)}
    if field.number_format:
        attrs["default-format"] = field.number_format
    column = _node(parent, "column", attrs)
    if formula is not None:
        _node(column, "calculation", **{"class": "tableau", "formula": formula})
    return column


def _constant(value):
    return json.dumps(value, ensure_ascii=False)


def _parameter(parent, param):
    value = _constant(param.default)
    column = _node(parent, "column", {"caption": param.name, "datatype": param.kind, "name": _bracket(param.name),
                                     "param-domain-type": "list", "role": "measure", "type": "quantitative" if param.kind == "real" else "nominal",
                                     "value": value, **({"default-format": PERCENT} if param.kind == "real" else {})})
    _node(column, "calculation", **{"class": "tableau", "formula": value})
    members = _node(column, "members")
    for allowed in param.values:
        _node(members, "member", value=_constant(allowed))


def _metadata(connection, table):
    records = _node(connection, "metadata-records")
    for ordinal, field in enumerate(table.fields):
        record = _node(records, "metadata-record", **{"class": "column"})
        for tag, value in (("remote-name", field.name), ("remote-type", REMOTE_TYPES[field.kind]),
                           ("local-name", _bracket(field.name)), ("parent-name", "[Extract]"), ("remote-alias", field.name),
                           ("ordinal", ordinal), ("local-type", field.kind), ("aggregation", "Count" if field.dimension else "Sum"),
                           ("contains-null", str(table.rows[field.name].isna().any()).lower())):
            _node(record, tag, text=value)
        _node(record, _feature(OBJECT_MODEL, "object-id"), text="[Extract]")


def _source_definition(parent, extract, calcs):
    source = _node(parent, "datasource", caption=extract.caption, inline="true", name=_source(extract.name), version=VERSION)
    connection = _node(source, "connection", **{"class": "federated"})
    identifier = "hyper." + extract.name
    named = _node(_node(connection, "named-connections"), "named-connection", caption=extract.caption, name=identifier)
    _node(named, "connection", {"authentication": "auth-none", "author-locale": "en_US", "class": "hyper",
                                "dbname": extract_member(extract.name), "default-settings": "yes", "port": "",
                                "sslmode": "", "username": "tableau_internal_user"})
    relation = {"connection": identifier, "name": "Extract", "table": "[Extract].[Extract]", "type": "table"}
    for enabled in (False, True):
        _node(connection, _feature(OBJECT_MODEL, "relation", enabled), relation)
    _metadata(connection, extract)
    for field in extract.fields:
        _column(source, field)
    for field, formula in calcs:
        _column(source, field, formula)
    _node(source, _feature("ObjectModelTableType", "column"), caption="Extract", datatype="table",
          name="[__tableau_internal_object_id__].[Extract]", role="measure", type="quantitative")
    graph = _node(source, _feature(OBJECT_MODEL, "object-graph"))
    table = _node(_node(graph, "objects"), "object", caption="Extract", id="Extract")
    _node(_node(table, "properties", context=""), "relation", relation)


def _format_run(parent, text, *, size=11, color=INK, bold=False):
    return _node(parent, "run", text=text, fontname=FONT, fontsize=str(size), fontcolor=color, bold=str(bold).lower())


def _style(parent, element, options):
    rule = _node(parent, "style-rule", element=element)
    for key, value in options.items():
        _node(rule, "format", attr=key, value=value)


def _instance_name(ref, field):
    if ref.aggregation == "Attribute":
        kind = "nominal"
    elif ref.aggregation != "None":
        kind = "quantitative"
    else:
        kind = _field_type(field)
    suffix = {"nominal": "nk", "ordinal": "ok", "quantitative": "qk"}[kind]
    return _bracket(f"{DERIVATION[ref.aggregation]}:{ref.name}:{suffix}"), kind


def _qualified(chart, ref, fields):
    return f"[{_source(chart.source)}].{_instance_name(ref, fields[ref.name])[0]}"


def _chart_references(chart):
    return tuple(dict.fromkeys((
        *chart.columns, *chart.rows, *chart.detail, *chart.tooltip, *(Ref(name) for name, _ in chart.filters),
        *(ref for ref in (chart.label, chart.color) if ref is not None),
    )))


def _dependencies(parent, extract, calcs, refs, fields):
    dependencies = _node(parent, "datasource-dependencies", datasource=_source(extract.name))
    for field in extract.fields:
        _column(dependencies, field)
    for field, formula in calcs:
        _column(dependencies, field, formula)
    for ref in refs:
        instance, kind = _instance_name(ref, fields[ref.name])
        _node(dependencies, "column-instance", column=_bracket(ref.name), derivation=ref.aggregation,
              name=instance, pivot="key", type=kind)


def _parameter_dependencies(parent, params):
    dependencies = _node(parent, "datasource-dependencies", datasource="Parameters")
    for param in params:
        _parameter(dependencies, param)


def _chart_parameters(calcs, params):
    formulas = " ".join(formula for _, formula in calcs)
    return tuple(param for param in params if f"[Parameters].[{param.name}]" in formulas)


def _worksheet(parent, chart, extract, calcs, params):
    fields = {field.name: field for field in (*extract.fields, *(field for field, _ in calcs))}
    refs = _chart_references(chart)
    chart_params = _chart_parameters(calcs, params)
    worksheet = _node(parent, "worksheet", name=chart.name)
    title = _node(_node(_node(worksheet, "layout-options"), "title"), "formatted-text")
    _format_run(title, chart.name, size=13, bold=True)
    if chart.subtitle:
        _format_run(title, "\n" + chart.subtitle, size=9, color=MUTED)
    table = _node(worksheet, "table")
    view = _node(table, "view")
    sources = _node(view, "datasources")
    _node(sources, "datasource", caption=extract.caption, name=_source(chart.source))
    if chart_params:
        _node(sources, "datasource", name="Parameters")
        _parameter_dependencies(view, chart_params)
    _dependencies(view, extract, calcs, refs, fields)

    filter_columns = []
    for field, member in chart.filters:
        ref = Ref(field)
        qualified = _qualified(chart, ref, fields)
        filter_columns.append(qualified)
        filter_node = _node(view, "filter", {"class": "categorical", "column": qualified})
        _node(filter_node, "groupfilter", function="member", level=_instance_name(ref, fields[field])[0],
              member=_constant(member))
    if chart.sort_by_value:
        _node(view, "computed-sort", column=_qualified(chart, chart.rows[0], fields), direction="DESC",
              using=_qualified(chart, chart.columns[0], fields))
    if chart.category_order:
        sort = _node(view, "manual-sort", column=_qualified(chart, chart.rows[0], fields), direction="ASC")
        dictionary = _node(sort, "dictionary")
        for category in chart.category_order:
            _node(dictionary, "bucket", text=_constant(category))
    if filter_columns:
        slices = _node(view, "slices")
        for name in filter_columns:
            _node(slices, "column", text=name)
    _node(view, "aggregation", value="true")

    table_style = _node(table, "style")
    _style(table_style, "pane", {"background-color": WHITE})
    pane = _node(_node(table, "panes"), "pane", {"selection-relaxation-option": "selection-relaxation-allow"})
    _node(_node(pane, "view"), "breakdown", value="auto")
    _node(pane, "mark", **{"class": chart.mark})
    if chart.mark == "Square":
        _node(pane, "mark-sizing", {"mark-sizing-setting": "marks-scaling-on"})
    encodings = _node(pane, "encodings")
    for channel, channel_refs in (
        ("lod", chart.detail), ("tooltip", chart.tooltip), ("text", (chart.label,) if chart.label else ()),
        ("color", (chart.color,) if chart.color else ()),
    ):
        for ref in channel_refs:
            _node(encodings, channel, column=_qualified(chart, ref, fields))
    tooltip_fields = tuple(dict.fromkeys((*chart.detail, *chart.rows, *chart.columns,
                                          *((chart.label,) if chart.label else ()), *chart.tooltip)))
    if tooltip_fields:
        tooltip = _node(_node(pane, "customized-tooltip"), "formatted-text")
        for index, ref in enumerate(tooltip_fields):
            _format_run(tooltip, ("\n" if index else "") + ref.name + "\t", color=MUTED)
            _format_run(tooltip, f"<{_qualified(chart, ref, fields)}>", bold=True)
    style = _node(pane, "style")
    options = {"mark-color": TEAL if chart.source == "quality" else BLUE}
    if chart.mark == "Circle":
        options.update({"mark-transparency": "165", "size": "0.6"})
    if chart.mark == "Square":
        options["size"] = "1"
    if chart.label:
        options.update({"mark-labels-show": "true", "mark-labels-cull": "false"})
    if chart.mark == "Text" and not chart.rows:
        options["font-size"] = "25"
        options["font-weight"] = "bold"
    _style(style, "mark", options)
    for axis, shelf_name in ((chart.rows, "rows"), (chart.columns, "cols")):
        contents = " / ".join(_qualified(chart, ref, fields) for ref in axis)
        _node(table, shelf_name, text=f"({contents})" if len(axis) > 1 else (contents or None))
    _simple_id(worksheet, "worksheet/" + chart.name)


def _zone(parent, identity, bounds, **attributes):
    xywh = dict(zip(("x", "y", "w", "h"), map(str, bounds), strict=True))
    return _node(parent, "zone", {**xywh, "id": str(identity), **attributes})


def _zone_style(zone, background, margin=0):
    styling = _node(zone, "zone-style")
    for key, value in (("background-color", background), ("border-color", DIVIDER), ("border-style", "none"),
                       ("border-width", "0"), ("margin", str(margin))):
        _node(styling, "format", attr=key, value=value)


def _dashboard(parent, design, all_params):
    dashboard = _node(parent, "dashboard", name=design.name)
    _style(_node(dashboard, "style"), "table", {"background-color": CANVAS})
    _node(dashboard, "size", maxheight="900", maxwidth="1280", minheight="900", minwidth="1280")
    params = tuple(param for param in all_params if param.name in design.parameters)
    if params:
        _node(_node(dashboard, "datasources"), "datasource", name="Parameters")
        _parameter_dependencies(dashboard, params)

    root = _zone(_node(dashboard, "zones"), 1, (0, 0, 100000, 100000), **{"type-v2": "layout-basic"})
    cursor = 2

    def add(bounds, **attrs):
        nonlocal cursor
        next_zone = _zone(root, cursor, bounds, **attrs)
        cursor += 1
        return next_zone

    title = add((0, 0, 100000, 10300), **{"type-v2": "text"})
    title_text = _node(title, "formatted-text")
    _format_run(title_text, design.name, size=24, color=WHITE, bold=True)
    _format_run(title_text, "\n" + design.description, size=11, color="#E1EFF4")
    _zone_style(title, INK, margin=12)

    for location, param in enumerate(params):
        zone = add((2500 + location * 19400, 11150, 18500, 6350),
                   param=f"[Parameters].[{param.name}]", **{"type-v2": "paramctrl", "mode": "compact"})
        _zone_style(zone, WHITE, margin=6)
    zone_ids = {}
    for tile in design.tiles:
        description = tile.chart.name + (". " + tile.chart.subtitle if tile.chart.subtitle else "")
        zone = add(tile.bounds, name=tile.chart.name, **{"show-title": "true", "alt-text": description})
        zone_ids[tile.chart.name] = int(zone.get("id"))
        _zone_style(zone, WHITE, margin=8)
    for bounds, text in design.notes:
        zone = add(bounds, **{"type-v2": "text"})
        _format_run(_node(zone, "formatted-text"), text, color=INK)
        _zone_style(zone, WHITE, margin=10)

    footer = add((2500, 94800, 95000, 4200), **{"type-v2": "text"})
    _format_run(_node(footer, "formatted-text"), "CMS Hospital Cost Reports and Care Compare  ·  Switch views with the dashboard tabs or Window menu",
                size=9, color=MUTED)
    _zone_style(footer, CANVAS, margin=4)
    _zone_style(root, CANVAS, margin=0)
    _simple_id(dashboard, "dashboard/" + design.name)
    return zone_ids


def _filter_action(root, dashboard):
    caption = "Show hospitals in the selected filing state"
    action = _node(_node(root, "actions"), "action", name="[ActionFilterFilingState]", caption=caption)
    _node(action, "activation", type="on-select", **{"auto-clear": "true"})
    _node(action, "source", dashboard=dashboard.name, type="sheet", worksheet="Weighted margin by filing state")
    predicate = quote(f"[{_source('annual')}].[Filing State]", safe="")
    expression = f"tsl:{quote(dashboard.name, safe='')}?{predicate}~s0=<[Filing State]~na>"
    _node(action, "link", {"caption": caption, "delimiter": ",", "escape": "\\", "expression": expression,
                           "include-null": "true", "multi-select": "true", "url-escape": "true"})
    command = _node(action, "command", command="tsc:tsl-filter")
    other_sheets = [tile.chart.name for tile in dashboard.tiles if tile.chart.name != "Hospital financial detail"]
    _node(command, "param", name="exclude", value=",".join(other_sheets))
    _node(command, "param", name="target", value=dashboard.name)


def compile_workbook(extracts, context):
    root = xml.Element("workbook", {"original-version": VERSION, "source-build": SOURCE_BUILD,
                                   "source-platform": "mac", "version": VERSION, "locale": "en_US"},
                       nsmap={"user": USER_NAMESPACE})
    manifest = _node(root, "document-format-change-manifest")
    for flag, gated in NATIVE_FEATURES:
        _node(manifest, _feature(flag, flag) if gated else flag)
    _node(root, "preferences")
    sources = _node(root, "datasources")
    all_calcs = calculations()
    params = parameters(context, extracts)
    p_source = _node(sources, "datasource", hasconnection="false", inline="true", name="Parameters", version=VERSION)
    for param in params:
        _parameter(p_source, param)
    extracts = {table.name: table for table in extracts}
    for name, extract in extracts.items():
        _source_definition(sources, extract, all_calcs.get(name, ()))
    designs = dashboard_design(context)
    _filter_action(root, next(design for design in designs if design.name == "Financial Intelligence"))
    charts = {tile.chart.name: tile.chart for design in designs for tile in design.tiles}
    worksheets = _node(root, "worksheets")
    for chart in charts.values():
        _worksheet(worksheets, chart, extracts[chart.source], all_calcs.get(chart.source, ()), params)
    dashboards = _node(root, "dashboards")
    zone_ids = {design.name: _dashboard(dashboards, design, params) for design in designs}
    windows = _node(root, "windows", **{"saved-dpi-scale-factor": "1", "source-height": "33"})
    for i, design in enumerate(designs):
        window = _node(windows, "window", {"class": "dashboard", "name": design.name, "tab-color": BLUE,
                                          **({"maximized": "true"} if i == 0 else {})})
        viewpoints = _node(window, "viewpoints")
        for tile in design.tiles:
            viewpoint = _node(viewpoints, "viewpoint", name=tile.chart.name)
            fit = "fit-width" if tile.chart.name in ("Hospital financial detail", "Weighted margin by filing state") else "entire-view"
            _node(viewpoint, "zoom", type=fit)
        _node(window, "active", id=str(next(iter(zone_ids[design.name].values()))))
        _simple_id(window, "dashboard_window/" + design.name)
    for chart in charts.values():
        window = _node(windows, "window", {"class": "worksheet", "name": chart.name, "hidden": "true"})
        cards = _node(window, "cards")
        left = _node(_node(cards, "edge", name="left"), "strip", size="160")
        for card in ("pages", "filters", "marks"):
            _node(left, "card", type=card)
        _node(window, "viewpoint")
        _simple_id(window, "worksheet_window/" + chart.name)
    explain = _node(root, _feature("ExplainData_AuthorControls", "explain-data"),
                    {"enabled-for-viewer": "false", "extreme-values-enabled-for-all": "false"})
    _node(_node(explain, "explanation-types"), "explanation-type", type="number-of-records", enabled="false")
    return xml.ElementTree(root)


QUALIFIED = re.compile(r"\[([^\]]+)\]\.\[([^\]]+)\]")


def _resolve_fields(sheet, source_columns):
    dependencies = {}
    for block in sheet.findall(".//datasource-dependencies"):
        name = block.get("datasource")
        if name not in source_columns:
            raise ValueError(f"Unknown datasource dependency {name}")
        names = {field.get("name") for field in block.findall("column")}
        if not names <= source_columns[name]:
            raise ValueError(f"Unregistered column in datasource {name}")
        for instance in block.findall("column-instance"):
            if instance.get("column") not in names:
                raise ValueError(f"Missing physical or calculated field for instance {instance.get('name')}")
            names.add(instance.get("name"))
        dependencies[name] = names
    references = [element.get("column", "") for element in sheet.xpath(".//*[@column]")]
    references += [element.get("using", "") for element in sheet.xpath(".//computed-sort")]
    references += [element.text or "" for element in sheet.xpath(".//rows | .//cols | .//slices/column")]
    references += [element.text or "" for element in sheet.xpath(".//customized-tooltip//run")]
    references += [zone.get("param", "") for zone in sheet.xpath(".//zone[@param]")]
    for value in references:
        for name, instance in QUALIFIED.findall(value):
            if _bracket(instance) not in dependencies.get(name, set()):
                raise ValueError(f"Unresolved field use {value} in {sheet.get('name')}")
    for filter_node in sheet.xpath(".//filter[groupfilter]"):
        match = QUALIFIED.fullmatch(filter_node.get("column"))
        if not match or filter_node.find("groupfilter").get("level") != _bracket(match[2]):
            raise ValueError(f"Unresolved filter level in {sheet.get('name')}")


def _load_schema(xsd):
    # Tableau publishes the main schema without resolving these two imports.
    # Supply the referenced namespaces for the local projection.
    imports = {
        USER_NAMESPACE: '<xs:attributeGroup name="UserAttributes-AG">'
                        '<xs:attribute name="ui-enumeration" type="xs:string"/>'
                        '<xs:attribute name="ui-marker" type="xs:string"/>'
                        '</xs:attributeGroup>',
        XML_NAMESPACE: '<xs:attribute name="base" type="xs:anyURI"/>',
    }
    stubs = {f"urn:phase6-xsd-import:{i}": f'<xs:schema xmlns:xs="{SCHEMA_NAMESPACE}" targetNamespace="{namespace}" '
             'attributeFormDefault="qualified">'
             f'{declaration}</xs:schema>' for i, (namespace, declaration) in enumerate(imports.items())}

    class LocalImports(xml.Resolver):
        def resolve(self, url, public_id, context):
            if url in stubs:
                return self.resolve_string(stubs[url], context)

    parser = xml.XMLParser(resolve_entities=False, no_network=True)
    parser.resolvers.add(LocalImports())
    definition = xml.parse(str(xsd), parser)
    if definition.getroot().get("version") != PUBLIC_SCHEMA_RELEASE:
        raise ValueError(f"Expected Tableau’s {PUBLIC_SCHEMA_RELEASE} workbook schema")
    for i, namespace in enumerate(imports):
        entry = definition.find(f"{{{SCHEMA_NAMESPACE}}}import[@namespace='{namespace}']")
        if entry is not None and entry.get("schemaLocation") is None:
            entry.set("schemaLocation", f"urn:phase6-xsd-import:{i}")
    return xml.XMLSchema(definition)


def _schema_projection(book):
    """Resolve Tableau's legacy feature branches for the published direct-authoring XSD."""
    root = deepcopy(book.getroot())
    enabled = {flag for flag, gated in NATIVE_FEATURES if gated}
    for element in list(root.iter()):
        parent = element.getparent()
        if parent is None or parent.tag == "document-format-change-manifest" or not isinstance(element.tag, str):
            continue
        match = re.fullmatch(r"_\.fcp\.([\w]+)\.(true|false)\.\.\.(.+)", element.tag)
        if match:
            flag, value, name = match.groups()
            if flag not in enabled:
                raise ValueError(f"Unrecognized native Tableau feature branch {flag}")
            if value == "true":
                element.tag = name
            else:
                parent.remove(element)
    return xml.ElementTree(root)


def validate_workbook(book, xsd, extracts):
    """Check the native document and its projection into the published Tableau schema."""
    _load_schema(xsd).assertValid(_schema_projection(book))
    root = book.getroot()
    if (root.get("version") != VERSION or root.find("document-format-change-manifest/ManifestByVersion") is not None
            or root.xpath(".//column-instance[@derivation='Attr']")):
        raise ValueError("Invalid Tableau-authored compatibility mode or aggregation spelling")
    if root.xpath("./worksheets/worksheet/simple-id | ./dashboards/dashboard/simple-id") and root.find(
        "document-format-change-manifest/SheetIdentifierTracking",
    ) is None:
        raise ValueError("Tableau requires SheetIdentifierTracking for native sheet IDs")
    source_columns = {source.get("name"): {col.get("name") for col in source.findall("column")}
                      for source in root.findall("datasources/datasource")}
    expected_extracts = {extract_member(table.name) for table in extracts}
    actual_extracts = {reference.get("dbname") for reference in root.xpath("./datasources//connection[@class='hyper']")}
    if expected_extracts != actual_extracts or any(c.get("class") not in ("federated", "hyper") for c in root.xpath(".//connection")):
        raise ValueError("The workbook must use only its packaged Hyper data files")
    for source in root.findall("datasources/datasource"):
        if source.get("name") == "Parameters":
            continue
        branch = source.find(f"connection/{_feature(OBJECT_MODEL, 'relation')}")
        graph = source.find(f"{_feature(OBJECT_MODEL, 'object-graph')}/objects/object/properties/relation")
        if branch is None or graph is None or branch.attrib != graph.attrib:
            raise ValueError(f"The source physical table and native object graph disagree in {source.get('name')}")
        for column in source.findall("column/calculation"):
            formula = column.get("formula")
            for name, parameter in QUALIFIED.findall(formula):
                if _bracket(parameter) not in source_columns.get(name, set()):
                    raise ValueError(f"Unknown parameter {parameter} in {source.get('name')}")
            local = re.sub(r'"[^"\n]*"', "", QUALIFIED.sub("", formula))
            for field in re.findall(r"\[[^\]]+\]", local):
                if field not in source_columns[source.get("name")]:
                    raise ValueError(f"Unknown calculated-field input {field}")

    sheets = {sheet.get("name"): sheet for sheet in root.findall("worksheets/worksheet")}
    dashboards = {dashboard.get("name"): dashboard for dashboard in root.findall("dashboards/dashboard")}
    for sheet in [*sheets.values(), *dashboards.values()]:
        _resolve_fields(sheet, source_columns)
    for dash in dashboards.values():
        for zone in dash.xpath(".//zone[@name and not(@type-v2)] | .//zone[@type-v2='filter']"):
            if zone.get("name") not in sheets:
                raise ValueError(f"Dashboard references missing worksheet {zone.get('name')}")
    for window in root.findall("windows/window"):
        views = sheets if window.get("class") == "worksheet" else dashboards
        if window.get("name") not in views or any(p.get("name") not in sheets for p in window.findall("viewpoints/viewpoint")):
            raise ValueError("Window references an unknown native sheet")
    for action in root.findall("actions/action"):
        source = action.find("source")
        target = action.find("command/param[@name='target']")
        if (source.get("worksheet") not in sheets or source.get("dashboard") not in dashboards
                or target.get("value") != source.get("dashboard") or action.find("command").get("command") != "tsc:tsl-filter"):
            raise ValueError("A workbook action references an unknown sheet")
        dash = dashboards[target.get("value")]
        targets = {zone.get("name") for zone in dash.xpath(".//zone[@name and not(@type-v2)]")}
        excluded = set(action.find("command/param[@name='exclude']").get("value").split(","))
        if not excluded <= targets or targets - excluded != {"Hospital financial detail"}:
            raise ValueError("The state action must target the hospital detail worksheet only")
    return {"native_workbook_version": VERSION, "public_xsd": PUBLIC_SCHEMA_RELEASE,
            "public_xsd_projection_valid": True, "native_reference_checks_passed": True,
            "dashboards": list(dashboards), "worksheets": list(sheets), "embedded_hyper_members": sorted(actual_extracts),
            "parameters": sorted(source_columns["Parameters"]), "action_count": len(root.findall("actions/action"))}

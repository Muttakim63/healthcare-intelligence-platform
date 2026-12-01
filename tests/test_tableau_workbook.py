"""Synthetic XML fixtures guard the native Tableau structures used in the repair."""

import pandas as pd
from lxml import etree

from src.tableau.datasets import Extract, Field, measure
from src.tableau.layout import FILING_STATE, Chart, Dashboard, Ref, Tile, parameters
from src.tableau.workbook import _filter_action, _schema_projection, _source_definition, _worksheet


def test_native_attribute_tooltip_and_sort_reference_the_same_bound_fields():
    fields = (Field("Synthetic Label"), Field("Synthetic Detail"), measure("Synthetic Value"))
    extract = Extract("test", "Synthetic extract", "One synthetic row", fields, pd.DataFrame([["A", "B", 1]]))
    chart = Chart("Synthetic worksheet", "test", "Bar", columns=(Ref("Synthetic Value", "Sum"),),
                  rows=(Ref("Synthetic Label"),), tooltip=(Ref("Synthetic Detail", "Attribute"),), sort_by_value=True)
    root = etree.Element("worksheets")
    _worksheet(root, chart, extract, (), ())
    instance = root.find(".//column-instance[@column='[Synthetic Detail]']")
    assert instance.get("derivation") == "Attribute"
    assert instance.get("name") == "[attr:Synthetic Detail:nk]"
    assert "<[federated.test].[attr:Synthetic Detail:nk]>" in root.xpath(".//customized-tooltip//run/text()")
    sort = root.find(".//computed-sort")
    assert sort.get("column") == "[federated.test].[none:Synthetic Label:nk]"
    assert sort.get("using") == "[federated.test].[sum:Synthetic Value:qk]"


def test_legacy_hyper_relations_and_object_graph_project_to_the_same_table():
    fields = (Field("Synthetic Label"),)
    extract = Extract("test", "Synthetic extract", "One synthetic row", fields, pd.DataFrame([["A"]]))
    root = etree.Element("workbook")
    _source_definition(etree.SubElement(root, "datasources"), extract, ())
    native = etree.tostring(root)
    projection = _schema_projection(etree.ElementTree(root))
    assert etree.tostring(root) == native
    connection = projection.find("datasources/datasource/connection")
    assert len(connection.findall("relation")) == 1
    graph = projection.find("datasources/datasource/object-graph/objects/object/properties/relation")
    assert graph.attrib == connection.find("relation").attrib


def test_state_action_uses_the_authored_command_and_filters_only_hospital_detail():
    names = ("Weighted margin by filing state", "Other chart", "Hospital financial detail")
    tiles = tuple(Tile(Chart(name, "annual", "Text"), (0, 0, 1, 1)) for name in names)
    root = etree.Element("workbook")
    _filter_action(root, Dashboard("Financial Intelligence", "Synthetic action exercise", tiles))
    action = root.find("actions/action")
    assert action.find("source").get("worksheet") == names[0]
    assert action.find("command").get("command") == "tsc:tsl-filter"
    assert action.find("command/param[@name='target']").get("value") == "Financial Intelligence"
    assert action.find("command/param[@name='exclude']").get("value").split(",") == list(names[:2])
    assert "%5BFiling%20State%5D" in action.find("link").get("expression")


def test_operations_state_selector_offers_only_observed_values_and_reset():
    rows = pd.DataFrame({"Hospital Type": ["Synthetic"] * 4, "Filing State": ["ZZ", "AA", "ZZ", None]})
    fields = (Field("Hospital Type"), Field("Filing State"))
    extract = Extract("annual", "Synthetic extract", "Synthetic records for parameter tests", fields, rows)
    state = next(param for param in parameters({"valid_years": ("2024",), "latest_year": 2024}, (extract,))
                 if param.name == FILING_STATE)
    assert state.values == ("All states", "AA", "ZZ")
    assert state.default == "All states"

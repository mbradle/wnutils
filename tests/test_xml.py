from pathlib import Path

import numpy as np
import pytest
from lxml import etree

import wnutils.multi_xml as wm
import wnutils.xml as wx

XML_FILE = Path(__file__).parent / "data" / "small_network.xml"


def test_fixture_is_valid_libnucnet_input():
    assert wx.validate(XML_FILE) is None
    assert wx.Xml(XML_FILE).get_type() == "libnucnet_input"


@pytest.mark.parametrize("root_name", ["libnucnet_input", "nucnet"])
def test_validation_accepts_nuclide_and_reaction_optional_properties(
    tmp_path, root_name
):
    tree = etree.parse(str(XML_FILE))
    tree.getroot().tag = root_name
    nuclide = tree.find(".//nuclide")
    reaction = tree.find(".//reaction")
    for parent, index in ((nuclide, 2), (reaction, len(reaction) - 1)):
        properties = etree.Element("optional_properties")
        prop = etree.SubElement(
            properties, "property", name="note", tag1="a", tag2="b"
        )
        prop.text = "value"
        parent.insert(index, properties)
    path = tmp_path / "network.xml"
    tree.write(str(path))

    assert wx.validate(path) is None


def test_validation_uses_local_schemas_without_catalog_environment(
    monkeypatch,
):
    monkeypatch.delenv("XML_CATALOG_FILES", raising=False)

    assert wx.validate(XML_FILE) is None


def test_nuclide_data_includes_ground_and_metastable_states():
    nuclides = wx.Xml(XML_FILE).get_nuclide_data()

    assert set(nuclides) == {
        "n",
        "h1",
        "h2",
        "he4",
        "n14",
        "al26g",
        "al26m",
        "si27",
        "fe56",
        "fe57",
    }
    assert nuclides["n14"]["z"] == 7
    assert nuclides["n14"]["n"] == 7
    assert nuclides["al26g"]["state"] == "g"
    assert nuclides["al26m"]["state"] == "m"
    np.testing.assert_allclose(nuclides["al26g"]["t9"], [1, 2, 3])


def test_all_supported_reaction_representations_are_read():
    reactions = wx.Xml(XML_FILE).get_reaction_data()

    assert reactions["al26m -> al26g + gamma"].compute_rate(1.0) == 1.5
    assert reactions["n + fe56 -> fe57 + gamma"].compute_rate(1.0) > 0
    assert reactions["h1 + al26g -> si27 + gamma"].compute_rate(1.0) > 0

    user_reaction = reactions["h1 + al26m -> si27 + gamma"]
    rate = user_reaction.compute_rate(
        2.0, {"fixture user rate": lambda reaction, t9: t9 + 1}
    )
    assert rate == 3.0


def test_rate_table_accepts_real_number_scalars():
    reaction = wx.Xml(XML_FILE).get_reaction_data()["n + fe56 -> fe57 + gamma"]
    expected = reaction.compute_rate(1.0)

    assert reaction.compute_rate(1) == expected
    assert reaction.compute_rate(np.int64(1)) == expected


def test_reaction_rate_errors_raise_exceptions():
    user_reaction = wx.Xml(XML_FILE).get_reaction_data()[
        "h1 + al26m -> si27 + gamma"
    ]
    with pytest.raises(KeyError, match="fixture user rate"):
        user_reaction.compute_rate(1.0)

    reaction = wx.Reaction()
    reaction.data = {"type": "unsupported"}
    with pytest.raises(ValueError, match="Unsupported reaction type"):
        reaction.compute_rate(1.0)


def test_invalid_xml_queries_raise_exceptions():
    xml = wx.Xml(XML_FILE)

    with pytest.raises(ValueError, match="between one and three"):
        xml.get_properties([("name", "tag1", "tag2", "tag3")])
    with pytest.raises(KeyError, match="missing"):
        xml.get_properties(["missing"])
    with pytest.raises(ValueError, match="exactly one zone"):
        xml.get_all_properties_for_zone("")
    with pytest.raises(ValueError, match="nucleon"):
        xml.get_abundances_vs_nucleon_number("invalid")


def test_invalid_new_xml_operations_raise_exceptions():
    with pytest.raises(ValueError, match="Invalid XML type"):
        wx.New_Xml("invalid")

    with pytest.raises(ValueError, match="nuclear_data"):
        wx.New_Xml("zone_data").set_nuclide_data({})
    with pytest.raises(ValueError, match="reaction_data"):
        wx.New_Xml("nuclear_data").set_reaction_data({})
    with pytest.raises(ValueError, match="zone_data"):
        wx.New_Xml("nuclear_data").set_zone_data({})


def test_invalid_xml_plot_parameters_raise_exceptions():
    xml = wx.Xml(XML_FILE)
    with pytest.raises(ValueError, match="number of species"):
        xml.plot_mass_fractions_vs_property(
            "time", ["h1"], plotParams=[{}, {}]
        )

    multi_xml = wm.Multi_Xml([XML_FILE, XML_FILE])
    with pytest.raises(ValueError, match="number of plots"):
        multi_xml.plot_property_vs_property("time", "t9", plotParams=[{}])


def test_zone_properties_mass_fractions_and_abundances():
    xml = wx.Xml(XML_FILE)

    properties = xml.get_properties(["time", ("rate scale", "weak")])
    assert properties["time"] == ["0.0", "1.0", "2.0"]
    assert properties[("rate scale", "weak")] == ["1.0", "1.2", "1.4"]

    mass_fractions = xml.get_mass_fractions(["h1", "he4", "al26m"])
    np.testing.assert_allclose(mass_fractions["h1"], [0.5, 0.2, 0.1])
    np.testing.assert_allclose(mass_fractions["he4"], [0.25, 0.2, 0.1])
    np.testing.assert_allclose(mass_fractions["al26m"], [0.1, 0.05, 0.1])

    abundances = xml.get_all_abundances_in_zones()
    assert abundances.shape == (3, 27, 32)
    np.testing.assert_allclose(abundances[:, 1, 0], [0.5, 0.2, 0.1])
    np.testing.assert_allclose(
        abundances[:, 13, 13],
        [(0.15 + 0.1) / 26, (0.1 + 0.05) / 26, (0.2 + 0.1) / 26],
    )


def test_new_xml_round_trip_preserves_both_al26_states(tmp_path):
    source = wx.Xml(XML_FILE)
    output = tmp_path / "round_trip.xml"
    new_xml = wx.New_Xml("libnucnet_input")
    new_xml.set_nuclide_data(source.get_nuclide_data())
    new_xml.set_reaction_data(source.get_reaction_data())
    new_xml.set_zone_data(source.get_zone_data())
    new_xml.write(output)

    result = wx.Xml(output)
    nuclides = result.get_nuclide_data()
    assert nuclides["al26g"]["state"] == "g"
    assert nuclides["al26m"]["state"] == "m"
    assert set(result.get_reaction_data()) == set(source.get_reaction_data())
    assert result.get_zone_data().keys() == source.get_zone_data().keys()


def test_new_xml_rejects_over_tagged_properties():
    zones = {
        "0": {
            "properties": {("name", "tag1", "tag2", "tag3"): "value"},
            "mass fractions": {},
        }
    }
    with pytest.raises(ValueError, match="between one and three"):
        wx.New_Xml("zone_data").set_zone_data(zones)

    reaction = wx.Reaction()
    reaction.data = {
        "type": "user_rate",
        "key": "fixture",
        ("name", "tag1", "tag2", "tag3"): "value",
    }
    with pytest.raises(ValueError, match="between one and three"):
        wx.New_Xml("reaction_data").set_reaction_data({"fixture": reaction})


@pytest.mark.parametrize(
    "table_type", ["plain_rate_table", "starlib_rate_table"]
)
def test_new_rate_tables_and_optional_properties_round_trip(
    tmp_path, table_type
):
    source = wx.Xml(XML_FILE)
    nuclides = source.get_nuclide_data()
    nuclides["al26g"]["optional_properties"] = {("note", None, "b"): "ground"}
    nuclides["al26m"]["optional_properties"] = {"note": "excited"}
    reaction = wx.Reaction()
    reaction.reactants = ["h1"]
    reaction.products = ["h2"]
    reaction.optional_properties = {("note", "", "b"): "reaction"}
    reaction.data = {"type": table_type, "t9": [2.0, 1.0], "rate": [4.0, 0.0]}
    if table_type == "starlib_rate_table":
        reaction.data["factor_uncertainty"] = [2.0, 1.0]
    output = tmp_path / "network.xml"
    writer = wx.New_Xml("nucnet")
    writer.set_nuclide_data(nuclides)
    writer.set_reaction_data({"reaction": reaction})
    writer.set_zone_data(source.get_zone_data())
    writer.write(output)
    wx.validate(output)
    result = wx.Xml(output)
    assert result.get_nuclide_data()["al26g"]["optional_properties"] == {
        ("note", None, "b"): "ground"
    }
    assert result.get_nuclide_data()["al26m"]["optional_properties"] == {
        "note": "excited"
    }
    restored = next(iter(result.get_reaction_data().values()))
    assert restored.optional_properties == reaction.optional_properties
    np.testing.assert_array_equal(restored.data["t9"], [1.0, 2.0])
    assert restored.compute_rate(1.0) == 0.0
    assert restored.compute_rate(2.0) == 4.0
    if table_type == "starlib_rate_table":
        assert restored.compute_rate(1.5) == 2.0
        np.testing.assert_array_equal(
            restored.data["factor_uncertainty"], [1.0, 2.0]
        )


def test_legacy_rate_table_matches_network_endpoint_and_spline_behavior():
    reaction = wx.Reaction()
    reaction.data = {
        "type": "rate_table",
        "t9": np.array([1.0, 2.0, 3.0]),
        "rate": np.array([1.0, 10.0, 100.0]),
        "sef": np.array([2.0, 2.0, 2.0]),
    }
    assert reaction.compute_rate(1.0) == 1.0
    assert reaction.compute_rate(3.0) == 100.0
    assert reaction.compute_rate(2.0) == pytest.approx(20.0)


def test_starlib_variation_and_policies():
    reaction = wx.Reaction()
    reaction.data = {
        "type": "starlib_rate_table",
        "t9": np.array([1.0, 2.0, 3.0, 4.0]),
        "rate": np.array([0.0, 0.0, 4.0, 16.0]),
        "factor_uncertainty": np.array([1.0, 1.0, 2.0, 8.0]),
    }
    assert reaction.compute_rate(3.5) == pytest.approx(8.0)
    assert reaction.starlib_factor_uncertainty(3.5) == pytest.approx(4.0)
    np.testing.assert_allclose(
        reaction.compute_rate([3.0, 3.5], variation=1), [8.0, 32.0]
    )
    assert reaction.compute_rate(3.5, variation=-1) == pytest.approx(2.0)
    assert reaction.compute_rate(2.5) == pytest.approx(2.0)
    assert reaction.compute_rate(1.5, variation=1) == 0.0
    with pytest.raises(ValueError, match="zero-to-positive"):
        reaction.compute_rate(2.5, zero_policy="error")
    with pytest.raises(ValueError, match="uncertainty"):
        reaction.compute_rate(2.5, variation=1)
    with pytest.raises(ValueError, match="uncertainty"):
        reaction.starlib_factor_uncertainty(1.0)
    with pytest.raises(ValueError, match="uncertainty"):
        reaction.starlib_factor_uncertainty(2.5)
    assert reaction.compute_rate(5.0, variation=1) == pytest.approx(128.0)
    assert reaction.compute_rate(5.0, endpoint_policy="zero") == 0.0
    with pytest.raises(ValueError, match="outside"):
        reaction.compute_rate(5.0, endpoint_policy="error")
    with pytest.raises(ValueError, match="uncertainty"):
        reaction.starlib_factor_uncertainty(5.0, endpoint_policy="zero")
    for kwargs in (
        {"variation": float("nan")},
        {"zero_policy": "bad"},
        {"endpoint_policy": "bad"},
    ):
        with pytest.raises(ValueError):
            reaction.compute_rate(3.0, **kwargs)
    reaction.data["rate"][-1] = 1.0e300
    with pytest.raises(OverflowError):
        reaction.compute_rate(4.0, variation=1000.0)

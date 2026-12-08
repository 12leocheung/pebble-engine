"""Visual scripting: graph execution, variables and safety limits."""

from __future__ import annotations

from pebble.components import VisualScript
from pebble.runtime import Runtime
from pebble.scene import Scene
from pebble.vscript import GraphRunner, new_graph


def _make_object(scene):
    obj = scene.create_object("Runner")
    return obj.add_component(VisualScript)


def test_global_variable_change_on_start(qapp):
    scene = Scene("VScript")
    component = _make_object(scene)
    component.graph = {
        "format": "pebble.graph/1",
        "nodes": [
            {"id": "start", "type": "event_start", "x": 0, "y": 0, "props": {}},
            {"id": "set", "type": "var_change", "x": 200, "y": 0,
             "props": {"name": "score", "scope": "global"}},
        ],
        "edges": [
            {"from": "start", "from_port": "then", "to": "set", "to_port": "in"},
        ],
        "variables": {},
    }
    runtime = Runtime(scene, None, (320, 180))
    runtime.start()
    assert runtime.variables.get("score") == 1.0
    runtime.tick(1 / 60)
    assert runtime.variables.get("score") == 1.0  # start fired only once
    assert not runtime.errors


def test_self_variable_is_per_graph(qapp):
    scene = Scene("SelfScope")
    first = _make_object(scene)
    second = _make_object(scene)
    second.transform.position = (1, 0)
    for component in (first, second):
        component.graph = {
            "format": "pebble.graph/1",
            "nodes": [
                {"id": "start", "type": "event_start", "x": 0, "y": 0, "props": {}},
                {"id": "bump", "type": "var_change", "x": 200, "y": 0,
                 "props": {"name": "lives", "scope": "self"}},
            ],
            "edges": [{"from": "start", "from_port": "then", "to": "bump", "to_port": "in"}],
            "variables": {},
        }
    runtime = Runtime(scene, None, (320, 180))
    runtime.start()
    assert "lives" not in runtime.variables
    assert first.runner.vars.get("lives") == 1.0
    assert second.runner.vars.get("lives") == 1.0


def test_math_and_text_nodes(qapp):
    scene = Scene("Data")
    component = _make_object(scene)
    component.graph = {
        "format": "pebble.graph/1",
        "nodes": [
            {"id": "start", "type": "event_start", "x": 0, "y": 0, "props": {}},
            {"id": "a", "type": "value_string", "x": 40, "y": 120,
             "props": {"value": "Score: "}},
            {"id": "b", "type": "value_string", "x": 40, "y": 220,
             "props": {"value": "7"}},
            {"id": "join", "type": "text_join", "x": 220, "y": 120,
             "props": {}},
            {"id": "set", "type": "var_set", "x": 420, "y": 0,
             "props": {"name": "label", "scope": "global"}},
        ],
        "edges": [
            {"from": "start", "from_port": "then", "to": "set", "to_port": "in"},
            {"from": "a", "from_port": "value", "to": "join", "to_port": "a"},
            {"from": "b", "from_port": "value", "to": "join", "to_port": "b"},
            {"from": "join", "from_port": "result", "to": "set", "to_port": "value"},
        ],
        "variables": {},
    }
    runtime = Runtime(scene, None, (320, 180))
    runtime.start()
    assert runtime.variables.get("label") == "Score: 7"


def test_unknown_nodes_do_not_crash(qapp):
    scene = Scene("Unknown")
    component = _make_object(scene)
    component.graph = {
        "format": "pebble.graph/1",
        "nodes": [{"id": "x", "type": "does_not_exist", "x": 0, "y": 0}],
        "edges": [],
        "variables": {},
    }
    runtime = Runtime(scene, None, (320, 180))
    runtime.start()
    runtime.tick(1 / 60)
    assert not runtime.errors


def test_branch_uses_condition(qapp):
    scene = Scene("Branch")
    component = _make_object(scene)
    component.graph = {
        "format": "pebble.graph/1",
        "nodes": [
            {"id": "start", "type": "event_start", "x": 0, "y": 0, "props": {}},
            {"id": "branch", "type": "flow_branch", "x": 180, "y": 0,
             "props": {}},
            {"id": "yes", "type": "var_change", "x": 360, "y": -60,
             "props": {"name": "yes", "scope": "global"}},
            {"id": "no", "type": "var_change", "x": 360, "y": 60,
             "props": {"name": "no", "scope": "global"}},
        ],
        "edges": [
            {"from": "start", "from_port": "then", "to": "branch", "to_port": "in"},
            {"from": "branch", "from_port": "false", "to": "yes", "to_port": "in"},
            {"from": "branch", "from_port": "true", "to": "no", "to_port": "in"},
        ],
        "variables": {},
    }
    # Default condition is False, so the "false" path should fire.
    runtime = Runtime(scene, None, (320, 180))
    runtime.start()
    assert runtime.variables.get("yes") == 1.0
    assert "no" not in runtime.variables

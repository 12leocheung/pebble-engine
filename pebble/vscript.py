"""Visual scripting: a typed node graph with flow and data ports.

The node library is the single source of truth shared by the runtime and the
graph editor, so every node you can drag onto the canvas is guaranteed to
work at play time.

Graphs are plain JSON::

    {
      "format": "pebble.graph/1",
      "nodes": [{"id": "n1", "type": "event_start", "x": 40, "y": 60, "props": {}}],
      "edges": [{"from": "n1", "from_port": "then", "to": "n2", "to_port": "in"}],
      "variables": {"score": 0}
    }

Execution is event driven: event nodes start a flow, flow nodes decide where
execution continues, and data ports are evaluated lazily.  Data links form a
DAG evaluated per event, with cycle guards and an operation budget so a bad
graph can never freeze the editor.
"""

from __future__ import annotations

import copy
import math
import random
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .math2d import Color, Vec2, clamp
from .scene import Property

__all__ = [
    "Port", "NodeDef", "NODE_DEFS", "get_node_def", "node_categories",
    "GraphRunner", "KIND_COLORS", "new_graph", "default_props",
]

FLOW = "flow"
NUMBER = "number"
VEC2 = "vec2"
BOOL = "bool"
STRING = "string"
OBJECT = "object"
COLOR = "color"
ANY = "any"

KIND_COLORS = {
    FLOW: "#eef4ff",
    NUMBER: "#7dd3fc",
    VEC2: "#86efac",
    BOOL: "#fca5a5",
    STRING: "#fcd34d",
    OBJECT: "#c4b5fd",
    COLOR: "#f9a8d4",
    ANY: "#cbd5e1",
}

CATEGORY_COLORS = {
    "Events": "#ef8a5b",
    "Flow": "#d9b45b",
    "Actions": "#5aa9e6",
    "Values": "#63c9a8",
    "Math": "#7bc4a4",
    "Logic": "#9b8cf0",
    "Objects": "#c39bf0",
    "Input": "#ef8aa8",
    "Physics": "#8ab4ef",
    "Time": "#6fc9d6",
    "Variables": "#e6b45e",
}


@dataclass
class Port:
    name: str
    kind: str = NUMBER
    label: str = ""
    default: Any = None
    tooltip: str = ""

    def __post_init__(self):
        if not self.label:
            self.label = self.name.replace("_", " ").title()


@dataclass
class NodeDef:
    type: str
    title: str
    category: str
    inputs: List[Port] = field(default_factory=list)
    outputs: List[Port] = field(default_factory=list)
    flow_in: bool = True
    flow_out: List[str] = field(default_factory=lambda: ["then"])
    props: List[Property] = field(default_factory=list)
    exec_fn: Any = None
    eval_fn: Any = None
    is_event: bool = False
    description: str = ""
    keywords: str = ""

    @property
    def color(self) -> str:
        return CATEGORY_COLORS.get(self.category, "#8a99ad")

    def has_flow(self) -> bool:
        return self.flow_in or bool(self.flow_out)


NODE_DEFS: Dict[str, NodeDef] = {}


def nd(
    type_name: str,
    title: str,
    category: str,
    inputs: Optional[List[Port]] = None,
    outputs: Optional[List[Port]] = None,
    flow_in: bool = True,
    flow_out: Optional[List[str]] = None,
    props: Optional[List[Property]] = None,
    exec_fn=None,
    eval_fn=None,
    is_event: bool = False,
    description: str = "",
) -> NodeDef:
    if flow_out is None:
        flow_out = ["then"] if flow_in else (["then"] if is_event else [])
    definition = NodeDef(
        type=type_name,
        title=title,
        category=category,
        inputs=inputs or [],
        outputs=outputs or [],
        flow_in=flow_in if not is_event else False,
        flow_out=list(flow_out),
        props=props or [],
        exec_fn=exec_fn,
        eval_fn=eval_fn,
        is_event=is_event,
        description=description,
        keywords=f"{title} {type_name} {category}".lower(),
    )
    NODE_DEFS[type_name] = definition
    return definition


def get_node_def(type_name: str) -> Optional[NodeDef]:
    return NODE_DEFS.get(type_name)


def node_categories() -> Dict[str, List[NodeDef]]:
    groups: Dict[str, List[NodeDef]] = {}
    for definition in NODE_DEFS.values():
        groups.setdefault(definition.category, []).append(definition)
    for items in groups.values():
        items.sort(key=lambda d: d.title)
    return groups


def default_props(type_name: str) -> Dict[str, Any]:
    definition = get_node_def(type_name)
    if definition is None:
        return {}
    return {prop.name: copy.deepcopy(prop.default) for prop in definition.props}


def new_graph() -> dict:
    return {"format": "pebble.graph/1", "nodes": [], "edges": [], "variables": {}}


# ---------------------------------------------------------------------------
# Coercion helpers
# ---------------------------------------------------------------------------

def to_number(value) -> float:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, Vec2):
        return value.length()
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return 0.0
    return 0.0


def to_vec2(value) -> Vec2:
    if isinstance(value, Vec2):
        return value.copy()
    if isinstance(value, (int, float)):
        return Vec2(float(value), float(value))
    return Vec2()


def to_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, Vec2):
        return value.length_squared() > 0
    if value is None:
        return False
    if isinstance(value, str):
        return value.strip().lower() not in ("", "0", "false", "no")
    return True


def to_str(value) -> str:
    if isinstance(value, float):
        return f"{value:g}"
    if isinstance(value, Vec2):
        return f"{value.x:g}, {value.y:g}"
    if isinstance(value, Color):
        return value.to_hex()
    if value is None:
        return ""
    return str(value)


def _default_for_kind(kind: str):
    if kind == NUMBER:
        return 0.0
    if kind == VEC2:
        return Vec2()
    if kind == BOOL:
        return False
    if kind == STRING:
        return ""
    if kind == COLOR:
        return Color.white()
    return None


def _prop(node: dict, name: str, default=None):
    props = node.get("props") or {}
    if name in props:
        return props[name]
    definition = get_node_def(str(node.get("type")))
    if definition is not None:
        for prop in definition.props:
            if prop.name == name:
                return prop.default
    return default


def _target(inputs: dict, runner) -> Any:
    value = inputs.get("target")
    if value is None:
        return runner.obj
    return value


def _var_store(runner, node: dict) -> dict:
    scope = str(_prop(node, "scope", "self"))
    if scope == "global":
        return runner.runtime.variables
    return runner.vars


_VAR_SCOPE_PROP = Property("scope", "enum", "self", "Scope", options=["self", "global"])


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------

nd("event_start", "On Start", "Events", is_event=True, flow_out=["then"],
   description="Runs once when play mode begins.")
nd("event_update", "On Update", "Events", is_event=True, flow_out=["then"],
   outputs=[Port("delta", NUMBER, "Delta Time")],
   description="Runs every frame.")
nd("event_key_down", "On Key Pressed", "Events", is_event=True, flow_out=["then"],
   props=[Property("key", "str", "space", "Key")],
   description="Runs on the frame a key goes down.")
nd("event_key", "While Key Held", "Events", is_event=True, flow_out=["then"],
   props=[Property("key", "str", "space", "Key")],
   description="Runs every frame while a key is held.")
nd("event_timer", "Every N Seconds", "Events", is_event=True, flow_out=["then"],
   props=[
       Property("interval", "float", 1.0, "Interval", min=0.02, max=3600.0, step=0.1),
       Property("start_immediately", "bool", False, "Fire Immediately"),
   ],
   outputs=[Port("tick", NUMBER, "Ticks")],
   description="Runs on a repeating timer.")
nd("event_collision_enter", "On Collision Enter", "Events", is_event=True, flow_out=["then"],
   props=[Property("filter_tag", "str", "", "Only Tag (optional)")],
   outputs=[Port("other", OBJECT, "Other"), Port("normal", VEC2, "Normal"), Port("point", VEC2, "Point")],
   description="Runs when a solid collision begins.")
nd("event_collision_exit", "On Collision Exit", "Events", is_event=True, flow_out=["then"],
   props=[Property("filter_tag", "str", "", "Only Tag (optional)")],
   outputs=[Port("other", OBJECT, "Other")])
nd("event_trigger_enter", "On Trigger Enter", "Events", is_event=True, flow_out=["then"],
   props=[Property("filter_tag", "str", "", "Only Tag (optional)")],
   outputs=[Port("other", OBJECT, "Other")],
   description="Runs when an object enters a trigger collider.")
nd("event_trigger_exit", "On Trigger Exit", "Events", is_event=True, flow_out=["then"],
   props=[Property("filter_tag", "str", "", "Only Tag (optional)")],
   outputs=[Port("other", OBJECT, "Other")])
nd("event_ui_click", "On UI Click", "Events", is_event=True, flow_out=["then"],
   description="Runs when a UI Button on this object is clicked.")


def _event_payload(runner, port: str):
    value = runner.event_payload.get(port)
    if port == "delta":
        return runner.runtime.time.delta_time if runner.runtime else 0.0
    if port == "tick":
        return value if value is not None else 0.0
    return value


# ---------------------------------------------------------------------------
# Flow nodes
# ---------------------------------------------------------------------------

def _exec_branch(runner, node, inputs):
    return "true" if to_bool(inputs.get("condition", False)) else "false"


nd("flow_branch", "Branch", "Flow", flow_in=True, flow_out=["true", "false"],
   inputs=[Port("condition", BOOL, "Condition", False)],
   exec_fn=_exec_branch,
   description="Chooses one of two paths based on a condition.")


def _exec_sequence(runner, node, inputs):
    runner.run_port(node["id"], "a")
    runner.run_port(node["id"], "b")
    return None


nd("flow_sequence", "Sequence", "Flow", flow_out=["a", "b"],
   exec_fn=_exec_sequence,
   description="Runs two chains in order.")


def _exec_do_once(runner, node, inputs):
    key = str(node.get("id"))
    if key in runner.do_once:
        return None
    runner.do_once.add(key)
    return "then"


nd("flow_do_once", "Do Once", "Flow", exec_fn=_exec_do_once,
   description="Allows the chain to run a single time.")


def _exec_delay(runner, node, inputs):
    seconds = max(0.0, to_number(inputs.get("seconds", 0.0)))
    node_id = str(node.get("id"))

    def resume():
        if runner.alive():
            runner.run_port(node_id, "then")

    runner.runtime.schedule(seconds, resume)
    return None


nd("flow_delay", "Delay", "Flow",
   inputs=[Port("seconds", NUMBER, "Seconds", 1.0)],
   exec_fn=_exec_delay,
   description="Continues the chain after a delay.")


def _exec_repeat(runner, node, inputs):
    total = int(max(0, min(1000, to_number(inputs.get("times", 3)))))
    for _ in range(total):
        if runner.budget <= 0:
            break
        runner.run_port(node["id"], "then")
    return None


nd("flow_repeat", "Repeat", "Flow",
   inputs=[Port("times", NUMBER, "Times", 3.0)],
   exec_fn=_exec_repeat,
   description="Runs the next chain N times immediately.")


def _exec_flip_flop(runner, node, inputs):
    key = str(node.get("id"))
    runner.flip_flop[key] = not runner.flip_flop.get(key, False)
    return "a" if runner.flip_flop[key] else "b"


nd("flow_flip_flop", "Flip Flop", "Flow", flow_out=["a", "b"],
   exec_fn=_exec_flip_flop,
   description="Alternates between two chains each time it runs.")


def _exec_stop(runner, node, inputs):
    runner.stop_requested = True
    return None


nd("flow_stop", "Stop", "Flow", flow_out=[],
   exec_fn=_exec_stop, description="Stops executing this chain.")


# ---------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------

def _exec_print(runner, node, inputs):
    runner.runtime.log(to_str(inputs.get("message", "")))
    return "then"


nd("action_print", "Print", "Actions",
   inputs=[Port("message", ANY, "Message", "Hello")],
   exec_fn=_exec_print, description="Prints a message to the Console.")


def _exec_set_position(runner, node, inputs):
    target = _target(inputs, runner)
    if target is not None:
        target.transform.world_position = to_vec2(inputs.get("position", Vec2()))
    return "then"


nd("action_set_position", "Set Position", "Actions",
   inputs=[Port("target", OBJECT, "Target"), Port("position", VEC2, "Position", Vec2(0, 0))],
   exec_fn=_exec_set_position)


def _exec_translate(runner, node, inputs):
    target = _target(inputs, runner)
    if target is not None:
        target.transform.world_position = (
            target.transform.world_position + to_vec2(inputs.get("delta", Vec2()))
        )
    return "then"


nd("action_translate", "Translate By", "Actions",
   inputs=[Port("target", OBJECT, "Target"), Port("delta", VEC2, "Delta", Vec2(0, 0))],
   exec_fn=_exec_translate)


def _exec_set_rotation(runner, node, inputs):
    target = _target(inputs, runner)
    if target is not None:
        target.transform.world_rotation = to_number(inputs.get("degrees", 0.0))
    return "then"


nd("action_set_rotation", "Set Rotation", "Actions",
   inputs=[Port("target", OBJECT, "Target"), Port("degrees", NUMBER, "Degrees", 0.0)],
   exec_fn=_exec_set_rotation)


def _exec_rotate(runner, node, inputs):
    target = _target(inputs, runner)
    if target is not None:
        target.transform.world_rotation = (
            target.transform.world_rotation + to_number(inputs.get("degrees", 0.0))
        )
    return "then"


nd("action_rotate", "Rotate By", "Actions",
   inputs=[Port("target", OBJECT, "Target"), Port("degrees", NUMBER, "Degrees", 15.0)],
   exec_fn=_exec_rotate)


def _exec_set_scale(runner, node, inputs):
    target = _target(inputs, runner)
    if target is not None:
        target.transform.scale = to_vec2(inputs.get("scale", Vec2(1, 1)))
    return "then"


nd("action_set_scale", "Set Scale", "Actions",
   inputs=[Port("target", OBJECT, "Target"), Port("scale", VEC2, "Scale", Vec2(1, 1))],
   exec_fn=_exec_set_scale)


def _exec_set_velocity(runner, node, inputs):
    from .physics import RigidBody

    target = _target(inputs, runner)
    if target is not None:
        body = target.get_component(RigidBody)
        if body is not None:
            body.velocity = to_vec2(inputs.get("velocity", Vec2()))
    return "then"


nd("action_set_velocity", "Set Velocity", "Actions",
   inputs=[Port("target", OBJECT, "Target"), Port("velocity", VEC2, "Velocity", Vec2(0, 0))],
   exec_fn=_exec_set_velocity)


def _exec_add_impulse(runner, node, inputs):
    from .physics import RigidBody

    target = _target(inputs, runner)
    if target is not None:
        body = target.get_component(RigidBody)
        if body is not None:
            body.apply_impulse(to_vec2(inputs.get("impulse", Vec2())))
    return "then"


nd("action_add_impulse", "Add Impulse", "Actions",
   inputs=[Port("target", OBJECT, "Target"), Port("impulse", VEC2, "Impulse", Vec2(0, -300))],
   exec_fn=_exec_add_impulse)


def _exec_spawn(runner, node, inputs):
    prefab = str(_prop(node, "prefab", ""))
    position = to_vec2(inputs.get("position", Vec2()))
    spawned = runner.runtime.spawn_prefab(prefab, position)
    runner.set_outputs(node, {"spawned": spawned})
    return "then"


nd("action_spawn", "Spawn Prefab", "Actions",
   props=[Property("prefab", "asset", "", "Prefab", asset_type="prefab")],
   inputs=[Port("position", VEC2, "Position", Vec2(0, 0))],
   outputs=[Port("spawned", OBJECT, "Spawned")],
   exec_fn=_exec_spawn, description="Instantiates a prefab asset in the scene.")


def _exec_destroy(runner, node, inputs):
    target = _target(inputs, runner)
    if target is not None:
        target.destroy()
    return "then"


nd("action_destroy", "Destroy", "Actions",
   inputs=[Port("target", OBJECT, "Target")],
   exec_fn=_exec_destroy)


def _exec_set_active(runner, node, inputs):
    target = _target(inputs, runner)
    if target is not None:
        target.active = to_bool(inputs.get("active", True))
    return "then"


nd("action_set_active", "Set Active", "Actions",
   inputs=[Port("target", OBJECT, "Target"), Port("active", BOOL, "Active", True)],
   exec_fn=_exec_set_active)


def _exec_play_sound(runner, node, inputs):
    clip = str(_prop(node, "clip", ""))
    volume = to_number(_prop(node, "volume", 1.0))
    runner.runtime.audio.play(clip, volume, False)
    return "then"


nd("action_play_sound", "Play Sound", "Actions",
   props=[
       Property("clip", "asset", "", "Clip", asset_type="audio"),
       Property("volume", "float", 1.0, "Volume", min=0.0, max=1.0, step=0.05),
   ],
   exec_fn=_exec_play_sound)


def _exec_play_animation(runner, node, inputs):
    from .components import SpriteAnimator

    target = _target(inputs, runner)
    if target is not None:
        animator = target.get_component(SpriteAnimator)
        if animator is not None:
            animator.play(str(_prop(node, "clip", "Idle")), restart=True)
    return "then"


nd("action_play_animation", "Play Animation", "Actions",
   props=[Property("clip", "str", "Idle", "Clip")],
   inputs=[Port("target", OBJECT, "Target")],
   exec_fn=_exec_play_animation)


def _exec_set_text(runner, node, inputs):
    from .components import TextRenderer
    from .ui import UIText

    target = _target(inputs, runner)
    if target is not None:
        text = to_str(inputs.get("text", ""))
        renderer = target.get_component(TextRenderer)
        if renderer is not None:
            renderer.text = text
        ui_text = target.get_component(UIText)
        if ui_text is not None:
            ui_text.text = text
    return "then"


nd("action_set_text", "Set Text", "Actions",
   inputs=[Port("target", OBJECT, "Target"), Port("text", ANY, "Text", "")],
   exec_fn=_exec_set_text)


def _exec_set_color(runner, node, inputs):
    target = _target(inputs, runner)
    color = inputs.get("color", Color.white())
    if target is not None and isinstance(color, Color):
        for comp in target.components:
            if hasattr(comp, "color"):
                comp.color = color.copy()
    return "then"


nd("action_set_color", "Set Color", "Actions",
   inputs=[Port("target", OBJECT, "Target"), Port("color", COLOR, "Color", Color.white())],
   exec_fn=_exec_set_color)


def _exec_look_at(runner, node, inputs):
    target = _target(inputs, runner)
    if target is not None:
        point = to_vec2(inputs.get("point", Vec2()))
        direction = point - target.transform.world_position
        target.transform.world_rotation = direction.angle_deg()
    return "then"


nd("action_look_at", "Look At", "Actions",
   inputs=[Port("target", OBJECT, "Target"), Port("point", VEC2, "Point", Vec2(0, 0))],
   exec_fn=_exec_look_at)


def _exec_load_scene(runner, node, inputs):
    scene_path = str(_prop(node, "scene", ""))
    if scene_path:
        runner.runtime.request_scene(scene_path)
    return "then"


nd("action_load_scene", "Load Scene", "Actions",
   props=[Property("scene", "asset", "", "Scene", asset_type="scene")],
   exec_fn=_exec_load_scene)


def _exec_shake(runner, node, inputs):
    camera = runner.scene.camera()
    if camera is not None:
        camera.shake(to_number(inputs.get("strength", 0.3)), to_number(inputs.get("duration", 0.3)))
    return "then"


nd("action_shake_camera", "Shake Camera", "Actions",
   inputs=[Port("strength", NUMBER, "Strength", 0.3), Port("duration", NUMBER, "Duration", 0.3)],
   exec_fn=_exec_shake)


def _exec_quit(runner, node, inputs):
    runner.runtime.quit()
    return None


nd("action_quit", "Quit Game", "Actions", exec_fn=_exec_quit)


# ---------------------------------------------------------------------------
# Values
# ---------------------------------------------------------------------------

def _eval_number(runner, node, inputs):
    return {"value": float(_prop(node, "value", 0.0))}


nd("value_number", "Number", "Values", flow_in=False, flow_out=[],
   outputs=[Port("value", NUMBER, "Value")], props=[Property("value", "float", 1.0, "Value", step=0.1)],
   eval_fn=_eval_number, description="A constant number.")


def _eval_vec2(runner, node, inputs):
    return {"value": Vec2(float(_prop(node, "x", 0.0)), float(_prop(node, "y", 0.0)))}


nd("value_vec2", "Vector 2", "Values", flow_in=False, flow_out=[],
   outputs=[Port("value", VEC2, "Value")],
   props=[Property("x", "float", 0.0, "X", step=0.1), Property("y", "float", 0.0, "Y", step=0.1)],
   eval_fn=_eval_vec2)


def _eval_string(runner, node, inputs):
    return {"value": str(_prop(node, "value", ""))}


nd("value_string", "Text", "Values", flow_in=False, flow_out=[],
   outputs=[Port("value", STRING, "Value")],
   props=[Property("value", "text", "", "Text")],
   eval_fn=_eval_string)


def _eval_bool(runner, node, inputs):
    return {"value": bool(_prop(node, "value", True))}


nd("value_bool", "Boolean", "Values", flow_in=False, flow_out=[],
   outputs=[Port("value", BOOL, "Value")],
   props=[Property("value", "bool", True, "Value")],
   eval_fn=_eval_bool)


def _eval_color(runner, node, inputs):
    return {"value": Color.from_any(_prop(node, "value", Color.white()))}


nd("value_color", "Color", "Values", flow_in=False, flow_out=[],
   outputs=[Port("value", COLOR, "Color")],
   props=[Property("value", "color", Color.from_hex("#ffd479"), "Color")],
   eval_fn=_eval_color)


# ---------------------------------------------------------------------------
# Math
# ---------------------------------------------------------------------------

def _binary(op):
    def _eval(runner, node, inputs):
        a = to_number(inputs.get("a", 0.0))
        b = to_number(inputs.get("b", 0.0))
        return {"result": op(a, b)}

    return _eval


def _safe_div(a, b):
    return a / b if abs(b) > 1e-9 else 0.0


nd("math_add", "Add", "Math", flow_in=False, flow_out=[],
   inputs=[Port("a", NUMBER, "A", 0.0), Port("b", NUMBER, "B", 0.0)],
   outputs=[Port("result", NUMBER, "Result")], eval_fn=_binary(lambda a, b: a + b))
nd("math_subtract", "Subtract", "Math", flow_in=False, flow_out=[],
   inputs=[Port("a", NUMBER, "A", 0.0), Port("b", NUMBER, "B", 0.0)],
   outputs=[Port("result", NUMBER, "Result")], eval_fn=_binary(lambda a, b: a - b))
nd("math_multiply", "Multiply", "Math", flow_in=False, flow_out=[],
   inputs=[Port("a", NUMBER, "A", 1.0), Port("b", NUMBER, "B", 1.0)],
   outputs=[Port("result", NUMBER, "Result")], eval_fn=_binary(lambda a, b: a * b))
nd("math_divide", "Divide", "Math", flow_in=False, flow_out=[],
   inputs=[Port("a", NUMBER, "A", 1.0), Port("b", NUMBER, "B", 1.0)],
   outputs=[Port("result", NUMBER, "Result")], eval_fn=_binary(_safe_div))
nd("math_min", "Minimum", "Math", flow_in=False, flow_out=[],
   inputs=[Port("a", NUMBER, "A", 0.0), Port("b", NUMBER, "B", 0.0)],
   outputs=[Port("result", NUMBER, "Result")], eval_fn=_binary(min))
nd("math_max", "Maximum", "Math", flow_in=False, flow_out=[],
   inputs=[Port("a", NUMBER, "A", 0.0), Port("b", NUMBER, "B", 0.0)],
   outputs=[Port("result", NUMBER, "Result")], eval_fn=_binary(max))


def _eval_random(runner, node, inputs):
    low = to_number(inputs.get("min", 0.0))
    high = to_number(inputs.get("max", 1.0))
    if high < low:
        low, high = high, low
    return {"result": random.uniform(low, high)}


nd("math_random", "Random", "Math", flow_in=False, flow_out=[],
   inputs=[Port("min", NUMBER, "Min", 0.0), Port("max", NUMBER, "Max", 1.0)],
   outputs=[Port("result", NUMBER, "Result")], eval_fn=_eval_random)


def _eval_clamp(runner, node, inputs):
    return {"result": clamp(to_number(inputs.get("value", 0.0)),
                            to_number(inputs.get("min", 0.0)),
                            to_number(inputs.get("max", 1.0)))}


nd("math_clamp", "Clamp", "Math", flow_in=False, flow_out=[],
   inputs=[Port("value", NUMBER, "Value", 0.0), Port("min", NUMBER, "Min", 0.0),
           Port("max", NUMBER, "Max", 1.0)],
   outputs=[Port("result", NUMBER, "Result")], eval_fn=_eval_clamp)


def _eval_lerp(runner, node, inputs):
    a = to_number(inputs.get("a", 0.0))
    b = to_number(inputs.get("b", 1.0))
    t = to_number(inputs.get("t", 0.5))
    return {"result": a + (b - a) * t}


nd("math_lerp", "Lerp", "Math", flow_in=False, flow_out=[],
   inputs=[Port("a", NUMBER, "A", 0.0), Port("b", NUMBER, "B", 1.0),
           Port("t", NUMBER, "T", 0.5)],
   outputs=[Port("result", NUMBER, "Result")], eval_fn=_eval_lerp)


def _unary(fn):
    def _eval(runner, node, inputs):
        return {"result": fn(to_number(inputs.get("value", 0.0)))}

    return _eval


nd("math_abs", "Absolute", "Math", flow_in=False, flow_out=[],
   inputs=[Port("value", NUMBER, "Value", 0.0)], outputs=[Port("result", NUMBER, "Result")],
   eval_fn=_unary(abs))
nd("math_sin", "Sine", "Math", flow_in=False, flow_out=[],
   inputs=[Port("value", NUMBER, "Degrees", 0.0)], outputs=[Port("result", NUMBER, "Result")],
   eval_fn=_unary(lambda v: math.sin(math.radians(v))))
nd("math_cos", "Cosine", "Math", flow_in=False, flow_out=[],
   inputs=[Port("value", NUMBER, "Degrees", 0.0)], outputs=[Port("result", NUMBER, "Result")],
   eval_fn=_unary(lambda v: math.cos(math.radians(v))))


def _eval_distance(runner, node, inputs):
    a = to_vec2(inputs.get("a", Vec2()))
    b = to_vec2(inputs.get("b", Vec2()))
    return {"result": a.distance_to(b)}


nd("math_distance", "Distance", "Math", flow_in=False, flow_out=[],
   inputs=[Port("a", VEC2, "A", Vec2(0, 0)), Port("b", VEC2, "B", Vec2(0, 0))],
   outputs=[Port("result", NUMBER, "Result")], eval_fn=_eval_distance)


def _eval_vector_add(runner, node, inputs):
    return {"result": to_vec2(inputs.get("a", Vec2())) + to_vec2(inputs.get("b", Vec2()))}


nd("vector_add", "Vector Add", "Math", flow_in=False, flow_out=[],
   inputs=[Port("a", VEC2, "A", Vec2()), Port("b", VEC2, "B", Vec2())],
   outputs=[Port("result", VEC2, "Result")], eval_fn=_eval_vector_add)


def _eval_vector_scale(runner, node, inputs):
    return {"result": to_vec2(inputs.get("vector", Vec2())) * to_number(inputs.get("factor", 1.0))}


nd("vector_scale", "Vector Scale", "Math", flow_in=False, flow_out=[],
   inputs=[Port("vector", VEC2, "Vector", Vec2(1, 1)), Port("factor", NUMBER, "Factor", 1.0)],
   outputs=[Port("result", VEC2, "Result")], eval_fn=_eval_vector_scale)


def _eval_vector_length(runner, node, inputs):
    return {"result": to_vec2(inputs.get("vector", Vec2())).length()}


nd("vector_length", "Vector Length", "Math", flow_in=False, flow_out=[],
   inputs=[Port("vector", VEC2, "Vector", Vec2())],
   outputs=[Port("result", NUMBER, "Result")], eval_fn=_eval_vector_length)


def _eval_vector_normalize(runner, node, inputs):
    return {"result": to_vec2(inputs.get("vector", Vec2())).normalized()}


nd("vector_normalize", "Vector Normalize", "Math", flow_in=False, flow_out=[],
   inputs=[Port("vector", VEC2, "Vector", Vec2())],
   outputs=[Port("result", VEC2, "Result")], eval_fn=_eval_vector_normalize)


# ---------------------------------------------------------------------------
# Logic
# ---------------------------------------------------------------------------

def _eval_compare(runner, node, inputs):
    operator = str(_prop(node, "operator", "=="))
    a = inputs.get("a")
    b = inputs.get("b")
    if isinstance(a, Vec2) or isinstance(b, Vec2):
        a = to_vec2(a)
        b = to_vec2(b)
    elif isinstance(a, str) or isinstance(b, str):
        a = to_str(a)
        b = to_str(b)
    else:
        a = to_number(a)
        b = to_number(b)
    try:
        if operator == "==":
            result = a == b
        elif operator == "!=":
            result = a != b
        elif operator == ">":
            result = a > b
        elif operator == "<":
            result = a < b
        elif operator == ">=":
            result = a >= b
        elif operator == "<=":
            result = a <= b
        else:
            result = False
    except TypeError:
        result = False
    return {"result": bool(result)}


nd("logic_compare", "Compare", "Logic", flow_in=False, flow_out=[],
   inputs=[Port("a", ANY, "A", 0.0), Port("b", ANY, "B", 0.0)],
   outputs=[Port("result", BOOL, "Result")],
   props=[Property("operator", "enum", "==", "Operator",
                   options=["==", "!=", ">", "<", ">=", "<="])],
   eval_fn=_eval_compare)


def _eval_and(runner, node, inputs):
    return {"result": to_bool(inputs.get("a")) and to_bool(inputs.get("b"))}


nd("logic_and", "And", "Logic", flow_in=False, flow_out=[],
   inputs=[Port("a", BOOL, "A", True), Port("b", BOOL, "B", True)],
   outputs=[Port("result", BOOL, "Result")], eval_fn=_eval_and)


def _eval_or(runner, node, inputs):
    return {"result": to_bool(inputs.get("a")) or to_bool(inputs.get("b"))}


nd("logic_or", "Or", "Logic", flow_in=False, flow_out=[],
   inputs=[Port("a", BOOL, "A", False), Port("b", BOOL, "B", False)],
   outputs=[Port("result", BOOL, "Result")], eval_fn=_eval_or)


def _eval_not(runner, node, inputs):
    return {"result": not to_bool(inputs.get("value"))}


nd("logic_not", "Not", "Logic", flow_in=False, flow_out=[],
   inputs=[Port("value", BOOL, "Value", True)],
   outputs=[Port("result", BOOL, "Result")], eval_fn=_eval_not)


# ---------------------------------------------------------------------------
# Object / input / physics queries
# ---------------------------------------------------------------------------

def _eval_self(runner, node, inputs):
    return {"value": runner.obj}


nd("get_self", "Self", "Objects", flow_in=False, flow_out=[],
   outputs=[Port("value", OBJECT, "Object")], eval_fn=_eval_self)


def _eval_find_name(runner, node, inputs):
    name = str(_prop(node, "name", ""))
    return {"value": runner.scene.find(name) if name else None}


nd("get_object_by_name", "Find Object", "Objects", flow_in=False, flow_out=[],
   props=[Property("name", "str", "", "Name")],
   outputs=[Port("value", OBJECT, "Object")], eval_fn=_eval_find_name)


def _eval_find_tag(runner, node, inputs):
    tag = str(_prop(node, "tag", ""))
    return {"value": runner.scene.find_with_tag(tag) if tag else None}


nd("get_object_by_tag", "Find By Tag", "Objects", flow_in=False, flow_out=[],
   props=[Property("tag", "str", "Player", "Tag")],
   outputs=[Port("value", OBJECT, "Object")], eval_fn=_eval_find_tag)


def _eval_position(runner, node, inputs):
    target = _target(inputs, runner)
    return {"value": target.transform.world_position if target is not None else Vec2()}


nd("get_position", "Get Position", "Objects", flow_in=False, flow_out=[],
   inputs=[Port("target", OBJECT, "Target")],
   outputs=[Port("value", VEC2, "Position")], eval_fn=_eval_position)


def _eval_rotation(runner, node, inputs):
    target = _target(inputs, runner)
    return {"value": target.transform.world_rotation if target is not None else 0.0}


nd("get_rotation", "Get Rotation", "Objects", flow_in=False, flow_out=[],
   inputs=[Port("target", OBJECT, "Target")],
   outputs=[Port("value", NUMBER, "Rotation")], eval_fn=_eval_rotation)


def _eval_velocity(runner, node, inputs):
    from .physics import RigidBody

    target = _target(inputs, runner)
    if target is None:
        return {"value": Vec2()}
    body = target.get_component(RigidBody)
    return {"value": body.velocity if body is not None else Vec2()}


nd("get_velocity", "Get Velocity", "Objects", flow_in=False, flow_out=[],
   inputs=[Port("target", OBJECT, "Target")],
   outputs=[Port("value", VEC2, "Velocity")], eval_fn=_eval_velocity)


def _eval_key_held(runner, node, inputs):
    key = str(_prop(node, "key", "space"))
    return {"value": runner.runtime.input.key(key)}


nd("input_key_held", "Key Held", "Input", flow_in=False, flow_out=[],
   props=[Property("key", "str", "space", "Key")],
   outputs=[Port("value", BOOL, "Held")], eval_fn=_eval_key_held)


def _eval_mouse_position(runner, node, inputs):
    return {
        "screen": runner.runtime.input.mouse_position,
        "world": runner.runtime.input.mouse_world_position,
    }


nd("get_mouse_position", "Mouse Position", "Input", flow_in=False, flow_out=[],
   outputs=[Port("screen", VEC2, "Screen"), Port("world", VEC2, "World")],
   eval_fn=_eval_mouse_position)


def _eval_time(runner, node, inputs):
    return {"value": runner.runtime.time.time}


nd("time_time", "Time", "Time", flow_in=False, flow_out=[],
   outputs=[Port("value", NUMBER, "Seconds")], eval_fn=_eval_time)


def _eval_delta(runner, node, inputs):
    return {"value": runner.runtime.time.delta_time}


nd("time_delta", "Delta Time", "Time", flow_in=False, flow_out=[],
   outputs=[Port("value", NUMBER, "Delta")], eval_fn=_eval_delta)


def _eval_raycast(runner, node, inputs):
    origin = to_vec2(inputs.get("origin", Vec2()))
    direction = to_vec2(inputs.get("direction", Vec2(1, 0)))
    distance = to_number(inputs.get("distance", 100.0))
    hit = runner.runtime.physics.raycast(origin, direction, distance, ignore=runner.obj)
    return {
        "hit": hit is not None,
        "object": hit.game_object if hit else None,
        "point": hit.point if hit else Vec2(),
        "distance": hit.distance if hit else 0.0,
    }


nd("physics_raycast", "Raycast", "Physics", flow_in=False, flow_out=[],
   inputs=[Port("origin", VEC2, "Origin", Vec2(0, 0)),
           Port("direction", VEC2, "Direction", Vec2(1, 0)),
           Port("distance", NUMBER, "Distance", 100.0)],
   outputs=[Port("hit", BOOL, "Hit"), Port("object", OBJECT, "Object"),
            Port("point", VEC2, "Point"), Port("distance", NUMBER, "Distance")],
   eval_fn=_eval_raycast)


# ---------------------------------------------------------------------------
# Variables
# ---------------------------------------------------------------------------

def _eval_var_get(runner, node, inputs):
    name = str(_prop(node, "name", "score"))
    return {"value": _var_store(runner, node).get(name, 0)}


nd("var_get", "Get Variable", "Variables", flow_in=False, flow_out=[],
   props=[Property("name", "str", "score", "Name"), _VAR_SCOPE_PROP],
   outputs=[Port("value", ANY, "Value")], eval_fn=_eval_var_get)


def _exec_var_set(runner, node, inputs):
    name = str(_prop(node, "name", "score"))
    _var_store(runner, node)[name] = inputs.get("value")
    return "then"


nd("var_set", "Set Variable", "Variables",
   props=[Property("name", "str", "score", "Name"), _VAR_SCOPE_PROP],
   inputs=[Port("value", ANY, "Value", 0.0)],
   exec_fn=_exec_var_set)


def _exec_var_change(runner, node, inputs):
    name = str(_prop(node, "name", "score"))
    amount = to_number(inputs.get("amount", 1.0))
    store = _var_store(runner, node)
    current = store.get(name, 0)
    if isinstance(current, Vec2):
        store[name] = current + to_vec2(amount)
    else:
        store[name] = to_number(current) + amount
    return "then"


nd("var_change", "Change Variable", "Variables",
   props=[Property("name", "str", "score", "Name"), _VAR_SCOPE_PROP],
   inputs=[Port("amount", NUMBER, "Amount", 1.0)],
   exec_fn=_exec_var_change)


def _exec_var_toggle(runner, node, inputs):
    name = str(_prop(node, "name", "flag"))
    store = _var_store(runner, node)
    store[name] = not to_bool(store.get(name, False))
    return "then"


nd("var_toggle", "Toggle Variable", "Variables",
   props=[Property("name", "str", "flag", "Name"), _VAR_SCOPE_PROP],
   exec_fn=_exec_var_toggle)


def _eval_text_join(runner, node, inputs):
    return {"result": to_str(inputs.get("a", "")) + to_str(inputs.get("b", ""))}


nd("text_join", "Join Text", "Values", flow_in=False, flow_out=[],
   inputs=[Port("a", ANY, "A", ""), Port("b", ANY, "B", "")],
   outputs=[Port("result", STRING, "Text")], eval_fn=_eval_text_join,
   description="Combines two values into one piece of text.")


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

class GraphRunner:
    MAX_BUDGET = 5000
    MAX_DEPTH = 160

    def __init__(self, component, runtime):
        self.component = component
        self.obj = component.game_object
        self.runtime = runtime
        self.scene = runtime.scene
        self.graph = component.graph if isinstance(component.graph, dict) else new_graph()
        self.nodes: Dict[str, dict] = {
            str(node.get("id")): node
            for node in self.graph.get("nodes", [])
            if isinstance(node, dict) and node.get("id")
        }
        self.edges: List[dict] = [
            edge for edge in self.graph.get("edges", [])
            if isinstance(edge, dict) and edge.get("from") in self.nodes
        ]
        self.vars: Dict[str, Any] = copy.deepcopy(self.graph.get("variables") or {})
        self.do_once: set = set()
        self.flip_flop: Dict[str, bool] = {}
        self.timers: Dict[str, float] = {}
        self.timer_ticks: Dict[str, int] = {}
        self.event_payload: Dict[str, Any] = {}
        self.budget = self.MAX_BUDGET
        self.depth = 0
        self.stop_requested = False
        self._cache: Dict[str, dict] = {}
        self._exec_outputs: Dict[str, dict] = {}
        self._visiting: set = set()
        self._in_edges: Dict[tuple, dict] = {}
        self._out_edges: Dict[tuple, List[dict]] = {}
        self._event_nodes: Dict[str, List[dict]] = {}
        self._index_edges()
        self.last_error: Optional[str] = None

    # -- graph indexing -------------------------------------------------------
    def _index_edges(self) -> None:
        for edge in self.edges:
            from_id = str(edge.get("from"))
            to_id = str(edge.get("to"))
            if to_id not in self.nodes:
                continue
            from_port = str(edge.get("from_port", "then"))
            to_port = str(edge.get("to_port", "in"))
            self._out_edges.setdefault((from_id, from_port), []).append(edge)
            self._in_edges[(to_id, to_port)] = edge
        for node in self.nodes.values():
            self._event_nodes.setdefault(str(node.get("type")), []).append(node)

    def _begin_event(self) -> None:
        self._cache.clear()
        self._exec_outputs.clear()
        self._visiting.clear()
        self.budget = self.MAX_BUDGET
        self.depth = 0
        self.stop_requested = False

    def alive(self) -> bool:
        return (self.obj is not None and self.obj.alive and self.obj.scene is self.runtime.scene
                and self.runtime.running)

    # -- data evaluation ------------------------------------------------------
    def _eval_input(self, node: dict, port: Port):
        edge = self._in_edges.get((str(node.get("id")), port.name))
        if edge is not None:
            return self._eval_output(str(edge.get("from")), str(edge.get("from_port")))
        return port.default if port.default is not None else _default_for_kind(port.kind)

    def _eval_output(self, node_id: str, port_name: str):
        cached = self._cache.get(node_id)
        if cached is not None:
            return cached.get(port_name)
        node = self.nodes.get(node_id)
        if node is None:
            return None
        if node_id in self._visiting:
            return 0
        definition = get_node_def(str(node.get("type")))
        if definition is None:
            return None
        if definition.eval_fn is None:
            return self._exec_outputs.get(node_id, {}).get(port_name)
        self._visiting.add(node_id)
        try:
            inputs = {
                port.name: self._eval_input(node, port)
                for port in definition.inputs
            }
            outputs = definition.eval_fn(self, node, inputs) or {}
        except Exception as exc:
            self.last_error = f"{definition.title}: {exc}"
            self.runtime.report_error(f"Visual script error in {definition.title}: {exc}")
            outputs = {}
        finally:
            self._visiting.discard(node_id)
        self._cache[node_id] = outputs
        return outputs.get(port_name, _default_for_kind(
            next((p.kind for p in definition.outputs if p.name == port_name), ANY)
        ))

    def set_outputs(self, node: dict, outputs: dict) -> None:
        self._exec_outputs[str(node.get("id"))] = dict(outputs)

    # -- execution ------------------------------------------------------------
    def run_port(self, node_id: str, port: str) -> None:
        for edge in self._out_edges.get((str(node_id), port), []):
            self._execute(str(edge.get("to")))

    def _execute(self, node_id: str) -> None:
        if self.budget <= 0 or self.stop_requested:
            return
        if self.depth > self.MAX_DEPTH:
            return
        node = self.nodes.get(node_id)
        if node is None:
            return
        definition = get_node_def(str(node.get("type")))
        if definition is None or definition.exec_fn is None:
            return
        self.budget -= 1
        try:
            inputs = {
                port.name: self._eval_input(node, port)
                for port in definition.inputs
            }
        except Exception as exc:
            self.runtime.report_error(f"Visual script input error: {exc}")
            return
        self.depth += 1
        try:
            next_port = definition.exec_fn(self, node, inputs)
        except Exception as exc:
            self.last_error = str(exc)
            self.runtime.report_error(
                f"Visual script error in {definition.title} ({self.obj.name if self.obj else '?'}): {exc}"
            )
            next_port = None
        finally:
            self.depth -= 1
        if isinstance(next_port, str):
            self.run_port(node_id, next_port)

    def _fire(self, node: dict, payload: Optional[dict] = None) -> None:
        if not self.alive():
            return
        definition = get_node_def(str(node.get("type")))
        if definition is None:
            return
        payload = payload or {}
        filter_tag = str(_prop(node, "filter_tag", "") or "").strip()
        if filter_tag:
            other = payload.get("other")
            if other is None or getattr(other, "tag", "") != filter_tag:
                return
        self.event_payload = payload
        self._begin_event()
        self.run_port(str(node.get("id")), "then")

    # -- lifecycle ------------------------------------------------------------
    def start(self) -> None:
        if not self.alive():
            return
        for node in list(self._event_nodes.get("event_start", [])):
            self._fire(node)
        for node in list(self._event_nodes.get("event_timer", [])):
            self.timers[str(node.get("id"))] = 0.0
            self.timer_ticks[str(node.get("id"))] = 0
            if bool(_prop(node, "start_immediately", False)):
                self._fire_timer(node)

    def _fire_timer(self, node: dict) -> None:
        self._fire(node, {"tick": float(self.timer_ticks.get(str(node.get("id")), 0))})

    def update_event(self) -> None:
        if not self.alive():
            return
        input_state = self.runtime.input
        delta = self.runtime.time.delta_time
        for node in list(self._event_nodes.get("event_update", [])):
            self._fire(node, {"delta": delta})
        for node in list(self._event_nodes.get("event_key_down", [])):
            if input_state.key_down(str(_prop(node, "key", "space"))):
                self._fire(node)
        for node in list(self._event_nodes.get("event_key", [])):
            if input_state.key(str(_prop(node, "key", "space"))):
                self._fire(node)
        for node in list(self._event_nodes.get("event_timer", [])):
            node_id = str(node.get("id"))
            interval = max(0.02, to_number(_prop(node, "interval", 1.0)))
            elapsed = self.timers.get(node_id, 0.0) + delta
            if elapsed >= interval:
                elapsed = math.fmod(elapsed, interval)
                self.timer_ticks[node_id] = self.timer_ticks.get(node_id, 0) + 1
                self.timers[node_id] = elapsed
                self._fire_timer(node)
            else:
                self.timers[node_id] = elapsed

    def dispatch_collision(self, kind: str, other, normal: Vec2, point: Vec2) -> None:
        event_type = {
            "collision_enter": "event_collision_enter",
            "collision_exit": "event_collision_exit",
            "trigger_enter": "event_trigger_enter",
            "trigger_exit": "event_trigger_exit",
        }.get(kind)
        if event_type is None:
            return
        payload = {"other": other, "normal": normal, "point": point}
        for node in list(self._event_nodes.get(event_type, [])):
            self._fire(node, payload)

    def dispatch(self, event_type: str, payload: Optional[dict] = None) -> None:
        for node in list(self._event_nodes.get(event_type, [])):
            self._fire(node, payload or {})

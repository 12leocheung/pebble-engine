"""Scene graph: GameObjects, Transforms, Components and serialization.

The object model is intentionally Unity-flavoured:

    Scene -> GameObject(s) -> Component(s)
                 |
                 +-> children

Every GameObject owns exactly one Transform component which is always first
in the component list.
"""

from __future__ import annotations

import copy
import json
import math
import os
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, Iterator, List, Optional, Type

from .component_registry import register_component
from .math2d import (
    Color, Vec2, mat_apply, mat_from_trs, mat_identity, mat_inverse, mat_mult,
)

__all__ = [
    "Property", "Component", "Transform", "GameObject", "Scene",
    "encode_value", "decode_value",
]

SCENE_FORMAT = "pebble.scene/1"
PREFAB_FORMAT = "pebble.prefab/1"


def new_id() -> str:
    return uuid.uuid4().hex[:12]


# ---------------------------------------------------------------------------
# Serialization helpers
# ---------------------------------------------------------------------------

def encode_value(value: Any) -> Any:
    if isinstance(value, Vec2):
        return {"$vec2": [value.x, value.y]}
    if isinstance(value, Color):
        return {"$color": [value.r, value.g, value.b, value.a]}
    if isinstance(value, GameObject):
        return {"$ref": value.id}
    if isinstance(value, (list, tuple)):
        return [encode_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): encode_value(item) for key, item in value.items()}
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return 0.0
        return value
    if value is None or isinstance(value, (bool, int, str)):
        return value
    # Fallback for unknown leaf types (enums, dataclasses with __dict__).
    if hasattr(value, "__dict__"):
        return {str(k): encode_value(v) for k, v in vars(value).items()}
    return str(value)


def decode_value(value: Any, scene: "Scene | None" = None) -> Any:
    if isinstance(value, dict):
        if "$vec2" in value:
            data = value["$vec2"]
            return Vec2(data[0], data[1])
        if "$color" in value:
            data = value["$color"]
            return Color(*data)
        if "$ref" in value:
            target = value["$ref"]
            return scene.find_by_id(target) if (scene is not None and target) else None
        return {str(k): decode_value(v, scene) for k, v in value.items()}
    if isinstance(value, list):
        return [decode_value(item, scene) for item in value]
    return value


# ---------------------------------------------------------------------------
# Inspector metadata
# ---------------------------------------------------------------------------

@dataclass
class Property:
    """Describes one editable component field for the inspector."""

    name: str
    kind: str = "float"  # float|int|bool|str|text|color|vec2|enum|asset|object|button|label
    default: Any = 0.0
    label: str = ""
    min: Optional[float] = None
    max: Optional[float] = None
    step: float = 0.1
    options: List[Any] = field(default_factory=list)
    asset_type: str = "any"  # texture|audio|scene|prefab|script|any
    tooltip: str = ""
    suffix: str = ""

    def __post_init__(self):
        if not self.label:
            self.name = self.name
            self.label = self.name.replace("_", " ").title()


# ---------------------------------------------------------------------------
# Component
# ---------------------------------------------------------------------------

class Component:
    """Base class for all components."""

    type_name = "Component"
    label = "Component"
    category = "Misc"
    icon = "component"
    PROPS: List[Property] = []
    removable = True

    def __init__(self):
        self.game_object: Optional["GameObject"] = None
        self.enabled: bool = True
        self.cid: str = new_id()
        self._started: bool = False
        self._attached: bool = False
        self.runtime = None  # assigned by Runtime in play mode

    # -- context helpers ------------------------------------------------------
    @property
    def transform(self) -> "Transform":
        if self.game_object is None:
            raise RuntimeError("Component is not attached to a GameObject")
        return self.game_object.transform

    @property
    def scene(self) -> "Scene":
        if self.game_object is None:
            raise RuntimeError("Component is not attached to a GameObject")
        return self.game_object.scene

    # -- lifecycle ------------------------------------------------------------
    def on_attach(self) -> None:
        """Called once when added to a GameObject (also in the editor)."""

    def on_detach(self) -> None:
        """Called when removed from its GameObject."""

    def on_enable(self) -> None:
        """Called when the component becomes enabled/active in play mode."""

    def on_start(self) -> None:
        """Called once at the beginning of play mode."""

    def update(self, dt: float) -> None:
        """Called every rendered frame in play mode."""

    def fixed_update(self, dt: float) -> None:
        """Called on the fixed physics step in play mode."""

    def late_update(self, dt: float) -> None:
        """Called after all update() calls each frame."""

    def on_destroy(self) -> None:
        """Called when the owning object is destroyed at runtime."""

    # -- collision callbacks --------------------------------------------------
    def on_collision_enter(self, other: "GameObject", normal: Vec2, point: Vec2) -> str | None:
        return None

    def on_collision_stay(self, other: "GameObject", normal: Vec2) -> None:
        pass

    def on_collision_exit(self, other: "GameObject") -> None:
        pass

    def on_trigger_enter(self, other: "GameObject") -> None:
        pass

    def on_trigger_exit(self, other: "GameObject") -> None:
        pass

    # -- serialization --------------------------------------------------------
    def serialize(self) -> dict:
        data: Dict[str, Any] = {"type": self.type_name, "id": self.cid, "enabled": self.enabled}
        for prop in self.PROPS:
            data[prop.name] = encode_value(getattr(self, prop.name, prop.default))
        data.update(self.serialize_extra())
        return data

    def serialize_extra(self) -> dict:
        return {}

    def deserialize(self, data: dict, scene: "Scene | None" = None) -> None:
        self.cid = data.get("id") or self.cid
        self.enabled = bool(data.get("enabled", True))
        for prop in self.PROPS:
            if prop.name in data:
                setattr(self, prop.name, decode_value(data[prop.name], scene))
        self.deserialize_extra(data, scene)

    def deserialize_extra(self, data: dict, scene: "Scene | None" = None) -> None:
        pass

    def copy(self) -> "Component":
        cloned = type(self)()
        cloned.cid = new_id()
        cloned.enabled = self.enabled
        for prop in self.PROPS:
            setattr(cloned, prop.name, copy.deepcopy(getattr(self, prop.name, prop.default)))
        extra = self.serialize_extra()
        cloned.deserialize_extra(copy.deepcopy(extra), None)
        return cloned

    def reset(self) -> None:
        for prop in self.PROPS:
            setattr(self, prop.name, copy.deepcopy(prop.default))

    def __repr__(self) -> str:
        return f"<{self.type_name} on {self.game_object.name if self.game_object else '?'}>"


# ---------------------------------------------------------------------------
# Transform
# ---------------------------------------------------------------------------

@register_component(category="Core")
class Transform(Component):
    type_name = "Transform"
    label = "Transform"
    category = "Core"
    icon = "transform"
    removable = False
    PROPS = [
        Property("position", "vec2", Vec2(0, 0), "Position", step=0.1),
        Property("position_z", "float", 0.0, "Z (depth)", step=0.1,
                 tooltip="Depth for 3D scenes; 0 is the 2D plane"),
        Property("rotation", "float", 0.0, "Rotation", step=1.0, suffix="\u00b0"),
        Property("scale", "vec2", Vec2(1, 1), "Scale", step=0.05),
    ]

    def __init__(self):
        super().__init__()
        self.position = Vec2(0, 0)
        self.position_z = 0.0
        self.rotation = 0.0
        self.scale = Vec2(1, 1)

    def reset(self) -> None:
        self.position = Vec2(0, 0)
        self.position_z = 0.0
        self.rotation = 0.0
        self.scale = Vec2(1, 1)

    # -- matrices -------------------------------------------------------------
    def local_matrix(self) -> tuple:
        return mat_from_trs(self.position, self.rotation, self.scale)

    def world_matrix(self) -> tuple:
        matrix = self.local_matrix()
        parent = self.game_object.parent if self.game_object else None
        while parent is not None:
            matrix = mat_mult(parent.transform.local_matrix(), matrix)
            parent = parent.parent
        return matrix

    def parent_matrix(self) -> tuple:
        parent = self.game_object.parent if self.game_object else None
        if parent is None:
            return mat_identity()
        return parent.transform.world_matrix()

    # -- world space ----------------------------------------------------------
    @property
    def world_position(self) -> Vec2:
        return mat_apply(self.world_matrix(), Vec2(0, 0))

    @world_position.setter
    def world_position(self, value: Vec2) -> None:
        parent_matrix = self.parent_matrix()
        local = mat_apply(mat_inverse(parent_matrix), value)
        self.position = local

    @property
    def world_rotation(self) -> float:
        parent_rot = self.game_object.parent.transform.world_rotation if (self.game_object and self.game_object.parent) else 0.0
        return self.rotation + parent_rot

    @world_rotation.setter
    def world_rotation(self, value: float) -> None:
        parent_rot = self.game_object.parent.transform.world_rotation if (self.game_object and self.game_object.parent) else 0.0
        self.rotation = value - parent_rot

    @property
    def world_scale(self) -> Vec2:
        parent_scale = self.game_object.parent.transform.world_scale if (self.game_object and self.game_object.parent) else Vec2(1, 1)
        return Vec2(self.scale.x * parent_scale.x, self.scale.y * parent_scale.y)

    @property
    def world_z(self) -> float:
        """Depth in a 3D scene: local Z plus every parent's Z."""
        total = float(self.position_z)
        obj = self.game_object.parent if self.game_object else None
        while obj is not None:
            total += float(obj.transform.position_z)
            obj = obj.parent
        return total

    def local_to_world(self, point: Vec2) -> Vec2:
        return mat_apply(self.world_matrix(), point)

    def world_to_local(self, point: Vec2) -> Vec2:
        return mat_apply(mat_inverse(self.world_matrix()), point)

    @property
    def forward(self) -> Vec2:
        return Vec2.from_angle(self.world_rotation)

    @property
    def right(self) -> Vec2:
        return Vec2.from_angle(self.world_rotation + 90)

    # -- hierarchy-safe editing ----------------------------------------------
    def set_world_position(self, value: Vec2) -> None:
        self.world_position = value

    def translate(self, delta: Vec2) -> None:
        self.position = self.position + delta

    def rotate(self, degrees: float) -> None:
        self.rotation += degrees

    def look_at(self, target: Vec2) -> None:
        direction = target - self.world_position
        self.rotation = direction.angle_deg() - (self.world_rotation - self.rotation)


# ---------------------------------------------------------------------------
# GameObject
# ---------------------------------------------------------------------------

class GameObject:
    def __init__(self, name: str = "GameObject", scene: Optional["Scene"] = None):
        self.id: str = new_id()
        self.name: str = name
        self.active: bool = True
        self.tag: str = "Untagged"
        self.layer: int = 0
        self.components: List[Component] = []
        self.children: List["GameObject"] = []
        self.parent: Optional["GameObject"] = None
        self.scene: Optional["Scene"] = scene
        self.destroyed: bool = False
        self._destroy_pending: bool = False
        self.transform = Transform()
        self._attach(self.transform)

    # -- basics ---------------------------------------------------------------
    def _attach(self, component: Component) -> Component:
        component.game_object = self
        self.components.append(component)
        component._attached = True
        component.on_attach()
        return component

    @property
    def active_in_hierarchy(self) -> bool:
        obj: Optional[GameObject] = self
        while obj is not None:
            if not obj.active:
                return False
            obj = obj.parent
        return True

    @property
    def alive(self) -> bool:
        return not self.destroyed and not self._destroy_pending

    def add_component(self, component) -> Component:
        if isinstance(component, type):
            component = component()
        if component.game_object is not None:
            raise ValueError("Component already attached to a GameObject")
        return self._attach(component)

    def get_component(self, cls: Type[Component]):
        for comp in self.components:
            if isinstance(comp, cls):
                return comp
        return None

    def get_components(self, cls: Type[Component]) -> List[Component]:
        return [c for c in self.components if isinstance(c, cls)]

    def try_get_component(self, cls: Type[Component]):
        return self.get_component(cls)

    def has_component(self, cls: Type[Component]) -> bool:
        return self.get_component(cls) is not None

    def remove_component(self, component: Component | Type[Component]) -> bool:
        if isinstance(component, type):
            component = self.get_component(component)
        if component is None or component not in self.components:
            return False
        if not getattr(component, "removable", True):
            return False
        component.on_detach()
        self.components.remove(component)
        component.game_object = None
        component._attached = False
        return True

    # -- hierarchy ------------------------------------------------------------
    def set_parent(self, parent: Optional["GameObject"], keep_world: bool = True) -> None:
        if parent is self:
            return
        ancestor = parent
        while ancestor is not None:
            if ancestor is self:
                raise ValueError("Cannot parent an object to one of its descendants")
            ancestor = ancestor.parent
        world = self.transform.world_matrix() if keep_world else None
        if self.parent is not None and self in self.parent.children:
            self.parent.children.remove(self)
        self.parent = parent
        if parent is not None:
            if self not in parent.children:
                parent.children.append(self)
            self.scene = parent.scene
        if keep_world and world is not None:
            from .math2d import mat_decompose
            pos, rot, scale = mat_decompose(world)
            parent_matrix = self.parent.transform.world_matrix() if self.parent else mat_identity()
            # Recompute local TRS from the retained world transform.
            local = mat_mult(mat_inverse(parent_matrix), world)
            pos, rot, scale = mat_decompose(local)
            self.transform.position = pos
            self.transform.rotation = rot
            self.transform.scale = scale
        if self.scene is not None:
            self._propagate_scene(self.scene)

    def _propagate_scene(self, scene: "Scene") -> None:
        self.scene = scene
        for child in self.children:
            child._propagate_scene(scene)

    def add_child(self, child: "GameObject") -> None:
        child.set_parent(self)

    def child(self, name: str) -> Optional["GameObject"]:
        for obj in self.children:
            if obj.name == name:
                return obj
        return None

    def find(self, name: str) -> Optional["GameObject"]:
        if self.name == name:
            return self
        for child in self.children:
            found = child.find(name)
            if found is not None:
                return found
        return None

    def find_with_tag(self, tag: str) -> Optional["GameObject"]:
        if self.tag == tag:
            return self
        for child in self.children:
            found = child.find_with_tag(tag)
            if found is not None:
                return found
        return None

    def iter_self_and_children(self) -> Iterator["GameObject"]:
        yield self
        for child in list(self.children):
            yield from child.iter_self_and_children()

    def depth(self) -> int:
        depth = 0
        obj = self.parent
        while obj is not None:
            depth += 1
            obj = obj.parent
        return depth

    # -- runtime --------------------------------------------------------------
    def destroy(self) -> None:
        if self._destroy_pending or self.destroyed:
            return
        self._destroy_pending = True
        if self.scene is not None:
            self.scene.mark_destroyed(self)
        else:
            self.destroyed = True

    def set_active(self, active: bool) -> None:
        self.active = bool(active)

    def find_component_in_children(self, cls: Type[Component]):
        for obj in self.iter_self_and_children():
            comp = obj.get_component(cls)
            if comp is not None:
                return comp
        return None

    # -- serialization --------------------------------------------------------
    def to_dict(self, include_children: bool = True) -> dict:
        data = {
            "id": self.id,
            "name": self.name,
            "active": self.active,
            "tag": self.tag,
            "layer": self.layer,
            "components": [comp.serialize() for comp in self.components],
        }
        if include_children:
            data["children"] = [child.to_dict(True) for child in self.children]
        return data

    @classmethod
    def from_dict(cls, data: dict, scene: Optional["Scene"] = None) -> "GameObject":
        from .component_registry import get_component_type

        obj = cls(str(data.get("name", "GameObject")), scene)
        obj.id = str(data.get("id") or new_id())
        obj.active = bool(data.get("active", True))
        obj.tag = str(data.get("tag", "Untagged"))
        obj.layer = int(data.get("layer", 0) or 0)
        # Start from a clean slate, then load the stored Transform.
        obj.components.clear()
        for comp_data in data.get("components", []):
            type_name = comp_data.get("type", "Component")
            comp_cls = get_component_type(type_name)
            if comp_cls is None:
                continue
            component = comp_cls()
            component.game_object = obj
            component.deserialize(comp_data, scene)
            component._attached = True
            obj.components.append(component)
            if isinstance(component, Transform):
                obj.transform = component
            component.on_attach()
        if not obj.components or not isinstance(obj.components[0], Transform):
            transform = Transform()
            transform.game_object = obj
            obj.components.insert(0, transform)
            obj.transform = transform
        for child_data in data.get("children", []):
            child = cls.from_dict(child_data, scene)
            child.parent = obj
            obj.children.append(child)
        return obj

    def duplicate(self, new_name: str | None = None) -> "GameObject":
        clone = GameObject.from_dict(self.to_dict(True), None)
        clone.name = new_name or f"{self.name} (1)"
        clone.remap_ids()
        return clone

    def remap_ids(self) -> None:
        self.id = new_id()
        for comp in self.components:
            comp.cid = new_id()
        for child in self.children:
            child.remap_ids()

    def __repr__(self) -> str:
        return f"<GameObject {self.name!r} id={self.id}>"


# ---------------------------------------------------------------------------
# Scene
# ---------------------------------------------------------------------------

class Scene:
    def __init__(self, name: str = "Untitled"):
        self.name = name
        self.objects: List[GameObject] = []
        self.background = Color.from_hex("#151a22")
        self.gravity = Vec2(0, 980)
        # "2d" uses the orthographic renderer, "3d" the perspective one.
        self.render_mode = "2d"
        self.path: Optional[str] = None
        self._destroy_queue: List[GameObject] = []
        self.metadata: Dict[str, Any] = {}

    # -- objects --------------------------------------------------------------
    def create_object(self, name: str = "GameObject", parent: Optional[GameObject] = None) -> GameObject:
        obj = GameObject(name, self)
        if parent is not None:
            obj.parent = parent
            parent.children.append(obj)
        else:
            self.objects.append(obj)
        return obj

    def add_object(self, obj: GameObject, parent: Optional[GameObject] = None) -> GameObject:
        obj._propagate_scene(self)
        if parent is not None:
            obj.parent = parent
            parent.children.append(obj)
        else:
            obj.parent = None
            self.objects.append(obj)
        return obj

    def remove_object(self, obj: GameObject, destroy_children: bool = True) -> None:
        for comp in list(obj.components):
            comp.on_detach()
        if destroy_children:
            for child in list(obj.children):
                self.remove_object(child, True)
        if obj.parent is not None:
            if obj in obj.parent.children:
                obj.parent.children.remove(obj)
        elif obj in self.objects:
            self.objects.remove(obj)
        obj.destroyed = True
        obj.scene = None

    def mark_destroyed(self, obj: GameObject) -> None:
        if obj not in self._destroy_queue:
            self._destroy_queue.append(obj)

    def flush_destroyed(self) -> None:
        while self._destroy_queue:
            obj = self._destroy_queue.pop(0)
            if obj.destroyed:
                continue
            for comp in list(obj.components):
                comp.on_destroy()
            self.remove_object(obj)
        self._destroy_queue.clear()

    # -- queries --------------------------------------------------------------
    def all_objects(self) -> List[GameObject]:
        result: List[GameObject] = []

        def walk(obj: GameObject):
            result.append(obj)
            for child in obj.children:
                walk(child)

        for root in self.objects:
            walk(root)
        return result

    def iter_objects(self) -> Iterator[GameObject]:
        for root in self.objects:
            yield from root.iter_self_and_children()

    def find_by_id(self, object_id: str) -> Optional[GameObject]:
        for obj in self.iter_objects():
            if obj.id == object_id:
                return obj
        return None

    def find(self, name: str) -> Optional[GameObject]:
        for root in self.objects:
            found = root.find(name)
            if found is not None:
                return found
        return None

    def find_with_tag(self, tag: str) -> Optional[GameObject]:
        for root in self.objects:
            found = root.find_with_tag(tag)
            if found is not None:
                return found
        return None

    def find_all_with_tag(self, tag: str) -> List[GameObject]:
        return [obj for obj in self.iter_objects() if obj.tag == tag]

    def find_component(self, cls: Type[Component]):
        for obj in self.iter_objects():
            comp = obj.get_component(cls)
            if comp is not None:
                return comp
        return None

    def camera(self):
        from .components import Camera

        best = None
        for obj in self.iter_objects():
            if not obj.active_in_hierarchy:
                continue
            cam = obj.get_component(Camera)
            if cam is not None and cam.enabled:
                if cam.primary:
                    return cam
                if best is None:
                    best = cam
        return best

    # -- serialization --------------------------------------------------------
    @property
    def is_3d(self) -> bool:
        return self.render_mode == "3d"

    def to_dict(self) -> dict:
        return {
            "format": SCENE_FORMAT,
            "name": self.name,
            "background": encode_value(self.background),
            "gravity": encode_value(self.gravity),
            "render_mode": self.render_mode,
            "objects": [obj.to_dict(True) for obj in self.objects],
            "metadata": encode_value(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Scene":
        scene = cls(str(data.get("name", "Untitled")))
        scene.background = decode_value(data.get("background"), None) or Color.from_hex("#151a22")
        gravity = decode_value(data.get("gravity"), None)
        scene.gravity = gravity if isinstance(gravity, Vec2) else Vec2(0, 980)
        mode = str(data.get("render_mode", "2d")).lower()
        scene.render_mode = "3d" if mode == "3d" else "2d"
        scene.metadata = decode_value(data.get("metadata"), None) or {}
        for obj_data in data.get("objects", []):
            obj = GameObject.from_dict(obj_data, scene)
            obj._propagate_scene(scene)
            scene.objects.append(obj)
            # Second pass so cross-object references resolve.
        scene._resolve_references(data)
        return scene

    def _resolve_references(self, data: dict) -> None:
        # References are resolved while creating components; re-run the decode
        # over every stored component dict now that all ids exist.
        def walk(obj: GameObject, obj_data: dict):
            from .component_registry import get_component_type

            for comp, comp_data in zip(obj.components, obj_data.get("components", [])):
                for key, value in comp_data.items():
                    if isinstance(value, dict) and "$ref" in value:
                        setattr(comp, key, self.find_by_id(value["$ref"]))
            for child, child_data in zip(obj.children, obj_data.get("children", [])):
                walk(child, child_data)

        for obj, obj_data in zip(self.objects, data.get("objects", [])):
            walk(obj, obj_data)

    def save(self, path: str) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(self.to_dict(), handle, indent=2)
        self.path = path

    @classmethod
    def load(cls, path: str) -> "Scene":
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        scene = cls.from_dict(data)
        scene.path = path
        return scene

    def clone(self) -> "Scene":
        clone = Scene.from_dict(self.to_dict())
        clone.path = self.path
        return clone

    def stats(self) -> dict:
        objects = self.all_objects()
        return {
            "objects": len(objects),
            "components": sum(len(o.components) for o in objects),
        }

    def __repr__(self) -> str:
        return f"<Scene {self.name!r} objects={len(self.all_objects())}>"

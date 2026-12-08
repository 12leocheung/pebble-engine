"""Central registry mapping component type names to classes.

Components register themselves with ``@register_component``.  Scenes and
prefabs are stored as JSON keyed by these stable type names, so renaming a
Python class never breaks saved projects as long as ``type_name`` is kept.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Type

__all__ = [
    "register_component", "get_component_type", "component_types",
    "component_categories", "is_registered", "create_component",
]

_REGISTRY: Dict[str, type] = {}
_CATEGORIES: Dict[str, str] = {}


def register_component(cls=None, *, category: str = "Misc"):
    """Class decorator: register a Component subclass by its type_name."""

    def _wrap(klass):
        type_name = getattr(klass, "type_name", klass.__name__)
        if not type_name:
            type_name = klass.__name__
        klass.type_name = type_name
        _REGISTRY[type_name] = klass
        _CATEGORIES[type_name] = getattr(klass, "category", category)
        return klass

    if cls is None:
        return _wrap
    return _wrap(cls)


def get_component_type(type_name: str) -> Type | None:
    return _REGISTRY.get(type_name)


def component_types() -> List[Type]:
    """All registered component classes sorted by category then label."""
    return sorted(
        _REGISTRY.values(),
        key=lambda c: (getattr(c, "category", "Misc"), getattr(c, "label", c.type_name)),
    )


def component_categories() -> Dict[str, List[Type]]:
    grouped: Dict[str, List[Type]] = {}
    for cls in component_types():
        grouped.setdefault(getattr(cls, "category", "Misc"), []).append(cls)
    return grouped


def is_registered(type_name: str) -> bool:
    return type_name in _REGISTRY


def create_component(type_name: str):
    cls = _REGISTRY.get(type_name)
    if cls is None:
        raise KeyError(f"Unknown component type: {type_name!r}")
    return cls()


def iter_type_names() -> Iterable[str]:
    return _REGISTRY.keys()

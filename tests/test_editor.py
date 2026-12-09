"""Editor integration tests (offscreen)."""

from __future__ import annotations

import os

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDoubleSpinBox, QPushButton

from pebble.components import SpriteRenderer, VisualScript
from pebble.editor.document import EditorDocument
from pebble.editor.graph_editor import GraphEditorDialog
from pebble.editor.main_window import MainWindow
from pebble.editor.scene_view import EditCanvas
from pebble.math2d import Vec2
from pebble.physics import BoxCollider
from pebble.scene import Scene


@pytest.fixture()
def window(qapp, platformer_project):
    win = MainWindow(platformer_project)
    win.resize(1400, 860)
    win.show()
    qapp.processEvents()
    yield win
    win._force_close = True
    win.close()
    qapp.processEvents()


def test_window_builds_with_all_panels(window, qapp):
    document = window.document
    assert document.scene_name == "Main"
    assert len(document.scene.all_objects()) > 10
    assert window.hierarchy.tree.topLevelItemCount() == len(document.scene.objects)
    assert window.assets.list.count() > 5
    assert window.inspector.content_layout.count() > 1
    assert window.console.messages()
    qapp.processEvents()


def test_hierarchy_filters_by_kind_and_searches_tags(window, qapp):
    from pebble.editor.hierarchy import object_kinds

    panel = window.hierarchy
    document = window.document
    player = document.scene.find("Player")
    assert {"sprite", "script"} <= set(object_kinds(player).split("|"))

    panel.kind_filter.setCurrentIndex(3)          # Cameras
    qapp.processEvents()
    camera = document.scene.find("Main Camera")
    assert not panel._items[camera.id].isHidden()
    assert panel._items[player.id].isHidden()

    panel.kind_filter.setCurrentIndex(0)
    panel.search.setText("coin")                  # the tag, not just the name
    qapp.processEvents()
    visible = [item.text(0) for item in panel._items.values() if not item.isHidden()]
    assert visible and all("coin" in name.lower() for name in visible)


def test_hierarchy_keeps_open_branches_open(window, qapp):
    panel = window.hierarchy
    document = window.document
    parent = document.create_object("Group")
    child = document.create_object("Child")
    document.set_parent(child, parent)
    qapp.processEvents()
    # A big scene opens as a short list: branches start closed.
    assert not panel._items[parent.id].isExpanded()

    panel._items[parent.id].setExpanded(True)
    qapp.processEvents()
    panel.rebuild()
    assert panel._items[parent.id].isExpanded()


def test_clicking_the_arrow_folds_a_branch(window, qapp):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    panel = window.hierarchy
    document = window.document
    parent = document.create_object("Group")
    child = document.create_object("Child")
    document.set_parent(child, parent)
    qapp.processEvents()

    item = panel._items[parent.id]
    item.setExpanded(True)
    qapp.processEvents()
    tree = panel.tree
    tree.scrollToItem(item)
    qapp.processEvents()
    rect = tree.visualItemRect(item)
    QTest.mouseClick(tree.viewport(), Qt.LeftButton, Qt.NoModifier,
                     QPoint(tree.indentation() // 2, rect.center().y()))
    qapp.processEvents()
    assert not item.isExpanded()


def test_selection_inspector_and_property_edit(window, qapp):
    document = window.document
    player = document.scene.find("Player")
    document.select([player.id])
    qapp.processEvents()

    assert document.primary_object() is player
    assert window.hierarchy.tree.selectedItems()
    spins = [s for s in window.inspector.findChildren(QDoubleSpinBox) if s.suffix() == "\u00b0"]
    assert spins
    rotation = spins[0]
    rotation.setValue(20)
    qapp.processEvents()
    assert player.transform.rotation == pytest.approx(20)
    assert document.dirty
    document.undo()
    assert document.scene.find("Player").transform.rotation == pytest.approx(0)


def test_scene_picking_and_move_gizmo(window, qapp):
    document = window.document
    player = document.scene.find("Player")
    document.select([player.id])
    canvas = window.scene_view.canvas
    canvas.resize(820, 560)
    qapp.processEvents()
    canvas.tool = "move"

    hit = canvas.object_at(player.transform.world_position)
    assert hit is player

    start = player.transform.world_position.copy()
    origin = canvas.world_to_screen(start).toPoint()
    QTest.mousePress(canvas, Qt.LeftButton, Qt.NoModifier, origin)
    QTest.mouseMove(canvas, origin + QPoint(70, 0), 15)
    QTest.mouseRelease(canvas, Qt.LeftButton, Qt.NoModifier, origin + QPoint(70, 0))
    qapp.processEvents()
    assert player.transform.world_position.x > start.x + 0.5
    assert document.undo_label() == "Move"
    document.undo()
    assert document.scene.find("Player").transform.world_position == start


def test_hierarchy_rename_reparent_and_delete(window, qapp):
    document = window.document
    player = document.scene.find("Player")
    child = document.scene.find("Dust")
    document.rename_object(player, "Hero")
    qapp.processEvents()
    assert document.scene.find("Hero") is player
    assert window.hierarchy.tree.topLevelItemCount() == len(document.scene.objects)

    document.set_parent(child, player)
    assert child.parent is player
    document.undo()
    assert document.scene.find("Dust").parent is not None  # Dust was already a child

    temp = document.create_object("Temporary")
    assert window.hierarchy.tree.topLevelItemCount() == len(document.scene.objects)
    document.select([temp.id])
    document.delete_selected()
    assert document.scene.find("Temporary") is None


def test_prefab_save_and_instantiate(window, qapp, tmp_path):
    document = window.document
    player = document.scene.find("Player")
    rel = document.save_prefab(player, "assets/hero.pebbleprefab")
    before = len(document.scene.all_objects())
    clone = document.instantiate_prefab(rel, Vec2(0, 0))
    assert clone is not None
    assert len(document.scene.all_objects()) > before
    assert clone.get_component(SpriteRenderer) is not None
    document.undo()
    assert len(document.scene.all_objects()) == before


def test_graph_editor_opens_edits_and_saves(window, qapp):
    document = window.document
    coin = next(obj for obj in document.scene.iter_objects() if obj.tag == "Coin")
    component = coin.get_component(VisualScript)
    assert component is not None
    dialog = GraphEditorDialog(document, component, window)
    dialog.show()
    qapp.processEvents()
    try:
        assert len(dialog.view.node_items) == len(component.graph["nodes"])
        before = len(component.graph["nodes"])
        item = dialog.view.add_node("flow_branch", dialog.view.mapToScene(40, 40))
        assert item is not None
        assert dialog._dirty
        dialog.apply()
        assert len(component.graph["nodes"]) == before + 1
        assert any(node["type"] == "flow_branch" for node in component.graph["nodes"])
    finally:
        dialog.close()
        qapp.processEvents()


def test_play_pause_step_stop_and_render(window, qapp):
    document = window.document
    canvas = window.scene_view.canvas
    canvas.resize(900, 600)
    image = canvas.grab().toImage()
    assert not image.isNull()
    assert image.width() == 900

    document.play()
    assert document.play_state == "playing"
    assert document.runtime is not None
    for _ in range(10):
        document.tick(1 / 60)
    assert document.runtime.errors == []
    document.pause()
    assert document.play_state == "paused"
    document.step()
    assert document.play_state == "paused"
    document.stop()
    assert document.play_state == "stopped"
    assert not document.is_playing
    assert window.scene_view.stack.currentWidget() is canvas


def test_scene_save_reload_preserves_state(window, qapp, platformer_project):
    document = window.document
    player = document.scene.find("Player")
    document.set_property(player.transform, "rotation", 27.0, label="Test Rotation")
    document.save_scene()
    assert not document.dirty

    loaded = platformer_project.load_scene(document.scene_path)
    restored = loaded.find("Player")
    assert restored is not None
    assert restored.transform.rotation == pytest.approx(27.0)
    assert restored.transform.position == player.transform.position

    fresh = MainWindow(platformer_project)
    try:
        assert fresh.document.scene.find("Player").transform.rotation == pytest.approx(27.0)
    finally:
        fresh._force_close = True
        fresh.close()
        qapp.processEvents()


def test_editor_document_undo_redo_and_scene_switch(window, qapp, platformer_project):
    document = EditorDocument(platformer_project)
    assert document.scene_path == "scenes/Main.pebblescene"
    obj = document.create_object("UndoMe")
    assert document.scene.find("UndoMe") is obj
    document.undo()
    assert document.scene.find("UndoMe") is None
    document.redo()
    assert document.scene.find("UndoMe") is not None

    document.new_scene("Second")
    assert document.scene_name == "Second"
    assert "scenes/Second.pebblescene" in platformer_project.scene_paths()
    document.open_scene("scenes/Main.pebblescene")
    assert document.scene_name == "Main"


def _send_mouse(canvas, kind, position, button=Qt.LeftButton, buttons=Qt.LeftButton):
    event = QMouseEvent(kind, QPointF(position), canvas.mapToGlobal(QPointF(position)),
                        button, buttons, Qt.NoModifier)
    if kind == QMouseEvent.MouseButtonPress:
        canvas.mousePressEvent(event)
    elif kind == QMouseEvent.MouseMove:
        canvas.mouseMoveEvent(event)
    else:
        canvas.mouseReleaseEvent(event)


def _canvas_for(document, qapp, size=(900, 600)):
    canvas = EditCanvas(document)
    canvas.resize(*size)
    canvas.show()
    qapp.processEvents()
    return canvas


def test_move_arrows_drag_objects_with_select_tool(qapp, blank_project):
    document = EditorDocument(blank_project)
    obj = document.create_object("Crate")
    obj.transform.position = Vec2(0, 0)
    canvas = _canvas_for(document, qapp)
    document.select([obj.id])
    canvas.tool = "select"
    qapp.processEvents()

    origin = canvas.world_to_screen(obj.transform.world_position)
    arrow = QPointF(origin.x() + 44, origin.y())
    # The handles are visible in Select mode, so they must also be draggable.
    assert canvas._hit_gizmo(arrow) == "x"
    _send_mouse(canvas, QMouseEvent.MouseButtonPress, arrow)
    _send_mouse(canvas, QMouseEvent.MouseMove, QPointF(arrow.x() + 80, arrow.y() + 30))
    _send_mouse(canvas, QMouseEvent.MouseButtonRelease,
                QPointF(arrow.x() + 80, arrow.y() + 30), Qt.NoButton, Qt.NoButton)
    qapp.processEvents()

    assert obj.transform.position.x > 0.5
    assert obj.transform.position.y == pytest.approx(0, abs=1e-6)
    assert document.undo_label() == "Move"

    document.undo()
    assert document.scene.find("Crate").transform.position == Vec2(0, 0)


def test_collider_shapes_are_edited_without_touching_the_sprite(qapp, blank_project):
    document = EditorDocument(blank_project)
    obj = document.create_object("Crate")
    obj.transform.position = Vec2(0, 0)
    renderer = obj.add_component(SpriteRenderer)
    image = QImage(64, 64, QImage.Format_ARGB32)
    image.fill(QColor("#ffffff"))
    assert image.save(os.path.join(blank_project.root, "assets", "crate.png"))
    blank_project.assets.invalidate()
    renderer.sprite = "assets/crate.png"

    collider = obj.add_component(BoxCollider)
    assert document.fit_collider_to_sprite(collider)
    assert collider.size == Vec2(0.64, 0.64)
    sprite_size = renderer.world_size(document.assets)
    assert sprite_size == Vec2(0.64, 0.64)

    canvas = _canvas_for(document, qapp)
    document.select([obj.id])
    canvas.set_collider_edit(True, collider)
    qapp.processEvents()

    corner = dict(canvas._collider_handles(collider))["c2"]
    _send_mouse(canvas, QMouseEvent.MouseButtonPress, corner)
    target = QPointF(corner.x() + 25, corner.y() + 25)
    _send_mouse(canvas, QMouseEvent.MouseMove, target)
    _send_mouse(canvas, QMouseEvent.MouseButtonRelease, target, Qt.NoButton, Qt.NoButton)
    qapp.processEvents()

    assert collider.size.x > 0.7 and collider.size.y > 0.7
    # Only the collider changed: sprite size, scale and position are untouched.
    assert renderer.world_size(document.assets) == sprite_size
    assert renderer.size == Vec2(0, 0)
    assert obj.transform.scale == Vec2(1, 1)
    assert obj.transform.position == Vec2(0, 0)
    assert document.undo_label() == "Edit Collider"


def test_inspector_offers_collider_shape_editing(window, qapp):
    document = window.document
    target = next((obj for obj in document.scene.iter_objects()
                   if obj.get_component(BoxCollider) is not None), None)
    assert target is not None
    document.select([target.id])
    qapp.processEvents()
    labels = {button.text() for button in window.inspector.findChildren(QPushButton)}
    assert "Edit Shape in Scene" in labels
    assert "Fit to Sprite" in labels

"""3D mode: camera math, Z serialization, rendering and editor wiring."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest

from pebble.components import Camera, ShapeRenderer
from pebble.editor.main_window import MainWindow
from pebble.math2d import Vec2
from pebble.math3d import Vec3
from pebble.render3d import Camera3D
from pebble.runtime import Runtime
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


def test_perspective_projection_follows_screen_axes():
    camera = Camera3D(Vec3(0, 0, 0), 0.0, 0.0, 10.0, 60.0, "perspective", 10.0, (800, 600))
    center = camera.project(Vec3(0, 0, 0))
    assert center is not None
    assert center[0] == pytest.approx(400.0)
    assert center[1] == pytest.approx(300.0)
    assert center[2] == pytest.approx(10.0)

    # +X is screen right and +Y is screen down, matching the 2D conventions.
    assert camera.project(Vec3(1, 0, 0))[0] > 400
    assert camera.project(Vec3(0, 1, 0))[1] > 300

    # Further away means smaller on screen.
    assert camera.pixels_per_unit(10.0) > camera.pixels_per_unit(20.0)
    # Behind the camera is not drawable.
    assert camera.project(Vec3(0, 0, -50)) is None


def test_pitch_raises_the_camera_and_keeps_the_focus_centred():
    camera = Camera3D(Vec3(0, 0, 0), 0.0, 30.0, 10.0, 60.0, "perspective", 10.0, (800, 600))
    # Y is down, so a positive pitch puts the eye above the focus point.
    assert camera.eye.y == pytest.approx(-5.0)
    assert camera.project(Vec3(0, 0, 0))[1] == pytest.approx(300.0)
    # Something below the focus point draws below the centre.
    assert camera.project(Vec3(0, 2, 0))[1] > 300.0


def test_screen_to_plane_unprojects_back_to_world():
    camera = Camera3D(Vec3(0, 0, 0), 25.0, 20.0, 14.0, 60.0, "perspective", 10.0, (800, 600))
    hit = camera.screen_to_plane(Vec2(400, 300), 0.0)
    assert hit is not None
    assert hit.x == pytest.approx(0.0, abs=1e-6)
    assert hit.y == pytest.approx(0.0, abs=1e-6)
    projected = camera.project(hit)
    assert projected[0] == pytest.approx(400.0, abs=1e-4)
    assert projected[1] == pytest.approx(300.0, abs=1e-4)


def test_pointer_capture_requests_release_and_relative_motion():
    from pebble.input import Input

    state = Input()
    calls = []
    state.add_mouse_lock_listener(lambda: calls.append(state.mouse_lock_wanted))

    state.lock_mouse(True)
    assert state.mouse_lock_wanted is True
    # Asking is not locking: the view confirms once it has the pointer.
    assert state.mouse_locked is False
    state.set_mouse_locked(True)
    assert state.mouse_locked is True

    # Esc releases the cursor without forgetting that the game wants it.
    state.unlock_mouse()
    assert state.mouse_locked is False
    assert state.mouse_lock_wanted is True

    state.feed_mouse_delta(4, -2)
    state.feed_mouse_delta(1, 1)
    assert state.mouse_delta.x == pytest.approx(5.0)
    assert state.mouse_delta.y == pytest.approx(-1.0)
    state.end_frame()
    assert state.mouse_delta.x == pytest.approx(0.0)

    state.lock_mouse(False)
    assert state.mouse_lock_wanted is False
    assert calls == [True, True, False]


def test_captured_view_turns_offsets_from_the_middle_into_look_motion(qapp):
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent

    from pebble.runtimeview import GameSurface

    runtime = Runtime(Scene("Capture"))
    surface = GameSurface(runtime)
    surface.resize(400, 300)
    surface._compute_fit()
    surface._warp_to_center = lambda: None
    surface._locked = True
    surface._lock_center = surface.rect().center()

    center = surface._lock_center
    point = QPointF(center.x() + 10, center.y() - 4)
    event = QMouseEvent(QEvent.Type.MouseMove, point, Qt.MouseButton.NoButton,
                        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    surface.mouseMoveEvent(event)

    # Deltas are reported in game pixels, so a scaled-down editor window feels
    # the same as a full-size player window.
    assert runtime.input.mouse_delta.x == pytest.approx(10 / surface._scale)
    assert runtime.input.mouse_delta.y == pytest.approx(-4 / surface._scale)


def test_transform_z_round_trips_and_children_inherit_depth():
    scene = Scene("Depth")
    parent = scene.create_object("Parent")
    parent.transform.position_z = 2.5
    child = scene.create_object("Child", parent)
    child.transform.position_z = -0.5
    assert child.transform.world_z == pytest.approx(2.0)

    restored = Scene.from_dict(scene.to_dict())
    assert restored.find("Parent").transform.position_z == pytest.approx(2.5)
    assert restored.find("Child").transform.position_z == pytest.approx(-0.5)
    assert restored.find("Child").transform.world_z == pytest.approx(2.0)


def test_scene_render_mode_round_trips_and_defaults_to_2d():
    scene = Scene("Mode")
    assert scene.render_mode == "2d"
    assert not scene.is_3d
    scene.render_mode = "3d"
    assert Scene.from_dict(scene.to_dict()).is_3d
    assert not Scene.from_dict({"name": "Old"}).is_3d


def test_runtime_renders_a_3d_scene_through_the_perspective_camera():
    scene = Scene("Three")
    scene.render_mode = "3d"
    camera_object = scene.create_object("Main Camera")
    camera = camera_object.add_component(Camera)
    camera.distance = 10.0
    camera.pitch = 18.0

    near = scene.create_object("Near")
    near_shape = near.add_component(ShapeRenderer)
    near_shape.size = Vec2(2.4, 2.4)

    far = scene.create_object("Far")
    far.add_component(ShapeRenderer).size = Vec2(2.4, 2.4)
    far.transform.position_z = 6.0

    runtime = Runtime(scene, None, (640, 360))
    runtime.start()
    runtime.tick(1.0 / 60.0)
    image = runtime.capture_frame(640, 360)

    assert not runtime.errors
    assert runtime.renderer3d.draw_calls > 0
    assert runtime.camera3d.depth_of(Vec3(0, 0, 6)) > runtime.camera3d.depth_of(Vec3(0, 0, 0))
    # The near rectangle covers the middle of the frame.
    assert image.pixelColor(320, 180) != QColor("#151a22")


def test_editor_has_a_3d_tab_and_toggles_the_scene_mode(window, qapp):
    titles = [window.tabs.tabText(i) for i in range(window.tabs.count())]
    assert titles == ["Scene", "3D", "Game"]

    window.mode_3d_action.trigger()
    qapp.processEvents()
    assert window.document.scene.is_3d
    assert window.tabs.currentWidget() is window.view3d
    assert window.mode_3d_action.isChecked()
    assert window.document.undo_label() == "3D Mode"

    window.mode_3d_action.trigger()
    qapp.processEvents()
    assert not window.document.scene.is_3d
    assert window.tabs.currentWidget() is window.scene_view


def test_3d_view_renders_and_picks_objects(window, qapp):
    document = window.document
    view = window.view3d
    view.resize(800, 500)
    qapp.processEvents()

    target = document.scene.find("Player")
    for obj in document.scene.iter_objects():
        obj.active = obj is target
    target.transform.position_z = 0.0
    view.target = Vec3(target.transform.world_position.x,
                       target.transform.world_position.y, 0.0)
    view.distance = 8.0
    view.yaw = 0.0
    view.pitch = 18.0

    image = view.grab().toImage()
    assert not image.isNull()

    document.clear_selection()
    projected = view.camera().project(Vec3(target.transform.world_position.x,
                                           target.transform.world_position.y, 0.0))
    assert projected is not None
    QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier,
                     QPoint(int(projected[0]), int(projected[1])))
    qapp.processEvents()
    assert document.selection == [target.id]

    QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, QPoint(6, 6))
    qapp.processEvents()
    assert document.selection == []


def test_mesh_renderer_builds_six_faces_and_a_floor_has_one():
    from pebble.components import MeshRenderer

    scene = Scene("Mesh")
    obj = scene.create_object("Box")
    mesh = obj.add_component(MeshRenderer)
    mesh.size = Vec2(2.0, 1.0)
    mesh.depth = 0.5

    from pebble.render3d import Renderer3D

    faces = Renderer3D(None).mesh_faces(mesh)
    assert len(faces) == 6
    assert all(abs(normal.length() - 1.0) < 1e-6 for normal, _corners in faces)
    back = [corners for normal, corners in faces if normal.z > 0.9][0]
    assert all(point.z == pytest.approx(0.25) for point in back)

    # Yaw turns the normals with the geometry, so a box always shows its sides.
    mesh.yaw = 90.0
    turned = Renderer3D(None).mesh_faces(mesh)
    normals = [normal for normal, _corners in turned]
    assert any(normal.x < -0.99 for normal in normals)

    mesh.mesh = "floor"
    floor = Renderer3D(None).mesh_faces(mesh)
    assert len(floor) == 1
    assert floor[0][0].y == pytest.approx(-1.0)  # -Y is up on screen


def test_directional_light_shades_faces_by_their_normal():
    from pebble.math2d import Color as PebbleColor
    from pebble.render3d import Light3D

    light = Light3D(yaw=-35.0, elevation=52.0, ambient=0.4)
    top = light.factor(Vec3(0, -1, 0))
    front = light.factor(Vec3(0, 0, -1))
    bottom = light.factor(Vec3(0, 1, 0))
    assert top > front > bottom
    assert bottom == pytest.approx(0.4)

    white = PebbleColor(1.0, 1.0, 1.0, 1.0)
    assert light.shade(white, Vec3(0, 1, 0)).r == pytest.approx(0.4)
    # Turning the light overhead brightens the top face and darkens the front.
    overhead = Light3D(yaw=0.0, elevation=89.0, ambient=0.4)
    assert overhead.factor(Vec3(0, -1, 0)) > light.factor(Vec3(0, -1, 0))
    assert overhead.factor(Vec3(0, 0, -1)) < light.factor(Vec3(0, 0, -1))


def test_mesh_and_light_round_trip_with_the_scene():
    from pebble.components import DirectionalLight, MeshRenderer

    scene = Scene("Lit3D")
    scene.render_mode = "3d"
    box = scene.create_object("Box")
    mesh = box.add_component(MeshRenderer)
    mesh.size = Vec2(3.0, 0.6)
    mesh.depth = 2.0
    mesh.yaw = 25.0
    from pebble.math2d import Color

    mesh.color = Color.from_hex("#8aa6c4")

    sun = scene.create_object("Sun").add_component(DirectionalLight)
    sun.yaw = -38.0
    sun.elevation = 54.0
    sun.ambient = 0.4

    restored = Scene.from_dict(scene.to_dict())
    loaded = restored.find("Box").get_component(MeshRenderer)
    assert loaded.depth == pytest.approx(2.0)
    assert loaded.yaw == pytest.approx(25.0)
    assert loaded.size.x == pytest.approx(3.0)
    loaded_sun = restored.find("Sun").get_component(DirectionalLight)
    assert loaded_sun.elevation == pytest.approx(54.0)
    assert loaded_sun.ambient == pytest.approx(0.4)


def test_runtime_renders_lit_meshes_from_the_scene_light():
    from pebble.components import DirectionalLight, MeshRenderer

    scene = Scene("Solid")
    scene.render_mode = "3d"
    camera_object = scene.create_object("Main Camera")
    camera = camera_object.add_component(Camera)
    camera.distance = 8.0
    camera.pitch = 20.0

    sun = scene.create_object("Sun").add_component(DirectionalLight)
    sun.yaw = -30.0
    sun.elevation = 50.0

    box = scene.create_object("Box")
    mesh = box.add_component(MeshRenderer)
    mesh.size = Vec2(2.0, 2.0)
    mesh.depth = 2.0

    runtime = Runtime(scene, None, (640, 360))
    runtime.start()
    runtime.tick(1.0 / 60.0)
    image = runtime.capture_frame(640, 360)

    assert runtime.errors == []
    assert runtime.renderer3d.light.yaw == pytest.approx(-30.0)
    # A pitched camera sees the front and the top of the box.
    assert runtime.renderer3d.draw_calls >= 2
    assert image.pixelColor(320, 180) != QColor("#151a22")


def test_a_farther_object_never_paints_over_a_nearer_wall():
    """Occlusion follows distance; a sorting layer only breaks exact ties."""
    from pebble.components import DirectionalLight, MeshRenderer
    from pebble.math2d import Color

    scene = Scene("Occlusion")
    scene.render_mode = "3d"
    camera = scene.create_object("Main Camera").add_component(Camera)
    camera.first_person = True
    camera.yaw = 0.0
    camera.pitch = 0.0
    scene.create_object("Sun").add_component(DirectionalLight)

    wall = scene.create_object("Wall").add_component(MeshRenderer)
    wall.size = Vec2(20.0, 20.0)
    wall.depth = 0.5
    wall.color = Color(0.9, 0.15, 0.15, 1.0)
    wall.sorting_layer = -2
    wall.shadow = False
    wall.transform.position_z = 5.0

    # On a *higher* sorting layer, but further away: the wall still hides it.
    crate = scene.create_object("Crate").add_component(MeshRenderer)
    crate.size = Vec2(4.0, 4.0)
    crate.depth = 1.0
    crate.color = Color(0.15, 0.3, 0.95, 1.0)
    crate.sorting_layer = 0
    crate.shadow = False
    crate.transform.position_z = 9.0

    runtime = Runtime(scene, None, (320, 180))
    runtime.start()
    runtime.tick(1.0 / 60.0)
    image = runtime.capture_frame(320, 180)

    assert runtime.errors == []
    centre = image.pixelColor(160, 90)
    assert centre.red() > centre.blue()


def test_large_floors_are_split_so_they_sort_cell_by_cell():
    from pebble.render3d import Renderer3D

    quad = [Vec3(-28, 0, -28), Vec3(28, 0, -28), Vec3(28, 0, 28), Vec3(-28, 0, 28)]
    cells = Renderer3D._split_quad(quad)
    assert len(cells) > 1
    assert all(len(cell) == 4 for cell in cells)
    # Cells tile the quad exactly: their centres stay inside it.
    centres = [sum((point.z for point in cell)) / 4.0 for cell in cells]
    assert min(centres) >= -28.0 and max(centres) <= 28.0

    small = [Vec3(-2, 0, -2), Vec3(2, 0, -2), Vec3(2, 0, 2), Vec3(-2, 0, 2)]
    assert Renderer3D._split_quad(small) == (small,)


def test_geometry_crossing_the_near_plane_is_clipped_not_dropped():
    from pebble.render3d import Renderer3D

    renderer = Renderer3D(None)
    renderer.camera = Camera3D(Vec3(0, 0, 0), 0.0, 0.0, 0.5, 60.0,
                               "perspective", 10.0, (640, 360))
    crossing = [Vec3(-1, -1, -5), Vec3(1, -1, -5), Vec3(1, 1, 5), Vec3(-1, 1, 5)]
    clipped = renderer._project_polygon(crossing)
    assert clipped is not None
    screen, depth = clipped
    assert len(screen) >= 3
    assert depth > renderer.camera.near

    behind = [Vec3(-1, -1, -6), Vec3(1, -1, -6), Vec3(1, 1, -6), Vec3(-1, 1, -6)]
    assert renderer._project_polygon(behind) is None


def test_2d_scene_draws_a_mesh_as_its_front_face():
    from pebble.components import MeshRenderer

    scene = Scene("Flat")
    scene.render_mode = "2d"
    camera_object = scene.create_object("Main Camera")
    camera = camera_object.add_component(Camera)
    camera.ortho_height = 8.0

    box = scene.create_object("Box")
    mesh = box.add_component(MeshRenderer)
    mesh.size = Vec2(4.0, 2.0)

    runtime = Runtime(scene, None, (320, 180))
    runtime.start()
    runtime.tick(1.0 / 60.0)
    image = runtime.capture_frame(320, 180)

    assert runtime.errors == []
    assert image.pixelColor(160, 90) != image.pixelColor(4, 4)


def test_cylinder_is_an_upright_column_with_caps():
    from pebble.components import MeshRenderer
    from pebble.render3d import Renderer3D

    scene = Scene("Column")
    mesh = scene.create_object("Column").add_component(MeshRenderer)
    mesh.mesh = "cylinder"
    mesh.size = Vec2(2.0, 2.0)
    mesh.depth = 2.0
    mesh.segments = 8

    faces = Renderer3D(None).mesh_faces(mesh)
    assert len(faces) == 10  # eight sides plus a cap at each end
    assert all(abs(normal.length() - 1.0) < 1e-6 for normal, _corners in faces)

    caps = [corners for normal, corners in faces if abs(normal.y) > 0.99]
    assert len(caps) == 2
    assert all(len(corners) == 8 for corners in caps)

    # The axis runs along Y, so every side face spans the full height.
    sides = [corners for normal, corners in faces if abs(normal.y) < 0.99]
    assert all(max(point.y for point in corners) - min(point.y for point in corners)
               == pytest.approx(2.0) for corners in sides)
    assert max(abs(point.x) for corners in sides for point in corners) == pytest.approx(1.0)


def test_wedge_is_a_five_sided_ramp():
    from pebble.components import MeshRenderer
    from pebble.render3d import Renderer3D

    scene = Scene("Ramp")
    mesh = scene.create_object("Ramp").add_component(MeshRenderer)
    mesh.mesh = "wedge"
    mesh.size = Vec2(2.0, 1.0)
    mesh.depth = 1.0

    faces = Renderer3D(None).mesh_faces(mesh)
    assert len(faces) == 5
    assert sorted(len(corners) for _normal, corners in faces) == [3, 3, 4, 4, 4]

    # The slope faces up the screen (-Y) and towards +X, and is not axis aligned.
    slope = [normal for normal, _corners in faces if normal.y < -0.4][0]
    assert slope.y < 0 and slope.x > 0


def test_pyramid_is_a_four_sided_spike():
    from pebble.components import MeshRenderer
    from pebble.render3d import Renderer3D

    scene = Scene("Spike")
    mesh = scene.create_object("Spike").add_component(MeshRenderer)
    mesh.mesh = "pyramid"
    mesh.size = Vec2(0.6, 1.2)
    mesh.depth = 0.6

    faces = Renderer3D(None).mesh_faces(mesh)
    assert sorted(len(corners) for _normal, corners in faces) == [3, 3, 3, 3, 4]

    # The point sits straight up (-Y) over the centre and the base is a square
    # at +Y, so a pyramid stands on the surface its collider does.
    points = [point for _normal, corners in faces for point in corners]
    apex = min(points, key=lambda point: point.y)
    assert apex.y == pytest.approx(-0.6)
    assert apex.x == pytest.approx(0.0) and apex.z == pytest.approx(0.0)
    base_normal, base = faces[-1]
    assert base_normal.y > 0.9
    assert all(point.y == pytest.approx(0.6) for point in base)
    assert max(abs(point.x) for point in base) == pytest.approx(0.3)


def test_fog_fades_distance_towards_the_sky():
    from pebble.render3d import Camera3D

    camera = Camera3D()
    camera.fog_start = 10.0
    camera.fog_end = 50.0
    assert camera.fog_factor(5.0) == pytest.approx(0.0)
    assert camera.fog_factor(30.0) == pytest.approx(0.45)
    assert camera.fog_factor(50.0) == pytest.approx(0.9)
    assert camera.fog_factor(90.0) == pytest.approx(0.9)

    # Fog Start 0 hazes from the camera; leaving Fog End at 0 switches it off.
    camera.fog_start = 0.0
    assert camera.fog_factor(40.0) == pytest.approx(0.72)
    camera.fog_end = 0.0
    assert camera.fog_factor(40.0) == pytest.approx(0.0)

    camera.fog_end = 50.0
    assert camera.copy().fog_end == pytest.approx(50.0)


def test_mesh_shadows_land_on_the_surface_below_and_follow_the_light():
    from pebble.components import MeshRenderer
    from pebble.render3d import Light3D, Renderer3D

    scene = Scene("Shadow")
    box = scene.create_object("Box")
    box.transform.position = Vec2(0.5, -0.25)
    mesh = box.add_component(MeshRenderer)
    mesh.size = Vec2(2.0, 1.0)
    mesh.depth = 1.0

    renderer = Renderer3D(None)
    renderer.light = Light3D(yaw=-40.0, elevation=55.0)
    shadow = renderer.shadow_polygon(mesh)
    assert shadow is not None
    assert len(shadow) >= 4

    # Every point sits on the base plane, half a unit below the object's origin.
    assert all(point.y == pytest.approx(box.transform.world_position.y + 0.5)
               for point in shadow)
    # The light comes from -X and -Z, so the shadow is pushed towards +X and +Z.
    assert sum(point.x for point in shadow) / len(shadow) > box.transform.world_position.x
    assert sum(point.z for point in shadow) / len(shadow) > 0.0

    mesh.shadow = False
    assert renderer.shadow_polygon(mesh) is None

    mesh.shadow = True
    mesh.mesh = "floor"
    assert renderer.shadow_polygon(mesh) is None


def test_shadows_add_one_draw_call_per_mesh():
    from pebble.components import DirectionalLight, MeshRenderer

    scene = Scene("Shadowed")
    scene.render_mode = "3d"
    camera = scene.create_object("Main Camera").add_component(Camera)
    camera.distance = 8.0
    camera.pitch = 20.0
    scene.create_object("Sun").add_component(DirectionalLight)
    box = scene.create_object("Box").add_component(MeshRenderer)
    box.size = Vec2(1.5, 1.5)

    def draws(cast: bool) -> int:
        box.shadow = cast
        runtime = Runtime(scene, None, (320, 180))
        runtime.start()
        runtime.tick(1.0 / 60.0)
        runtime.capture_frame(320, 180)
        assert runtime.errors == []
        return runtime.renderer3d.draw_calls

    assert draws(True) == draws(False) + 1


def test_first_person_camera_sits_at_its_own_position():
    viewport = (800, 600)
    eyes = Camera3D(Vec3(2, 3, 4), 90.0, 0.0, 12.0, 60.0, "perspective", 10.0, viewport,
                    first_person=True)
    assert (eyes.eye.x, eyes.eye.y, eyes.eye.z) == pytest.approx((2.0, 3.0, 4.0))
    # Yaw 90 looks towards +X, so a point further along X is dead centre.
    ahead = eyes.project(Vec3(12, 3, 4))
    assert ahead[0] == pytest.approx(400.0)
    assert ahead[1] == pytest.approx(300.0)

    # The orbit camera, by contrast, sits back from the focus point.
    orbit = Camera3D(Vec3(2, 3, 4), 90.0, 0.0, 12.0, 60.0, "perspective", 10.0, viewport)
    assert orbit.eye.x < 0
    assert eyes.copy().first_person is True


def test_first_person_camera_round_trips_with_the_scene():
    scene = Scene("Eyes")
    scene.render_mode = "3d"
    camera = scene.create_object("Main Camera").add_component(Camera)
    camera.first_person = True
    camera.yaw = 90.0

    restored = Scene.from_dict(scene.to_dict())
    loaded = restored.find("Main Camera").get_component(Camera)
    assert loaded.first_person is True
    assert loaded.yaw == pytest.approx(90.0)


def test_sprites_are_camera_facing_in_3d(platformer_project):
    """Sprites read as billboards from any angle, exactly like a 3D engine."""
    from pebble.components import SpriteRenderer

    scene = Scene("Billboard")
    scene.render_mode = "3d"
    camera = scene.create_object("Main Camera").add_component(Camera)
    camera.first_person = True
    camera.yaw = 90.0
    camera.pitch = 0.0

    sprite = scene.create_object("Pickup").add_component(SpriteRenderer)
    assert not hasattr(sprite, "billboard")
    sprite.sprite = "assets/player.png"
    sprite.size = Vec2(64, 64)
    sprite.transform.position = Vec2(3.0, 0.0)

    runtime = Runtime(scene, platformer_project.assets, (640, 360))
    runtime.start()
    runtime.tick(1.0 / 60.0)
    image = runtime.capture_frame(640, 360)
    assert runtime.errors == []

    # The camera looks straight along the old card plane, so a flat card would
    # vanish edge-on.  A billboard faces the viewer and covers the middle.
    assert runtime.renderer3d.draw_calls == 1
    assert image.pixelColor(320, 180) != QColor("#151a22")

# Visual scripting reference

![Visual script editor](visual-scripting.png)

Visual scripts are attached as a **Visual Script** component and edited in the graph
editor. They run through the same runtime and physics as Python scripts, so both can be
mixed on the same object.

## How a graph runs

- An **event node** starts a chain. Events include On Start, On Update, On Key Pressed,
  While Key Held, Every N Seconds, collision/trigger events and On UI Click.
- **Flow ports** (white) are execution links. Connect an event's `Then` port to an
  action's `In` port, then continue from that action's `Then`.
- **Data ports** (colored) pass values. Drag from an output port to a compatible input
  port. `Any` ports accept every type.
- If a data input is not connected, the value typed into the node field is used.
- Geometries can be chained freely. A graph can have multiple event chains.

## Graph editor

| Action | Control |
| --- | --- |
| Add a node | Toolbar **+ Add Node**, right-click → Add Node |
| Search nodes | Type in the Add Node dialog (searches titles, categories and descriptions) |
| Connect | Drag from a port to a compatible port |
| Select | Click, Ctrl+click to add, drag a rubber band |
| Move | Drag the node header |
| Duplicate | **Ctrl+D** |
| Delete | **Delete** |
| Frame all | **F** |
| Zoom / pan | Mouse wheel / middle-drag |

Edits are applied to the component when you press **Save** or close the window. The whole
edit becomes a single undo step in the scene.

## Node reference

### Events

| Node | Fires |
| --- | --- |
| On Start | Once when play mode starts |
| On Update | Every frame; outputs `Delta Time` |
| On Key Pressed | The frame a key goes down |
| While Key Held | Every frame while the key is held |
| Every N Seconds | Repeating timer; outputs `Ticks`, can fire immediately |
| On Collision Enter / Exit | Solid collisions; outputs the other object, normal and point |
| On Trigger Enter / Exit | Trigger overlaps; outputs the other object |
| On UI Click | A UI Button on this object is clicked |

Collision/trigger nodes accept an optional **Only Tag** filter, so a coin only reacts to
the `Player` tag.

### Flow

| Node | Purpose |
| --- | --- |
| Branch | Runs `True` or `False` based on a boolean |
| Sequence | Runs two chains in order |
| Do Once | Passes execution only once per play session |
| Delay | Continues after N seconds (scheduled on the runtime clock) |
| Repeat | Runs the next chain N times (safe budget limit) |
| Flip Flop | Alternates between two chains |
| Stop | Ends the current chain |

### Actions

Print, Set Position, Translate By, Set Rotation, Rotate By, Set Scale, Set Velocity,
Add Impulse, Spawn Prefab, Destroy, Set Active, Play Sound, Play Animation, Set Text,
Set Color, Look At, Load Scene, Shake Camera, Quit Game.

Most actions take a **Target** object. If it is not wired, the object that owns the
graph is used. `Set Text` and `Set Color` work with both world Text and UI Text/Image
components.

### Values and Math

Number, Vector 2, Text, Boolean, Color constants; Add, Subtract, Multiply, Divide,
Minimum, Maximum, Random, Clamp, Lerp, Absolute, Sine, Cosine, Distance; Join Text.

### Physics and Input

Raycast (origin, direction, distance → hit, object, point, distance); Key Held,
Key Pressed and Mouse Position.

### Objects

Self, Find Object (by name), Find By Tag, Get Position, Get Rotation, Get Velocity.

### Variables

Get Variable, Set Variable, Change Variable, Toggle Variable. Each node has a **Scope**
field:

- **self** — private to that Visual Script component (per object, reset on play).
- **global** — shared by every graph and by Python through `self.runtime.variables`,
  persisting across scene loads for the session.

Variables are dynamically typed: a value can be a number, text, vector, color, object or
boolean. `Change Variable` adds numbers and vectors; `Toggle Variable` flips booleans.

## Example: collectible coin

```
On Trigger Enter (Only Tag: Player)
  → Change Variable (score, global, +1)
  → Set Text (Target: Find Object "Score Text", Text: Join Text("Score: ", Get Variable score))
  → Play Sound (assets/coin.wav)
  → Destroy (Target: Self)
```

## Example: patrol enemy

```
On Update
  → Get Position (Self)
  → Multiply (Speed, Delta Time)
  → Add (Position X, result)
  → Set Position (X = result, Y = Position Y)
```

Enemy movement is often easier in Python once it needs state (patrol points,
line-of-sight, attack timers). For anything longer than a few nodes, consider a Python script — both options are
first-class and can call into the same objects. Visual scripting is ideal for designers,
prototypes, level events and simple gameplay logic; Python is better for complex state
machines, procedural generation and systems.

## Safety

- Execution has a per-event node budget and depth limit, so accidental cycles cannot
  freeze the editor.
- Disconnected or missing references resolve to safe defaults instead of crashing.
- Unknown node types are ignored at runtime (the graph editor shows them so you can
  repair old graphs).
- Script errors are reported in the Console with the node title and object name.

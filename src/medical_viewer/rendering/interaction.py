"""2D mouse bindings: selectable left pan/WL, middle pan, right zoom, wheel slices."""

from vtkmodules.vtkInteractionStyle import vtkInteractorStyleImage, vtkInteractorStyleTrackballCamera


def configure_slice_interaction(
    interactor, renderer, *, on_wheel, on_end,
    window_level_enabled=lambda: False, on_window_level=None, on_reset_window_level=None,
    position_enabled=lambda: False, on_position=None,
):
    style = vtkInteractorStyleImage()
    style.SetInteractionModeToImage2D()
    style.SetDefaultRenderer(renderer)
    # Remember the binding at press time so switching modes mid-drag releases it correctly.
    wl_drag = False
    position_drag = False
    previous_position = (0, 0)

    def left_down(obj, _):
        nonlocal wl_drag, position_drag
        position_drag = position_enabled() and on_position is not None
        if position_drag:
            on_position(*interactor.GetEventPosition())
            return
        wl_drag = window_level_enabled() and on_window_level is not None
        if wl_drag:
            obj.OnLeftButtonDown()
        else:
            obj.OnMiddleButtonDown()

    def left_up(obj, _):
        nonlocal wl_drag, position_drag
        if position_drag:
            position_drag = False
            on_end()
            return
        if wl_drag:
            obj.OnLeftButtonUp()
        else:
            obj.OnMiddleButtonUp()
        wl_drag = False

    def mouse_move(obj, _):
        if position_drag:
            on_position(*interactor.GetEventPosition())
        else:
            obj.OnMouseMove()

    def start_window_level(obj, _):
        nonlocal previous_position
        previous_position = obj.GetWindowLevelStartPosition()

    def window_level(obj, _):
        nonlocal previous_position
        current = obj.GetWindowLevelCurrentPosition()
        if on_window_level is not None:
            on_window_level(4 * (current[0] - previous_position[0]), 2 * (current[1] - previous_position[1]))
        previous_position = current

    def on_char(*_):
        # Keep the web shortcut, without native exit or camera-orientation keys.
        if on_reset_window_level is not None and (interactor.GetKeySym() or "").lower() == "r":
            on_reset_window_level()

    style.AddObserver("MouseWheelForwardEvent", lambda *_: on_wheel(1))
    style.AddObserver("MouseWheelBackwardEvent", lambda *_: on_wheel(-1))
    style.AddObserver("LeftButtonPressEvent", left_down)
    style.AddObserver("LeftButtonReleaseEvent", left_up)
    if on_position is not None:
        style.AddObserver("MouseMoveEvent", mouse_move)
    style.AddObserver("StartWindowLevelEvent", start_window_level)
    style.AddObserver("WindowLevelEvent", window_level)
    style.AddObserver("CharEvent", on_char)
    if on_reset_window_level is not None:
        style.AddObserver("ResetWindowLevelEvent", lambda *_: on_reset_window_level())
    style.AddObserver("EndInteractionEvent", lambda *_: on_end())
    interactor.SetInteractorStyle(style)
    return style


def configure_volume_interaction(interactor, renderer, *, on_end, mouse_mode=lambda: "rotate", on_reset=None, on_clip=None):
    """Standard trackball: left rotate, middle pan, right/wheel dolly."""
    style = vtkInteractorStyleTrackballCamera()
    style.SetDefaultRenderer(renderer)
    gesture = "rotate"
    previous_y = 0

    def left_down(obj, _):
        nonlocal gesture, previous_y
        gesture = mouse_mode()
        previous_y = interactor.GetEventPosition()[1]
        if gesture == "clip":
            return
        if gesture == "pan":
            obj.OnMiddleButtonDown()
        elif gesture == "zoom":
            obj.OnRightButtonDown()
        else:
            obj.OnLeftButtonDown()

    def left_up(obj, _):
        nonlocal gesture
        if gesture == "clip":
            gesture = "rotate"
            on_end()
            return
        if gesture == "pan":
            obj.OnMiddleButtonUp()
        elif gesture == "zoom":
            obj.OnRightButtonUp()
        else:
            obj.OnLeftButtonUp()

    def move(obj, _):
        nonlocal previous_y
        if gesture == "clip":
            y = interactor.GetEventPosition()[1]
            if on_clip is not None:
                on_clip(y - previous_y)
            previous_y = y
        else:
            obj.OnMouseMove()

    def on_char(*_):
        # A web view must never invoke VTK's native E/Q ExitCallback. Browser
        # key events can encode Enter as keycode 'e' plus keysym "Enter".
        if on_reset is not None and (interactor.GetKeySym() or "").lower() == "r":
            on_reset()

    style.AddObserver("LeftButtonPressEvent", left_down)
    style.AddObserver("LeftButtonReleaseEvent", left_up)
    style.AddObserver("CharEvent", on_char)
    style.AddObserver("MouseMoveEvent", move)
    style.AddObserver("EndInteractionEvent", lambda *_: on_end())
    interactor.SetInteractorStyle(style)
    return style

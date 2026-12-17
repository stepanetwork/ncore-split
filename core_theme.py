# Loaded into the shared namespace by nullcore-hub.plugin.
import os
import sys
import time
import math
import random
import zlib
import json
import base64
import hashlib
import builtins
import threading
import urllib.request
import urllib.error
import client_utils
from java import jclass, dynamic_proxy
from base_plugin import BasePlugin
from ui.bulletin import BulletinHelper

# BEGIN module crypto compatibility helpers
# The loader executes core files in one shared globals() namespace. Keep local
# fallbacks here too, so this core remains safe when loaded independently.
if not isinstance(globals().get("_NC_SECRET_SALT"), bytes):
    _NC_SECRET_SALT = b"\x4e\x55\x4c\x4c\x43\x4f\x52\x45\x5f\x56\x4d\x5f\x32\x30\x32\x36"

if not callable(globals().get("_nc_derive_key")):
    def _nc_derive_key(author_str="stepanetwork", id_str="nullcore-hub"):
        author = globals().get("__author__", "") if author_str is None else author_str
        plugin_id = globals().get("__id__", "") if id_str is None else id_str
        seed = f"{plugin_id}::{author}::NULLCORE_SHIELD".encode("utf-8")
        return hashlib.sha512(seed + _NC_SECRET_SALT).digest()

if not callable(globals().get("_nc_xor_stream")):
    def _nc_xor_stream(data_bytes, key_bytes):
        out = bytearray(len(data_bytes))
        current_key = key_bytes
        key_len = len(current_key)
        for index in range(len(data_bytes)):
            if index > 0 and index % key_len == 0:
                current_key = hashlib.sha512(current_key + _NC_SECRET_SALT).digest()
            out[index] = data_bytes[index] ^ current_key[index % key_len]
        return bytes(out)

if not callable(globals().get("_nc_encrypt_module_only")):
    def _nc_encrypt_module_only(code_str):
        compressed = zlib.compress(str(code_str).encode("utf-8"), level=9)
        encrypted = _nc_xor_stream(compressed, _nc_derive_key("stepanetwork", "nullcore-hub"))
        return "NC_MOD_ENC::" + base64.b85encode(encrypted).decode("ascii")

if not callable(globals().get("_nc_decrypt_module_text")):
    def _nc_decrypt_module_text(code_str):
        value = str(code_str).strip()
        if not value.startswith("NC_MOD_ENC::"):
            return code_str
        payload = value.split("NC_MOD_ENC::", 1)[1]
        payload = payload.replace("\n", "").replace("\r", "").replace(" ", "")
        encrypted = base64.b85decode(payload)
        compressed = _nc_xor_stream(encrypted, _nc_derive_key("stepanetwork", "nullcore-hub"))
        return zlib.decompress(compressed).decode("utf-8")

# Keep legacy callers working while the module code uses the explicit helpers.
def nc_encrypt_module_only(code_str):
    return _nc_encrypt_module_only(code_str)

def nc_decrypt_if_needed(code_str):
    return _nc_decrypt_module_text(code_str)
# END module crypto compatibility helpers

def _safe_color(value, default_int=0xFF000000):
    """Parse an Android color without allowing malformed input to crash the UI."""
    try:
        text = str(value or "").strip()
        if not text:
            return int(default_int)
        return int(jclass("android.graphics.Color").parseColor(text))
    except Exception:
        return int(default_int)


class ParallaxSensorController:
    """Compatibility no-op: overlays use GPU-native static layers, not sensors."""
    def __init__(self, activity=None, targets=None, dp_fn=None):
        self.active = False
    def start(self):
        return False
    def stop(self):
        self.active = False


class CoreTheme:
    def _remove_gesture_zone(self):
        def _rem():
            try:
                if self.gesture_zone is not None:
                    parent = self.gesture_zone.getParent()
                    if parent is not None:
                        parent.removeView(self.gesture_zone)
                    self.gesture_zone = None
            except Exception:
                pass
        try:
            client_utils.run_on_ui_thread(_rem)
        except Exception:
            pass

    def _get_status_bar_height(self, activity, decor_view, dp_fn):
        try:
            insets = decor_view.getRootWindowInsets()
            if insets is not None and hasattr(insets, "getDisplayCutout"):
                cutout = insets.getDisplayCutout()
                if cutout is not None:
                    safe_top = int(cutout.getSafeInsetTop())
                    if safe_top > 0:
                        return safe_top
        except Exception:
            pass
        try:
            res = activity.getResources()
            rid = int(res.getIdentifier("status_bar_height", "dimen", "android"))
            if rid > 0:
                return int(res.getDimensionPixelSize(rid))
        except Exception:
            pass
        return dp_fn(32)

    def _attach_overlay_back(self, overlay, on_back):
        try:
            View = jclass("android.view.View")
            KeyEvent = jclass("android.view.KeyEvent")
            Listener = jclass("android.view.View$OnKeyListener")
            overlay.setFocusable(True)
            overlay.setFocusableInTouchMode(True)
            overlay.requestFocus()
            class BackListener(dynamic_proxy(Listener)):
                def onKey(self_cb, view, key_code, event):
                    try:
                        if int(key_code) == int(KeyEvent.KEYCODE_BACK) and int(event.getAction()) == int(KeyEvent.ACTION_UP):
                            on_back()
                            return True
                    except Exception:
                        pass
                    return False
            overlay.setOnKeyListener(BackListener())
            return True
        except Exception:
            return False

    def _make_liquid_glass_bg(self, dp_fn, radius_dp=16, neon_accent=False, elev_dp=8):
        """Build a cheap native layered glass drawable; no bitmap blur or per-frame work."""
        try:
            GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
            Orientation = jclass("android.graphics.drawable.GradientDrawable$Orientation")
            LayerDrawable = jclass("android.graphics.drawable.LayerDrawable")
            base = GradientDrawable()
            base.setShape(GradientDrawable.RECTANGLE)
            base.setOrientation(Orientation.TOP_BOTTOM)
            base.setColors(self._to_int_arr([_safe_color("#9C10151F"), _safe_color("#7818202E")]))
            base.setCornerRadius(float(dp_fn(radius_dp)))
            sheen = GradientDrawable()
            sheen.setShape(GradientDrawable.RECTANGLE)
            sheen.setOrientation(Orientation.TOP_BOTTOM)
            sheen.setColors(self._to_int_arr([_safe_color("#38FFFFFF"), _safe_color("#00FFFFFF")]))
            sheen.setCornerRadius(float(dp_fn(radius_dp)))
            edge = GradientDrawable()
            edge.setShape(GradientDrawable.RECTANGLE)
            edge.setOrientation(Orientation.LEFT_RIGHT)
            edge.setColors(self._to_int_arr([_safe_color("#66FFFFFF"), _safe_color("#2800D2B8")]) if not neon_accent else self._to_int_arr([_safe_color("#6600D2B8"), _safe_color("#28007791")]))
            edge.setCornerRadius(float(dp_fn(radius_dp)))
            edge.setStroke(max(1, dp_fn(1)), _safe_color("#52FFFFFF" if not neon_accent else "#6600D2B8"))
            glow = GradientDrawable()
            glow.setShape(GradientDrawable.RECTANGLE)
            glow.setGradientType(GradientDrawable.RADIAL_GRADIENT)
            glow.setGradientCenter(0.5, 0.5)
            glow.setGradientRadius(float(max(dp_fn(radius_dp), dp_fn(22))))
            glow.setColors(self._to_int_arr([_safe_color("#3300D2B8"), _safe_color("#12008B9B"), _safe_color("#00000000")]))
            glow.setCornerRadius(float(dp_fn(radius_dp) + dp_fn(8)))
            Array = jclass("java.lang.reflect.Array")
            Drawable = jclass("android.graphics.drawable.Drawable")
            layers = Array.newInstance(Drawable.class_, 4)
            Array.set(layers, 0, glow)
            Array.set(layers, 1, base)
            Array.set(layers, 2, sheen)
            Array.set(layers, 3, edge)
            highlight_inset = max(1, dp_fn(1))
            glow_inset = -max(1, dp_fn(5))
            layer = LayerDrawable(layers)
            layer.setLayerInset(0, glow_inset, glow_inset, glow_inset, glow_inset)
            layer.setLayerInset(2, highlight_inset, highlight_inset, highlight_inset, highlight_inset)
            layer.setLayerInset(3, highlight_inset, highlight_inset, highlight_inset, highlight_inset)
            return layer
        except Exception:
            try:
                fallback = jclass("android.graphics.drawable.GradientDrawable")()
                fallback.setColor(_safe_color("#D90D1017"))
                fallback.setCornerRadius(float(dp_fn(radius_dp)))
                return fallback
            except Exception:
                return None

    def _create_neon_spot_layer(self, activity, dp_fn, width=-1, height=-1):
        """Create three low-cost hardware animated radial glow spots."""
        try:
            Frame = jclass("android.widget.FrameLayout")
            View = jclass("android.view.View")
            Gradient = jclass("android.graphics.drawable.GradientDrawable")
            Animator = jclass("android.animation.ObjectAnimator")
            AnimatorSet = jclass("android.animation.AnimatorSet")
            Linear = jclass("android.view.animation.LinearInterpolator")
            parent = Frame(activity)
            parent.setClickable(False)
            parent.setFocusable(False)
            parent.setImportantForAccessibility(2)
            parent.setClipChildren(False)
            parent.setClipToPadding(False)
            parent.setLayerType(View.LAYER_TYPE_HARDWARE, None)
            parent.setTag(0x4E4302, [])
            colors = ("#4D9D4EDD", "#4D00D2B8", "#4D2563EB")
            specs = ((0.12, 0.20), (0.56, 0.38), (0.36, 0.72))
            animators = []
            for color, (x_factor, y_factor) in zip(colors, specs):
                spot = View(activity)
                bg = Gradient()
                bg.setShape(Gradient.RECTANGLE)
                bg.setGradientType(Gradient.RADIAL_GRADIENT)
                bg.setGradientCenter(0.5, 0.5)
                bg.setGradientRadius(float(dp_fn(150)))
                bg.setColors(self._to_int_arr([_safe_color(color), _safe_color("#00000000")]))
                bg.setCornerRadius(float(dp_fn(150)))
                spot.setBackground(bg)
                spot.setClickable(False)
                spot.setImportantForAccessibility(2)
                spot.setLayerType(View.LAYER_TYPE_HARDWARE, None)
                size = dp_fn(300)
                lp = Frame.LayoutParams(size, size)
                parent.addView(spot, lp)
                spot.setTranslationX(float(dp_fn(300) * x_factor))
                spot.setTranslationY(float(dp_fn(300) * y_factor))
                rotate = Animator.ofFloat(spot, "rotation", [0.0, 360.0])
                rotate.setDuration(20000)
                rotate.setInterpolator(Linear())
                rotate.setRepeatCount(-1)
                scale = Animator.ofFloat(spot, "scaleX", [0.85, 1.18])
                scale.setDuration(4500)
                scale.setRepeatCount(-1)
                scale.setRepeatMode(2)
                scale.setInterpolator(Linear())
                scale_y = Animator.ofFloat(spot, "scaleY", [0.85, 1.18])
                scale_y.setDuration(4500)
                scale_y.setRepeatCount(-1)
                scale_y.setRepeatMode(2)
                scale_y.setInterpolator(Linear())
                group = AnimatorSet()
                group.playTogether([rotate, scale, scale_y])
                group.start()
                animators.append(group)
            parent.setTag(0x4E4302, animators)
            parent.setLayoutParams(Frame.LayoutParams(width, height))
            return parent
        except Exception:
            return None

    def _cancel_neon_spot_layer(self, layer):
        try:
            animators = layer.getTag(0x4E4302) if layer is not None else None
            if animators is not None:
                for animator in animators:
                    try:
                        animator.cancel()
                    except Exception:
                        pass
        except Exception:
            pass

    def _apply_neon_card_style(self, view, dp_fn, elevation_dp=14):
        try:
            View = jclass("android.view.View")
            view.setElevation(float(dp_fn(elevation_dp)))
            view.setTranslationZ(float(dp_fn(max(0, elevation_dp // 3))))
            view.setOutlineProvider(jclass("android.view.ViewOutlineProvider").BACKGROUND)
            view.setOutlineSpotShadowColor(_safe_color("#7700D2B8"))
            view.setOutlineAmbientShadowColor(_safe_color("#44008B9B"))
            view.setClipToOutline(True)
        except Exception:
            pass
        return view

    def _make_glass_background(self, dp_fn, radius_dp=16, active=False):
        return self._make_liquid_glass_bg(dp_fn, radius_dp, active, 8)

    def _post_glass_sheen(self, view, delay_ms=0):
        try:
            Runnable = jclass("java.lang.Runnable")
            class PlaySheen(dynamic_proxy(Runnable)):
                def run(self_cb):
                    self._play_glass_sheen(view)
            view.postDelayed(PlaySheen(), int(max(0, delay_ms)))
        except Exception:
            self._play_glass_sheen(view)

    def _play_glass_sheen(self, view):
        """Sweep a non-interactive diagonal overlay across a ViewGroup once."""
        try:
            View = jclass("android.view.View")
            Frame = jclass("android.widget.FrameLayout")
            Shape = jclass("android.graphics.drawable.GradientDrawable")
            width, height = int(view.getWidth()), int(view.getHeight())
            if width <= 0 or height <= 0 or not hasattr(view, "addView"):
                return
            host = Frame(view.getContext())
            host.setClickable(False)
            host.setFocusable(False)
            host.setImportantForAccessibility(2)
            host.setClipChildren(True)
            band = View(view.getContext())
            bg = Shape()
            bg.setOrientation(jclass("android.graphics.drawable.GradientDrawable$Orientation").LEFT_RIGHT)
            bg.setColors(self._to_int_arr([_safe_color("#00FFFFFF"), _safe_color("#38FFFFFF"), _safe_color("#00FFFFFF")]))
            band.setBackground(bg)
            band.setRotation(22.0)
            band.setTranslationX(-float(width) * 0.5)
            band.setAlpha(0.0)
            host.addView(band, Frame.LayoutParams(max(1, width // 3), height * 2))
            ViewGroupParams = jclass("android.view.ViewGroup$LayoutParams")
            view.addView(host, ViewGroupParams(-1, -1))
            class RemoveSheen(dynamic_proxy(jclass("java.lang.Runnable"))):
                def run(self_cb):
                    try:
                        view.removeView(host)
                        band.setLayerType(View.LAYER_TYPE_NONE, None)
                    except Exception:
                        pass
            band.animate().translationX(float(width) * 1.4).alpha(1.0).setDuration(400).withLayer().withEndAction(RemoveSheen()).start()
        except Exception:
            pass

    def _attach_liquid_press(self, view):
        """Apply spring feedback to an individual button or switch only."""
        try:
            Touch = jclass("android.view.View$OnTouchListener")
            OvershootInterpolator = jclass("android.view.animation.OvershootInterpolator")
            Haptics = jclass("android.view.HapticFeedbackConstants")
            interp = OvershootInterpolator(1.4)
            keyboard_tap = int(Haptics.KEYBOARD_TAP)
            class SpringTouch(dynamic_proxy(Touch)):
                def onTouch(self_cb, target, event):
                    try:
                        action = int(event.getActionMasked())
                        if action == 0:
                            target.performHapticFeedback(keyboard_tap)
                            target.animate().scaleX(0.955).scaleY(0.955).setDuration(80).start()
                        elif action in (1, 3):
                            target.animate().scaleX(1.0).scaleY(1.0).setDuration(170).setInterpolator(interp).start()
                    except Exception:
                        pass
                    return False
            view.setOnTouchListener(SpringTouch())
        except Exception:
            pass
        return view

    def _attach_spring_touch(self, view):
        return self._attach_liquid_press(view)

    def _add_radial_glow(self, parent, activity, dp_fn, width=-1, height=-1):
        try:
            Frame = jclass("android.widget.FrameLayout")
            View = jclass("android.view.View")
            GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
            glow = View(activity)
            bg = GradientDrawable()
            bg.setShape(GradientDrawable.RECTANGLE)
            bg.setGradientType(1)
            bg.setGradientCenter(0.42, 0.38)
            bg.setGradientRadius(float(dp_fn(520)))
            bg.setColors(self._to_int_arr([_safe_color("#1A00A896"), _safe_color("#07131A"), _safe_color("#05070B")]))
            glow.setBackground(bg)
            glow.setClickable(False)
            glow.setImportantForAccessibility(2)
            parent.addView(glow, Frame.LayoutParams(width, height))
            return glow
        except Exception:
            return None

    def _attach_breathing_stroke(self, view, drawable, dp_fn, duration_ms=2100):
        return None

    def _get_navigation_bar_height(self, activity, dp_fn):
        try:
            res = activity.getResources()
            rid = int(res.getIdentifier("navigation_bar_height", "dimen", "android"))
            if rid > 0:
                return int(res.getDimensionPixelSize(rid))
        except Exception:
            pass
        return dp_fn(24)

    def _attach_parallax_controller(self, activity, targets, dp_fn):
        try:
            controller = ParallaxSensorController(activity, targets, dp_fn)
            if not controller.start():
                return None
            try:
                AttachListener = jclass("android.view.View$OnAttachStateChangeListener")
                target = controller.targets[0] if controller.targets else None
                if target is not None:
                    owner = controller
                    class ParallaxDetach(dynamic_proxy(AttachListener)):
                        def onViewAttachedToWindow(self_cb, view):
                            pass
                        def onViewDetachedFromWindow(self_cb, view):
                            owner.stop()
                    controller.attach_listener = ParallaxDetach()
                    target.addOnAttachStateChangeListener(controller.attach_listener)
            except Exception:
                pass
            return controller
        except Exception:
            return None

    def _stop_parallax_controller(self, controller):
        try:
            if controller is not None:
                controller.stop()
        except Exception:
            pass

    def _is_gesture_screen_allowed(self, frag):
        if frag is None:
            return False
        cls_name = str(frag.getClass().getName()).lower()
        if "chatactivity" in cls_name:
            return True
        return self._is_on_home_screen(frag)

    def _sync_gesture_zone(self):
        now = time.time()
        if now - self.last_gesture_check < 0.30:
            return
        self.last_gesture_check = now

        act, frag = self._get_active_activity()
        if act is None or frag is None:
            return

        allowed = self._is_gesture_screen_allowed(frag) and (not self.onboarding_showing) and (not self.hub_menu_open)

        def _ui_sync():
            try:
                View = jclass("android.view.View")
                FrameLayout = jclass("android.widget.FrameLayout")
                Gravity = jclass("android.view.Gravity")
                Color = jclass("android.graphics.Color")
                MotionEvent = jclass("android.view.MotionEvent")
                SystemClock = jclass("android.os.SystemClock")
                OnTouchListener = jclass("android.view.View$OnTouchListener")

                decor_view = act.getWindow().getDecorView()

                if not allowed:
                    if self.gesture_zone is not None:
                        self.gesture_zone.setVisibility(View.GONE)
                    return

                if self.gesture_zone is not None and self.gesture_zone.getParent() is not None:
                    if self.gesture_zone.getVisibility() != View.VISIBLE:
                        self.gesture_zone.setVisibility(View.VISIBLE)
                        self.gesture_zone.bringToFront()
                    return

                dm = act.getResources().getDisplayMetrics()
                sw = int(dm.widthPixels)
                density = float(dm.density)

                def dp(val):
                    return int(val * density)

                sb_h = self._get_status_bar_height(act, decor_view, dp)

                zone_w = sw
                zone_h = sb_h + dp(85)

                zone = View(act)
                zone.setBackgroundColor(Color.TRANSPARENT)
                zone.setClickable(True)

                lp = FrameLayout.LayoutParams(zone_w, zone_h)
                lp.gravity = Gravity.TOP | Gravity.CENTER_HORIZONTAL
                lp.topMargin = 0
                zone.setLayoutParams(lp)

                try:
                    zone.setElevation(float(dp(26)))
                    zone.setTranslationZ(float(dp(26)))
                except Exception:
                    pass

                g_state = {"sx": 0.0, "sy": 0.0, "st": 0.0, "fired": False}

                class _SwipeUpTouchListener(dynamic_proxy(OnTouchListener)):
                    def onTouch(self_cb, v, ev):
                        try:
                            action = int(ev.getActionMasked())
                            if action == MotionEvent.ACTION_DOWN:
                                g_state["sx"] = float(ev.getRawX())
                                g_state["sy"] = float(ev.getRawY())
                                g_state["st"] = time.time()
                                g_state["fired"] = False
                                return True

                            elif action == MotionEvent.ACTION_MOVE:
                                if g_state["fired"]:
                                    return True
                                rx = float(ev.getRawX())
                                ry = float(ev.getRawY())
                                dx = rx - g_state["sx"]
                                dy = ry - g_state["sy"]
                                top_zone = sb_h + dp(85)
                                if g_state["sy"] <= top_zone and dy <= -float(dp(38)) and abs(dy) > abs(dx):
                                    g_state["fired"] = True
                                    try: v.performHapticFeedback(0)
                                    except Exception: pass
                                    if not self.hub_menu_open:
                                        self._open_bento_hub_menu(act)
                                elif g_state["sy"] <= top_zone and dx <= -float(dp(38)) and abs(dx) > abs(dy):
                                    g_state["fired"] = True
                                    try: v.performHapticFeedback(0)
                                    except Exception: pass
                                    if not self.hub_menu_open:
                                        self._ai_open_chat(act)
                                return True

                            elif action == MotionEvent.ACTION_UP:
                                if not g_state["fired"]:
                                    rx = float(ev.getRawX())
                                    ry = float(ev.getRawY())
                                    dx = abs(rx - g_state["sx"])
                                    dy = abs(ry - g_state["sy"])
                                    if dx < float(dp(14)) and dy < float(dp(14)) and (time.time() - g_state["st"]) < 0.38:
                                        try:
                                            v.setVisibility(View.GONE)
                                            now_ms = int(SystemClock.uptimeMillis())
                                            ev_d = MotionEvent.obtain(now_ms, now_ms, MotionEvent.ACTION_DOWN, rx, ry, 0)
                                            ev_u = MotionEvent.obtain(now_ms, now_ms + 15, MotionEvent.ACTION_UP, rx, ry, 0)
                                            decor_view.dispatchTouchEvent(ev_d)
                                            decor_view.dispatchTouchEvent(ev_u)
                                            ev_d.recycle()
                                            ev_u.recycle()
                                        except Exception:
                                            pass
                                        finally:
                                            if not self.hub_menu_open and not self.onboarding_showing:
                                                v.setVisibility(View.VISIBLE)
                                return True
                        except Exception:
                            pass
                        return False

                zone.setOnTouchListener(_SwipeUpTouchListener())

                decor_view.addView(zone)
                zone.bringToFront()
                self.gesture_zone = zone
            except Exception as e:
                if time.time() > self.bar_err_cooldown:
                    self.bar_err_cooldown = time.time() + 15.0
                    self._toast(f"⚠️ Жест-зона: {e}", error=True)

        try:
            client_utils.run_on_ui_thread(_ui_sync)
        except Exception:
            pass

    def _create_animated_switch(self, activity, dp_fn, initial_on, on_toggle_fn):
        FrameLayout = jclass("android.widget.FrameLayout")
        View = jclass("android.view.View")
        Gravity = jclass("android.view.Gravity")
        Color = jclass("android.graphics.Color")
        GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
        OvershootInterpolator = jclass("android.view.animation.OvershootInterpolator")
        OnClickListener = jclass("android.view.View$OnClickListener")

        track_w = dp_fn(40)
        track_h = dp_fn(21)
        thumb_sz = dp_fn(15)
        pad = dp_fn(3)
        travel = float(track_w - thumb_sz - pad * 2)

        track = FrameLayout(activity)
        track.setLayoutParams(FrameLayout.LayoutParams(track_w, track_h))
        track.setClickable(True)

        track_bg = GradientDrawable()
        track_bg.setShape(GradientDrawable.RECTANGLE)
        track_bg.setCornerRadius(float(track_h // 2))
        track.setBackground(track_bg)
        try:
            track.setOutlineProvider(jclass("android.view.ViewOutlineProvider").BACKGROUND)
            track.setClipToOutline(True)
        except Exception:
            pass

        thumb = View(activity)
        thumb_lp = FrameLayout.LayoutParams(thumb_sz, thumb_sz)
        thumb_lp.gravity = Gravity.CENTER_VERTICAL | Gravity.LEFT
        thumb_lp.leftMargin = pad
        thumb.setLayoutParams(thumb_lp)

        thumb_bg = GradientDrawable()
        thumb_bg.setShape(GradientDrawable.OVAL)
        thumb.setBackground(thumb_bg)
        track.addView(thumb)

        state = {"on": bool(initial_on)}
        overshoot = OvershootInterpolator(1.5)

        def _apply_visual(is_on, animate=True):
            state["on"] = bool(is_on)
            target_x = travel if is_on else 0.0
            if is_on:
                track_bg.setColor(_safe_color("#007791"))
                track_bg.setStroke(dp_fn(1), _safe_color("#00A896"))
                thumb_bg.setColor(_safe_color("#FFFFFF"))
                try:
                    track.setElevation(float(dp_fn(4)))
                    track.setOutlineSpotShadowColor(_safe_color("#3300D2B8"))
                    track.setOutlineAmbientShadowColor(_safe_color("#2200D2B8"))
                except Exception:
                    pass
            else:
                track_bg.setColor(_safe_color("#111117"))
                track_bg.setStroke(dp_fn(1), _safe_color("#23232F"))
                thumb_bg.setColor(_safe_color("#8A8A96"))
                try:
                    track.setElevation(0.0)
                except Exception:
                    pass
            track_bg.invalidateSelf()
            thumb_bg.invalidateSelf()

            if animate:
                thumb.animate().translationX(target_x).scaleX(1.10).scaleY(1.10).setDuration(220).setInterpolator(overshoot).start()
            else:
                thumb.setTranslationX(target_x)

        _apply_visual(initial_on, animate=False)

        class _SwClick(dynamic_proxy(OnClickListener)):
            def onClick(self_cb, v):
                new_val = not state["on"]
                allowed = on_toggle_fn(new_val)
                if allowed is not False:
                    _apply_visual(new_val, animate=True)

        track.setOnClickListener(_SwClick())
        self._attach_spring_touch(track)
        return track, _apply_visual

    def _to_int_arr(self, py_ints):
        Array = jclass("java.lang.reflect.Array")
        Integer = jclass("java.lang.Integer")
        arr = Array.newInstance(Integer.TYPE, len(py_ints))
        for idx, val in enumerate(py_ints):
            Array.setInt(arr, idx, int(val))
        return arr

    def _toast(self, text, error=False):
        try:
            if self.get_setting("nc_nulltoast_enabled", True) is False:
                (BulletinHelper.show_error if error else BulletinHelper.show_info)(str(text))
                return
        except Exception:
            pass
        def _show():
            try:
                act, _frag = self._get_active_activity()
                if act is None:
                    try: act=jclass("org.telegram.messenger.ApplicationLoader").applicationContext
                    except Exception: act=None
                if act is None:
                    (BulletinHelper.show_error if error else BulletinHelper.show_info)(str(text)); return
                Frame=jclass("android.widget.FrameLayout"); TV=jclass("android.widget.TextView")
                Color=jclass("android.graphics.Color"); Shape=jclass("android.graphics.drawable.GradientDrawable")
                Gravity=jclass("android.view.Gravity"); Runnable=jclass("java.lang.Runnable")
                root=act.getWindow().getDecorView(); density=float(act.getResources().getDisplayMetrics().density)
                dp=lambda n:int(float(n)*density+0.5)
                capsule=TV(act); capsule.setText(("●  nullcore  ·  "+("Ошибка" if error else "Уведомление"))+"\n"+str(text)); capsule.setTextColor(Color.WHITE); capsule.setTextSize(13); capsule.setPadding(dp(15),dp(10),dp(15),dp(10))
                bg=Shape(); bg.setShape(Shape.RECTANGLE); bg.setColor(_safe_color("#F409090D")); bg.setCornerRadius(float(dp(16))); bg.setStroke(dp(1),_safe_color("#3323232F")); capsule.setBackground(bg)
                try: capsule.setElevation(float(dp(12))); capsule.setOutlineSpotShadowColor(_safe_color("#33007791")); capsule.setOutlineAmbientShadowColor(_safe_color("#3300A896"))
                except Exception: pass
                lp=Frame.LayoutParams(-1,-2); lp.gravity=Gravity.BOTTOM|Gravity.CENTER_HORIZONTAL; lp.leftMargin=dp(18); lp.rightMargin=dp(18); lp.bottomMargin=dp(74); root.addView(capsule,lp)
                capsule.setAlpha(0.0); capsule.setTranslationY(float(dp(36))); capsule.animate().alpha(1.0).translationY(0.0).setDuration(300).start()
                class Detach(dynamic_proxy(Runnable)):
                    def run(self_r):
                        try: root.removeView(capsule)
                        except Exception: pass
                class Remove(dynamic_proxy(Runnable)):
                    def run(self_r):
                        try: capsule.animate().alpha(0.0).translationY(float(dp(24))).setDuration(180).withEndAction(Detach()).start()
                        except Exception:
                            try: root.removeView(capsule)
                            except Exception: pass
                capsule.postDelayed(Remove(),2200)
            except Exception:
                try: (BulletinHelper.show_error if error else BulletinHelper.show_info)(str(text))
                except Exception: pass
        try: client_utils.run_on_ui_thread(_show)
        except Exception: _show()

    def _update_clicked_view_text(self, view, new_text):
        if view is None:
            return
        try:
            if hasattr(view, "setText"):
                try:
                    view.setText(str(new_text), False)
                    return
                except Exception:
                    view.setText(str(new_text))
                    return
            if hasattr(view, "getTextView"):
                tv = view.getTextView()
                if tv is not None and hasattr(tv, "setText"):
                    tv.setText(str(new_text))
        except Exception:
            pass


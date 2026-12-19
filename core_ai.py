# AI assistant module; executed into nullcore-hub.plugin's shared namespace.
import os
import json
import time
import base64
import threading
import re
import urllib.request
import urllib.error
import client_utils
from java import jint, jclass, dynamic_proxy

def _i32(c):
    c = int(c) & 0xFFFFFFFF
    return c - 0x100000000 if c >= 0x80000000 else c

class CoreAI:
    def _ai_runnable(self, callback):
        Runnable = jclass("java.lang.Runnable")
        class CallbackRunnable(dynamic_proxy(Runnable)):
            def run(self_cb):
                callback()
        return CallbackRunnable()

    def _ai_run_ui(self, activity, callback):
        """Post work to Android's main thread; never run UI work as a fallback."""
        dispatcher = getattr(self, "_run_ui", None)
        if activity is None and callable(dispatcher):
            try:
                dispatcher(callback)
                return True
            except Exception:
                pass
        if activity is None:
            try:
                activity = getattr(self, "_ai_lifecycle_activity", None) or self._get_active_activity()[0]
            except Exception:
                activity = None
        if activity is not None:
            try:
                activity.runOnUiThread(self._ai_runnable(callback))
                return True
            except Exception:
                if callable(dispatcher):
                    try:
                        dispatcher(callback)
                        return True
                    except Exception:
                        pass
        return False

    def _ai_name(self):
        return str(self.get_setting("nc_ai_name", "Володя") or "Володя").strip()[:48] or "Володя"

    def _ai_history_path(self):
        folder = getattr(self, "modules_dir", "") or "."
        try:
            os.makedirs(folder, exist_ok=True)
        except Exception:
            pass
        return os.path.join(folder, "nc_ai_history.json")

    def _ai_history(self):
        try:
            with open(self._ai_history_path(), "r", encoding="utf-8") as stream:
                value = json.load(stream)
            return value if isinstance(value, list) else []
        except Exception:
            return []

    def _ai_save_history(self, history):
        try:
            data = json.dumps(list(history)[-20:], ensure_ascii=False)
            with open(self._ai_history_path() + ".tmp", "w", encoding="utf-8") as stream:
                stream.write(data)
            os.replace(self._ai_history_path() + ".tmp", self._ai_history_path())
        except Exception:
            pass

    def _ai_tier_quota(self):
        if str(self._get_my_id()) == "8180485366":
            return "OWNER", 999999
        tier = str(self.get_setting("nc_license_tier", "") or "").upper()
        trial = self._expiry_seconds(self.get_setting("nc_trial_expires_at", 0)) > int(time.time())
        if tier == "ULTRA":
            return "ULTRA", 400
        if tier == "PRO" or trial or self._is_pro_activated():
            return "PRO", 50
        return "LITE", 0

    def _ai_used_today(self):
        try:
            return max(0, int(self.get_setting("nc_ai_quota_used", 0) or 0))
        except Exception:
            return 0

    def _ai_system_prompt(self):
        styles = {"Деловой": "Отвечай профессионально и структурированно.", "Краткий": "Отвечай кратко, без лишних вступлений.", "С юмором / Сленг": "Общайся дружелюбно и уместно добавляй лёгкий юмор.", "Переводчик": "В первую очередь помогай с переводом, сохраняя смысл и тон."}
        style = str(self.get_setting("nc_ai_style", "Краткий") or "Краткий")
        return styles.get(style, styles["Краткий"])

    def _ai_post(self, prompt, image_base64="", history=None, callback=None, assistant_name=None, system_prompt=None, activity=None):
        endpoint = str(self._worker_url() or "").rstrip("/")
        def deliver(data, error):
            if callback:
                self._ai_run_ui(activity, lambda: callback(data, error))
        if not endpoint.startswith("https://"):
            deliver(None, "WORKER_URL должен использовать HTTPS")
            return
        payload = {"user_id": str(self._get_my_id()), "prompt": str(prompt or "")[:16000], "image_base64": str(image_base64 or ""), "assistant_name": assistant_name or self._ai_name(), "system_prompt": system_prompt or self._ai_system_prompt(), "history": (history if history is not None else self._ai_history())[-8:]}
        def request_worker():
            try:
                raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                request = urllib.request.Request(endpoint + "/ai/chat", data=raw, headers={
                    "User-Agent": "Mozilla/5.0 (Linux; Android 14; SM-A536B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36",
                    "Accept": "application/json, text/plain, */*",
                    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8",
                    "Origin": "https://nullcore.app",
                    "Content-Type": "application/json; charset=utf-8",
                }, method="POST")
                with urllib.request.urlopen(request, timeout=60) as response:
                    data = json.loads(response.read().decode("utf-8") or "{}")
                if not data.get("ok"):
                    raise RuntimeError(str(data.get("error", "AI request failed")))
                deliver(data, None)
            except urllib.error.HTTPError as exc:
                try:
                    body = exc.read().decode("utf-8", errors="replace")
                except Exception:
                    body = ""
                detail = {}
                try:
                    detail = json.loads(body or "{}")
                except Exception:
                    pass
                err = detail.get("error", "") if isinstance(detail, dict) else ""
                if isinstance(err, dict):
                    err = err.get("message", "")
                diagnostic = body.strip() or str(err) or "HTTP request failed"
                deliver(None, f"⚠️ HTTP {exc.code}: {diagnostic[:1200]}")
            except Exception as exc:
                deliver(None, "⚠️ Ошибка сети: " + str(exc))
        threading.Thread(target=request_worker, daemon=True).start()

    def _ai_copy(self, text):
        try:
            ClipData = jclass("android.content.ClipData")
            Clipboard = jclass("android.content.ClipboardManager")
            ctx = jclass("org.telegram.messenger.ApplicationLoader").applicationContext
            ctx.getSystemService("clipboard").setPrimaryClip(ClipData.newPlainText("AI", str(text)))
            self._toast("Скопировано")
        except Exception:
            pass

    def _ai_share_to_chat(self, text, activity=None):
        value = str(text or "")
        try:
            activity = activity or getattr(self, "_ai_lifecycle_activity", None) or self._get_active_activity()[0]
        except Exception:
            activity = None

        def share_on_ui():
            try:
                fragment = client_utils.get_last_fragment() if hasattr(client_utils, "get_last_fragment") else None
                enter = getattr(fragment, "chatActivityEnterView", None) if fragment is not None else None
                if enter is None and fragment is not None and hasattr(fragment, "getChatActivityEnterView"):
                    enter = fragment.getChatActivityEnterView()
                field = getattr(enter, "messageEditText", None) if enter is not None else None
                if field is None and enter is not None and hasattr(enter, "getEditField"):
                    field = enter.getEditField()
                if field is not None and hasattr(field, "setText"):
                    field.setText(value)
                    try: field.setSelection(field.getText().length())
                    except Exception: pass
                    try: field.requestFocus()
                    except Exception: pass
                    self._toast("Ответ подставлен в поле ввода")
                    return
                if hasattr(client_utils, "send_message"):
                    client_utils.send_message({"message": value})
                    return
                self._ai_copy(value)
                self._toast("Ответ скопирован — вставьте его в чат")
            except Exception:
                try:
                    self._ai_copy(value)
                    self._toast("Ответ скопирован — вставьте его в чат")
                except Exception:
                    pass
        return self._ai_run_ui(activity, share_on_ui)

    def _ai_install_edge_gesture(self, activity):
        """Install a Window.Callback wrapper so Telegram chat lists cannot consume the edge swipe first."""
        try:
            window = activity.getWindow()
            if getattr(self, "_ai_window", None) is window and getattr(self, "_ai_window_callback", None) is not None:
                return
            self._ai_restore_window_callback()
            WindowCallback = jclass("android.view.Window$Callback")
            MotionEvent = jclass("android.view.MotionEvent")
            dm = activity.getResources().getDisplayMetrics()
            density = float(dm.density)
            screen_w = int(dm.widthPixels)
            screen_h = int(dm.heightPixels)
            state = {"x": 0.0, "y": 0.0, "t": 0, "armed": False, "shown": False, "kind": "", "capsule_y": None}
            original = window.getCallback()
            owner = self

            def delegate(name, *args):
                method = getattr(original, name, None) if original is not None else None
                if method is None:
                    return None
                try:
                    return method(*args)
                except Exception:
                    return None

            class WindowCallbackProxy(dynamic_proxy(WindowCallback)):
                def dispatchTouchEvent(self_cb, event):
                    close_capsule = False
                    try:
                        action = int(event.getActionMasked())
                        x = float(event.getRawX())
                        y = float(event.getRawY())
                        now = int(time.monotonic() * 1000)
                        capsule = getattr(owner, "_ai_sheet", None)
                        if action == MotionEvent.ACTION_DOWN:
                            capsule_rect = jclass("android.graphics.Rect")()
                            if capsule is not None and capsule.getGlobalVisibleRect(capsule_rect) and capsule_rect.contains(int(x), int(y)):
                                state["capsule_y"] = y
                            else:
                                state["capsule_y"] = None
                        elif action == MotionEvent.ACTION_UP and state.get("capsule_y") is not None:
                            close_capsule = y - float(state["capsule_y"]) > int(35.0 * density)
                            state["capsule_y"] = None
                        elif action == MotionEvent.ACTION_CANCEL:
                            state["capsule_y"] = None
                        edge = screen_w - int(30.0 * density)
                        sb_h = owner._get_status_bar_height(activity, activity.getWindow().getDecorView(), lambda n: int(n * density))
                        top_zone = sb_h + int(85.0 * density)
                        if action == MotionEvent.ACTION_DOWN:
                            kind = "edge" if x >= edge and y > top_zone and y <= screen_h * 0.35 else ""
                            state.update(x=x, y=y, t=now, armed=bool(kind), shown=False, kind=kind)
                        elif state["armed"] and action == MotionEvent.ACTION_MOVE:
                            dx = x - state["x"]
                            dy = y - state["y"]
                            if state["kind"] == "edge" and dx <= -int(40.0 * density) and not state["shown"]:
                                try:
                                    owner._ai_vibrate(activity)
                                except Exception:
                                    pass
                                owner._ai_show_edge_drop(activity, state["y"])
                                state["shown"] = True
                        elif state["armed"] and action in (MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL):
                            if state["shown"] and action == MotionEvent.ACTION_UP:
                                if state["kind"] == "edge":
                                    held = now - state["t"]
                                    owner._ai_remove_edge_drop()
                                    if held >= 350:
                                        owner._ai_select_screen(activity)
                                    else:
                                        owner._ai_open_chat(activity)
                            elif state["shown"]:
                                owner._ai_remove_edge_drop()
                            state["armed"] = False
                    except Exception:
                        pass
                    result = delegate("dispatchTouchEvent", event)
                    if close_capsule:
                        try:
                            owner._ai_close_sheet(activity, getattr(owner, "_ai_overlay", None))
                        except Exception:
                            pass
                    return result

                def dispatchKeyEvent(self_cb, event):
                    try:
                        if int(event.getKeyCode()) == 4 and int(event.getAction()) == 1:
                            overlay = getattr(owner, "_ai_overlay", None)
                            if overlay is not None and overlay.getParent() is not None:
                                owner._ai_close_sheet(activity, overlay)
                                return True
                    except Exception:
                        pass
                    return delegate("dispatchKeyEvent", event)
                def dispatchKeyShortcutEvent(self_cb, event):
                    return delegate("dispatchKeyShortcutEvent", event)
                def dispatchTrackballEvent(self_cb, event):
                    return delegate("dispatchTrackballEvent", event)
                def dispatchGenericMotionEvent(self_cb, event):
                    return delegate("dispatchGenericMotionEvent", event)
                def dispatchPopulateAccessibilityEvent(self_cb, event):
                    return delegate("dispatchPopulateAccessibilityEvent", event)
                def onCreatePanelView(self_cb, feature_id):
                    return delegate("onCreatePanelView", feature_id)
                def onCreatePanelMenu(self_cb, feature_id, menu):
                    return delegate("onCreatePanelMenu", feature_id, menu)
                def onPreparePanel(self_cb, feature_id, view, menu):
                    return delegate("onPreparePanel", feature_id, view, menu)
                def onMenuOpened(self_cb, feature_id, menu):
                    return delegate("onMenuOpened", feature_id, menu)
                def onMenuItemSelected(self_cb, feature_id, item):
                    return delegate("onMenuItemSelected", feature_id, item)
                def onWindowAttributesChanged(self_cb, attrs):
                    return delegate("onWindowAttributesChanged", attrs)
                def onContentChanged(self_cb):
                    return delegate("onContentChanged")
                def onWindowFocusChanged(self_cb, has_focus):
                    return delegate("onWindowFocusChanged", has_focus)
                def onAttachedToWindow(self_cb):
                    return delegate("onAttachedToWindow")
                def onDetachedFromWindow(self_cb):
                    return delegate("onDetachedFromWindow")
                def onPanelClosed(self_cb, feature_id, menu):
                    return delegate("onPanelClosed", feature_id, menu)
                def onSearchRequested(self_cb, *args):
                    return delegate("onSearchRequested", *args)
                def onWindowStartingActionMode(self_cb, *args):
                    return delegate("onWindowStartingActionMode", *args)
                def onActionModeStarted(self_cb, mode):
                    return delegate("onActionModeStarted", mode)
                def onActionModeFinished(self_cb, mode):
                    return delegate("onActionModeFinished", mode)

            callback = WindowCallbackProxy()
            window.setCallback(callback)
            self._ai_window = window
            self._ai_orig_callback = original
            self._ai_window_callback = callback
            self._ai_edge_state = state
        except Exception:
            try:
                self._ai_restore_window_callback()
            except Exception:
                pass

    def _ai_restore_window_callback(self):
        window = getattr(self, "_ai_window", None)
        original = getattr(self, "_ai_orig_callback", None)
        current = getattr(self, "_ai_window_callback", None)
        if window is not None and original is not None:
            try:
                if current is None or window.getCallback() == current:
                    window.setCallback(original)
            except Exception:
                pass
        self._ai_window = None
        self._ai_orig_callback = None
        self._ai_window_callback = None
        self._ai_edge_state = None

    def _ai_vibrate(self, activity):
        try:
            vibrator = activity.getSystemService("vibrator")
            vibrator.vibrate(10)
        except Exception:
            try:
                activity.getWindow().getDecorView().performHapticFeedback(3)
            except Exception:
                pass

    def _ai_show_edge_drop(self, activity, y):
        try:
            Frame = jclass("android.widget.FrameLayout")
            Text = jclass("android.widget.TextView")
            Shape = jclass("android.graphics.drawable.GradientDrawable")
            Gravity = jclass("android.view.Gravity")
            Touch = jclass("android.view.View$OnTouchListener")
            decor = activity.getWindow().getDecorView()
            d = float(activity.getResources().getDisplayMetrics().density)
            dp = lambda n: int(n*d)
            drop = Frame(activity)
            label = Text(activity); label.setText("✨"); label.setTextSize(20); label.setGravity(17); label.setTextColor(_i32(0xFF8DF8ED))
            shape = Shape(); shape.setShape(Shape.OVAL); shape.setColor(_i32(0x6630E8D6)); shape.setStroke(dp(1), _i32(0xAA62FFF1)); label.setBackground(shape)
            drop.addView(label, Frame.LayoutParams(dp(54), dp(54)))
            lp = Frame.LayoutParams(dp(58), dp(58), Gravity.TOP|Gravity.RIGHT); lp.topMargin=max(dp(8),int(y-dp(27)))
            decor.addView(drop, lp); drop.setAlpha(.78); drop.setScaleX(.65); drop.setScaleY(.65)
            drop.animate().scaleX(1).scaleY(1).alpha(1).setDuration(180).start()
            self._ai_edge_drop = drop
        except Exception:
            pass

    def _ai_remove_edge_drop(self):
        drop = getattr(self, "_ai_edge_drop", None)
        if drop is not None:
            try: drop.getParent().removeView(drop)
            except Exception: pass
        self._ai_edge_drop = None

    def _ai_install_input_double_tap(self, activity):
        try:
            fragment = client_utils.get_last_fragment() if hasattr(client_utils, "get_last_fragment") else None
            enter = getattr(fragment, "chatActivityEnterView", None) if fragment is not None else None
            if enter is None and fragment is not None and hasattr(fragment, "getChatActivityEnterView"): enter = fragment.getChatActivityEnterView()
            field = getattr(enter, "messageEditText", None) if enter is not None else None
            if field is None and enter is not None and hasattr(enter, "getEditField"): field = enter.getEditField()
            if field is None or getattr(self, "_ai_double_tap_field", None) is field: return
            Touch = jclass("android.view.View$OnTouchListener")
            state = {"at": 0, "x": 0.0, "y": 0.0}
            owner = self
            class DoubleTap(dynamic_proxy(Touch)):
                def onTouch(self_cb, view, event):
                    try:
                        if int(event.getActionMasked()) != 0: return False
                        now = int(time.monotonic()*1000); x=float(event.getX()); y=float(event.getY())
                        if now-state["at"] < 320 and abs(x-state["x"]) < 24*float(activity.getResources().getDisplayMetrics().density) and abs(y-state["y"]) < 24*float(activity.getResources().getDisplayMetrics().density):
                            owner._ai_open_chat(activity)
                            state["at"] = 0
                        else: state.update(at=now,x=x,y=y)
                    except Exception: pass
                    return False
            listener = DoubleTap(); field.setOnTouchListener(listener)
            self._ai_double_tap_field, self._ai_double_tap_listener = field, listener
        except Exception:
            pass

    def _ai_click_listener(self, callback):
        Click = jclass("android.view.View$OnClickListener")
        class ClickHandler(dynamic_proxy(Click)):
            def onClick(self_cb, view):
                callback()
        return ClickHandler()

    def _ai_add_neon_frame(self, activity, decor, dp):
        try:
            Frame = jclass("android.widget.FrameLayout")
            View = jclass("android.view.View")
            Gravity = jclass("android.view.Gravity")
            Shape = jclass("android.graphics.drawable.GradientDrawable")
            Orientation = jclass("android.graphics.drawable.GradientDrawable$Orientation")
            frame = Frame(activity)
            frame.setClickable(False)
            frame.setFocusable(False)
            frame.setLayerType(View.LAYER_TYPE_HARDWARE, None)
            colors = self._to_int_arr([_i32(0xFF00D2B8), _i32(0xFF9D4EDD), _i32(0xFF2563EB)])
            edges = ((Gravity.TOP, -1, dp(4), Orientation.LEFT_RIGHT), (Gravity.BOTTOM, -1, dp(4), Orientation.RIGHT_LEFT), (Gravity.LEFT, dp(4), -1, Orientation.TOP_BOTTOM), (Gravity.RIGHT, dp(4), -1, Orientation.BOTTOM_TOP))
            for gravity, width, height, direction in edges:
                strip = View(activity)
                shape = Shape()
                shape.setShape(Shape.RECTANGLE)
                shape.setOrientation(direction)
                shape.setColors(colors)
                strip.setBackground(shape)
                strip.setClickable(False)
                frame.addView(strip, Frame.LayoutParams(width, height, gravity))
            decor.addView(frame, Frame.LayoutParams(-1, -1))
            frame.setAlpha(0.0)
            frame.animate().alpha(0.92).setDuration(850).start()
            self._ai_neon_frame = frame
        except Exception:
            self._ai_neon_frame = None

    def _ai_open_chat(self, activity=None, initial_prompt=""):
        activity = activity or self._get_active_activity()[0]
        if activity is None:
            return
        current = getattr(self, "_ai_overlay", None)
        if current is not None:
            try:
                if current.getParent() is not None:
                    field = getattr(self, "_ai_input_field", None)
                    if initial_prompt and field is not None:
                        field.setText(str(initial_prompt))
                    if field is not None:
                        field.requestFocus()
                    return
            except Exception:
                pass
            try:
                self._ai_close_sheet(activity, current)
            except Exception:
                pass
        try:
            FrameLayout = jclass("android.widget.FrameLayout")
            LinearLayout = jclass("android.widget.LinearLayout")
            TextView = jclass("android.widget.TextView")
            EditText = jclass("android.widget.EditText")
            ImageView = jclass("android.widget.ImageView")
            View = jclass("android.view.View")
            MotionEvent = jclass("android.view.MotionEvent")
            KeyEvent = jclass("android.view.KeyEvent")
            Gravity = jclass("android.view.Gravity")
            Color = jclass("android.graphics.Color")
            Canvas = jclass("android.graphics.Canvas")
            Paint = jclass("android.graphics.Paint")
            RectF = jclass("android.graphics.RectF")
            Bitmap = jclass("android.graphics.Bitmap")
            BitmapDrawable = jclass("android.graphics.drawable.BitmapDrawable")
            GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
            TypedValue = jclass("android.util.TypedValue")
            TextWatcher = jclass("android.text.TextWatcher")
            EditorActionListener = jclass("android.widget.TextView$OnEditorActionListener")
            TouchListener = jclass("android.view.View$OnTouchListener")
            KeyListener = jclass("android.view.View$OnKeyListener")
            ClickListener = jclass("android.view.View$OnClickListener")
            density = float(activity.getResources().getDisplayMetrics().density)
            dp = lambda value: int(float(value) * density)
            decor = activity.getWindow().getDecorView()
            screen_h = int(activity.getResources().getDisplayMetrics().heightPixels)
            screen_w = int(activity.getResources().getDisplayMetrics().widthPixels)
            try:
                nav_h = int(self._get_navigation_bar_height(activity, dp))
            except Exception:
                nav_h = dp(24)

            # Bottom-only diffuse glow, behind the capsule.
            overlay = FrameLayout(activity)
            overlay.setBackgroundColor(Color.TRANSPARENT)
            overlay.setClickable(True)
            overlay.setFocusable(True)
            overlay.setFocusableInTouchMode(True)
            self._ai_glow_animators = []
            overlay.setClipChildren(False)
            overlay.setClipToPadding(False)
            glow = View(activity)
            glow.setClickable(False)
            glow.setFocusable(False)
            glow_bg = GradientDrawable()
            glow_bg.setShape(GradientDrawable.RECTANGLE)
            Orientation = jclass("android.graphics.drawable.GradientDrawable$Orientation")
            glow_bg.setOrientation(Orientation.BOTTOM_TOP)
            glow_bg.setColors(self._to_int_arr([
                _i32(0x7A2563EB), _i32(0x669D4EDD), _i32(0x5500D2B8), _i32(0x00000000)
            ]))
            glow.setBackground(glow_bg)
            glow.setAlpha(0.0)
            glow.setTranslationY(float(dp(12)))
            overlay.addView(glow, FrameLayout.LayoutParams(-1, dp(230), Gravity.BOTTOM))

            def shape(color, radius, stroke_color=0, stroke_width=0):
                bg = GradientDrawable()
                bg.setShape(GradientDrawable.RECTANGLE)
                bg.setColor(_i32(color))
                bg.setCornerRadius(float(dp(radius)))
                if stroke_width:
                    bg.setStroke(dp(stroke_width), _i32(stroke_color))
                return bg

            def vector_icon(kind, size=24):
                icon_px = max(1, dp(size))
                bitmap = Bitmap.createBitmap(icon_px, icon_px, Bitmap.Config.ARGB_8888)
                canvas = Canvas(bitmap)
                canvas.scale(icon_px / 24.0, icon_px / 24.0)
                paint = Paint(Paint.ANTI_ALIAS_FLAG)
                paint.setColor(jint(_i32(0xE6FFFFFF)))
                paint.setStyle(Paint.Style.STROKE)
                paint.setStrokeWidth(1.8)
                try:
                    paint.setStrokeCap(Paint.Cap.ROUND)
                    paint.setStrokeJoin(Paint.Join.ROUND)
                except Exception:
                    pass
                def line(x1, y1, x2, y2):
                    canvas.drawLine(float(x1), float(y1), float(x2), float(y2), paint)
                if kind == "plus":
                    line(12, 4, 12, 20); line(4, 12, 20, 12)
                elif kind == "crop":
                    line(4, 9, 4, 4); line(4, 4, 9, 4)
                    line(15, 4, 20, 4); line(20, 4, 20, 9)
                    line(20, 15, 20, 20); line(20, 20, 15, 20)
                    line(9, 20, 4, 20); line(4, 20, 4, 15)
                elif kind == "gear":
                    import math
                    for idx in range(8):
                        angle = idx * math.pi / 4.0
                        cx, cy = 12 + math.cos(angle) * 7, 12 + math.sin(angle) * 7
                        ox, oy = 12 + math.cos(angle) * 10, 12 + math.sin(angle) * 10
                        line(cx, cy, ox, oy)
                    canvas.drawCircle(12.0, 12.0, 6.0, paint)
                    canvas.drawCircle(12.0, 12.0, 2.2, paint)
                elif kind == "mic":
                    canvas.drawRoundRect(RectF(9.0, 3.0, 15.0, 15.0), 3.0, 3.0, paint)
                    canvas.drawArc(RectF(5.0, 7.0, 19.0, 20.0), 0.0, 180.0, False, paint)
                    line(12, 20, 12, 23); line(8, 23, 16, 23)
                elif kind == "up":
                    line(12, 20, 12, 5); line(5, 12, 12, 5); line(12, 5, 19, 12)
                elif kind == "close":
                    line(6, 6, 18, 18); line(18, 6, 6, 18)
                return BitmapDrawable(activity.getResources(), bitmap)

            def apply_shadow(view, color, elevation_dp):
                try:
                    view.setElevation(float(dp(elevation_dp)))
                    view.setOutlineSpotShadowColor(_i32(color))
                except Exception:
                    try: view.setElevation(float(dp(elevation_dp)))
                    except Exception: pass

            def spring_button(button):
                try:
                    button.setLayerType(View.LAYER_TYPE_HARDWARE, None)
                    class SpringTouch(dynamic_proxy(TouchListener)):
                        def onTouch(self_cb, view, event):
                            try:
                                action = int(event.getActionMasked())
                                if action == MotionEvent.ACTION_DOWN:
                                    view.animate().cancel()
                                    view.animate().scaleX(0.88).scaleY(0.88).setDuration(75).withLayer().start()
                                elif action in (MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL):
                                    view.animate().cancel()
                                    bounce = view.animate().scaleX(1.04).scaleY(1.04).setDuration(90).withLayer()
                                    settle = lambda: view.animate().scaleX(1.0).scaleY(1.0).setDuration(105).withLayer().start()
                                    bounce.withEndAction(self._ai_runnable(settle)).start()
                            except Exception:
                                pass
                            return False
                    button.setOnTouchListener(SpringTouch())
                except Exception:
                    pass
                return button

            def make_sheen(view, lp, corner_dp):
                sheen = View(activity)
                sheen.setClickable(False)
                sheen.setFocusable(False)
                sheen_bg = GradientDrawable()
                sheen_bg.setShape(GradientDrawable.RECTANGLE)
                sheen_bg.setOrientation(Orientation.LEFT_RIGHT)
                sheen_bg.setColors(self._to_int_arr([_i32(0x00FFFFFF), _i32(0x55D8FFFF), _i32(0x00FFFFFF)]))
                sheen_bg.setCornerRadius(float(dp(corner_dp)))
                sheen.setBackground(sheen_bg)
                sheen.setAlpha(0.0)
                sheen.setRotation(-18.0)
                sheen.setLayerType(View.LAYER_TYPE_HARDWARE, None)
                overlay.addView(sheen, lp)
                return sheen

            def run_sheen(sheen):
                if sheen is None:
                    return
                try:
                    sheen.animate().cancel()
                    sheen.setAlpha(0.0)
                    sheen.setTranslationX(float(-screen_w * 0.72))
                    sheen.animate().translationX(float(screen_w * 1.1)).alpha(0.72).setDuration(520).withLayer().withEndAction(self._ai_runnable(lambda: sheen.setAlpha(0.0))).start()
                except Exception:
                    pass

            def icon_button(kind, callback, width=42, height=46, bg_color=None):
                button = ImageView(activity)
                button.setImageDrawable(vector_icon(kind))
                button.setScaleType(ImageView.ScaleType.CENTER_INSIDE)
                if bg_color is not None:
                    circle = GradientDrawable()
                    circle.setShape(GradientDrawable.OVAL)
                    circle.setColor(_i32(bg_color))
                    button.setBackground(circle)
                button.setClickable(True)
                button.setFocusable(True)
                button.setOnClickListener(self._ai_click_listener(callback))
                button.setContentDescription({"plus": "Действия", "crop": "Выделить экран", "gear": "Настройки", "mic": "Голосовой ввод", "up": "Отправить", "close": "Закрыть"}.get(kind, kind))
                button.setLayoutParams(LinearLayout.LayoutParams(dp(width), dp(height)))
                spring_button(button)
                return button

            capsule = LinearLayout(activity)
            capsule.setOrientation(LinearLayout.HORIZONTAL)
            capsule.setGravity(Gravity.CENTER_VERTICAL)
            capsule.setPadding(dp(8), 0, dp(8), 0)
            capsule.setBackground(shape(0xF214171F, 27, 0x38FFFFFF, 1))
            capsule.setElevation(float(dp(12)))
            capsule.setMinimumHeight(dp(54))
            capsule.setClipToOutline(True)
            capsule.setAlpha(0.0)
            capsule.setTranslationY(float(dp(90)))
            capsule.setScaleX(0.94)
            capsule.setScaleY(0.94)
            overlay.addView(capsule, FrameLayout.LayoutParams(-1, dp(54), Gravity.BOTTOM | Gravity.LEFT | Gravity.RIGHT))
            capsule_lp = capsule.getLayoutParams()
            capsule_lp.leftMargin = dp(14)
            capsule_lp.rightMargin = dp(14)
            capsule_lp.bottomMargin = nav_h + dp(14)
            capsule.setLayoutParams(capsule_lp)
            apply_shadow(capsule, 0xFF37E9D4, 16)

            # Layered aurora outline sits beneath the glass capsule and softly breathes.
            aurora = View(activity)
            aurora.setClickable(False)
            aurora.setFocusable(False)
            aurora_bg = GradientDrawable()
            aurora_bg.setShape(GradientDrawable.RECTANGLE)
            aurora_bg.setColor(_i32(0x162FDFD1))
            aurora_bg.setCornerRadius(float(dp(31)))
            aurora_bg.setStroke(dp(2), _i32(0xAA35E8D2))
            aurora.setBackground(aurora_bg)
            aurora.setAlpha(0.65)
            aurora.setScaleX(0.96)
            aurora.setScaleY(0.96)
            aurora.setLayerType(View.LAYER_TYPE_HARDWARE, None)
            aurora_lp = FrameLayout.LayoutParams(-1, dp(62), Gravity.BOTTOM | Gravity.LEFT | Gravity.RIGHT)
            aurora_lp.leftMargin = dp(10)
            aurora_lp.rightMargin = dp(10)
            aurora_lp.bottomMargin = nav_h + dp(10)
            overlay.addView(aurora, 1, aurora_lp)
            apply_shadow(aurora, 0xFF8A5CFF, 12)

            capsule_sheen_lp = FrameLayout.LayoutParams(int(screen_w * 0.62), dp(60), Gravity.BOTTOM | Gravity.LEFT)
            capsule_sheen_lp.leftMargin = dp(20)
            capsule_sheen_lp.bottomMargin = nav_h + dp(11)
            capsule_sheen = make_sheen(None, capsule_sheen_lp, 26)

            field = EditText(activity)
            field.setSingleLine(True)
            field.setHint("Спросить Володю...")
            field.setTextColor(_i32(0xFFF4F5F8))
            field.setHintTextColor(_i32(0xFFB4B7C1))
            field.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16)
            field.setBackgroundColor(Color.TRANSPARENT)
            field.setPadding(dp(7), dp(4), dp(4), dp(4))
            field.setImeOptions(jclass("android.view.inputmethod.EditorInfo").IME_ACTION_SEND)
            if initial_prompt:
                field.setText(str(initial_prompt))
            capsule.addView(icon_button("plus", lambda: toggle_menu()), LinearLayout.LayoutParams(dp(40), dp(50)))
            field_lp = LinearLayout.LayoutParams(0, dp(50), 1.0)
            capsule.addView(field, field_lp)
            mic = icon_button("mic", lambda: self._ai_start_speech(activity, field), 42, 46)
            capsule.addView(mic)
            send = icon_button("up", lambda: send_prompt(), 42, 42, 0xFF252A35)
            send_lp = send.getLayoutParams()
            send_lp.width = dp(38); send_lp.height = dp(38)
            send.setLayoutParams(send_lp)
            capsule.addView(send)

            # Actions popover is intentionally compact and sits directly above the capsule.
            mini_menu = LinearLayout(activity)
            mini_menu.setOrientation(LinearLayout.VERTICAL)
            mini_menu.setPadding(dp(5), dp(5), dp(5), dp(5))
            mini_menu.setBackground(shape(0xF214171F, 18, 0x38FFFFFF, 1))
            mini_menu.setElevation(float(dp(8)))
            menu_actions = (("crop", "Выделить экран", lambda: self._ai_select_screen(activity)),
                            ("gear", "Настройки Володи", lambda: self._ai_settings(activity)))
            for kind, label, action in menu_actions:
                row = LinearLayout(activity)
                row.setOrientation(LinearLayout.HORIZONTAL)
                row.setGravity(Gravity.CENTER_VERTICAL)
                icon_view = ImageView(activity)
                icon_view.setImageDrawable(vector_icon(kind))
                icon_view.setScaleType(ImageView.ScaleType.CENTER_INSIDE)
                row.addView(icon_view, LinearLayout.LayoutParams(dp(28), dp(28)))
                text = TextView(activity)
                text.setText(label)
                text.setTextColor(_i32(0xFFE6E8EE))
                text.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14)
                text.setPadding(dp(8), dp(6), dp(16), dp(6))
                row.addView(text)
                row.setOnClickListener(self._ai_click_listener(action))
                spring_button(row)
                mini_menu.addView(row, LinearLayout.LayoutParams(-1, dp(40)))
            mini_menu.setVisibility(View.GONE)
            menu_lp = FrameLayout.LayoutParams(-2, -2, Gravity.BOTTOM | Gravity.LEFT)
            menu_lp.leftMargin = dp(14)
            menu_lp.bottomMargin = nav_h + dp(14) + dp(54) + dp(8)
            overlay.addView(mini_menu, menu_lp)

            # Glass response card, revealed only after a request (or history expansion).
            response_card = LinearLayout(activity)
            response_card.setOrientation(LinearLayout.VERTICAL)
            response_card.setPadding(dp(12), dp(9), dp(12), dp(9))
            response_bg = shape(0xF214171F, 20, 0x38FFFFFF, 1)
            response_card.setBackground(response_bg)
            response_card.setAlpha(0.0)
            response_card.setTranslationY(float(dp(28)))
            response_card.setElevation(float(dp(10)))
            response_card.setVisibility(View.GONE)
            card_lp = FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM | Gravity.LEFT | Gravity.RIGHT)
            card_lp.leftMargin = dp(14); card_lp.rightMargin = dp(14)
            card_lp.bottomMargin = nav_h + dp(14) + dp(54) + dp(9)
            overlay.addView(response_card, card_lp)
            apply_shadow(response_card, 0xFF9B67FF, 14)
            card_sheen_lp = FrameLayout.LayoutParams(int(screen_w * 0.72), dp(78), Gravity.BOTTOM | Gravity.LEFT)
            card_sheen_lp.leftMargin = dp(20)
            card_sheen_lp.bottomMargin = card_lp.bottomMargin + dp(2)
            card_sheen = make_sheen(None, card_sheen_lp, 19)
            card_sheen.setVisibility(View.GONE)

            question_row = LinearLayout(activity)
            question_row.setOrientation(LinearLayout.HORIZONTAL)
            question_row.setGravity(Gravity.RIGHT | Gravity.CENTER_VERTICAL)
            response_card.addView(question_row, LinearLayout.LayoutParams(-1, -2))
            question_pill = TextView(activity)
            question_pill.setTextColor(_i32(0xFFF4F5F8))
            question_pill.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13)
            question_pill.setPadding(dp(11), dp(7), dp(11), dp(7))
            question_pill.setBackground(shape(0xFF28303D, 15))
            question_pill.setMaxWidth(int(screen_w * 0.72))
            question_row.addView(question_pill, LinearLayout.LayoutParams(-2, -2, 1.0))
            close = ImageView(activity)
            close.setImageDrawable(vector_icon("close", 18))
            close.setScaleType(ImageView.ScaleType.CENTER_INSIDE)
            close.setOnClickListener(self._ai_click_listener(lambda: self._ai_close_sheet(activity, overlay)))
            spring_button(close)
            question_row.addView(close, LinearLayout.LayoutParams(dp(34), dp(34)))
            answer_bubble = TextView(activity)
            answer_bubble.setTextColor(_i32(0xFFF0F1F4))
            answer_bubble.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14)
            answer_bubble.setPadding(dp(11), dp(8), dp(11), dp(8))
            answer_bubble.setBackground(shape(0x332D3542, 15))
            answer_bubble.setText("Володя печатает...")
            answer_bubble.setMaxHeight(int(screen_h * 0.38))
            try:
                answer_bubble.setMovementMethod(jclass("android.text.method.ScrollingMovementMethod").getInstance())
            except Exception:
                pass
            response_card.addView(answer_bubble, LinearLayout.LayoutParams(-1, -2))
            action_row = LinearLayout(activity)
            action_row.setOrientation(LinearLayout.HORIZONTAL)
            action_row.setVisibility(View.GONE)
            response_card.addView(action_row, LinearLayout.LayoutParams(-1, -2))

            def stop_typing_pulse():
                animator = getattr(self, "_ai_typing_animator", None)
                if animator is not None:
                    try: animator.cancel()
                    except Exception: pass
                self._ai_typing_animator = None
                try: answer_bubble.setAlpha(1.0)
                except Exception: pass

            def start_typing_pulse():
                stop_typing_pulse()
                try:
                    ValueAnimator = jclass("android.animation.ValueAnimator")
                    Update = jclass("android.animation.ValueAnimator$AnimatorUpdateListener")
                    pulse = ValueAnimator.ofFloat(0.45, 1.0)
                    pulse.setDuration(650)
                    pulse.setRepeatCount(3)
                    pulse.setRepeatMode(ValueAnimator.REVERSE)
                    class TypingPulse(dynamic_proxy(Update)):
                        def onAnimationUpdate(self_cb, animator):
                            try:
                                value = float(animator.getAnimatedValue())
                                answer_bubble.setAlpha(value)
                                low, high = 0x38, 0xAA
                                stroke_alpha = int(low + (high - low) * ((value - 0.45) / 0.55))
                                response_bg.setStroke(dp(1), _i32((stroke_alpha << 24) | 0x62FFF1))
                            except Exception: pass
                    pulse.addUpdateListener(TypingPulse())
                    self._ai_typing_animator = pulse
                    pulse.start()
                    self._ai_glow_animators.append(pulse)
                except Exception:
                    pass

            def reveal_answer(view):
                try:
                    view.setAlpha(0.0)
                    view.animate().alpha(1.0).setDuration(220).withLayer().start()
                except Exception:
                    view.setAlpha(1.0)

            def cancel_typewriter():
                handler = getattr(self, "_ai_typewriter_handler", None)
                runnable = getattr(self, "_ai_typewriter_runnable", None)
                if handler is not None and runnable is not None:
                    try: handler.removeCallbacks(runnable)
                    except Exception: pass
                self._ai_typewriter_handler = None
                self._ai_typewriter_runnable = None

            def typewriter_reveal(answer, on_complete=None):
                cancel_typewriter()
                pieces = re.findall(r"\S+\s*", str(answer or ""))
                if not pieces:
                    answer_bubble.setText("")
                    if on_complete: on_complete()
                    return
                try:
                    Handler = jclass("android.os.Handler")
                    Looper = jclass("android.os.Looper")
                    handler = Handler(Looper.getMainLooper())
                    state = {"index": 0, "shown": ""}
                    class Typewriter(dynamic_proxy(jclass("java.lang.Runnable"))):
                        def run(self_cb):
                            try:
                                if getattr(self, "_ai_overlay", None) is not overlay:
                                    cancel_typewriter()
                                    return
                                state["shown"] += pieces[state["index"]]
                                state["index"] += 1
                                answer_bubble.setText(state["shown"])
                                layout = answer_bubble.getLayout()
                                if layout is not None:
                                    bottom = max(0, int(layout.getLineTop(layout.getLineCount()) - answer_bubble.getHeight()))
                                    answer_bubble.scrollTo(0, bottom)
                                if state["index"] < len(pieces):
                                    handler.postDelayed(self_cb, 18)
                                else:
                                    self._ai_typewriter_handler = None
                                    self._ai_typewriter_runnable = None
                                    if on_complete: on_complete()
                            except Exception:
                                cancel_typewriter()
                                answer_bubble.setText(str(answer or ""))
                                if on_complete: on_complete()
                    runnable = Typewriter()
                    self._ai_typewriter_handler = handler
                    self._ai_typewriter_runnable = runnable
                    answer_bubble.setText("")
                    handler.post(runnable)
                except Exception:
                    answer_bubble.setText(str(answer or ""))
                    if on_complete: on_complete()

            def show_actions(answer):
                action_row.removeAllViews()
                for label, action in (("Копировать", lambda value=str(answer): self._ai_copy(value)),
                                      ("В чат", lambda value=str(answer): self._ai_share_to_chat(value, activity))):
                    button = TextView(activity)
                    button.setText(label)
                    button.setTextColor(_i32(0xFFB8E8FF))
                    button.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12)
                    button.setPadding(dp(10), dp(8), dp(14), dp(3))
                    button.setAlpha(0.0)
                    button.setTranslationY(float(dp(7)))
                    button.setOnClickListener(self._ai_click_listener(action))
                    spring_button(button)
                    action_row.addView(button)
                    button.animate().alpha(1.0).translationY(0.0).setDuration(200).withLayer().start()
                action_row.setAlpha(0.0)
                action_row.setVisibility(View.VISIBLE)
                action_row.animate().alpha(1.0).setDuration(200).withLayer().start()

            send_pulse = {"animator": None}
            def stop_send_pulse():
                animator = send_pulse.get("animator")
                if animator is not None:
                    try: animator.cancel()
                    except Exception: pass
                send_pulse["animator"] = None
                try: send.setElevation(float(dp(2)))
                except Exception: pass

            def start_send_pulse():
                stop_send_pulse()
                try:
                    ValueAnimator = jclass("android.animation.ValueAnimator")
                    Update = jclass("android.animation.ValueAnimator$AnimatorUpdateListener")
                    pulse = ValueAnimator.ofFloat(0.0, 1.0)
                    pulse.setDuration(720)
                    pulse.setRepeatCount(3)
                    pulse.setRepeatMode(ValueAnimator.REVERSE)
                    class SendGlow(dynamic_proxy(Update)):
                        def onAnimationUpdate(self_cb, animator):
                            try: send.setElevation(float(dp(3 + 5 * float(animator.getAnimatedValue()))))
                            except Exception: pass
                    pulse.addUpdateListener(SendGlow())
                    send_pulse["animator"] = pulse
                    self._ai_glow_animators.append(pulse)
                    pulse.start()
                except Exception:
                    pass

            menu_open = {"value": False}
            def toggle_menu():
                menu_open["value"] = not menu_open["value"]
                if menu_open["value"]:
                    mini_menu.setAlpha(0.0)
                    mini_menu.setScaleX(0.7)
                    mini_menu.setScaleY(0.7)
                    mini_menu.setVisibility(View.VISIBLE)
                    Overshoot = jclass("android.view.animation.OvershootInterpolator")
                    mini_menu.animate().alpha(1.0).scaleX(1.0).scaleY(1.0).setInterpolator(Overshoot(1.0)).setDuration(200).withLayer().start()
                else:
                    def hide_menu(): mini_menu.setVisibility(View.GONE)
                    mini_menu.animate().alpha(0.0).scaleX(0.7).scaleY(0.7).setDuration(130).withEndAction(self._ai_runnable(hide_menu)).start()

            history = self._ai_history()
            def expand_sheet():
                response_card.setVisibility(View.VISIBLE)
                card_sheen.setVisibility(View.VISIBLE)
                mini_menu.setVisibility(View.GONE)
                menu_open["value"] = False
                response_card.requestLayout()
                response_card.animate().translationY(0.0).alpha(1.0).setInterpolator(jclass("android.view.animation.DecelerateInterpolator")()).setDuration(240).withLayer().start()
                run_sheen(card_sheen)

            def update_send_state(*args):
                enabled = bool(str(field.getText().toString()).strip())
                send.setEnabled(enabled)
                send_bg = GradientDrawable()
                send_bg.setShape(GradientDrawable.OVAL)
                if enabled:
                    send_bg.setColors(self._to_int_arr([_i32(0xFF69B6FF), _i32(0xFF6279E8)]))
                    send_bg.setOrientation(Orientation.TL_BR)
                else:
                    send_bg.setColor(_i32(0xFF252A35))
                    stop_send_pulse()
                send.setBackground(send_bg)
                current_pulse = send_pulse.get("animator")
                if enabled and (current_pulse is None or not bool(current_pulse.isRunning())):
                    start_send_pulse()
            class InputWatcher(dynamic_proxy(TextWatcher)):
                def beforeTextChanged(self_cb, text, start, count, after): pass
                def onTextChanged(self_cb, text, start, before, count): update_send_state()
                def afterTextChanged(self_cb, editable): pass
            watcher = InputWatcher()
            field.addTextChangedListener(watcher)
            update_send_state()

            def send_prompt(_view=None):
                try:
                    prompt = str(field.getText().toString()).strip()
                except Exception:
                    prompt = str(field.getText()).strip()
                if not prompt:
                    return
                expand_sheet()
                field.setText("")
                question_pill.setText(prompt)
                cancel_typewriter()
                answer_bubble.setText("Володя печатает...")
                answer_bubble.setAlpha(1.0)
                action_row.setVisibility(View.GONE)
                start_typing_pulse()
                history.append({"role": "user", "content": prompt})
                self._ai_save_history(history)
                send.setEnabled(False)
                def finished(data, error):
                    def update():
                        try:
                            stop_typing_pulse()
                            send.setEnabled(True)
                            if error:
                                answer_bubble.setText(str(error))
                                reveal_answer(answer_bubble)
                                return
                            answer = str((data or {}).get("reply", ""))
                            answer_bubble.setText("")
                            reveal_answer(answer_bubble)
                            history.append({"role": "assistant", "content": answer})
                            self._ai_save_history(history)
                            typewriter_reveal(answer, lambda: show_actions(answer))
                        except Exception as exc:
                            try:
                                stop_typing_pulse()
                                answer_bubble.setText("⚠️ " + str(exc))
                                reveal_answer(answer_bubble)
                            except Exception:
                                pass
                    self._ai_run_ui(activity, update)
                try:
                    self._ai_post(prompt, history=history[:-1], callback=finished, activity=activity)
                except Exception as exc:
                    finished(None, "⚠️ " + str(exc))

            class SendOnEditorAction(dynamic_proxy(EditorActionListener)):
                def onEditorAction(self_cb, view, action_id, event):
                    send_prompt()
                    return True
            field.setOnEditorActionListener(SendOnEditorAction())
            send.setOnClickListener(self._ai_click_listener(send_prompt))

            def close_overlay():
                self._ai_close_sheet(activity, overlay)
            overlay.setOnClickListener(self._ai_click_listener(close_overlay))
            class BackKey(dynamic_proxy(KeyListener)):
                def onKey(self_cb, view, key_code, event):
                    try:
                        if int(key_code) == int(KeyEvent.KEYCODE_BACK) and int(event.getAction()) == int(KeyEvent.ACTION_UP):
                            close_overlay()
                            return True
                    except Exception:
                        pass
                    return False
            overlay.setOnKeyListener(BackKey())
            overlay.requestFocus()

            decor.addView(overlay, FrameLayout.LayoutParams(-1, -1))
            self._ai_overlay = overlay
            self._ai_sheet = capsule
            self._ai_response_card = response_card
            self._ai_input_field = field
            self._ai_history_runtime = history
            self._ai_glow_view = glow
            self._ai_open_dialog = True
            Overshoot = jclass("android.view.animation.OvershootInterpolator")
            capsule.animate().translationY(0.0).scaleX(1.0).scaleY(1.0).alpha(1.0).setInterpolator(Overshoot(0.85)).setDuration(280).withLayer().start()
            glow.animate().alpha(0.65).translationY(0.0).setDuration(280).withLayer().start()
            try:
                ValueAnimator = jclass("android.animation.ValueAnimator")
                Update = jclass("android.animation.ValueAnimator$AnimatorUpdateListener")
                breathe = ValueAnimator.ofFloat(0.0, 1.0)
                breathe.setDuration(2600)
                breathe.setRepeatCount(4)
                breathe.setRepeatMode(ValueAnimator.REVERSE)
                class GlowBreathe(dynamic_proxy(Update)):
                    def onAnimationUpdate(self_cb, animator):
                        try:
                            value = float(animator.getAnimatedValue())
                            glow.setAlpha(0.65 + 0.35 * value)
                            glow.setTranslationY(float(dp(12)) * (1.0 - value))
                        except Exception: pass
                breathe.addUpdateListener(GlowBreathe())
                breathe.start()
                self._ai_glow_animators.append(breathe)
                aura_anim = ValueAnimator.ofFloat(0.0, 1.0)
                aura_anim.setDuration(2200)
                aura_anim.setRepeatCount(4)
                aura_anim.setRepeatMode(ValueAnimator.REVERSE)
                class AuroraBreathe(dynamic_proxy(Update)):
                    def onAnimationUpdate(self_cb, animator):
                        try:
                            value = float(animator.getAnimatedValue())
                            aurora.setScaleX(0.96 + 0.10 * value)
                            aurora.setScaleY(0.96 + 0.10 * value)
                            aurora.setAlpha(0.65 + 0.35 * value)
                            alpha = int(100 + 120 * value)
                            aurora_bg.setStroke(dp(2), _i32((alpha << 24) | (0x37E9D4 if value < 0.5 else 0xA06BFF)))
                        except Exception: pass
                aura_anim.addUpdateListener(AuroraBreathe())
                aura_anim.setStartDelay(150)
                aura_anim.start()
                self._ai_glow_animators.append(aura_anim)
            except Exception:
                pass
            capsule_sheen.bringToFront()
            card_sheen.bringToFront()
            run_sheen(capsule_sheen)
            self._ai_install_edge_gesture(activity)
            overlay.requestFocus()
            if initial_prompt:
                field.requestFocus()
            else:
                try:
                    field.clearFocus()
                except Exception:
                    pass
        except Exception as exc:
            self._toast("ИИ: не удалось открыть окно: " + str(exc), error=True)

    def _ai_close_sheet(self, activity=None, overlay=None):
        overlay = overlay or getattr(self, "_ai_overlay", None)
        if overlay is None or getattr(self, "_ai_closing_overlay", None) == overlay:
            return
        try:
            if overlay.getParent() is None:
                return
        except Exception:
            return
        self._ai_closing_overlay = overlay
        # Stop repeating glow/typing animators before starting the exit animation.
        for animator in getattr(self, "_ai_glow_animators", []):
            try: animator.cancel()
            except Exception: pass
        self._ai_glow_animators = []
        self._ai_typing_animator = None
        try:
            handler = getattr(self, "_ai_typewriter_handler", None)
            runnable = getattr(self, "_ai_typewriter_runnable", None)
            if handler is not None and runnable is not None: handler.removeCallbacks(runnable)
        except Exception: pass
        self._ai_typewriter_handler = None
        self._ai_typewriter_runnable = None
        capsule = getattr(self, "_ai_sheet", None)
        card = getattr(self, "_ai_response_card", None)
        def cancel_view_animations(view):
            if view is None:
                return
            try: view.animate().cancel()
            except Exception: pass
            try:
                child_count = int(view.getChildCount())
            except Exception:
                child_count = 0
            for index in range(child_count):
                try: cancel_view_animations(view.getChildAt(index))
                except Exception: pass
        cancel_view_animations(overlay)
        def finish_close():
            try:
                parent = overlay.getParent()
                if parent is not None:
                    parent.removeView(overlay)
            except Exception: pass
            observer = getattr(self, "_ai_keyboard_observer", None)
            listener = getattr(self, "_ai_keyboard_listener", None)
            if observer is not None and listener is not None:
                try: observer.removeOnGlobalLayoutListener(listener)
                except Exception:
                    try: observer.removeGlobalOnLayoutListener(listener)
                    except Exception: pass
            self._ai_keyboard_observer = None
            self._ai_keyboard_listener = None
            glow = getattr(self, "_ai_glow_view", None)
            if glow is not None:
                try:
                    parent = glow.getParent()
                    if parent is not None: parent.removeView(glow)
                except Exception: pass
            self._ai_glow_view = None
            self._ai_overlay = None
            self._ai_sheet = None
            self._ai_response_card = None
            self._ai_closing_overlay = None
            neon = getattr(self, "_ai_neon_frame", None)
            if neon is not None:
                try:
                    parent = neon.getParent()
                    if parent is not None: parent.removeView(neon)
                except Exception: pass
            self._ai_neon_frame = None
            self._ai_remove_edge_drop()
            self._ai_stop_speech()
            try:
                if bool(getattr(self, "_ai_app_foreground", False)) and bool(self.get_setting("nc_ai_always_listen", False)):
                    self._ai_start_speech(activity or getattr(self, "_ai_lifecycle_activity", None) or self._get_active_activity()[0], None, always_listen=True)
                elif bool(self.hub_menu_open) and bool(self.get_setting("nc_ai_voice_wake", True)):
                    self._ai_start_menu_wake()
            except Exception: pass
        end_action = self._ai_runnable(finish_close)
        try:
            Decelerate = jclass("android.view.animation.DecelerateInterpolator")
            if capsule is not None:
                exit_anim = capsule.animate().translationY(float(90.0 * float(activity.getResources().getDisplayMetrics().density if activity is not None else 1.0))).alpha(0.0).setInterpolator(Decelerate()).setDuration(180).withLayer()
                if card is not None:
                    card.animate().translationY(float(90.0 * float(activity.getResources().getDisplayMetrics().density if activity is not None else 1.0))).alpha(0.0).setInterpolator(Decelerate()).setDuration(180).withLayer().start()
                exit_anim.withEndAction(end_action).start()
            else:
                overlay.animate().translationY(float(90.0 * float(activity.getResources().getDisplayMetrics().density if activity is not None else 1.0))).alpha(0.0).setInterpolator(Decelerate()).setDuration(180).withLayer().withEndAction(end_action).start()
        except Exception:
            # If animation APIs fail, still schedule removal on the UI queue, never inline.
            self._ai_run_ui(activity, finish_close)

    def _ai_settings(self, activity):
        try:
            Builder = jclass("org.telegram.ui.ActionBar.AlertDialog$Builder")
            Edit = jclass("android.widget.EditText")
            Linear = jclass("android.widget.LinearLayout")
            Text = jclass("android.widget.TextView")
            Button = jclass("org.telegram.ui.ActionBar.AlertDialog$OnButtonClickListener")
            Click = jclass("android.view.View$OnClickListener")
            Color = jclass("android.graphics.Color")
            TypedValue = jclass("android.util.TypedValue")
            density = float(activity.getResources().getDisplayMetrics().density)
            dp = lambda value: int(float(value) * density)
            panel = Linear(activity)
            panel.setOrientation(Linear.VERTICAL)
            panel.setPadding(dp(18), dp(8), dp(18), dp(4))
            field = Edit(activity)
            field.setSingleLine(True)
            field.setHint("Имя ассистента")
            field.setText(self._ai_name())
            panel.addView(field, Linear.LayoutParams(-1, dp(48)))

            always_button = Text(activity)
            always_button.setTextColor(_i32(0xFFD9FFF8))
            always_button.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 16)
            always_button.setGravity(17)
            always_button.setPadding(dp(12), dp(14), dp(12), dp(14))
            always_button.setBackgroundColor(_i32(0xFF15313A))
            always_lp = Linear.LayoutParams(-1, -2)
            always_lp.topMargin = dp(10)
            always_lp.bottomMargin = dp(8)
            panel.addView(always_button, always_lp)

            def refresh_always_button():
                state = "ВКЛ" if bool(self.get_setting("nc_ai_always_listen", False)) else "ВЫКЛ"
                always_button.setText("🎙 Всегда слушать в приложении  ·  " + state)

            refresh_always_button()
            class AlwaysListenClick(dynamic_proxy(Click)):
                def onClick(self_cb, view):
                    self._ai_set_always_listen(not bool(self.get_setting("nc_ai_always_listen", False)), activity)
                    refresh_always_button()
            always_button.setOnClickListener(AlwaysListenClick())

            def add_option(label, index):
                option = Text(activity)
                option.setText(label)
                option.setTextColor(Color.WHITE)
                option.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 14)
                option.setGravity(16)
                option.setPadding(dp(12), dp(11), dp(12), dp(11))
                option.setBackgroundColor(_i32(0xFF171C25))
                option_lp = Linear.LayoutParams(-1, -2)
                option_lp.bottomMargin = dp(5)
                panel.addView(option, option_lp)
                class OptionClick(dynamic_proxy(Click)):
                    def onClick(self_cb, view):
                        self._ai_toggle_preference(index, activity)
                option.setOnClickListener(OptionClick())

            add_option("Характер / Стиль: " + str(self.get_setting("nc_ai_style", "Краткий")), 1)
            add_option("Отклик на имя голосом: " + ("ВКЛ" if self.get_setting("nc_ai_voice_wake", True) else "ВЫКЛ"), 2)
            add_option("Жест свайпа справа: " + ("ВКЛ" if self.get_setting("nc_ai_edge_gesture", True) else "ВЫКЛ"), 3)

            class SaveName(dynamic_proxy(Button)):
                def onClick(self_cb, dialog, which):
                    self.set_setting("nc_ai_name", str(field.getText()).strip() or "Володя")
            class ClearAIHistory(dynamic_proxy(Button)):
                def onClick(self_cb, dialog, which):
                    self._ai_save_history([])
                    self._toast("История очищена")
            Builder(activity).setTitle("Настройки ИИ").setView(panel).setPositiveButton("Сохранить имя", SaveName()).setNeutralButton("Очистить историю", ClearAIHistory()).setNegativeButton("Закрыть", None).show()
        except Exception as exc:
            self._toast("Не удалось открыть настройки ИИ: " + str(exc), error=True)

    def _ai_set_always_listen(self, enabled, activity=None):
        enabled = bool(enabled)
        self.set_setting("nc_ai_always_listen", enabled)
        if enabled:
            activity = activity or getattr(self, "_ai_lifecycle_activity", None) or self._get_active_activity()[0]
            if activity is not None:
                self._ai_lifecycle_activity = activity
                self._ai_app_foreground = True
                self._ai_start_speech(activity, None, always_listen=True)
        else:
            self._ai_stop_speech()
        return enabled

    def _ai_toggle_preference(self, which, activity=None):
        if which == 0:
            self._ai_set_always_listen(not bool(self.get_setting("nc_ai_always_listen", False)), activity)
        elif which == 1:
            styles = ["Деловой", "Краткий", "С юмором / Сленг", "Переводчик"]
            current = str(self.get_setting("nc_ai_style", "Краткий"))
            self.set_setting("nc_ai_style", styles[(styles.index(current) + 1) % len(styles)] if current in styles else styles[0])
        elif which == 2:
            self.set_setting("nc_ai_voice_wake", not bool(self.get_setting("nc_ai_voice_wake", True)))
        elif which == 3:
            self.set_setting("nc_ai_edge_gesture", not bool(self.get_setting("nc_ai_edge_gesture", True)))
        if activity is not None:
            self._ai_settings(activity)

    def _ai_select_screen(self, activity=None):
        activity=activity or self._get_active_activity()[0]
        if activity is None:return
        try:
            decor=activity.getWindow().getDecorView(); bitmap=self._ai_capture_screen(decor)
            self._ai_show_lasso(activity,bitmap)
        except Exception as exc: self._toast("Выделение экрана: "+str(exc),error=True)

    def _ai_capture_screen(self, decor):
        Bitmap=jclass("android.graphics.Bitmap"); Config=jclass("android.graphics.Bitmap$Config"); Canvas=jclass("android.graphics.Canvas")
        width=max(1,int(decor.getWidth())); height=max(1,int(decor.getHeight()))
        scale=min(1.0,1280.0/max(width,height)); self._ai_capture_scale=scale; bitmap=Bitmap.createBitmap(max(1,int(width*scale)),max(1,int(height*scale)),Config.RGB_565)
        canvas=Canvas(bitmap); canvas.scale(scale,scale); decor.draw(canvas)
        return bitmap

    def _ai_show_lasso(self, activity, bitmap):
        FrameLayout=jclass("android.widget.FrameLayout"); View=jclass("android.view.View"); TextView=jclass("android.widget.TextView"); MotionEvent=jclass("android.view.MotionEvent"); Color=jclass("android.graphics.Color"); Paint=jclass("android.graphics.Paint"); Path=jclass("android.graphics.Path"); RectF=jclass("android.graphics.RectF"); Gravity=jclass("android.view.Gravity"); OnTouchListener=jclass("android.view.View$OnTouchListener"); OnClickListener=jclass("android.view.View$OnClickListener"); density=float(activity.getResources().getDisplayMetrics().density); decor=activity.getWindow().getDecorView(); overlay=FrameLayout(activity); overlay.setBackgroundColor(_i32(0x66304050)); width=float(decor.getWidth()); height=float(decor.getHeight()); points=[]
        initial = RectF(width*.2, height*.28, width*.8, height*.68)
        rect_state = {"rect": initial, "drag": -1, "start_x": 0.0, "start_y": 0.0, "free": False}
        class LassoView(dynamic_proxy(View)):
            def __init__(self,ctx):
                super().__init__(ctx); self.paint=Paint(3); self.paint.setColor(jint(_i32(0xFF00D2B8))); self.paint.setStrokeWidth(max(3.0,3.0*density)); self.paint.setStyle(Paint.Style.STROKE); self.path=Path()
            def onDraw(self,canvas):
                try:
                    r=rect_state["rect"]
                    haze=Paint(3); haze.setColor(jint(_i32(0x5500D2B8))); haze.setStrokeWidth(15*density); haze.setStyle(Paint.Style.STROKE); canvas.drawRoundRect(r, 12*density, 12*density, haze); canvas.drawRoundRect(r, 12*density, 12*density, self.paint)
                    glow=Paint(3); glow.setStyle(Paint.Style.FILL); glow.setColor(jint(_i32(0xFF9BFFF4))); glow.setShadowLayer(12*density,0,0,_i32(0xFF00E8D0))
                    for px,py in ((r.left,r.top),(r.right,r.top),(r.right,r.bottom),(r.left,r.bottom)):
                        canvas.drawCircle(px,py,7*density,glow); canvas.drawCircle(px,py,3*density,self.paint)
                except Exception: pass
        lasso=LassoView(activity)
        def touch(_p,view,event):
            action=int(event.getActionMasked()); x=float(event.getX()); y=float(event.getY())
            r=rect_state["rect"]
            corners=((r.left,r.top),(r.right,r.top),(r.right,r.bottom),(r.left,r.bottom))
            if action==0:
                points[:]=[(x,y)]; rect_state["drag"]=-1; rect_state["free"]=False
                radius=28*density
                for index,(cx,cy) in enumerate(corners):
                    if (x-cx)**2+(y-cy)**2 <= radius**2:
                        rect_state["drag"]=index; break
                rect_state["start_x"],rect_state["start_y"]=x,y
                if rect_state["drag"] < 0 and not (r.left<=x<=r.right and r.top<=y<=r.bottom):
                    rect_state["free"]=True; lasso.path.reset(); lasso.path.moveTo(x,y)
                lasso.invalidate(); return True
            if action==2:
                if rect_state["drag"] >= 0:
                    index=rect_state["drag"]; vals=[r.left,r.top,r.right,r.bottom]
                    if index in (0,3): vals[0]=x
                    else: vals[2]=x
                    if index in (0,1): vals[1]=y
                    else: vals[3]=y
                    rect_state["rect"]=RectF(max(0,min(vals[0],vals[2])),max(0,min(vals[1],vals[3])),min(width,max(vals[0],vals[2])),min(height,max(vals[1],vals[3])))
                elif rect_state["free"]:
                    points.append((x,y)); lasso.path.lineTo(x,y)
                else:
                    dx=x-rect_state["start_x"]; dy=y-rect_state["start_y"]
                    rect_state["rect"]=RectF(max(0,min(width-(r.right-r.left),r.left+dx)),max(0,min(height-(r.bottom-r.top),r.top+dy)),max(0,min(width,r.right+dx)),max(0,min(height,r.bottom+dy)))
                    rect_state["start_x"],rect_state["start_y"]=x,y
                lasso.invalidate(); return True
            if action==1:
                if rect_state["free"] and points:
                    points.append((x,y)); xs=[p[0] for p in points]; ys=[p[1] for p in points]; span=max(max(xs)-min(xs),max(ys)-min(ys))
                    if span>=8*density: rect_state["rect"]=RectF(max(0,min(xs)),max(0,min(ys)),min(width,max(xs)),min(height,max(ys)))
                rect=rect_state["rect"]
                self._ai_finish_lasso(activity,bitmap,overlay,rect,float(getattr(self,"_ai_capture_scale",1.0)))
                return True
            return True
        class LassoTouchListener(dynamic_proxy(OnTouchListener)):
            def onTouch(self_cb, view, event):
                return touch(None, view, event)
        lasso.setOnTouchListener(LassoTouchListener()); overlay.addView(lasso,FrameLayout.LayoutParams(-1,-1))
        preview = jclass("android.widget.ImageView")(activity); preview.setScaleType(jclass("android.widget.ImageView$ScaleType").FIT_CENTER); preview.setBackgroundColor(_i32(0xCC151720))
        preview_lp=FrameLayout.LayoutParams(int(132*density),int(92*density),Gravity.BOTTOM|Gravity.RIGHT); preview_lp.rightMargin=int(14*density); preview_lp.bottomMargin=int(14*density); overlay.addView(preview,preview_lp)
        def update_preview():
            try:
                r=rect_state["rect"]; factor=float(getattr(self,"_ai_capture_scale",1.0))
                left=max(0,min(bitmap.getWidth()-1,int(r.left*factor))); top=max(0,min(bitmap.getHeight()-1,int(r.top*factor)))
                right=max(left+1,min(bitmap.getWidth(),int(r.right*factor))); bottom=max(top+1,min(bitmap.getHeight(),int(r.bottom*factor)))
                thumb=jclass("android.graphics.Bitmap").createBitmap(bitmap,left,top,right-left,bottom-top)
                preview.setImageBitmap(thumb)
            except Exception: pass
        old_touch = touch
        def touch_with_preview(_p,view,event):
            consumed=old_touch(_p,view,event)
            try:
                if int(event.getActionMasked()) in (0,1,2): update_preview()
            except Exception: pass
            return consumed
        class LassoPreviewTouchListener(dynamic_proxy(OnTouchListener)):
            def onTouch(self_cb, view, event):
                return touch_with_preview(None, view, event)
        lasso.setOnTouchListener(LassoPreviewTouchListener()); update_preview()
        cancel=TextView(activity); cancel.setText("✕"); cancel.setTextSize(22); cancel.setTextColor(Color.WHITE); cancel.setGravity(17); cancel.setBackgroundColor(_i32(0x66303038)); cancel.setOnClickListener(self._ai_click_listener(lambda:self._ai_close_sheet(activity,overlay))); lp=FrameLayout.LayoutParams(int(48*density),int(48*density),Gravity.TOP|Gravity.RIGHT); overlay.addView(cancel,lp); decor.addView(overlay,FrameLayout.LayoutParams(-1,-1)); self._ai_overlay=overlay

    def _ai_finish_lasso(self, activity, bitmap, overlay, rect, scale):
        try:
            FrameLayout=jclass("android.widget.FrameLayout"); LinearLayout=jclass("android.widget.LinearLayout"); ImageView=jclass("android.widget.ImageView"); Edit=jclass("android.widget.EditText"); TextView=jclass("android.widget.TextView"); View=jclass("android.view.View"); Gravity=jclass("android.view.Gravity"); Color=jclass("android.graphics.Color"); Bitmap=jclass("android.graphics.Bitmap"); Config=jclass("android.graphics.Bitmap$Config"); GradientDrawable=jclass("android.graphics.drawable.GradientDrawable"); OnClickListener=jclass("android.view.View$OnClickListener"); density=float(activity.getResources().getDisplayMetrics().density)
            crop_rect=jclass("android.graphics.Rect")(int(rect.left*scale),int(rect.top*scale),int(rect.right*scale),int(rect.bottom*scale)); crop=Bitmap.createBitmap(bitmap,crop_rect.left,crop_rect.top,max(1,crop_rect.width()),max(1,crop_rect.height())); factor=min(1.0,1024.0/max(crop.getWidth(),crop.getHeight()));
            if factor<1: crop=Bitmap.createScaledBitmap(crop,max(1,int(crop.getWidth()*factor)),max(1,int(crop.getHeight()*factor)),True)
            sheet=LinearLayout(activity); sheet.setOrientation(LinearLayout.VERTICAL); sheet.setPadding(int(14*density),int(14*density),int(14*density),int(14*density)); bg=GradientDrawable(); bg.setColor(_i32(0xF51B1C28)); bg.setCornerRadii([24*density,24*density,24*density,24*density,0,0,0,0]); sheet.setBackground(bg)
            preview=ImageView(activity); preview.setImageBitmap(crop); preview.setScaleType(ImageView.ScaleType.FIT_CENTER); sheet.addView(preview,LinearLayout.LayoutParams(-1,int(112*density)))
            chips=LinearLayout(activity); chips.setOrientation(LinearLayout.HORIZONTAL)
            field=Edit(activity); field.setHint("Задайте вопрос по фрагменту…"); field.setTextColor(Color.WHITE); field.setHintTextColor(_i32(0xFF9999A5)); field.setSingleLine(True)
            def send_question(prompt):
                try:
                    output=jclass("java.io.ByteArrayOutputStream")(); crop.compress(Bitmap.CompressFormat.JPEG,75,output); image=base64.b64encode(bytes(output.toByteArray())).decode("ascii")
                except Exception: image=""
                result=TextView(activity); result.setText("Думаю…"); result.setTextColor(Color.WHITE); result.setPadding(0,int(8*density),0,int(6*density)); sheet.addView(result)
                def done(data,error):
                    def update():
                        if error: result.setText("Ошибка: "+str(error)); return
                        answer=str(data.get("reply","")); result.setText(answer)
                        row=LinearLayout(activity); row.setOrientation(LinearLayout.HORIZONTAL)
                        for label,fn in (("📋 Копировать",lambda:self._ai_copy(answer)),("📤 В чат",lambda:self._ai_share_to_chat(answer, activity))):
                            button=TextView(activity); button.setText(label); button.setTextColor(_i32(0xFF8DF8ED)); button.setPadding(int(8*density),int(8*density),int(8*density),int(4*density)); button.setOnClickListener(self._ai_click_listener(fn)); row.addView(button)
                        sheet.addView(row)
                    self._ai_run_ui(activity, update)
                self._ai_post(prompt,image,callback=done,activity=activity)
            for label in ("Перевести","Объясни суть","Оцени подарок","Реши"):
                chip=TextView(activity); chip.setText(label); chip.setTextColor(_i32(0xFF8DF8ED)); chip.setTextSize(10); chip.setPadding(int(6*density),int(6*density),int(6*density),int(6*density)); chip.setOnClickListener(self._ai_click_listener(lambda prompt=label:send_question(prompt))); chips.addView(chip)
            sheet.addView(chips); fieldrow=LinearLayout(activity); fieldrow.setOrientation(LinearLayout.HORIZONTAL); fieldrow.addView(field,LinearLayout.LayoutParams(0,int(48*density),1.0)); send=TextView(activity); send.setText("➤"); send.setTextSize(21); send.setTextColor(_i32(0xFF00D2B8)); send.setGravity(Gravity.CENTER); fieldrow.addView(send,LinearLayout.LayoutParams(int(44*density),int(48*density))); send.setOnClickListener(self._ai_click_listener(lambda:send_question(str(field.getText()).strip()))); sheet.addView(fieldrow)
            overlay.removeAllViews(); overlay.setBackgroundColor(_i32(0x55000000)); lp=FrameLayout.LayoutParams(-1,int(290*density),Gravity.BOTTOM); overlay.addView(sheet,lp); sheet.setTranslationY(float(40*density)); sheet.animate().translationY(0.0).setDuration(220).start()
        except Exception as exc:self._toast("Не удалось подготовить фрагмент: "+str(exc),error=True)

    def _ai_start_speech(self, activity, field=None, menu_wake=False, always_listen=False):
        try:
            permission = "android.permission.RECORD_AUDIO"
            if int(activity.checkSelfPermission(permission)) != 0:
                if not bool(getattr(self, "_ai_voice_permission_pending", False)):
                    activity.requestPermissions([permission], 9042)
                    self._ai_voice_permission_pending = True
                    self._toast("Разрешите доступ к микрофону для активации по имени «Володя»")
                return
            self._ai_voice_permission_pending = False
        except Exception as exc:
            self._toast("Не удалось проверить доступ к микрофону: " + str(exc), error=True)
            return

        owner = self
        def restart_wake():
            menu_active = menu_wake and bool(owner.hub_menu_open) and bool(owner.get_setting("nc_ai_voice_wake", True))
            app_active = always_listen and bool(owner.get_setting("nc_ai_always_listen", False)) and bool(getattr(owner, "_ai_app_foreground", False))
            if (not (menu_active or app_active)) or getattr(owner, "_ai_overlay", None) is not None:
                return
            def restart():
                if always_listen and (not bool(owner.get_setting("nc_ai_always_listen", False)) or not bool(getattr(owner, "_ai_app_foreground", False))):
                    return
                if menu_wake and (not bool(owner.hub_menu_open) or not bool(owner.get_setting("nc_ai_voice_wake", True))):
                    return
                owner._ai_start_speech(activity, None, menu_wake=menu_wake, always_listen=always_listen)
            try:
                delay = 450 if always_listen else 300
                class RestartWake(dynamic_proxy(jclass("java.lang.Runnable"))):
                    def run(self_cb):
                        restart()
                activity.getWindow().getDecorView().postDelayed(RestartWake(), delay)
            except Exception:
                pass

        def start_on_ui():
            try:
                SpeechRecognizer = jclass("android.speech.SpeechRecognizer")
                Intent = jclass("android.content.Intent")
                RecognizerIntent = jclass("android.speech.RecognizerIntent")
                Listener = jclass("android.speech.RecognitionListener")
                self._ai_stop_speech()
                recognizer = SpeechRecognizer.createSpeechRecognizer(activity)
                self._ai_recognizer = recognizer
                self._ai_speech_field = field
                owner = self

                restart_later = restart_wake

                class Recognition(dynamic_proxy(Listener)):
                    def onReadyForSpeech(self_cb, params): pass
                    def onBeginningOfSpeech(self_cb): pass
                    def onRmsChanged(self_cb, value): pass
                    def onBufferReceived(self_cb, buffer): pass
                    def onEndOfSpeech(self_cb): restart_later()
                    def onError(self_cb, error): restart_later()
                    def onResults(self_cb, bundle):
                        try:
                            matches = bundle.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                            if matches and field is not None:
                                field.setText(str(matches.get(0)))
                        except Exception:
                            pass
                    def onPartialResults(self_cb, bundle):
                        try:
                            matches = bundle.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                            if not matches:
                                return
                            phrase = str(matches.get(0))
                            name = owner._ai_name().lower()
                            idx = phrase.lower().find(name)
                            if idx >= 0:
                                remainder = phrase[idx + len(name):].strip(" ,.!?")
                                owner._ai_stop_speech()
                                owner._ai_open_chat(activity, remainder)
                        except Exception:
                            pass
                    def onEvent(self_cb, event, params): pass

                recognizer.setRecognitionListener(Recognition())
                intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
                intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "ru-RU")
                intent.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, True)
                recognizer.startListening(intent)
            except Exception as exc:
                if menu_wake or always_listen:
                    restart_wake()
                else:
                    owner = self
                    owner._toast("Голосовой ввод недоступен: " + str(exc), error=True)

        try:
            activity.runOnUiThread(start_on_ui)
        except Exception:
            start_on_ui()

    def _ai_stop_speech(self):
        recognizer=getattr(self,"_ai_recognizer",None)
        if recognizer is not None:
            try: recognizer.stopListening()
            except Exception: pass
            try: recognizer.destroy()
            except Exception: pass
        self._ai_recognizer=None

    def _ai_inline_command(self, text, reply_text="", callback=None):
        command=str(text or "").strip(); low=command.lower(); name=self._ai_name().lower(); prompt=""
        if low.startswith(".ai "): prompt=command[4:].strip()
        elif low.startswith("."+name+" "): prompt=command[len(name)+2:].strip()
        elif low==".tr" or low.startswith(".tr "): prompt="Переведи на русский, если исходный текст не русский; иначе на английский. Сохрани смысл и живой тон:\n"+str(reply_text or command[3:]).strip()
        elif low==".sum" or low.startswith(".sum "): prompt="Сделай краткую выжимку сообщения ровно в 3 маркированных пункта:\n"+str(reply_text or command[4:]).strip()
        else:return False
        if not prompt:return False
        handler = callback or (lambda data, error: self._toast(("ИИ: " + str(error)) if error else str(data.get("reply", ""))))
        self._ai_post(prompt, callback=handler)
        return True

    def _ai_install_lifecycle_listener(self):
        if getattr(self, "_ai_lifecycle_callbacks", None) is not None:
            return
        try:
            app = jclass("org.telegram.messenger.ApplicationLoader").applicationContext
            Callbacks = jclass("android.app.Application$ActivityLifecycleCallbacks")
            owner = self
            class Lifecycle(dynamic_proxy(Callbacks)):
                def onActivityCreated(self_cb, activity, state): pass
                def onActivityStarted(self_cb, activity): pass
                def onActivityPaused(self_cb, activity):
                    if activity == getattr(owner, "_ai_lifecycle_activity", None):
                        owner._ai_app_foreground = False
                        owner._ai_stop_speech()
                def onActivityResumed(self_cb, activity):
                    if "launchactivity" not in str(activity.getClass().getName()).lower():
                        return
                    owner._ai_lifecycle_activity = activity
                    owner._ai_app_foreground = True
                    if bool(owner.get_setting("nc_ai_always_listen", False)):
                        owner._ai_start_speech(activity, None, always_listen=True)
                def onActivitySaveInstanceState(self_cb, activity, state): pass
                def onActivityStopped(self_cb, activity): pass
                def onActivityDestroyed(self_cb, activity):
                    if activity == getattr(owner, "_ai_lifecycle_activity", None):
                        owner._ai_app_foreground = False
                        owner._ai_stop_speech()
            callbacks = Lifecycle()
            app.registerActivityLifecycleCallbacks(callbacks)
            self._ai_lifecycle_callbacks = callbacks
        except Exception:
            pass

    def _ai_start_menu_wake(self):
        activity = self._get_active_activity()[0]
        if activity is None or not bool(self.get_setting("nc_ai_voice_wake", True)):
            return
        if getattr(self, "_ai_recognizer", None) is not None:
            return
        try:
            self._ai_start_speech(activity, None, True)
        except Exception:
            pass

    def _ai_edge_gesture(self, start_x, start_y, end_x, end_y, screen_width, screen_height, held_ms=0):
        if not bool(self.get_setting("nc_ai_edge_gesture", True)):
            return False
        try:
            activity = self._get_active_activity()[0]
            density = float(activity.getResources().getDisplayMetrics().density)
            if float(start_y) >= float(screen_height) * 0.35 or float(start_x) < float(screen_width) - 12.0 * density:
                return False
            if float(end_x) - float(start_x) > -45.0 * density:
                return False
            try:
                activity.getSystemService("vibrator").vibrate(10)
            except Exception:
                pass
            if int(held_ms) >= 350:
                self._ai_select_screen(activity)
            else:
                self._ai_open_chat(activity)
            return True
        except Exception:
            return False

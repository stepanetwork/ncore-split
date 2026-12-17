# AI assistant module; executed into nullcore-hub.plugin's shared namespace.
import os
import json
import time
import base64
import threading
import urllib.request
import urllib.error
import client_utils
from java import jclass, dynamic_proxy

def _i32(c):
    c = int(c) & 0xFFFFFFFF
    return c - 0x100000000 if c >= 0x80000000 else c

class CoreAI:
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

    def _ai_post(self, prompt, image_base64="", history=None, callback=None, assistant_name=None, system_prompt=None):
        endpoint = str(self._worker_url() or "").rstrip("/")
        if not endpoint.startswith("https://"):
            if callback: callback(None, "WORKER_URL должен использовать HTTPS")
            return
        payload = {"user_id": str(self._get_my_id()), "prompt": str(prompt or "")[:16000], "image_base64": str(image_base64 or ""), "assistant_name": assistant_name or self._ai_name(), "system_prompt": system_prompt or self._ai_system_prompt(), "history": (history if history is not None else self._ai_history())[-8:]}
        def request_worker():
            try:
                raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                request = urllib.request.Request(endpoint + "/ai/chat", data=raw, headers={"Content-Type": "application/json", "Accept": "application/json"}, method="POST")
                with urllib.request.urlopen(request, timeout=60) as response:
                    data = json.loads(response.read().decode("utf-8") or "{}")
                if not data.get("ok"):
                    raise RuntimeError(str(data.get("error", "AI request failed")))
                if callback: callback(data, None)
            except urllib.error.HTTPError as exc:
                try: detail = json.loads(exc.read().decode("utf-8"))
                except Exception: detail = {}
                err = detail.get("error", "AI request failed")
                if isinstance(err, dict): err = err.get("message", "AI request failed")
                if callback: callback(None, f"⚠️ Ошибка сервера (HTTP {exc.code}): {err}")
            except Exception as exc:
                if callback: callback(None, "⚠️ Ошибка сети: " + str(exc))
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
            activity = activity or self._get_active_activity()[0]
            fragment = client_utils.get_last_fragment() if hasattr(client_utils, "get_last_fragment") else None
            enter = getattr(fragment, "chatActivityEnterView", None) if fragment is not None else None
            if enter is None and fragment is not None and hasattr(fragment, "getChatActivityEnterView"):
                enter = fragment.getChatActivityEnterView()
            field = getattr(enter, "messageEditText", None) if enter is not None else None
            if field is None and enter is not None and hasattr(enter, "getEditField"):
                field = enter.getEditField()
            if field is not None and hasattr(field, "setText"):
                def insert_text():
                    field.setText(value)
                    try: field.setSelection(field.getText().length())
                    except Exception: pass
                    try: field.requestFocus()
                    except Exception: pass
                if activity is not None: activity.runOnUiThread(insert_text)
                else: insert_text()
                self._toast("Ответ подставлен в поле ввода")
                return True
        except Exception:
            pass
        try:
            if hasattr(client_utils, "send_message"):
                client_utils.send_message({"message": value})
                return True
        except Exception:
            pass
        self._ai_copy(value)
        self._toast("Ответ скопирован — вставьте его в чат")
        return False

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
            state = {"x": 0.0, "y": 0.0, "t": 0, "armed": False, "shown": False, "kind": ""}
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
                    try:
                        action = int(event.getActionMasked())
                        x = float(event.getRawX())
                        y = float(event.getRawY())
                        now = int(time.monotonic() * 1000)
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
                    return delegate("dispatchTouchEvent", event)

                def dispatchKeyEvent(self_cb, event):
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
        try:
            FrameLayout = jclass("android.widget.FrameLayout")
            LinearLayout = jclass("android.widget.LinearLayout")
            ScrollView = jclass("android.widget.ScrollView")
            TextView = jclass("android.widget.TextView")
            EditText = jclass("android.widget.EditText")
            View = jclass("android.view.View")
            Gravity = jclass("android.view.Gravity")
            Color = jclass("android.graphics.Color")
            GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
            TypedValue = jclass("android.util.TypedValue")
            ValueAnimator = jclass("android.animation.ValueAnimator")
            UpdateListener = jclass("android.animation.ValueAnimator$AnimatorUpdateListener")
            GlobalLayoutListener = jclass("android.view.ViewTreeObserver$OnGlobalLayoutListener")
            Rect = jclass("android.graphics.Rect")
            density = float(activity.getResources().getDisplayMetrics().density)
            dp = lambda value: int(float(value) * density)
            decor = activity.getWindow().getDecorView()
            screen_h = int(activity.getResources().getDisplayMetrics().heightPixels)
            try:
                nav_h = int(self._get_navigation_bar_height(activity, dp))
            except Exception:
                nav_h = dp(24)

            # A touch-through bottom wash, with color and opacity fading softly upward.
            glow = FrameLayout(activity)
            glow.setClickable(False)
            glow.setFocusable(False)
            glow.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO)
            glow_bg = GradientDrawable()
            glow_bg.setShape(GradientDrawable.RECTANGLE)
            GradientOrientation = jclass("android.graphics.drawable.GradientDrawable$Orientation")
            glow_bg.setOrientation(GradientOrientation.BOTTOM_TOP)
            glow_bg.setColors(self._to_int_arr([_i32(0x552563EB), _i32(0x449D4EDD), _i32(0x3300D2B8), _i32(0x00000000)]))
            glow.setBackground(glow_bg)
            glow_lp = FrameLayout.LayoutParams(-1, dp(220), Gravity.BOTTOM)
            decor.addView(glow, glow_lp)
            glow_anim = ValueAnimator.ofFloat(0.75, 1.0)
            glow_anim.setDuration(2400)
            glow_anim.setRepeatCount(-1)
            glow_anim.setRepeatMode(ValueAnimator.REVERSE)
            class GlowOpacity(dynamic_proxy(UpdateListener)):
                def onAnimationUpdate(self_cb, animator):
                    try:
                        glow.setAlpha(float(animator.getAnimatedValue()))
                    except Exception:
                        pass
            glow_listener = GlowOpacity()
            glow_anim.addUpdateListener(glow_listener)
            glow_anim.start()

            overlay = FrameLayout(activity)
            overlay.setClickable(False)
            overlay.setFocusable(False)
            sheet = FrameLayout(activity)
            sheet.setClickable(True)
            sheet.setClipChildren(False)
            sheet.setClipToPadding(False)
            surface = GradientDrawable()
            surface.setShape(GradientDrawable.RECTANGLE)
            surface.setColor(_i32(0xD9141821))
            surface.setCornerRadius(float(dp(28)))
            surface.setStroke(dp(1), _i32(0x38FFFFFF))
            sheet.setBackground(surface)
            sheet.setElevation(float(dp(12)))

            content = LinearLayout(activity)
            content.setOrientation(LinearLayout.VERTICAL)
            content.setPadding(dp(10), dp(7), dp(10), dp(7))
            sheet.addView(content, FrameLayout.LayoutParams(-1, -1))

            tier, limit = self._ai_tier_quota()
            title_row = LinearLayout(activity)
            title_row.setOrientation(LinearLayout.HORIZONTAL)
            title_row.setGravity(Gravity.CENTER_VERTICAL)
            title = TextView(activity)
            title.setText("●  " + self._ai_name() + "   " + tier + (" • ∞" if tier == "OWNER" else " • квота " + str(limit) + "/день"))
            title.setTextColor(_i32(0xFF8DF8ED))
            title.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 13)
            title.setLayoutParams(LinearLayout.LayoutParams(0, -2, 1.0))
            title_row.addView(title)
            history_button = TextView(activity)
            history_button.setText("◷")
            history_button.setTextColor(Color.WHITE)
            history_button.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 19)
            history_button.setGravity(Gravity.CENTER)
            history_button.setPadding(dp(8), dp(3), dp(8), dp(3))
            title_row.addView(history_button)
            close_button = TextView(activity)
            close_button.setText("✕")
            close_button.setTextColor(_i32(0xFFB9BEC9))
            close_button.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 17)
            close_button.setGravity(Gravity.CENTER)
            close_button.setPadding(dp(8), dp(3), dp(3), dp(3))
            title_row.addView(close_button)
            title_row.setVisibility(View.GONE)
            content.addView(title_row)

            scroll = ScrollView(activity)
            scroll.setFillViewport(False)
            scroll.setVerticalScrollBarEnabled(False)
            transcript = LinearLayout(activity)
            transcript.setOrientation(LinearLayout.VERTICAL)
            transcript.setPadding(dp(8), dp(8), dp(8), dp(8))
            transcript_bg = GradientDrawable()
            transcript_bg.setShape(GradientDrawable.RECTANGLE)
            transcript_bg.setColor(_i32(0xE60B0F17))
            transcript_bg.setCornerRadius(float(dp(24)))
            scroll.setBackground(transcript_bg)
            scroll.addView(transcript, ScrollView.LayoutParams(-1, -2))
            max_chat_h = int(screen_h * 0.52)
            scroll_lp = LinearLayout.LayoutParams(-1, max_chat_h)
            scroll_lp.topMargin = dp(5)
            scroll_lp.bottomMargin = dp(6)
            scroll.setVisibility(View.GONE)
            content.addView(scroll, scroll_lp)

            history = self._ai_history()
            def append_message(role, value):
                row = LinearLayout(activity)
                row.setOrientation(LinearLayout.HORIZONTAL)
                row.setGravity(Gravity.CENTER_VERTICAL | (Gravity.RIGHT if role == "user" else Gravity.LEFT))
                bubble = TextView(activity)
                bubble.setText(str(value))
                bubble.setTextColor(Color.WHITE)
                bubble.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 14)
                bubble.setPadding(dp(12), dp(9), dp(12), dp(9))
                bubble.setMaxWidth(int(activity.getResources().getDisplayMetrics().widthPixels * 0.78))
                bubble_bg = GradientDrawable()
                bubble_bg.setShape(GradientDrawable.RECTANGLE)
                bubble_bg.setColor(_i32(0x5530C9BD) if role == "user" else _i32(0x332D2D3A))
                bubble_bg.setCornerRadius(float(dp(18)))
                bubble.setBackground(bubble_bg)
                row.addView(bubble, LinearLayout.LayoutParams(-2, -2))
                row_lp = LinearLayout.LayoutParams(-1, -2)
                row_lp.bottomMargin = dp(4)
                transcript.addView(row, row_lp)
                if role == "assistant":
                    actions = LinearLayout(activity)
                    actions.setOrientation(LinearLayout.HORIZONTAL)
                    for label, action in (("📋 Копировать", lambda value=str(value): self._ai_copy(value)), ("📤 В чат", lambda value=str(value): self._ai_share_to_chat(value, activity))):
                        item = TextView(activity)
                        item.setText(label)
                        item.setTextColor(_i32(0xFF8DF8ED))
                        item.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11)
                        item.setPadding(dp(8), dp(2), dp(10), dp(5))
                        item.setOnClickListener(self._ai_click_listener(action))
                        actions.addView(item)
                    transcript.addView(actions)
                return bubble

            for item in history[-20:]:
                append_message(str(item.get("role", "user")), str(item.get("content", "")))

            entryrow = LinearLayout(activity)
            entryrow.setOrientation(LinearLayout.HORIZONTAL)
            entryrow.setGravity(Gravity.CENTER_VERTICAL)
            entryrow.setMinimumHeight(dp(52))
            def capsule_button(label, callback, size=20):
                item = TextView(activity)
                item.setText(label)
                item.setTextColor(Color.WHITE)
                item.setTextSize(TypedValue.COMPLEX_UNIT_DIP, size)
                item.setGravity(Gravity.CENTER)
                item.setPadding(dp(5), 0, dp(5), 0)
                item.setOnClickListener(self._ai_click_listener(callback))
                return item
            clip = capsule_button("✂️", lambda: self._ai_select_screen(activity), 19)
            entryrow.addView(clip, LinearLayout.LayoutParams(dp(38), dp(46)))
            settings = capsule_button("⚙", lambda: self._ai_settings(activity), 19)
            entryrow.addView(settings, LinearLayout.LayoutParams(dp(36), dp(46)))
            field = EditText(activity)
            field.setSingleLine(True)
            field.setHint("Спросить Володю...")
            field.setTextColor(Color.WHITE)
            field.setHintTextColor(_i32(0xFF8E929E))
            field.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15)
            field.setBackgroundColor(_i32(0x00000000))
            field.setPadding(dp(6), dp(5), dp(4), dp(5))
            if initial_prompt:
                field.setText(str(initial_prompt))
            entryrow.addView(field, LinearLayout.LayoutParams(0, dp(48), 1.0))
            mic = capsule_button("🎤", lambda: self._ai_start_speech(activity, field), 19)
            entryrow.addView(mic, LinearLayout.LayoutParams(dp(42), dp(46)))
            send = TextView(activity)
            send.setText("↑")
            send.setTextColor(Color.WHITE)
            send.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 22)
            send.setGravity(Gravity.CENTER)
            send_bg = GradientDrawable()
            send_bg.setShape(GradientDrawable.OVAL)
            send_bg.setColor(_i32(0xFF252A35))
            send.setBackground(send_bg)
            entryrow.addView(send, LinearLayout.LayoutParams(dp(42), dp(42)))
            content.addView(entryrow)

            def expand_sheet():
                try:
                    title_row.setVisibility(View.VISIBLE)
                    scroll.setVisibility(View.VISIBLE)
                    scroll.post(lambda: scroll.fullScroll(View.FOCUS_DOWN))
                    params = sheet.getLayoutParams()
                    start_height = int(params.height)
                    target_height = min(int(screen_h * 0.88), max_chat_h + dp(132))
                    animator = ValueAnimator.ofInt(start_height, target_height)
                    animator.setDuration(280)
                    class ResizeUpdate(dynamic_proxy(UpdateListener)):
                        def onAnimationUpdate(self_cb, value):
                            try:
                                params.height = int(value.getAnimatedValue())
                                sheet.setLayoutParams(params)
                            except Exception:
                                pass
                    resize_listener = ResizeUpdate()
                    animator.addUpdateListener(resize_listener)
                    animator.start()
                    self._ai_expand_animator = animator
                except Exception:
                    title_row.setVisibility(View.VISIBLE)
                    scroll.setVisibility(View.VISIBLE)

            history_button.setOnClickListener(self._ai_click_listener(expand_sheet))
            close_button.setOnClickListener(self._ai_click_listener(lambda: self._ai_close_sheet(activity, overlay)))

            def send_prompt(_view=None):
                prompt = str(field.getText()).strip()
                if not prompt:
                    return
                expand_sheet()
                field.setText("")
                append_message("user", prompt)
                typing = append_message("assistant", "Володя печатает...")
                history.append({"role": "user", "content": prompt})
                self._ai_save_history(history)
                send.setEnabled(False)
                def finished(data, error):
                    def update():
                        send.setEnabled(True)
                        if error:
                            typing.setText(str(error))
                            return
                        answer = str(data.get("reply", ""))
                        typing.setText(answer)
                        history.append({"role": "assistant", "content": answer})
                        self._ai_save_history(history)
                        title.setText("●  " + self._ai_name() + "   " + str(data.get("tier", tier)) + (" • ∞" if data.get("tier") == "OWNER" else " • " + str(data.get("used", 0)) + "/" + str(data.get("limit", limit))))
                        actions = LinearLayout(activity)
                        actions.setOrientation(LinearLayout.HORIZONTAL)
                        for label, action in (("📋 Копировать", lambda: self._ai_copy(answer)), ("📤 В чат", lambda: self._ai_share_to_chat(answer, activity))):
                            item = TextView(activity)
                            item.setText(label)
                            item.setTextColor(_i32(0xFF8DF8ED))
                            item.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11)
                            item.setPadding(dp(8), dp(2), dp(10), dp(5))
                            item.setOnClickListener(self._ai_click_listener(action))
                            actions.addView(item)
                        transcript.addView(actions)
                        scroll.post(lambda: scroll.fullScroll(View.FOCUS_DOWN))
                    try:
                        activity.runOnUiThread(update)
                    except Exception:
                        update()
                self._ai_post(prompt, history=history[:-1], callback=finished)
            send.setOnClickListener(self._ai_click_listener(send_prompt))
            EditorActionListener = jclass("android.widget.TextView$OnEditorActionListener")
            class SendOnEditorAction(dynamic_proxy(EditorActionListener)):
                def onEditorAction(self_cb, view, action_id, event):
                    send_prompt()
                    return True
            field.setOnEditorActionListener(SendOnEditorAction())

            frame_lp = FrameLayout.LayoutParams(-1, dp(70), Gravity.BOTTOM)
            frame_lp.leftMargin = dp(14)
            frame_lp.rightMargin = dp(14)
            frame_lp.bottomMargin = nav_h + dp(14)
            overlay.addView(sheet, frame_lp)
            decor.addView(overlay, FrameLayout.LayoutParams(-1, -1))
            sheet.setTranslationY(float(dp(80)))
            sheet.setAlpha(0.0)
            sheet.animate().translationY(0.0).alpha(1.0).setDuration(240).start()

            state = {"last_kb": 0}
            owner = self
            class KeyboardLayoutListener(dynamic_proxy(GlobalLayoutListener)):
                def onGlobalLayout(self_cb):
                    try:
                        visible = Rect()
                        decor.getWindowVisibleDisplayFrame(visible)
                        root_h = int(decor.getRootView().getHeight())
                        kb_h = max(0, root_h - int(visible.bottom))
                        shift = -float(kb_h) if kb_h > dp(100) else 0.0
                        if state["last_kb"] != kb_h:
                            state["last_kb"] = kb_h
                            sheet.setTranslationY(shift)
                            glow.setTranslationY(shift)
                    except Exception:
                        pass
            layout_listener = KeyboardLayoutListener()
            observer = decor.getViewTreeObserver()
            observer.addOnGlobalLayoutListener(layout_listener)
            self._ai_keyboard_observer = observer
            self._ai_keyboard_listener = layout_listener
            self._ai_glow_view = glow
            self._ai_glow_animators = [glow_anim]
            self._ai_overlay = overlay
            self._ai_sheet = sheet
            self._ai_history_runtime = history
            self._ai_open_dialog = True
            if initial_prompt:
                expand_sheet()
        except Exception as exc:
            self._toast("ИИ: не удалось открыть окно: " + str(exc), error=True)

    def _ai_close_sheet(self, activity=None, overlay=None):
        overlay = overlay or getattr(self,"_ai_overlay",None)
        if overlay is not None:
            try: overlay.getParent().removeView(overlay)
            except Exception: pass
        observer = getattr(self, "_ai_keyboard_observer", None)
        listener = getattr(self, "_ai_keyboard_listener", None)
        if observer is not None and listener is not None:
            try:
                observer.removeOnGlobalLayoutListener(listener)
            except Exception:
                try: observer.removeGlobalOnLayoutListener(listener)
                except Exception: pass
        self._ai_keyboard_observer = None
        self._ai_keyboard_listener = None
        glow = getattr(self, "_ai_glow_view", None)
        if glow is not None:
            try: glow.getParent().removeView(glow)
            except Exception: pass
        self._ai_glow_view = None
        self._ai_overlay=None; self._ai_sheet=None
        neon = getattr(self, "_ai_neon_frame", None)
        if neon is not None:
            try: neon.getParent().removeView(neon)
            except Exception: pass
        self._ai_neon_frame = None
        for animator in getattr(self, "_ai_glow_animators", []):
            try: animator.cancel()
            except Exception: pass
        self._ai_glow_animators = []
        self._ai_remove_edge_drop()
        self._ai_stop_speech()
        try:
            if bool(getattr(self, "_ai_app_foreground", False)) and bool(self.get_setting("nc_ai_always_listen", False)):
                self._ai_start_speech(activity or getattr(self, "_ai_lifecycle_activity", None) or self._get_active_activity()[0], None, always_listen=True)
            elif bool(self.hub_menu_open) and bool(self.get_setting("nc_ai_voice_wake", True)):
                self._ai_start_menu_wake()
        except Exception:
            pass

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
                super().__init__(ctx); self.paint=Paint(3); self.paint.setColor(_i32(0xFF00D2B8)); self.paint.setStrokeWidth(max(3.0,3.0*density)); self.paint.setStyle(Paint.Style.STROKE); self.path=Path()
            def onDraw(self,canvas):
                try:
                    r=rect_state["rect"]
                    haze=Paint(3); haze.setColor(_i32(0x5500D2B8)); haze.setStrokeWidth(15*density); haze.setStyle(Paint.Style.STROKE); canvas.drawRoundRect(r, 12*density, 12*density, haze); canvas.drawRoundRect(r, 12*density, 12*density, self.paint)
                    glow=Paint(3); glow.setStyle(Paint.Style.FILL); glow.setColor(_i32(0xFF9BFFF4)); glow.setShadowLayer(12*density,0,0,_i32(0xFF00E8D0))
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
                    try: activity.runOnUiThread(update)
                    except Exception:update()
                self._ai_post(prompt,image,callback=done)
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

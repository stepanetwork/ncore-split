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

class CoreOnboarding:
    def _is_on_home_screen(self, frag):
        if frag is None:
            return False
        try:
            cls_name = str(frag.getClass().getName()).lower()
        except Exception:
            return False
        # Do not infer the chat list from a shallow fragment stack: onboarding may
        # only start once Telegram's actual dialogs/main-tabs screen is visible.
        blocked = ("chatactivity", "plugin", "setting", "preferences", "theme", "privacy")
        if any(blocked_name in cls_name for blocked_name in blocked):
            return False
        return "dialogsactivity" in cls_name or "maintabsactivity" in cls_name or "dialogsactivity" in cls_name.split("$")[-1]

    def _get_active_activity(self):
        try:
            frag = None
            if hasattr(client_utils, "get_last_fragment"):
                frag = client_utils.get_last_fragment()
            if frag is not None and hasattr(frag, "getParentActivity"):
                act = frag.getParentActivity()
                if act is not None:
                    return act, frag
        except Exception:
            pass
        try:
            LaunchActivity = jclass("org.telegram.ui.LaunchActivity")
            frag = LaunchActivity.getLastFragment()
            if frag is not None and hasattr(frag, "getParentActivity"):
                return frag.getParentActivity(), frag
        except Exception:
            pass
        return None, None

    def _schedule_onboarding(self, activity, manual=False):
        """Wait for the dialogs screen to settle; recheck visibility on the UI thread."""
        if getattr(self, "_wizard_pending", False) or self.onboarding_showing:
            return False
        self._wizard_pending = True
        def schedule():
            try:
                root = activity.getWindow().getDecorView()
                class OpenWizard(dynamic_proxy(jclass("java.lang.Runnable"))):
                    def run(self_cb):
                        self._wizard_pending = False
                        if not self.running or self.onboarding_showing:
                            return
                        act, frag = self._get_active_activity()
                        if act is None:
                            return
                        if not self._is_on_home_screen(frag):
                            if manual:
                                self._toast("Откройте список чатов, затем повторите .ncsetup", error=True)
                            return
                        if not manual and bool(self.get_setting("nc_onboarding_done_v13", False)):
                            return
                        self.onboarding_showing = True
                        self._start_neon_wizard(act)
                root.postDelayed(OpenWizard(), 600)
            except Exception:
                self._wizard_pending = False
        try:
            client_utils.run_on_ui_thread(schedule)
        except Exception:
            self._wizard_pending = False
            return False
        return True

    def _check_home_screen_onboarding(self):
        try:
            if time.time() - self.boot_time < 1.5:
                return
            if bool(self.get_setting("nc_onboarding_done_v13", False)) or self.onboarding_showing or time.time() < self.onboarding_cooldown:
                return
            act, frag = self._get_active_activity()
            if act is None or not self._is_on_home_screen(frag):
                return
            self._schedule_onboarding(act, manual=False)
        except Exception:
            self.onboarding_showing = False
            self.onboarding_cooldown = time.time() + 15.0

    def _hide_keyboard_safely(self, activity, target_view):
        try:
            Context = jclass("android.content.Context")
            imm = activity.getSystemService(Context.INPUT_METHOD_SERVICE)
            if imm is not None:
                token = None
                if target_view is not None:
                    target_view.clearFocus()
                    token = target_view.getWindowToken()
                if token is None:
                    decor = activity.getWindow().getDecorView()
                    if decor is not None:
                        token = decor.getWindowToken()
                if token is not None:
                    imm.hideSoftInputFromWindow(token, 0)
        except Exception:
            pass

    def _onboarding_transition_access(self, mode, key, activity, field, next_step):
        """Validate/persist onboarding tier and guard the following screen transition."""
        try:
            self._hide_keyboard_safely(activity, field)
            if mode == "pro":
                self._activate_license_remote(key, "", lambda: next_step(True, key))
                return True
            elif mode == "lite":
                self.set_setting("nc_license_tier", "lite")
                for mid, meta in CLOUD_REGISTRY.items():
                    if meta.get("pro_only"):
                        self.set_setting("mod_enable_" + mid, False)
            else:
                raise ValueError("unknown access mode")
            next_step()
            return True
        except Exception as exc:
            self._toast("Не удалось перейти дальше: " + str(exc), error=True)
            return False

    def _start_neon_wizard(self, activity):
        try:
            FrameLayout = jclass("android.widget.FrameLayout")
            LinearLayout = jclass("android.widget.LinearLayout")
            ScrollView = jclass("android.widget.ScrollView")
            TextView = jclass("android.widget.TextView")
            EditText = jclass("android.widget.EditText")
            CheckBox = jclass("android.widget.CheckBox")
            View = jclass("android.view.View")
            Gravity = jclass("android.view.Gravity")
            Color = jclass("android.graphics.Color")
            Typeface = jclass("android.graphics.Typeface")
            GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
            GradientOrientation = jclass("android.graphics.drawable.GradientDrawable$Orientation")
            DecelerateInterpolator = jclass("android.view.animation.DecelerateInterpolator")
            LinearInterpolator = jclass("android.view.animation.LinearInterpolator")
            TypedValue = jclass("android.util.TypedValue")
            OnClickListener = jclass("android.view.View$OnClickListener")
            Runnable = jclass("java.lang.Runnable")

            decor_view = activity.getWindow().getDecorView()
            root_group = decor_view.findViewById(16908290)
            if root_group is None:
                root_group = decor_view

            if self.gesture_zone is not None:
                self.gesture_zone.setVisibility(View.GONE)

            dm = activity.getResources().getDisplayMetrics()
            sw = int(dm.widthPixels)
            sh = int(dm.heightPixels)
            density = float(dm.density)

            def dp(val):
                return int(val * density)

            try:
                sb_h = int(self._get_status_bar_height(activity, decor_view, dp))
            except Exception:
                sb_h = dp(28)
            try:
                nav_h = int(self._get_navigation_bar_height(activity, dp))
            except Exception:
                nav_h = dp(24)
            if sb_h <= 0:
                sb_h = dp(28)
            if nav_h <= 0:
                nav_h = dp(24)

            def lerp_rgb(rgb1, rgb2, t_val):
                f = max(0.0, min(1.0, float(t_val)))
                r = int(rgb1[0] + (rgb2[0] - rgb1[0]) * f)
                g = int(rgb1[1] + (rgb2[1] - rgb1[1]) * f)
                b = int(rgb1[2] + (rgb2[2] - rgb1[2]) * f)
                return Color.argb(255, r, g, b)

            neon_ring_palette = [
                (5, 5, 7),
                (0, 119, 145),
                (0, 168, 150),
                (154, 154, 166),
                (255, 255, 255),
            ]
            n_pal = len(neon_ring_palette)

            def get_flowing_color(phase_val):
                idx = int(phase_val) % n_pal
                nxt = (idx + 1) % n_pal
                frac = phase_val - math.floor(phase_val)
                return lerp_rgb(neon_ring_palette[idx], neon_ring_palette[nxt], frac)

            overlay = FrameLayout(activity)
            overlay.setClickable(True)
            overlay.setFocusable(True)
            overlay.setFocusableInTouchMode(True)
            overlay.requestFocus()
            overlay.setBackgroundColor(_safe_color("#F708080C"))
            overlay.setAlpha(0.0)
            overlay.setClipChildren(False)
            overlay.setClipToPadding(False)
            overlay.setClipChildren(False)
            overlay.setClipToPadding(False)
            self._add_radial_glow(overlay, activity, dp, sw, sh)
            try:
                overlay.setPadding(0, sb_h, 0, nav_h)
            except Exception:
                pass
            root_group.addView(overlay, FrameLayout.LayoutParams(-1, -1))
            overlay.bringToFront()
            self._onboarding_overlay = overlay

            edge_views = []
            edge_depth = dp(54)
            try:
                overlay.setElevation(float(dp(35)))
                overlay.setTranslationZ(float(dp(35)))
            except Exception:
                pass

            ambient_layer = FrameLayout(activity)
            ambient_layer.setLayoutParams(FrameLayout.LayoutParams(-1, -1))

            particles = []
            for _ in range(18):
                p_view = View(activity)
                p_size = dp(random.choice([2, 3, 4]))
                p_bg = GradientDrawable()
                p_bg.setShape(GradientDrawable.OVAL)
                p_bg.setColor(random.choice([
                    _safe_color("#007791"),
                    _safe_color("#8A8A96"),
                    _safe_color("#8A8A96")
                ]))
                p_view.setBackground(p_bg)
                p_lp = FrameLayout.LayoutParams(p_size, p_size)
                p_lp.gravity = Gravity.TOP | Gravity.LEFT
                p_view.setLayoutParams(p_lp)
                px = random.uniform(dp(12), sw - dp(12))
                py = random.uniform(dp(12), sh - dp(12))
                p_view.setTranslationX(float(px))
                p_view.setTranslationY(float(py))
                ambient_layer.addView(p_view)
                particles.append({
                    "view": p_view,
                    "x": px,
                    "y": py,
                    "vy": random.uniform(22.0, 48.0) * density,
                    "phase": random.uniform(0.0, 6.28)
                })

            edge_margin = dp(8)
            full_w = sw - (edge_margin * 2)
            full_h = sh - sb_h - nav_h - (edge_margin * 2)
            beam_thick = dp(1)

            beam_top = View(activity)
            beam_right = View(activity)
            beam_bottom = View(activity)
            beam_left = View(activity)

            for b_view, orient in (
                (beam_top, GradientOrientation.LEFT_RIGHT),
                (beam_right, GradientOrientation.TOP_BOTTOM),
                (beam_bottom, GradientOrientation.RIGHT_LEFT),
                (beam_left, GradientOrientation.BOTTOM_TOP),
            ):
                bg = GradientDrawable()
                bg.setShape(GradientDrawable.RECTANGLE)
                bg.setOrientation(orient)
                bg.setColors(self._to_int_arr([
                    _safe_color("#00007791"),
                    _safe_color("#33008B8B"),
                    _safe_color("#0000A896")
                ]))
                bg.setCornerRadius(float(dp(2)))
                b_view.setBackground(bg)
                b_view.setAlpha(0.0)

            lp_top = FrameLayout.LayoutParams(full_w, beam_thick)
            lp_top.gravity = Gravity.TOP | Gravity.LEFT
            lp_top.topMargin = edge_margin
            lp_top.leftMargin = edge_margin
            beam_top.setLayoutParams(lp_top)
            beam_top.setPivotX(0.0)
            beam_top.setScaleX(0.0)

            lp_right = FrameLayout.LayoutParams(beam_thick, full_h)
            lp_right.gravity = Gravity.TOP | Gravity.RIGHT
            lp_right.topMargin = edge_margin
            lp_right.rightMargin = edge_margin
            beam_right.setLayoutParams(lp_right)
            beam_right.setPivotY(0.0)
            beam_right.setScaleY(0.0)

            lp_bottom = FrameLayout.LayoutParams(full_w, beam_thick)
            lp_bottom.gravity = Gravity.BOTTOM | Gravity.LEFT
            lp_bottom.bottomMargin = edge_margin
            lp_bottom.leftMargin = edge_margin
            beam_bottom.setLayoutParams(lp_bottom)
            beam_bottom.setPivotX(float(full_w))
            beam_bottom.setScaleX(0.0)

            lp_left = FrameLayout.LayoutParams(beam_thick, full_h)
            lp_left.gravity = Gravity.TOP | Gravity.LEFT
            lp_left.topMargin = edge_margin
            lp_left.leftMargin = edge_margin
            beam_left.setLayoutParams(lp_left)
            beam_left.setPivotY(float(full_h))
            beam_left.setScaleY(0.0)

            card_w = min(sw - dp(36), dp(345))
            card_h = min(sh - dp(130), dp(455))

            glow_outer = FrameLayout(activity)
            glow_outer_bg = GradientDrawable()
            glow_outer_bg.setShape(GradientDrawable.RECTANGLE)
            glow_outer_bg.setColor(_safe_color("#111117"))
            glow_outer_bg.setStroke(dp(1), _safe_color("#23232F"))
            glow_outer_bg.setCornerRadius(float(dp(22)))
            glow_outer.setBackground(glow_outer_bg)
            glow_outer.setVisibility(View.GONE)
            glow_lp = FrameLayout.LayoutParams(full_w, full_h)
            glow_lp.gravity = Gravity.CENTER
            glow_outer.setLayoutParams(glow_lp)
            glow_outer.setPadding(dp(3), dp(3), dp(3), dp(3))
            glow_outer.setAlpha(0.0)

            ring_cutout = View(activity)
            cutout_bg = GradientDrawable()
            cutout_bg.setShape(GradientDrawable.RECTANGLE)
            ring_cutout.setBackground(self._make_liquid_glass_bg(dp, 19, False, 4))
            ring_cutout.setLayoutParams(FrameLayout.LayoutParams(-1, -1))
            ring_cutout.setAlpha(0.0)
            glow_outer.addView(ring_cutout)

            card_holder = FrameLayout(activity)
            card_params = FrameLayout.LayoutParams(card_w - dp(6), card_h - dp(6))
            card_params.gravity = Gravity.CENTER
            card_holder.setLayoutParams(card_params)

            card_inner_bg = GradientDrawable()
            card_inner_bg.setShape(GradientDrawable.RECTANGLE)
            card_inner_bg.setOrientation(GradientOrientation.TL_BR)
            card_inner_bg.setColors(self._to_int_arr([
                _safe_color("#111118"),
                _safe_color("#13131C"),
                _safe_color("#161620")
            ]))
            card_inner_bg.setStroke(dp(1), _safe_color("#262634"))
            card_inner_bg.setCornerRadius(float(dp(19)))
            card_holder.setBackground(self._make_liquid_glass_bg(dp, 19, False, 8))
            try:
                self._apply_neon_card_style(card_holder, dp, 14)
            except Exception:
                pass
            card_holder.setAlpha(0.0)
            card_holder.setVisibility(View.INVISIBLE)

            inner_card = LinearLayout(activity)
            inner_card.setOrientation(LinearLayout.VERTICAL)
            inner_card.setPadding(dp(16), dp(16), dp(16), dp(14))

            # ================= ШАГ 1: МОДУЛИ И СОГЛАШЕНИЕ =================
            step1_layout = LinearLayout(activity)
            step1_layout.setOrientation(LinearLayout.VERTICAL)

            title_tv = TextView(activity)
            title_tv.setText("Давайте настроим всё\nпо вашему вкусу")
            title_tv.setTextColor(Color.WHITE)
            title_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 19.0)
            title_tv.setGravity(Gravity.CENTER)
            title_tv.setMinLines(2)
            title_tv.setIncludeFontPadding(True)
            title_tv.setPadding(0, dp(8), 0, dp(8))
            step1_layout.addView(title_tv)

            sub_tv = TextView(activity)
            sub_tv.setText("Выберите модули для автоматической установки:")
            sub_tv.setTextColor(_safe_color("#007791"))
            sub_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.5)
            sub_tv.setGravity(Gravity.CENTER)
            sub_tv.setPadding(0, 0, 0, dp(10))
            step1_layout.addView(sub_tv)

            mod_checkboxes = {}
            mod_box_bgs = []
            animated_step1_views = [title_tv, sub_tv]
            module_row = LinearLayout(activity)
            module_row.setOrientation(LinearLayout.HORIZONTAL)
            module_row_lp = LinearLayout.LayoutParams(-1, dp(210))
            module_row_lp.bottomMargin = dp(8)
            module_row.setLayoutParams(module_row_lp)
            module_list_card = LinearLayout(activity)
            module_list_card.setOrientation(LinearLayout.VERTICAL)
            module_list_card.setPadding(dp(8), dp(7), dp(6), dp(5))
            module_list_card.setBackground(self._make_liquid_glass_bg(dp, 12, False, 8))
            self._apply_neon_card_style(module_list_card, dp, 14)
            module_preview_card = LinearLayout(activity)
            module_preview_card.setOrientation(LinearLayout.VERTICAL)
            module_preview_card.setPadding(dp(10), dp(9), dp(9), dp(7))
            module_preview_bg = GradientDrawable()
            module_preview_bg.setShape(GradientDrawable.RECTANGLE)
            module_preview_bg.setColor(_safe_color("#111117"))
            module_preview_bg.setStroke(dp(1), _safe_color("#23232F"))
            module_preview_bg.setCornerRadius(float(dp(12)))
            module_preview_card.setBackground(self._make_liquid_glass_bg(dp, 12, False, 8))
            self._apply_neon_card_style(module_preview_card, dp, 14)
            list_lp = LinearLayout.LayoutParams(0, -1, 1.0)
            list_lp.rightMargin = dp(5)
            module_row.addView(module_list_card, list_lp)
            preview_lp = LinearLayout.LayoutParams(0, -1, 1.0)
            preview_lp.leftMargin = dp(5)
            module_row.addView(module_preview_card, preview_lp)
            module_list_title = TextView(activity)
            module_list_title.setText("МОДУЛИ")
            module_list_title.setTextColor(_safe_color("#F3F7FC"))
            module_list_title.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 10.0)
            module_list_title.setTypeface(None, Typeface.BOLD)
            module_list_card.addView(module_list_title)
            module_list_scroll = ScrollView(activity)
            module_list_scroll.setVerticalScrollBarEnabled(False)
            module_list_scroll.setLayoutParams(LinearLayout.LayoutParams(-1, 0, 1.0))
            module_list = LinearLayout(activity)
            module_list.setOrientation(LinearLayout.VERTICAL)
            module_list_scroll.addView(module_list)
            module_list_card.addView(module_list_scroll)
            preview_title = TextView(activity)
            preview_title.setText("Выберите модуль")
            preview_title.setTextColor(_safe_color("#00A896"))
            preview_title.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.0)
            preview_title.setTypeface(None, Typeface.BOLD)
            module_preview_card.addView(preview_title)
            preview_desc = TextView(activity)
            preview_desc.setText("Краткое описание появится здесь.")
            preview_desc.setTextColor(_safe_color("#EAEAEF"))
            preview_desc.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 10.5)
            preview_desc.setPadding(0, dp(6), 0, dp(5))
            module_preview_card.addView(preview_desc)
            preview_demo = TextView(activity)
            preview_demo.setText("ПРЕДВАРИТЕЛЬНЫЙ ПРОСМОТР")
            preview_demo.setTextColor(_safe_color("#8A8A96"))
            preview_demo.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 8.5)
            module_preview_card.addView(preview_demo)
            def _preview_module(title, description):
                preview_title.setText(title)
                preview_desc.setText(description)
                for preview_view in (preview_title, preview_desc, preview_demo):
                    preview_view.setAlpha(0.0)
                    preview_view.setTranslationY(float(dp(8)))
                    preview_view.animate().alpha(1.0).translationY(0.0).setDuration(180).start()
            animated_step1_views.append(module_row)

            onboarding_modules = list(CLOUD_REGISTRY.items())
            if "friends" not in CLOUD_REGISTRY:
                onboarding_modules.append(("friends", {"full_name": "🤝 Friends", "subtext": "Френдлист и инструменты друзей", "pro_only": True}))
            if "gifttrader_helper" not in CLOUD_REGISTRY:
                onboarding_modules.append(("gifttrader_helper", {"full_name": "🎁 GiftTrader Helper", "subtext": "Помощник для торговли подарками", "pro_only": True}))

            for mod_id, meta in onboarding_modules:
                mod_box = LinearLayout(activity)
                mod_box.setOrientation(LinearLayout.VERTICAL)
                mod_bg = GradientDrawable()
                mod_bg.setShape(GradientDrawable.RECTANGLE)
                mod_bg.setColor(_safe_color("#D90D1017"))
                mod_bg.setStroke(dp(1), _safe_color("#38FFFFFF"))
                mod_bg.setCornerRadius(float(dp(14)))
                mod_box.setBackground(self._make_liquid_glass_bg(dp, 14, False, 8))
                self._apply_neon_card_style(mod_box, dp, 12)
                mod_box.setPadding(dp(10), dp(7), dp(10), dp(7))
                mod_lp = LinearLayout.LayoutParams(-1, -2)
                mod_lp.bottomMargin = dp(8)
                mod_box.setLayoutParams(mod_lp)
                mod_box_bgs.append(mod_bg)

                cb = CheckBox(activity)
                tag_pro = "  [PRO]" if meta.get("pro_only") else "  [Lite / PRO]"
                cb.setText(f"{meta['full_name']}{tag_pro}")
                cb.setTextColor(_safe_color("#F3F7FC"))
                cb.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11.0)
                cb.setChecked(True)
                mod_checkboxes[mod_id] = cb
                mod_box.addView(cb)

                desc_tv = TextView(activity)
                desc_tv.setText(meta["subtext"])
                desc_tv.setTextColor(_safe_color("#B7C0D0"))
                desc_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11.0)
                desc_tv.setPadding(dp(32), 0, dp(4), dp(2))
                mod_box.addView(desc_tv)

                module_list.addView(mod_box)
                def _make_preview_click(name=meta["full_name"], description=meta["subtext"]):
                    class PreviewClick(dynamic_proxy(OnClickListener)):
                        def onClick(self_cb, view):
                            _preview_module(name, description)
                    return PreviewClick()
                mod_box.setOnClickListener(_make_preview_click())

            step1_layout.addView(module_row)

            eula_box = TextView(activity)
            eula_box.setText(
                "📜 Пользовательское соглашение:\n"
                "Используя nullcore-hub, вы берете на себя ответственность за работу подключаемых модулей."
            )
            eula_box.setTextColor(_safe_color("#8A8A96"))
            eula_box.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 10.8)
            eula_box.setPadding(dp(4), dp(2), dp(4), dp(4))
            step1_layout.addView(eula_box)
            animated_step1_views.append(eula_box)

            eula_cb = CheckBox(activity)
            eula_cb.setText("Принимаю Пользовательское соглашение и Политику конфиденциальности")
            eula_cb.setTextColor(_safe_color("#FFFFFF"))
            eula_cb.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11.5)
            eula_cb.setChecked(False)
            eula_button_drawable = GradientDrawable()
            eula_button_drawable.setShape(GradientDrawable.RECTANGLE)
            eula_button_drawable.setColor(_safe_color("#111118"))
            eula_button_drawable.setStroke(dp(1), _safe_color("#00A896"))
            eula_button_drawable.setCornerRadius(float(dp(4)))
            try:
                eula_cb.setButtonTintList(jclass("android.content.res.ColorStateList").valueOf(_safe_color("#00D2B8")))
            except Exception:
                pass
            step1_layout.addView(eula_cb)
            class _PolicySpringSettle(dynamic_proxy(Runnable)):
                def run(self_r):
                    eula_cb.animate().scaleX(1.0).scaleY(1.0).setDuration(100).start()
            class _PolicySpringPeak(dynamic_proxy(Runnable)):
                def run(self_r):
                    eula_cb.animate().scaleX(1.08).scaleY(1.08).setDuration(80).withEndAction(_PolicySpringSettle()).start()
            class _PolicyClick(dynamic_proxy(OnClickListener)):
                def onClick(self_cb, view):
                    try:
                        view.performHapticFeedback(int(jclass("android.view.HapticFeedbackConstants").KEYBOARD_TAP))
                    except Exception:
                        pass
                    accepted = bool(eula_cb.isChecked())
                    btn_next.setTextColor(_safe_color("#09090D" if accepted else "#8A8A96"))
                    btn_next_bg.setColor(_safe_color("#FFFFFF" if accepted else "#1C1C24"))
                    btn_next_bg.setStroke(dp(1), _safe_color("#FFFFFF" if accepted else "#23232F"))
                    btn_next_bg.invalidateSelf()
                    eula_cb.animate().scaleX(0.85).scaleY(0.85).setDuration(75).withEndAction(_PolicySpringPeak()).start()
            eula_cb.setOnClickListener(_PolicyClick())
            self._attach_spring_touch(eula_cb)
            animated_step1_views.append(eula_cb)

            privacy_link = TextView(activity)
            privacy_link.setText("Открыть Политику конфиденциальности")
            privacy_link.setTextColor(_safe_color("#8A8A96"))
            privacy_link.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.0)
            privacy_link.setGravity(Gravity.CENTER)
            step1_layout.addView(privacy_link)
            animated_step1_views.append(privacy_link)

            class _PrivacyClick(dynamic_proxy(OnClickListener)):
                def onClick(self_cb, view):
                    try:
                        AlertDialog = jclass("org.telegram.ui.ActionBar.AlertDialog$Builder")
                        dlg = AlertDialog(activity).setTitle("Политика конфиденциальности").setMessage(
                            "nullcore-hub выполняет функции локально на устройстве. Telegram User ID и публичный ник могут использоваться только для проверки PRO-лицензии, персональных скидок и агрегированной статистики популярности модулей. Передача этих данных возможна только при явно настроенном WORKER_URL. Переписки, сообщения, медиафайлы и содержимое чатов не собираются и не передаются на сервер. Локальная статистика и настройки хранятся в данных плагина. Лицензия проверяется криптографической подписью; приватный ключ хранится на сервере и не включается в клиент.")
                        dlg.setPositiveButton("Понятно", None).show()
                    except Exception:
                        self._toast("nullcore-hub работает локально; содержимое переписок не отправляется.")
            privacy_link.setOnClickListener(_PrivacyClick())
            self._attach_spring_touch(privacy_link)

            btn_next = TextView(activity)
            btn_next.setText("Продолжить")
            btn_next.setTextColor(_safe_color("#8A8A96"))
            btn_next.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15.0)
            btn_next.setGravity(Gravity.CENTER)
            btn_next_bg = GradientDrawable()
            btn_next_bg.setShape(GradientDrawable.RECTANGLE)
            btn_next_bg.setOrientation(GradientOrientation.LEFT_RIGHT)
            btn_next_bg.setColors(self._to_int_arr([_safe_color("#007791"), _safe_color("#007791")]))
            btn_next_bg.setCornerRadius(float(dp(14)))
            btn_next.setBackground(btn_next_bg)
            btn_next_bg.setColor(_safe_color("#1C1C24"))
            btn_next_bg.setStroke(dp(1), _safe_color("#23232F"))
            btn_next_lp = LinearLayout.LayoutParams(-1, dp(43))
            btn_next_lp.topMargin = dp(10)
            btn_next.setLayoutParams(btn_next_lp)
            step1_layout.addView(btn_next)
            animated_step1_views.append(btn_next)

            btn_existing = TextView(activity)
            btn_existing.setText("🔑 У меня уже есть подписка")
            btn_existing.setTextColor(_safe_color("#EAF7F5"))
            btn_existing.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.5)
            btn_existing.setGravity(Gravity.CENTER)
            btn_existing.setBackground(self._make_liquid_glass_bg(dp, 13, True, 6))
            existing_lp = LinearLayout.LayoutParams(-1, dp(40))
            existing_lp.topMargin = dp(7)
            step1_layout.addView(btn_existing, existing_lp)
            animated_step1_views.append(btn_existing)

            for v_item in animated_step1_views:
                v_item.setAlpha(0.0)
                v_item.setTranslationY(float(dp(18)))

            # ================= ШАГ 2: АКТИВАЦИЯ КЛЮЧА =================
            step2_layout = LinearLayout(activity)
            step2_layout.setOrientation(LinearLayout.VERTICAL)
            step2_layout.setVisibility(View.GONE)

            key_title = TextView(activity)
            key_title.setText("🔑 Активация ключа")
            key_title.setTextColor(Color.WHITE)
            key_title.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 20.0)
            key_title.setGravity(Gravity.CENTER)
            key_title.setPadding(0, dp(4), 0, dp(6))
            step2_layout.addView(key_title)

            key_desc = TextView(activity)
            key_desc.setText(
                "Введите подписанный PRO-ключ для этого аккаунта. Если ключа ещё нет, свяжитесь с @stepanetwork.\n\n"
                "Без ключа можно продолжить в LITE-режиме."
            )
            key_desc.setTextColor(_safe_color("#8A8A96"))
            key_desc.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.5)
            key_desc.setGravity(Gravity.CENTER)
            key_desc.setPadding(dp(4), 0, dp(4), dp(14))
            step2_layout.addView(key_desc)

            tier_compare = LinearLayout(activity)
            tier_compare.setOrientation(LinearLayout.HORIZONTAL)
            tier_compare.setPadding(0, dp(2), 0, dp(10))
            def _tier_card(label, detail, accent):
                tier = LinearLayout(activity)
                tier.setOrientation(LinearLayout.VERTICAL)
                tier.setPadding(dp(10), dp(8), dp(10), dp(8))
                tier_bg = GradientDrawable()
                tier_bg.setShape(GradientDrawable.RECTANGLE)
                tier_bg.setColor(_safe_color("#111117"))
                tier_bg.setStroke(dp(1), _safe_color("#23232F"))
                tier_bg.setCornerRadius(float(dp(12)))
                tier.setBackground(self._make_liquid_glass_bg(dp, 12, True, 6))
                self._apply_neon_card_style(tier, dp, 12)
                title = TextView(activity)
                title.setText(label)
                title.setTextColor(_safe_color(accent))
                title.setTypeface(None, Typeface.BOLD)
                title.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.0)
                detail_tv = TextView(activity)
                detail_tv.setText(detail)
                detail_tv.setTextColor(_safe_color("#8A8A96"))
                detail_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 10.5)
                tier.addView(title)
                tier.addView(detail_tv)
                return tier
            lite_card = _tier_card("LITE", "Базовые модули", "#8A8A96")
            pro_card = _tier_card("PRO", "Все функции и модули", "#00A896")
            ultra_card = _tier_card("ULTRA", "Максимум возможностей", "#67E8D5")
            tier_compare.addView(lite_card, LinearLayout.LayoutParams(0, -2, 1.0))
            tier_gap = View(activity)
            tier_compare.addView(tier_gap, LinearLayout.LayoutParams(dp(5), 1))
            tier_compare.addView(pro_card, LinearLayout.LayoutParams(0, -2, 1.0))
            tier_gap2 = View(activity)
            tier_compare.addView(tier_gap2, LinearLayout.LayoutParams(dp(5), 1))
            tier_compare.addView(ultra_card, LinearLayout.LayoutParams(0, -2, 1.0))
            step2_layout.addView(tier_compare)

            key_input = EditText(activity)
            key_input.setHint("Введите ключ доступа...")
            key_input.setHintTextColor(_safe_color("#8A8A96"))
            key_input.setTextColor(_safe_color("#FFFFFF"))
            key_input.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 14.5)
            key_input.setSingleLine(True)
            key_input.setPadding(dp(14), dp(10), dp(14), dp(10))
            inp_bg = GradientDrawable()
            inp_bg.setShape(GradientDrawable.RECTANGLE)
            inp_bg.setColor(Color.argb(255, 17, 17, 23))
            inp_bg.setStroke(dp(1), _safe_color("#23232F"))
            inp_bg.setCornerRadius(float(dp(12)))
            key_input.setBackground(inp_bg)
            saved_license_key = str(self.get_setting("nc_license_key", "") or "").strip()
            def _saved_pro_license_is_active():
                if self._is_pro_activated():
                    return True
                if not saved_license_key:
                    return False
                try:
                    if bool(self.get_setting("nc_server_pro_verified", False)) and str(self.get_setting("nc_license_tier", "") or "").lower() == "pro":
                        expiry = self._expiry_seconds(self.get_setting("nc_license_expires_at", 0))
                        if not expiry or int(time.time()) < expiry:
                            return True
                    payload = self._verify_license_key(saved_license_key)
                    if not payload or payload.get("user_id") not in ("0", str(self._get_my_id())):
                        return False
                    expiry = self._expiry_seconds(payload.get("expires_at", 0))
                    return not expiry or int(time.time()) < expiry
                except Exception:
                    return False
            license_is_active = _saved_pro_license_is_active()
            try:
                owner_account = int(self._get_my_id()) == 8180485366
            except Exception:
                owner_account = False
            if license_is_active and saved_license_key:
                key_input.setText(saved_license_key)
            key_row = LinearLayout(activity)
            key_row.setOrientation(LinearLayout.HORIZONTAL)
            key_row.setGravity(Gravity.CENTER_VERTICAL)
            key_row.addView(key_input, LinearLayout.LayoutParams(0, -2, 1.0))
            btn_paste = TextView(activity)
            btn_paste.setText("Вставить")
            btn_paste.setTextColor(_safe_color("#00A896"))
            btn_paste.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.0)
            btn_paste.setGravity(Gravity.CENTER)
            btn_paste.setPadding(dp(10), dp(10), dp(10), dp(10))
            paste_lp = LinearLayout.LayoutParams(-2, -2)
            paste_lp.leftMargin = dp(6)
            key_row.addView(btn_paste, paste_lp)
            class _PasteKeyClick(dynamic_proxy(OnClickListener)):
                def onClick(self_cb, view):
                    try:
                        Context = jclass("android.content.Context")
                        Clipboard = jclass("android.content.ClipboardManager")
                        ctx = activity.getApplicationContext()
                        try:
                            clipboard = ctx.getSystemService(Clipboard)
                        except Exception:
                            clipboard = ctx.getSystemService("clipboard")
                        clip = clipboard.getPrimaryClip() if clipboard is not None else None
                        if clip is not None and int(clip.getItemCount()) > 0:
                            item = clip.getItemAt(0)
                            pasted = item.coerceToText(ctx)
                            key_input.setText(str(pasted or "").strip())
                            key_input.setSelection(key_input.length())
                        else:
                            self._toast("Буфер обмена пуст", error=True)
                    except Exception as exc:
                        self._toast("Не удалось вставить ключ: " + str(exc), error=True)
            btn_paste.setOnClickListener(_PasteKeyClick())
            self._attach_spring_touch(btn_paste)
            step2_layout.addView(key_row)
            key_status = TextView(activity)
            if license_is_active:
                key_status.setText("💎 Лицензия уже активна")
                key_status.setTextColor(_safe_color("#00D2B8"))
                key_desc.setText("Подписка PRO уже подтверждена для этого аккаунта. Ключ сохранён.")
            elif owner_account:
                key_status.setText("👑 Доступ владельца активен")
                key_status.setTextColor(_safe_color("#00D2B8"))
                key_desc.setText("Для этого аккаунта доступ владельца; текущий ключ и настройки сохраняются.")
            else:
                key_status.setText("Ключ не активирован")
                key_status.setTextColor(_safe_color("#8A8A96"))
            key_status.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11.5)
            key_status.setGravity(Gravity.CENTER)
            key_status.setPadding(0, dp(6), 0, dp(2))
            step2_layout.addView(key_status)

            btn_activate = TextView(activity)
            btn_activate.setText("⚡ Активировать ключ (PRO)")
            btn_activate.setTextColor(Color.WHITE)
            btn_activate.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 14.5)
            btn_activate.setGravity(Gravity.CENTER)
            btn_activate_bg = GradientDrawable()
            btn_activate_bg.setShape(GradientDrawable.RECTANGLE)
            btn_activate_bg.setOrientation(GradientOrientation.LEFT_RIGHT)
            btn_activate_bg.setColors(self._to_int_arr([_safe_color("#007791"), _safe_color("#007791")]))
            btn_activate_bg.setCornerRadius(float(dp(14)))
            btn_activate.setBackground(btn_activate_bg)
            act_lp = LinearLayout.LayoutParams(-1, dp(44))
            act_lp.topMargin = dp(14)
            btn_activate.setLayoutParams(act_lp)
            step2_layout.addView(btn_activate)

            btn_buy = TextView(activity)
            btn_buy.setText("💎 Купить PRO-ключ · @stepanetwork")
            btn_buy.setTextColor(_safe_color("#007791"))
            btn_buy.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 13.0)
            btn_buy.setGravity(Gravity.CENTER)
            buy_lp = LinearLayout.LayoutParams(-1, dp(40))
            buy_lp.topMargin = dp(6)
            btn_buy.setLayoutParams(buy_lp)
            class _BuyKeyClick(dynamic_proxy(OnClickListener)):
                def onClick(self_cb, v):
                    self._open_purchase_chat()
            btn_buy.setOnClickListener(_BuyKeyClick())
            self._attach_spring_touch(btn_buy)
            step2_layout.addView(btn_buy)

            btn_skip = TextView(activity)
            btn_skip.setText("Пропустить (Lite-версия)")
            btn_skip.setTextColor(_safe_color("#8A8A96"))
            btn_skip.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 13.5)
            btn_skip.setGravity(Gravity.CENTER)
            skip_bg = GradientDrawable()
            skip_bg.setShape(GradientDrawable.RECTANGLE)
            skip_bg.setColor(Color.argb(255, 17, 17, 23))
            skip_bg.setStroke(dp(1), _safe_color("#23232F"))
            skip_bg.setCornerRadius(float(dp(14)))
            btn_skip.setBackground(skip_bg)
            skip_lp = LinearLayout.LayoutParams(-1, dp(42))
            skip_lp.topMargin = dp(10)
            btn_skip.setLayoutParams(skip_lp)
            step2_layout.addView(btn_skip)

            # ================= ШАГ 3: ПОДСКАЗКА ПО ЖЕСТУ ОТКРЫТИЯ МЕНЮ =================
            step3_layout = LinearLayout(activity)
            step3_layout.setOrientation(LinearLayout.VERTICAL)
            step3_layout.setGravity(Gravity.CENTER_HORIZONTAL)
            step3_layout.setVisibility(View.GONE)

            hint_badge_tv = TextView(activity)
            hint_badge_tv.setText("💎 PRO-ВЕРСИЯ АКТИВИРОВАНА")
            hint_badge_tv.setTypeface(Typeface.MONOSPACE, Typeface.BOLD)
            hint_badge_tv.setTextColor(_safe_color("#007791"))
            hint_badge_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11.5)
            hint_badge_tv.setGravity(Gravity.CENTER)
            hint_badge_tv.setPadding(0, dp(2), 0, dp(4))
            step3_layout.addView(hint_badge_tv)

            hint_title_tv = TextView(activity)
            hint_title_tv.setText("Как открыть меню nullcore?")
            hint_title_tv.setTextColor(Color.WHITE)
            hint_title_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 18.0)
            hint_title_tv.setTypeface(None, Typeface.BOLD)
            hint_title_tv.setGravity(Gravity.CENTER)
            hint_title_tv.setPadding(0, 0, 0, dp(10))
            step3_layout.addView(hint_title_tv)

            demo_box = FrameLayout(activity)
            demo_bg = GradientDrawable()
            demo_bg.setShape(GradientDrawable.RECTANGLE)
            demo_bg.setColor(_safe_color("#111117"))
            demo_bg.setStroke(dp(1), _safe_color("#23232F"))
            demo_bg.setCornerRadius(float(dp(16)))
            demo_box.setBackground(self._make_liquid_glass_bg(dp, 16, False, 8))
            self._apply_neon_card_style(demo_box, dp, 14)
            demo_lp = LinearLayout.LayoutParams(-1, dp(104))
            demo_lp.bottomMargin = dp(12)
            demo_box.setLayoutParams(demo_lp)

            demo_top_glow = View(activity)
            dtg_bg = GradientDrawable()
            dtg_bg.setShape(GradientDrawable.RECTANGLE)
            dtg_bg.setColor(_safe_color("#007791"))
            dtg_bg.setCornerRadius(float(dp(3)))
            demo_top_glow.setBackground(dtg_bg)
            dtg_lp = FrameLayout.LayoutParams(dp(96), dp(3))
            dtg_lp.gravity = Gravity.TOP | Gravity.CENTER_HORIZONTAL
            dtg_lp.topMargin = dp(4)
            demo_top_glow.setLayoutParams(dtg_lp)
            demo_top_glow.setAlpha(0.25)
            demo_box.addView(demo_top_glow)

            demo_cam = View(activity)
            dc_bg = GradientDrawable()
            dc_bg.setShape(GradientDrawable.OVAL)
            dc_bg.setColor(_safe_color("#040408"))
            dc_bg.setStroke(dp(1), _safe_color("#23232F"))
            demo_cam.setBackground(dc_bg)
            dc_lp = FrameLayout.LayoutParams(dp(12), dp(12))
            dc_lp.gravity = Gravity.TOP | Gravity.CENTER_HORIZONTAL
            dc_lp.topMargin = dp(11)
            demo_cam.setLayoutParams(dc_lp)
            demo_box.addView(demo_cam)

            demo_nick = TextView(activity)
            demo_nick.setText("Ник  /  Название чата")
            demo_nick.setTextColor(Color.WHITE)
            demo_nick.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 14.0)
            demo_nick.setTypeface(None, Typeface.BOLD)
            demo_nick.setGravity(Gravity.CENTER)
            dn_lp = FrameLayout.LayoutParams(-2, -2)
            dn_lp.gravity = Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL
            dn_lp.bottomMargin = dp(24)
            demo_nick.setLayoutParams(dn_lp)
            demo_box.addView(demo_nick)

            demo_finger = TextView(activity)
            demo_finger.setText("⌃")
            demo_finger.setTextColor(_safe_color("#007791"))
            demo_finger.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 22.0)
            demo_finger.setTypeface(None, Typeface.BOLD)
            demo_finger.setGravity(Gravity.CENTER)
            df_bg = GradientDrawable()
            df_bg.setShape(GradientDrawable.OVAL)
            df_bg.setColor(Color.argb(90, 35, 35, 47))
            df_bg.setStroke(dp(1.5), Color.WHITE)
            demo_finger.setBackground(df_bg)
            df_lp = FrameLayout.LayoutParams(dp(30), dp(30))
            df_lp.gravity = Gravity.TOP | Gravity.CENTER_HORIZONTAL
            demo_finger.setLayoutParams(df_lp)
            demo_box.addView(demo_finger)

            step3_layout.addView(demo_box)

            hint_desc_tv = TextView(activity)
            hint_desc_tv.setText(
                "Свайпни вверх от своего ника (или заголовка в любом чате) прямо к верхнему краю телефона.\n\n"
                "Меню откроется мгновенно с плавной анимацией — работает даже во время переписки!"
            )
            hint_desc_tv.setTextColor(_safe_color("#8A8A96"))
            hint_desc_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.2)
            hint_desc_tv.setGravity(Gravity.CENTER)
            hint_desc_tv.setPadding(dp(4), 0, dp(4), dp(14))
            step3_layout.addView(hint_desc_tv)
            swipe_test_tv = TextView(activity)
            swipe_test_tv.setText("☝ Проверь свайп: проведи пальцем вверх по карточке")
            swipe_test_tv.setTextColor(_safe_color("#007791"))
            swipe_test_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.0)
            swipe_test_tv.setGravity(Gravity.CENTER)
            swipe_test_tv.setPadding(dp(8), dp(10), dp(8), dp(10))
            swipe_test_tv.setBackground(self._make_liquid_glass_bg(dp, 12, True, 6))
            class _SwipeTest(dynamic_proxy(jclass("android.view.View$OnTouchListener"))):
                def onTouch(self_cb, view, event):
                    try:
                        action = int(event.getActionMasked())
                        if action == 0:
                            swipe_test_tv.setTag(float(event.getY()))
                            return True
                        if action == 1:
                            start_y = float(swipe_test_tv.getTag() or 0.0)
                            if start_y - float(event.getY()) > dp(36):
                                anim_state["swipe_test_passed"] = True
                                swipe_test_tv.setText("✅ Свайп работает — можно завершить настройку")
                                try:
                                    jclass("android.view.HapticFeedbackConstants")
                                    view.performHapticFeedback(1)
                                except Exception:
                                    pass
                            else:
                                swipe_test_tv.setText("↕ Проведи пальцем снизу вверх")
                            return True
                        return True
                    except Exception:
                        return False
            swipe_test_tv.setOnTouchListener(_SwipeTest())
            step3_layout.addView(swipe_test_tv)

            btn_done_hint = TextView(activity)
            btn_done_hint.setText("🚀 Понятно, погнали!")
            btn_done_hint.setTextColor(Color.WHITE)
            btn_done_hint.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15.0)
            btn_done_hint.setGravity(Gravity.CENTER)
            btn_done_bg = GradientDrawable()
            btn_done_bg.setShape(GradientDrawable.RECTANGLE)
            btn_done_bg.setOrientation(GradientOrientation.LEFT_RIGHT)
            btn_done_bg.setColors(self._to_int_arr([_safe_color("#007791"), _safe_color("#007791")]))
            btn_done_bg.setCornerRadius(float(dp(14)))
            btn_done_hint.setBackground(btn_done_bg)
            done_lp = LinearLayout.LayoutParams(-1, dp(45))
            btn_done_hint.setLayoutParams(done_lp)
            step3_layout.addView(btn_done_hint)

            scroll = ScrollView(activity)
            scroll.setVerticalScrollBarEnabled(False)
            scroll_inner = LinearLayout(activity)
            scroll_inner.setOrientation(LinearLayout.VERTICAL)
            scroll_inner.addView(step1_layout)
            scroll_inner.addView(step2_layout)
            scroll_inner.addView(step3_layout)
            scroll.addView(scroll_inner)
            inner_card.addView(scroll)

            card_holder.addView(inner_card)

            overlay.addView(ambient_layer)
            parallax_controller = self._attach_parallax_controller(activity, [card_holder], dp)
            beam_top.setVisibility(View.GONE)
            beam_right.setVisibility(View.GONE)
            beam_bottom.setVisibility(View.GONE)
            beam_left.setVisibility(View.GONE)
            overlay.addView(beam_top)
            overlay.addView(beam_right)
            overlay.addView(beam_bottom)
            overlay.addView(beam_left)
            overlay.addView(glow_outer)
            overlay.addView(card_holder)

            # The source point sits safely below the camera cutout; light traces the frame outward.
            edge_origin = View(activity)
            origin_bg = GradientDrawable()
            origin_bg.setShape(GradientDrawable.OVAL)
            origin_bg.setColor(_safe_color("#55007791"))
            edge_origin.setBackground(origin_bg)
            origin_size = dp(8)
            origin_lp = FrameLayout.LayoutParams(origin_size, origin_size)
            origin_lp.gravity = Gravity.TOP | Gravity.CENTER_HORIZONTAL
            origin_lp.topMargin = max(sb_h + dp(14), edge_margin + dp(18))
            edge_origin.setLayoutParams(origin_lp)
            edge_origin.setAlpha(0.0)
            overlay.addView(edge_origin)


            # Animation state is initialized before any showcase pulse callback can run.
            anim_state = {
                "alive": True,
                "start_t": time.time(),
                "step2_switching": False,
                "step3_switching": False,
                "cascade_done": False,
                "swipe_test_passed": False,
                "intro_animator": None,
                "pulse_animator": None,
                "showcase_animators": []
            }

            showcase_views = []
            showcase_specs = [
                ("MODULES", "AyuCore  ·  ON", -1),
                ("PRIVACY", "LOCAL  ·  SAFE", 0),
                ("WORKSPACE", "FLOAT  ·  MOVE", 1),
            ]
            showcase_w = min(dp(96), max(dp(76), (sw - dp(52)) // 3))
            showcase_h = dp(78)
            showcase_gap = dp(7)
            showcase_total = showcase_w * 3 + showcase_gap * 2
            showcase_start_x = max(dp(8), (sw - showcase_total) // 2)
            showcase_y = max(dp(18), dp(62) - sb_h)
            for showcase_index, (showcase_title, showcase_detail, side) in enumerate(showcase_specs):
                showcase = FrameLayout(activity)
                showcase_bg = GradientDrawable()
                showcase_bg.setShape(GradientDrawable.RECTANGLE)
                showcase_bg.setColor(_safe_color("#F4111117"))
                showcase_bg.setStroke(dp(1), _safe_color("#262634"))
                showcase_bg.setCornerRadius(float(dp(13)))
                showcase.setBackground(self._make_liquid_glass_bg(dp, 13, True, 8))
                self._apply_neon_card_style(showcase, dp, 14)
                showcase.setCameraDistance(float(dp(1200)))
                showcase_lp = FrameLayout.LayoutParams(showcase_w, showcase_h)
                showcase_lp.gravity = Gravity.TOP | Gravity.LEFT
                showcase_lp.leftMargin = showcase_start_x + showcase_index * (showcase_w + showcase_gap)
                showcase_lp.topMargin = showcase_y
                showcase.setLayoutParams(showcase_lp)
                showcase.setAlpha(0.0)
                showcase.setScaleX(1.45)
                showcase.setScaleY(1.45)
                showcase.setRotationY(float(-22 if side < 0 else (22 if side > 0 else 0)))
                showcase.setRotation(float(-3 if side < 0 else (3 if side > 0 else 0)))
                showcase.setTranslationX(float(-sw if side < 0 else (sw if side > 0 else 0)))
                showcase.setTranslationZ(float(dp(36)))
                showcase_inner = LinearLayout(activity)
                showcase_inner.setOrientation(LinearLayout.VERTICAL)
                showcase_inner.setGravity(Gravity.CENTER)
                showcase_inner.setPadding(dp(5), dp(7), dp(5), dp(6))
                showcase.addView(showcase_inner, FrameLayout.LayoutParams(-1, -1))
                showcase_title_tv = TextView(activity)
                showcase_title_tv.setText(showcase_title)
                showcase_title_tv.setTextColor(_safe_color("#00D2B8"))
                showcase_title_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 9.0)
                showcase_title_tv.setTypeface(Typeface.MONOSPACE, Typeface.BOLD)
                showcase_title_tv.setGravity(Gravity.CENTER)
                showcase_inner.addView(showcase_title_tv)
                showcase_detail_tv = TextView(activity)
                showcase_detail_tv.setText(showcase_detail)
                showcase_detail_tv.setTextColor(_safe_color("#FFFFFF"))
                showcase_detail_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 8.5)
                showcase_detail_tv.setGravity(Gravity.CENTER)
                showcase_inner.addView(showcase_detail_tv)
                indicator = View(activity)
                indicator_bg = GradientDrawable()
                indicator_bg.setShape(GradientDrawable.OVAL)
                indicator_bg.setColor(_safe_color("#00D2B8"))
                indicator.setBackground(indicator_bg)
                indicator_lp = LinearLayout.LayoutParams(dp(7), dp(7))
                indicator_lp.topMargin = dp(4)
                showcase_inner.addView(indicator, indicator_lp)
                try:
                    indicator.setAlpha(0.86)
                except Exception:
                    pass
                overlay.addView(showcase)
                showcase_views.append(showcase)



            linear_interp = LinearInterpolator()
            decel_interp = DecelerateInterpolator(2.0)
            try:
                overlay.setLayerType(View.LAYER_TYPE_HARDWARE, None)
                glow_outer.setLayerType(View.LAYER_TYPE_HARDWARE, None)
            except Exception:
                pass

            total_perim = float(full_w * 2 + full_h * 2)
            total_trace_ms = 900.0
            dur_h = int(total_trace_ms * (float(full_w) / total_perim))
            dur_v = int(total_trace_ms * (float(full_h) / total_perim))

            t0 = 30
            t1 = t0 + dur_h
            t2 = t1 + dur_v
            t3 = t2 + dur_h
            t_full_box_ms = t3 + dur_v
            t_full_sec = float(t_full_box_ms) / 1000.0
            shrink_duration = 1.80

            overlay.setLayerType(View.LAYER_TYPE_HARDWARE, None)
            class _OverlayIntroEnd(dynamic_proxy(Runnable)):
                def run(self_r):
                    try:
                        overlay.setLayerType(View.LAYER_TYPE_NONE, None)
                        overlay.requestLayout()
                    except Exception:
                        pass
            overlay.animate().alpha(1.0).setDuration(420).withLayer().withEndAction(_OverlayIntroEnd()).start()
            edge_origin.setScaleX(0.25)
            edge_origin.setScaleY(0.25)
            edge_origin.animate().alpha(0.72).scaleX(1.8).scaleY(1.8).setDuration(260).setInterpolator(decel_interp).start()
            beam_top.setVisibility(View.VISIBLE)
            beam_right.setVisibility(View.VISIBLE)
            beam_bottom.setVisibility(View.VISIBLE)
            beam_left.setVisibility(View.VISIBLE)
            beam_top.setScaleX(1.0)
            beam_right.setScaleY(1.0)
            beam_bottom.setScaleX(1.0)
            beam_left.setScaleY(1.0)
            edge_origin.animate().alpha(0.0).setStartDelay(280).setDuration(460).start()
            for showcase_index, showcase in enumerate(showcase_views):
                showcase.animate().alpha(0.96).scaleX(1.0).scaleY(1.0).rotationY(0.0).rotation(0.0).translationX(0.0).translationZ(0.0).setStartDelay(180 + showcase_index * 22).setDuration(460).setInterpolator(decel_interp).start()
                def _make_showcase_fade(target):
                    class _FadeShowcase(dynamic_proxy(Runnable)):
                        def run(self_r):
                            try:
                                target.animate().alpha(0.0).setDuration(260).start()
                            except Exception:
                                pass
                    return _FadeShowcase()
                overlay.postDelayed(_make_showcase_fade(showcase), 1880 + showcase_index * 55)

            orientations = [
                GradientOrientation.TL_BR,
                GradientOrientation.TOP_BOTTOM,
                GradientOrientation.TR_BL,
                GradientOrientation.RIGHT_LEFT,
                GradientOrientation.BR_TL,
                GradientOrientation.BOTTOM_TOP,
                GradientOrientation.BL_TR,
                GradientOrientation.LEFT_RIGHT,
            ]

            reveal_duration_ms = int((t_full_sec + shrink_duration) * 1000.0)
            reveal_animator = jclass("android.animation.ValueAnimator").ofFloat(0.0, 1.0)
            reveal_animator.setDuration(reveal_duration_ms)
            reveal_animator.setInterpolator(LinearInterpolator())

            class _RevealUpdate(dynamic_proxy(jclass("android.animation.ValueAnimator$AnimatorUpdateListener"))):
                def onAnimationUpdate(self_cb, source):
                    try:
                        progress = max(0.0, min(1.0, float(source.getAnimatedValue())))
                        elapsed_ms = progress * reveal_duration_ms
                        intro_progress = min(1.0, elapsed_ms / max(1.0, t_full_sec * 1000.0))
                        glow_outer.setAlpha(float(0.72 * intro_progress))
                        for edge in (beam_top, beam_right, beam_bottom, beam_left):
                            edge.setAlpha(float(0.42 * intro_progress))
                        if elapsed_ms >= t_full_sec * 1000.0:
                            if beam_top.getVisibility() != View.GONE:
                                for edge in (beam_top, beam_right, beam_bottom, beam_left):
                                    edge.setVisibility(View.GONE)
                            shrink_progress = max(0.0, min(1.0, (elapsed_ms - t_full_sec * 1000.0) / (shrink_duration * 1000.0)))
                            ease = 1.0 - pow(1.0 - shrink_progress, 3)
                            glow_outer.setScaleX(float(1.0 + ((float(card_w) / max(1.0, float(full_w))) - 1.0) * ease))
                            glow_outer.setScaleY(float(1.0 + ((float(card_h) / max(1.0, float(full_h))) - 1.0) * ease))
                            ring_cutout.setAlpha(float(min(1.0, shrink_progress * 1.35)))
                            if shrink_progress > 0.50:
                                if card_holder.getVisibility() != View.VISIBLE:
                                    card_holder.setVisibility(View.VISIBLE)
                                card_holder.setAlpha(float(min(1.0, (shrink_progress - 0.50) * 2.0)))
                                if not anim_state["cascade_done"]:
                                    anim_state["cascade_done"] = True
                                    for idx_v, child_v in enumerate(animated_step1_views):
                                        child_v.animate().alpha(1.0).translationY(0.0).setStartDelay(idx_v * 28).setDuration(340).setInterpolator(decel_interp).start()
                    except Exception:
                        pass

            reveal_animator.addUpdateListener(_RevealUpdate())
            anim_state["glow_anim"] = reveal_animator
            reveal_animator.start()

            # Run the glass sheen on visible card content as each step enters.
            def _play_step_sheen(step_view):
                self._post_glass_sheen(step_view)

            def _open_key_step(focus_input=False):
                if anim_state["step2_switching"]:
                    return
                anim_state["step2_switching"] = True
                step1_layout.animate().alpha(0.0).scaleX(0.92).translationX(-float(dp(36))).setDuration(220).withLayer().start()
                overlay.postDelayed(_SwitchStep2Runnable(), 210)
                overlay.postDelayed(lambda: _play_step_sheen(step2_layout), 260)
                if focus_input:
                    class _FocusKeyInput(dynamic_proxy(Runnable)):
                        def run(self_focus):
                            try:
                                key_input.requestFocus()
                                key_input.postDelayed(lambda: None, 1)
                                imm = activity.getSystemService(jclass("android.content.Context").INPUT_METHOD_SERVICE)
                                if imm is not None:
                                    imm.showSoftInput(key_input, 1)
                            except Exception:
                                pass
                    overlay.postDelayed(_FocusKeyInput(), 300)

            class _ExistingSubscriptionClick(dynamic_proxy(OnClickListener)):
                def onClick(self_cb, view):
                    btn_existing.setEnabled(False)
                    btn_existing.setAlpha(0.65)
                    user_id = str(self._get_my_id())
                    endpoint = str(self._worker_url() or "").rstrip("/")
                    def _lookup():
                        confirmed = None
                        try:
                            if not endpoint.startswith("https://"):
                                raise RuntimeError("Worker URL недоступен")
                            local_tier = str(self.get_setting("nc_license_tier", "lite") or "lite").upper()
                            local_key = str(self.get_setting("nc_license_key", "") or "")[:128]
                            local_expiry = self._expiry_seconds(self.get_setting("nc_license_expires_at", 0))
                            body = json.dumps({"user_id": user_id, "launch": False, "module": "", "tier": local_tier, "expires_at": local_expiry, "active_key": local_key}).encode("utf-8")
                            req = urllib.request.Request(endpoint + "/sync", data=body, headers={"Content-Type": "application/json", "User-Agent": "NullCore-Hub/5"}, method="POST")
                            with urllib.request.urlopen(req, timeout=10) as response:
                                payload = json.loads(response.read().decode("utf-8") or "{}")
                            entitlement = payload.get("subscription", payload.get("license", payload.get("entitlement", {})))
                            if not isinstance(entitlement, dict):
                                entitlement = {}
                            tier_value = str(payload.get("tier", payload.get("license_tier", payload.get("plan", entitlement.get("tier", entitlement.get("plan", ""))))) or "").upper()
                            active = payload.get("active", payload.get("license_active", payload.get("subscription_active", payload.get("is_active", payload.get("valid", entitlement.get("active", entitlement.get("is_active", tier_value in ("PRO", "ULTRA", "OWNER"))))))))
                            exp = self._expiry_seconds(payload.get("expires_at", payload.get("license_expires_at", entitlement.get("expires_at", entitlement.get("expires", 0)))))
                            if tier_value in ("PRO", "ULTRA", "OWNER") and bool(active) and (not exp or int(time.time()) < exp):
                                confirmed = {"tier": tier_value, "expires": exp, "key": str(payload.get("active_key", payload.get("key", entitlement.get("key", ""))) or "")}
                        except Exception:
                            confirmed = None
                        def _finish_lookup():
                            try:
                                btn_existing.setEnabled(True)
                                btn_existing.setAlpha(1.0)
                                if confirmed:
                                    tier_value = confirmed["tier"]
                                    if tier_value == "OWNER":
                                        hint_badge_tv.setText("👑 OWNER-ДОСТУП АКТИВИРОВАН")
                                    elif tier_value == "ULTRA":
                                        hint_badge_tv.setText("✦ ULTRA АКТИВИРОВАН")
                                    self.set_setting("nc_license_tier", tier_value.lower())
                                    self.set_setting("nc_server_pro_verified", True)
                                    self.set_setting("nc_license_expires_at", confirmed["expires"])
                                    self.set_setting("nc_onboarding_done_v13", True)
                                    if confirmed["key"]:
                                        self.set_setting("nc_license_key", confirmed["key"])
                                    _go_to_gesture_hint(True, confirmed["key"], confirmed["tier"])
                                else:
                                    _open_key_step(True)
                            except Exception as exc:
                                self._toast("Проверка подписки: " + str(exc), error=True)
                                _open_key_step(True)
                        try:
                            client_utils.run_on_ui_thread(_finish_lookup)
                        except Exception:
                            _finish_lookup()
                    threading.Thread(target=_lookup, daemon=True).start()

            btn_existing.setOnClickListener(_ExistingSubscriptionClick())
            self._attach_spring_touch(btn_existing)

            def _switch_to_step2():
                _open_key_step(False)

            class _SwitchStep2Runnable(dynamic_proxy(Runnable)):
                def run(self_r):
                    try:
                        step1_layout.setVisibility(View.GONE)
                        step2_layout.setAlpha(0.0)
                        step2_layout.setScaleX(0.92)
                        step2_layout.setTranslationX(float(dp(36)))
                        step2_layout.setVisibility(View.VISIBLE)
                        step2_layout.animate().alpha(1.0).scaleX(1.0).translationX(0.0).setDuration(260).withLayer().start()
                    except Exception:
                        pass

            class _OnNextClick(dynamic_proxy(OnClickListener)):
                def onClick(self_cb, v):
                    try:
                        if anim_state["step2_switching"]:
                            return
                        if not eula_cb.isChecked():
                            self._toast("⚠️ Примите Пользовательское соглашение!", error=True)
                            return
                        for m_id, cb_view in mod_checkboxes.items():
                            self.set_setting(f"mod_enable_{m_id}", bool(cb_view.isChecked()))
                        _open_key_step(False)
                    except Exception:
                        anim_state["step2_switching"] = False

            class _SwitchStep3Runnable(dynamic_proxy(Runnable)):
                def run(self_r):
                    try:
                        step2_layout.setVisibility(View.GONE)
                        step3_layout.setAlpha(0.0)
                        step3_layout.setTranslationX(float(dp(36)))
                        step3_layout.setVisibility(View.VISIBLE)
                        step3_layout.animate().alpha(1.0).translationX(0.0).setDuration(340).withLayer().start()
                        demo_finger.setTranslationY(float(dp(58)))
                        demo_finger.setAlpha(0.0)
                        demo_finger.animate().alpha(1.0).translationY(float(dp(10))).setStartDelay(180).setDuration(720).setInterpolator(decel_interp).start()
                    except Exception:
                        pass

            def _go_to_gesture_hint(is_pro, entered_key="", verified_tier=None):
                try:
                    if anim_state["step3_switching"]:
                        return
                    anim_state["step3_switching"] = True
                    self._hide_keyboard_safely(activity, key_input)

                    self.set_setting("nc_onboarding_done_v13", True)
                    active_before_transition = bool(_saved_pro_license_is_active() or self._is_pro_activated())
                    try:
                        owner_before_transition = int(self._get_my_id()) == 8180485366
                    except Exception:
                        owner_before_transition = False
                    if is_pro or active_before_transition:
                        preserved_key = str(entered_key or self.get_setting("nc_license_key", "") or "").strip()
                        if preserved_key:
                            self.set_setting("nc_license_key", preserved_key)
                        if verified_tier in ("PRO", "ULTRA", "OWNER"):
                            self.set_setting("nc_license_tier", verified_tier.lower())
                            self.set_setting("nc_server_pro_verified", True)
                            hint_badge_tv.setText({"OWNER": "👑 OWNER-ДОСТУП АКТИВИРОВАН", "ULTRA": "✦ ULTRA АКТИВИРОВАН", "PRO": "💎 PRO АКТИВИРОВАН"}[verified_tier])
                        elif owner_before_transition:
                            hint_badge_tv.setText("👑 OWNER-ДОСТУП АКТИВИРОВАН")
                        else:
                            self.set_setting("nc_license_tier", "pro")
                            hint_badge_tv.setText("💎 PRO АКТИВИРОВАН")
                    elif owner_before_transition:
                        hint_badge_tv.setText("👑 OWNER-ДОСТУП АКТИВИРОВАН")
                    else:
                        self.set_setting("nc_license_tier", "lite")
                        for m_id, meta in CLOUD_REGISTRY.items():
                            if meta.get("pro_only", False):
                                self.set_setting(f"mod_enable_{m_id}", False)
                        hint_badge_tv.setText("⚡ LITE-РЕЖИМ АКТИВИРОВАН")

                    step2_layout.animate().alpha(0.0).translationX(-float(dp(36))).setDuration(240).start()
                    overlay.postDelayed(_SwitchStep3Runnable(), 230)
                except Exception:
                    anim_state["step3_switching"] = False

            def _close_wizard_final():
                try:
                    anim_state["alive"] = False
                    self._stop_parallax_controller(parallax_controller)
                    for intro_animator in anim_state.get("showcase_animators", []):
                        try:
                            intro_animator.cancel()
                        except Exception:
                            pass
                    try:
                        animator = anim_state.get("glow_anim")
                        if animator is not None:
                            animator.cancel()

                    except Exception:
                        pass
                    self._hide_keyboard_safely(activity, key_input)

                    class _RemoveOverlayRunnable(dynamic_proxy(Runnable)):
                        def run(self_r):
                            try:
                                root_group.removeView(overlay)
                            except Exception:
                                pass
                            if getattr(self, "_onboarding_overlay", None) is overlay:
                                self._onboarding_overlay = None
                            if self.gesture_zone is not None:
                                self.gesture_zone.setVisibility(View.VISIBLE)

                    overlay.animate().alpha(0.0).setDuration(300).start()
                    overlay.postDelayed(_RemoveOverlayRunnable(), 310)

                    self.onboarding_showing = False
                    self.onboarding_cooldown = 0.0
                    self._boot_modules(auto_download_missing=True)
                    self._toast("⚡ Свайпни вверх от ника/заголовка, чтобы открыть nullcore!")
                except Exception:
                    self.onboarding_showing = False

            class _OnActivateProClick(dynamic_proxy(OnClickListener)):
                def onClick(self_cb, v):
                    k_txt = str(key_input.getText()).strip()
                    if not k_txt:
                        self._toast("⚠️ Введите ключ активации", error=True)
                        return
                    self._activate_license_remote(k_txt, "", lambda: _go_to_gesture_hint(True, k_txt))

            class _OnSkipLiteClick(dynamic_proxy(OnClickListener)):
                def onClick(self_cb, v):
                    current_key = str(self.get_setting("nc_license_key", "") or "").strip()
                    try:
                        owner_now = int(self._get_my_id()) == 8180485366
                    except Exception:
                        owner_now = False
                    if _saved_pro_license_is_active() or self._is_pro_activated():
                        _go_to_gesture_hint(True, current_key)
                    elif owner_now:
                        _go_to_gesture_hint(False, current_key)
                    else:
                        _go_to_gesture_hint(False, "")

            class _OnDoneHintClick(dynamic_proxy(OnClickListener)):
                def onClick(self_cb, v):
                    _close_wizard_final()

            def _onboarding_back():
                self._hide_keyboard_safely(activity, key_input)
                if step3_layout.getVisibility() == View.VISIBLE:
                    step3_layout.setVisibility(View.GONE)
                    step2_layout.setVisibility(View.VISIBLE)
                    step2_layout.setAlpha(1.0)
                    step2_layout.setTranslationX(0.0)
                    step2_layout.setScaleX(1.0)
                    anim_state["step3_switching"] = False
                elif step2_layout.getVisibility() == View.VISIBLE:
                    step2_layout.setVisibility(View.GONE)
                    step1_layout.setVisibility(View.VISIBLE)
                    step1_layout.setAlpha(1.0)
                    step1_layout.setTranslationX(0.0)
                    step1_layout.setScaleX(1.0)
                    anim_state["step2_switching"] = False
                else:
                    _close_wizard_final()
            self._attach_overlay_back(overlay, _onboarding_back)

            btn_next.setOnClickListener(_OnNextClick())
            self._attach_spring_touch(btn_next)
            btn_activate.setOnClickListener(_OnActivateProClick())
            self._attach_spring_touch(btn_activate)
            btn_skip.setOnClickListener(_OnSkipLiteClick())
            self._attach_spring_touch(btn_skip)
            btn_done_hint.setOnClickListener(_OnDoneHintClick())
            self._attach_spring_touch(btn_done_hint)
        except Exception as e:
            self.onboarding_showing = False
            self.onboarding_cooldown = time.time() + 30.0
            self._toast(f"Ошибка UI: {e}", error=True)

    def _sync_all_modules(self, view=None):
        def _sync_task():
            self._update_clicked_view_text(view, "⏳ Обновление...")
            ok_cnt = 0
            for mod_id in CLOUD_REGISTRY:
                if self._download_single_module_sync(mod_id):
                    ok_cnt += 1
            self._update_clicked_view_text(view, f"✅ Готово ({ok_cnt}/{len(CLOUD_REGISTRY)})")
            self._toast(f"✅ Модули обновлены ({ok_cnt}/{len(CLOUD_REGISTRY)})")
        threading.Thread(target=_sync_task, daemon=True).start()

    def _on_toggle_module(self, new_val, mod_id):
        def _toggle_task():
            try:
                time.sleep(0.05)
                meta = CLOUD_REGISTRY.get(mod_id, {})
                title = meta.get("full_name", mod_id)

                if meta.get("pro_only", False) and not self._is_pro_activated():
                    self.set_setting(f"mod_enable_{mod_id}", False)
                    self._toast(f"🔒 Модуль {title} доступен только в PRO-версии! Введите ключ через .ncsetup", error=True)
                    return

                enabled = bool(new_val) if new_val is not None else self._is_mod_enabled(mod_id)
                self.set_setting(f"mod_enable_{mod_id}", enabled)

                if enabled:
                    self._sync_worker_async(module=mod_id)
                    code = self._get_saved_module_code(mod_id)
                    if code:
                        self._exec_and_mount_module(mod_id, code)
                        self._toast(f"🟢 {title} включен!")
                    else:
                        self._toast(f"⏳ Загрузка {title}...")
                        if self._download_single_module_sync(mod_id):
                            self._toast(f"🟢 {title} установлен и включен!")
                else:
                    old = self.loaded_modules.pop(mod_id, None)
                    if old and hasattr(old, "on_unload"):
                        try:
                            old.on_unload()
                        except Exception:
                            pass
                    self._toast(f"⚪️ {title} отключен")
            except Exception:
                pass

        threading.Thread(target=_toggle_task, daemon=True).start()

    def _reset_onboarding_wizard(self, view=None):
        try:
            act, _frag = self._get_active_activity()
            if act is None:
                raise RuntimeError("нет активного экрана")
            if self.onboarding_showing:
                self._toast("Мастер настройки уже открыт")
                return False
            return self._schedule_onboarding(act, manual=True)
        except Exception as exc:
            self.onboarding_showing = False
            self._toast("Не удалось открыть мастер: " + str(exc), error=True)
            return False


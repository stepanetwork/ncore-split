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

class CoreUI:
    def _open_bento_hub_menu(self, activity):
        if self.hub_menu_open:
            return
        self.hub_menu_open = True

        try:
            FrameLayout = jclass("android.widget.FrameLayout")
            LinearLayout = jclass("android.widget.LinearLayout")
            ScrollView = jclass("android.widget.ScrollView")
            HorizontalScrollView = jclass("android.widget.HorizontalScrollView")
            TextView = jclass("android.widget.TextView")
            View = jclass("android.view.View")
            Gravity = jclass("android.view.Gravity")
            Color = jclass("android.graphics.Color")
            Typeface = jclass("android.graphics.Typeface")
            MotionEvent = jclass("android.view.MotionEvent")
            GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
            GradientOrientation = jclass("android.graphics.drawable.GradientDrawable$Orientation")
            PathInterpolator = jclass("android.view.animation.PathInterpolator")
            OvershootInterpolator = jclass("android.view.animation.OvershootInterpolator")
            TypedValue = jclass("android.util.TypedValue")
            OnClickListener = jclass("android.view.View$OnClickListener")
            OnTouchListener = jclass("android.view.View$OnTouchListener")
            Runnable = jclass("java.lang.Runnable")

            decor_view = activity.getWindow().getDecorView()
            root_group = decor_view

            if self.gesture_zone is not None:
                self.gesture_zone.setVisibility(View.GONE)

            dm = activity.getResources().getDisplayMetrics()
            sw = int(dm.widthPixels)
            sh = int(dm.heightPixels)
            density = float(dm.density)

            def dp(val):
                return int(val * density)

            def lerp_rgb(rgb1, rgb2, t_val):
                f = max(0.0, min(1.0, float(t_val)))
                r = int(rgb1[0] + (rgb2[0] - rgb1[0]) * f)
                g = int(rgb1[1] + (rgb2[1] - rgb1[1]) * f)
                b = int(rgb1[2] + (rgb2[2] - rgb1[2]) * f)
                return Color.argb(255, r, g, b)

            neon_palette = [
                (5, 5, 7),
                (0, 119, 145),
                (0, 168, 150),
                (142, 142, 152),
                (255, 255, 255),
            ]
            n_pal = len(neon_palette)

            def get_flow(ph):
                idx = int(ph) % n_pal
                nxt = (idx + 1) % n_pal
                return lerp_rgb(neon_palette[idx], neon_palette[nxt], ph - math.floor(ph))

            smooth_open = OvershootInterpolator(0.8)
            smooth_close = PathInterpolator(0.4, 0.0, 1.0, 1.0)
            smooth_morph = PathInterpolator(0.25, 0.9, 0.3, 1.0)

            menu_overlay = FrameLayout(activity)
            menu_overlay.setClickable(True)
            menu_overlay.setFocusable(True)
            menu_overlay.setFocusableInTouchMode(True)
            menu_overlay.requestFocus()
            menu_bg = GradientDrawable()
            menu_bg.setShape(GradientDrawable.RECTANGLE)
            menu_bg.setOrientation(GradientOrientation.TOP_BOTTOM)
            menu_bg.setColors(self._to_int_arr([_safe_color("#A607131A"), _safe_color("#BF05070B")]))
            menu_overlay.setBackground(menu_bg)
            menu_overlay.setClipChildren(False)
            menu_overlay.setClipToPadding(False)
            menu_overlay.setAlpha(0.0)
            self._add_radial_glow(menu_overlay, activity, dp, sw, sh)

            edge_views = []

            try:
                menu_overlay.setElevation(float(dp(36)))
                menu_overlay.setTranslationZ(float(dp(36)))
            except Exception:
                pass

            sb_h = self._get_status_bar_height(activity, decor_view, dp)
            try:
                nav_h = self._get_navigation_bar_height(activity, dp)
            except Exception:
                nav_h = dp(24)
            safe_top = sb_h + dp(8)
            safe_bot = max(dp(8), nav_h)
            avail_h = max(dp(1), sh - safe_top - safe_bot)
            grid_w = max(dp(1), sw - dp(12))
            gap = dp(6)

            # Адаптивные размеры под 1, 2 окна + выдвижную панель выбора (всё влезает без обрезки!)
            picker_h = min(dp(96), int(avail_h * 0.145))
            top_h = min(dp(186), int(avail_h * 0.265))
            mod_h = min(dp(194), int((avail_h - top_h - picker_h - gap * 3) * 0.49))

            s1_w = min(grid_w - dp(14), dp(320))
            s1_h = dp(246)
            s1_x = (grid_w - s1_w) // 2
            s1_y = (avail_h - s1_h) // 2

            s2_1_w = int(grid_w * 0.63)
            s2_m_w = grid_w - s2_1_w - gap
            s2_m_x = s2_1_w + gap

            bento_stage = FrameLayout(activity)
            stage_lp = FrameLayout.LayoutParams(grid_w, avail_h)
            stage_lp.gravity = Gravity.TOP | Gravity.CENTER_HORIZONTAL
            stage_lp.topMargin = safe_top
            bento_stage.setLayoutParams(stage_lp)
            bento_stage.setClipChildren(False)
            bento_stage.setClipToPadding(False)
            bento_stage.setCameraDistance(float(dp(1400)))

            def _make_neon_box(init_w, init_h, init_x, init_y, corner_dp=19):
                shell = FrameLayout(activity)
                sh_bg = GradientDrawable()
                sh_bg.setShape(GradientDrawable.RECTANGLE)
                sh_bg.setColor(_safe_color("#F409090D"))
                sh_bg.setStroke(dp(1), _safe_color("#262634"))
                sh_bg.setCornerRadius(float(dp(corner_dp)))
                glass_bg = self._make_liquid_glass_bg(dp, corner_dp, False, 14)
                shell.setBackground(glass_bg if glass_bg is not None else sh_bg)
                try:
                    shell.setElevation(float(dp(14)))
                    shell.setOutlineProvider(jclass("android.view.ViewOutlineProvider").BACKGROUND)
                    shell.setOutlineSpotShadowColor(_safe_color("#33007791"))
                    shell.setOutlineAmbientShadowColor(_safe_color("#3300A896"))
                    shell.setClipToOutline(True)
                except Exception:
                    pass
                lp = FrameLayout.LayoutParams(init_w, init_h)
                lp.gravity = Gravity.TOP | Gravity.LEFT
                lp.leftMargin = max(0, init_x)
                lp.topMargin = 0
                shell.setLayoutParams(lp)
                shell.setTranslationY(float(init_y))
                shell.setPadding(dp(2), dp(2), dp(2), dp(2))
                shell.setClickable(True)

                body = LinearLayout(activity)
                body.setOrientation(LinearLayout.VERTICAL)
                b_bg = GradientDrawable()
                b_bg.setShape(GradientDrawable.RECTANGLE)
                b_bg.setColor(_safe_color("#C10D1017"))
                b_bg.setCornerRadius(float(dp(corner_dp - 2)))
                body.setBackground(b_bg)
                body.setLayoutParams(FrameLayout.LayoutParams(-1, -1))
                body.setClipChildren(False)
                body.setClipToPadding(False)
                body.setPadding(dp(13), dp(11), dp(13), dp(11))
                shell.addView(body)
                return shell, sh_bg, body

            # Создаем все 5 блоков (Y-позиция у всех управляется ТОЛЬКО через translationY для идеальной плавности!)
            box1_shell, box1_bg, box1_body = _make_neon_box(s1_w, s1_h, s1_x, s1_y, 20)
            boxM_shell, boxM_bg, boxM_body = _make_neon_box(s2_m_w, top_h, s2_m_x, s1_y, 20)
            boxTR_shell, boxTR_bg, boxTR_body = _make_neon_box(grid_w, mod_h, 0, s1_y + top_h + gap, 20)
            boxAR_shell, boxAR_bg, boxAR_body = _make_neon_box(grid_w, mod_h, 0, s1_y + top_h + gap + mod_h + gap, 20)
            picker_shell, picker_bg, picker_body = _make_neon_box(grid_w - dp(8), picker_h, dp(4), s1_y + top_h + gap, 16)

            for hidden_box in (boxM_shell, boxTR_shell, boxAR_shell, picker_shell):
                hidden_box.setAlpha(0.0)
                hidden_box.setVisibility(View.INVISIBLE)

            menu_state = {
                "alive": True,
                "start_t": time.time(),
                "morph_cur": 0.0,
                "morph_target": 0.0,
                "slot1_mod": None,
                "slot2_pages": [],
                "slot2_idx": 0,
                "picker_slot": None,   # None | 1 | 2 (одновременно только одна панель выбора!)
                "picker_key": None,
                "closing": False
            }

            def _close_menu():
                workspace_close = getattr(self, "_workspace_close_action", None)
                if callable(workspace_close):
                    self._workspace_return_to_bento = False
                    workspace_close()
                if not menu_state["alive"] or menu_state["closing"]:
                    return
                menu_state["closing"] = True
                menu_state["alive"] = False
                try:
                    if bool(self.get_setting("nc_ai_always_listen", False)) and bool(getattr(self, "_ai_app_foreground", False)):
                        self._ai_start_speech(activity, None, always_listen=True)
                    else:
                        self._ai_stop_speech()
                except Exception:
                    pass
                try:
                    self._cancel_neon_spot_layer(neon_spots)
                    animator = menu_state.get("glow_animator")
                    if animator is not None:
                        animator.cancel()

                except Exception:
                    pass

                try:
                    bento_stage.setLayerType(View.LAYER_TYPE_HARDWARE, None)
                except Exception:
                    pass

                self._stop_parallax_controller(parallax_controller)
                try:
                    pulse = modules_card.getTag(0x4E4301)
                    if pulse is not None:
                        pulse.cancel()
                except Exception:
                    pass
                for tile in dashboard_tiles:
                    try:
                        px = float(tile.getX()) + float(tile.getWidth()) * 0.5
                        py = float(tile.getY()) + float(tile.getHeight()) * 0.5
                        dx = (px - float(grid_w) * 0.5) * 1.75
                        dy = (py - float(avail_h) * 0.5) * 1.75
                        tile.animate().scaleX(0.92).scaleY(0.92).alpha(0.0).setDuration(180).setInterpolator(DecelerateInterpolator(1.8)).start()
                    except Exception:
                        pass

                class _RemMenuRun(dynamic_proxy(Runnable)):
                    def run(self_r):
                        try:
                            root_group.removeView(menu_overlay)
                        except Exception:
                            pass
                        self.hub_menu_open = False
                        if getattr(self, "_bento_overlay", None) is menu_overlay:
                            self._bento_overlay = None
                        self._stop_parallax_controller(parallax_controller)
                        if getattr(self, "_bento_close_action", None) is _close_menu:
                            self._bento_close_action = None
                        if self.gesture_zone is not None and not self.onboarding_showing:
                            self.gesture_zone.setVisibility(View.VISIBLE)

                bento_stage.setPivotX(float(grid_w) * 0.5)
                bento_stage.setPivotY(0.0)
                for tile in dashboard_tiles:
                    try:
                        tile.animate().scaleX(0.92).scaleY(0.92).alpha(0.0).setDuration(180).setInterpolator(smooth_close).start()
                    except Exception:
                        pass
                menu_overlay.animate().alpha(0.0).setDuration(200).start()
                menu_overlay.postDelayed(_RemMenuRun(), 205)

            self._bento_close_action = _close_menu

            # ================= ВЫДВИЖНАЯ ПАНЕЛЬ ВЫБОРА (ДЛЯ SELECTOR-ЭЛЕМЕНТОВ) =================
            pk_hdr = LinearLayout(activity)
            pk_hdr.setOrientation(LinearLayout.HORIZONTAL)
            pk_hdr.setGravity(Gravity.CENTER_VERTICAL)

            pk_title_tv = TextView(activity)
            pk_title_tv.setText("Выбор")
            pk_title_tv.setTextColor(_safe_color("#00A896"))
            pk_title_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 13.5)
            pk_title_tv.setTypeface(None, Typeface.BOLD)
            pk_title_tv.setLayoutParams(LinearLayout.LayoutParams(0, -2, 1.0))
            pk_hdr.addView(pk_title_tv)

            pk_close_tv = TextView(activity)
            pk_close_tv.setText("✕")
            pk_close_tv.setTextColor(_safe_color("#8A8A96"))
            pk_close_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 14.5)
            pk_close_tv.setPadding(dp(8), dp(1), dp(2), dp(1))
            pk_hdr.addView(pk_close_tv)
            picker_body.addView(pk_hdr)

            pk_hscroll = HorizontalScrollView(activity)
            pk_hscroll.setHorizontalScrollBarEnabled(False)
            pk_hs_lp = LinearLayout.LayoutParams(-1, 0, 1.0)
            pk_hs_lp.topMargin = dp(6)
            pk_hscroll.setLayoutParams(pk_hs_lp)

            pk_options_row = LinearLayout(activity)
            pk_options_row.setOrientation(LinearLayout.HORIZONTAL)
            pk_options_row.setGravity(Gravity.CENTER_VERTICAL)
            pk_hscroll.addView(pk_options_row)
            picker_body.addView(pk_hscroll)

            # ================= ЕДИНЫЙ РАСЧЕТ ПОЗИЦИЙ ВСЕХ БЛОКОВ =================
            def _recalc_bento_layout():
                has_s1 = menu_state["slot1_mod"] is not None
                has_s2 = len(menu_state["slot2_pages"]) > 0
                pk_slot = menu_state["picker_slot"]  # None, 1, or 2

                toggle_layout_tv.setText("◱" if has_s1 else "◫")

                if not has_s1:
                    menu_state["morph_target"] = 0.0
                    menu_state["picker_slot"] = None
                    menu_state["picker_key"] = None
                    box1_shell.animate().translationY(float(s1_y)).setDuration(320).setInterpolator(smooth_morph).start()
                    for v_hide in (boxM_shell, boxTR_shell, boxAR_shell, picker_shell):
                        if v_hide.getVisibility() == View.VISIBLE:
                            v_hide.animate().alpha(0.0).setDuration(220).start()
                    class _HideAll(dynamic_proxy(Runnable)):
                        def run(self_r):
                            if menu_state["slot1_mod"] is None:
                                for vh in (boxM_shell, boxTR_shell, boxAR_shell, picker_shell):
                                    vh.setVisibility(View.INVISIBLE)
                    menu_overlay.postDelayed(_HideAll(), 230)
                    return

                menu_state["morph_target"] = 1.0

                # Считаем общую высоту активных блоков и центрируем вертикально
                total_h = top_h + gap + mod_h
                if has_s2:
                    total_h += gap + mod_h
                if pk_slot is not None:
                    total_h += gap + picker_h

                y_top = max(0, (avail_h - total_h) // 2)
                y_s1 = y_top + top_h + gap

                if pk_slot == 1:
                    y_pk = y_s1 + mod_h + gap
                    y_s2 = y_pk + picker_h + gap
                else:
                    y_s2 = y_s1 + mod_h + gap
                    y_pk = y_s2 + mod_h + gap

                # 1. Верхняя строка: [1] + [M]
                box1_shell.animate().translationY(float(y_top)).setDuration(340).setInterpolator(smooth_morph).start()
                if boxM_shell.getVisibility() != View.VISIBLE:
                    boxM_shell.setTranslationY(float(y_top))
                    boxM_shell.setVisibility(View.VISIBLE)
                boxM_shell.animate().translationY(float(y_top)).alpha(1.0).setDuration(340).setInterpolator(smooth_morph).start()

                # 2. Слот 1: [TR]
                if boxTR_shell.getVisibility() != View.VISIBLE:
                    boxTR_shell.setTranslationY(float(y_s1 + dp(24)))
                    boxTR_shell.setAlpha(0.0)
                    boxTR_shell.setVisibility(View.VISIBLE)
                boxTR_shell.animate().translationY(float(y_s1)).alpha(1.0).scaleX(1.0).scaleY(1.0).setDuration(350).setInterpolator(smooth_morph).start()

                # 3. Слот 2: [AR]
                if has_s2:
                    if boxAR_shell.getVisibility() != View.VISIBLE:
                        boxAR_shell.setTranslationY(float(y_s1 + dp(10)))
                        boxAR_shell.setAlpha(0.0)
                        boxAR_shell.setVisibility(View.VISIBLE)
                    boxAR_shell.animate().translationY(float(y_s2)).alpha(1.0).scaleX(1.0).scaleY(1.0).setDuration(360).setInterpolator(smooth_open).start()
                else:
                    if boxAR_shell.getVisibility() == View.VISIBLE:
                        boxAR_shell.animate().translationY(float(y_s1)).alpha(0.0).setDuration(240).setInterpolator(smooth_close).start()
                        class _HideS2(dynamic_proxy(Runnable)):
                            def run(self_r):
                                if len(menu_state["slot2_pages"]) == 0:
                                    boxAR_shell.setVisibility(View.INVISIBLE)
                        menu_overlay.postDelayed(_HideS2(), 250)

                # 4. Панель выбора [Picker] (под Слотом 1 или под Слотом 2)
                if pk_slot is not None:
                    start_pk_y = float(y_s1 + mod_h - dp(28)) if pk_slot == 1 else float(y_s2 + mod_h - dp(28))
                    if picker_shell.getVisibility() != View.VISIBLE:
                        picker_shell.setTranslationY(start_pk_y)
                        picker_shell.setAlpha(0.0)
                        picker_shell.setScaleY(0.82)
                        picker_shell.setVisibility(View.VISIBLE)
                    picker_shell.animate().translationY(float(y_pk)).alpha(1.0).scaleY(1.0).setDuration(320).setInterpolator(smooth_open).start()
                else:
                    if picker_shell.getVisibility() == View.VISIBLE:
                        picker_shell.animate().alpha(0.0).scaleY(0.82).setDuration(210).setInterpolator(smooth_close).start()
                        class _HidePk(dynamic_proxy(Runnable)):
                            def run(self_r):
                                if menu_state["picker_slot"] is None:
                                    picker_shell.setVisibility(View.INVISIBLE)
                        menu_overlay.postDelayed(_HidePk(), 220)

            def _close_picker():
                if menu_state["picker_slot"] is not None:
                    menu_state["picker_slot"] = None
                    menu_state["picker_key"] = None
                    _recalc_bento_layout()

            class _ClosePkClick(dynamic_proxy(OnClickListener)):
                def onClick(self_cb, v):
                    _close_picker()

            pk_close_tv.setOnClickListener(_ClosePkClick())

            def _open_selector_picker(slot_num, title_str, s_key, items_arr, val_tv_ref, on_ch_cb):
                # Нельзя открыть два сразу: тап по уже открытому — закрывает его; по другому — переключает
                if menu_state["picker_slot"] == slot_num and menu_state["picker_key"] == s_key:
                    _close_picker()
                    return

                menu_state["picker_slot"] = slot_num
                menu_state["picker_key"] = s_key
                pk_title_tv.setText(f"⚙️ {title_str}")
                pk_options_row.removeAllViews()

                cur_idx = int(self.get_setting(s_key, 0)) if s_key else 0
                if items_arr:
                    cur_idx = cur_idx % len(items_arr)

                for opt_i, opt_label in enumerate(items_arr):
                    is_active = (opt_i == cur_idx)
                    chip = TextView(activity)
                    chip.setText(str(opt_label))
                    chip.setTextColor(Color.WHITE if is_active else _safe_color("#8A8A96"))
                    chip.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.2)
                    chip.setGravity(Gravity.CENTER)
                    chip.setPadding(dp(14), dp(8), dp(14), dp(8))

                    c_bg = GradientDrawable()
                    c_bg.setShape(GradientDrawable.RECTANGLE)
                    if is_active:
                        c_bg.setColor(_safe_color("#007791"))
                        c_bg.setStroke(dp(1.3), _safe_color("#00A896"))
                    else:
                        c_bg.setColor(Color.argb(255, 17, 17, 23))
                        c_bg.setStroke(dp(1), _safe_color("#23232F"))
                    c_bg.setCornerRadius(float(dp(12)))
                    chip.setBackground(c_bg)

                    c_lp = LinearLayout.LayoutParams(-2, -2)
                    c_lp.rightMargin = dp(8)
                    chip.setLayoutParams(c_lp)

                    def _make_opt_click(idx_val=opt_i, txt_val=str(opt_label)):
                        class _OptClick(dynamic_proxy(OnClickListener)):
                            def onClick(self_cb, v):
                                if s_key:
                                    self.set_setting(s_key, idx_val)
                                try:
                                    val_tv_ref.setText(txt_val)
                                except Exception:
                                    pass
                                if on_ch_cb is not None:
                                    try:
                                        on_ch_cb(idx_val)
                                    except Exception:
                                        pass
                                _close_picker()
                        return _OptClick()

                    chip.setOnClickListener(_make_opt_click())
                    pk_options_row.addView(chip)

                _recalc_bento_layout()

            # ================= ШАПКИ И КОНТЕНТ ОКОН МОДУЛЕЙ (SLOT 1 И SLOT 2) =================
            def _build_module_panel_chrome(parent_body, is_second_slot):
                hdr = LinearLayout(activity)
                hdr.setOrientation(LinearLayout.HORIZONTAL)
                hdr.setGravity(Gravity.CENTER_VERTICAL)

                t_tv = TextView(activity)
                t_tv.setText("Модуль")
                t_tv.setTextColor(Color.WHITE)
                t_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 14.0)
                t_tv.setTypeface(None, Typeface.BOLD)
                t_tv.setLayoutParams(LinearLayout.LayoutParams(0, -2, 1.0))
                hdr.addView(t_tv)

                pager_tv = None
                if is_second_slot:
                    pager_tv = TextView(activity)
                    pager_tv.setText("◀ 1/2 ▶")
                    pager_tv.setTextColor(_safe_color("#8A8A96"))
                    pager_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11.0)
                    pager_tv.setPadding(dp(6), dp(2), dp(8), dp(2))
                    pager_tv.setVisibility(View.GONE)
                    hdr.addView(pager_tv)

                close_btn = TextView(activity)
                close_btn.setText("▲ Свернуть")
                close_btn.setTextColor(_safe_color("#00A896"))
                close_btn.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11.7)
                close_btn.setPadding(dp(6), dp(2), dp(2), dp(2))
                hdr.addView(close_btn)
                parent_body.addView(hdr)

                hint_banner = None
                if is_second_slot:
                    hint_banner = TextView(activity)
                    hint_banner.setText("👈 Свайпни влево в этом окне для 3-го модуля")
                    hint_banner.setTextColor(_safe_color("#00A896"))
                    hint_banner.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 10.8)
                    hint_banner.setGravity(Gravity.CENTER)
                    hb_bg = GradientDrawable()
                    hb_bg.setShape(GradientDrawable.RECTANGLE)
                    hb_bg.setColor(Color.argb(90, 0, 119, 145))
                    hb_bg.setStroke(dp(1), _safe_color("#00A896"))
                    hb_bg.setCornerRadius(float(dp(9)))
                    hint_banner.setBackground(hb_bg)
                    hint_banner.setPadding(dp(8), dp(4), dp(8), dp(4))
                    hb_lp = LinearLayout.LayoutParams(-1, -2)
                    hb_lp.topMargin = dp(4)
                    hint_banner.setLayoutParams(hb_lp)
                    hint_banner.setVisibility(View.GONE)
                    parent_body.addView(hint_banner)

                sc = ScrollView(activity)
                sc.setVerticalScrollBarEnabled(False)
                sc_lp = LinearLayout.LayoutParams(-1, 0, 1.0)
                sc_lp.topMargin = dp(5)
                sc.setLayoutParams(sc_lp)
                col = LinearLayout(activity)
                col.setOrientation(LinearLayout.VERTICAL)
                sc.addView(col)
                parent_body.addView(sc)
                return t_tv, close_btn, col, sc, pager_tv, hint_banner

            tr_title_tv, tr_close_tv, tr_content_col, tr_scroll, _, _ = _build_module_panel_chrome(boxTR_body, False)
            ar_title_tv, ar_close_tv, ar_content_col, ar_scroll, ar_pager_tv, ar_hint_banner = _build_module_panel_chrome(boxAR_body, True)

            def _get_filtered_module_items(bento_id):
                meta = BENTO_META.get(bento_id, {})
                cloud_id = meta.get("cloud_id", bento_id)
                mod_obj = self.loaded_modules.get(cloud_id)
                if mod_obj is None or not hasattr(mod_obj, "get_settings_items"):
                    return []

                if bento_id == "friends" and hasattr(mod_obj, "_load_friends"):
                    try:
                        mod_obj._load_friends()
                    except Exception:
                        pass
                elif bento_id == "autoroll" and hasattr(mod_obj, "_load_roll_stats"):
                    try:
                        mod_obj._load_roll_stats()
                    except Exception:
                        pass

                raw_items = mod_obj.get_settings_items()
                if bento_id == "trololo":
                    out = []
                    for it in raw_items:
                        if "Френдлист" in str(getattr(it, "text", "") or ""):
                            break
                        out.append(it)
                    return out
                if bento_id == "friends":
                    out = []
                    in_f = False
                    for it in raw_items:
                        if "Френдлист" in str(getattr(it, "text", "") or ""):
                            in_f = True
                        if in_f:
                            out.append(it)
                    return out
                return raw_items

            def _fill_module_col(bento_id, title_tv_ref, col_ref, slot_num, slide_dir=0):
                meta = BENTO_META.get(bento_id, {})
                cloud_id = meta.get("cloud_id", bento_id)
                title_tv_ref.setText(meta.get("full_name", meta.get("name", bento_id)))
                col_ref.removeAllViews()

                is_locked = meta.get("pro_only", False) and not self._is_pro_activated()
                if is_locked:
                    lock_tv = TextView(activity)
                    lock_tv.setText("🔒 Только PRO\nНажми, чтобы узнать о покупке ключа")
                    lock_tv.setTextColor(_safe_color("#00A896"))
                    lock_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.0)
                    lock_tv.setPadding(dp(4), dp(10), dp(4), dp(6))
                    lock_tv.setClickable(True)
                    class _LockedBuyClick(dynamic_proxy(OnClickListener)):
                        def onClick(self_cb, view):
                            self._open_purchase_chat()
                    lock_tv.setOnClickListener(_LockedBuyClick())
                    col_ref.addView(lock_tv)
                    return

                if not self._is_mod_enabled(cloud_id) or cloud_id not in self.loaded_modules:
                    off_tv = TextView(activity)
                    off_tv.setText("⚪️ Модуль выключен или загружается.\nВключи тумблер Trololo/AutoRoll сверху.")
                    off_tv.setTextColor(_safe_color("#8A8A96"))
                    off_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.0)
                    off_tv.setPadding(dp(4), dp(10), dp(4), dp(6))
                    col_ref.addView(off_tv)
                    return

                raw_items = _get_filtered_module_items(bento_id)

                rendered = 0
                for it in raw_items:
                    cls_n = str(type(it).__name__)
                    it_txt = str(getattr(it, "text", "") or "").strip()
                    if not it_txt or cls_n == "Divider":
                        continue

                    if cls_n == "Header":
                        h_tv = TextView(activity)
                        h_tv.setText(it_txt)
                        h_tv.setTextColor(_safe_color("#00A896"))
                        h_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11.0)
                        h_tv.setPadding(dp(2), dp(4), dp(2), dp(3))
                        col_ref.addView(h_tv)
                        continue

                    row = LinearLayout(activity)
                    row.setOrientation(LinearLayout.HORIZONTAL)
                    row.setGravity(Gravity.CENTER_VERTICAL)
                    r_bg = GradientDrawable()
                    r_bg.setShape(GradientDrawable.RECTANGLE)
                    r_bg.setColor(Color.argb(255, 17, 17, 23))
                    r_bg.setStroke(dp(1), _safe_color("#23232F"))
                    r_bg.setCornerRadius(float(dp(11)))
                    row.setBackground(r_bg)
                    row.setPadding(dp(10), dp(6), dp(10), dp(6))
                    r_lp = LinearLayout.LayoutParams(-1, -2)
                    r_lp.bottomMargin = dp(5)
                    row.setLayoutParams(r_lp)

                    lbl_v = TextView(activity)
                    lbl_v.setText(it_txt)
                    lbl_v.setTextColor(Color.WHITE)
                    lbl_v.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11.8)
                    lbl_v.setLayoutParams(LinearLayout.LayoutParams(0, -2, 1.0))
                    row.addView(lbl_v)

                    if cls_n == "Switch":
                        s_key = getattr(it, "key", None)
                        s_def = bool(getattr(it, "default", False))
                        cur_v = bool(self.get_setting(s_key, s_def)) if s_key else s_def
                        on_ch = getattr(it, "on_change", None)

                        def _make_sub_sw(k=s_key, cb=on_ch):
                            def _on_t(nv):
                                if k:
                                    self.set_setting(k, bool(nv))
                                if cb is not None:
                                    try:
                                        cb(bool(nv))
                                    except Exception:
                                        pass
                                return True
                            return _on_t

                        sw_v, _ = self._create_animated_switch(activity, dp, cur_v, _make_sub_sw())
                        row.addView(sw_v)
                    elif cls_n == "Selector":
                        s_key = getattr(it, "key", None)
                        s_items = list(getattr(it, "items", []) or [])
                        s_def = int(getattr(it, "default", 0))
                        cur_idx = int(self.get_setting(s_key, s_def)) if s_key else s_def
                        if s_items:
                            cur_idx = cur_idx % len(s_items)
                            val_tv = TextView(activity)
                            val_tv.setText(f"{s_items[cur_idx]} ▾")
                            val_tv.setTextColor(_safe_color("#00A896"))
                            val_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11.0)
                            val_tv.setPadding(dp(6), 0, 0, 0)
                            row.addView(val_tv)

                            def _make_sel_click(sl=slot_num, ttl=it_txt, k=s_key, arr=s_items, vtv=val_tv, cb=getattr(it, "on_change", None)):
                                class _SelC(dynamic_proxy(OnClickListener)):
                                    def onClick(self_cb, v):
                                        _open_selector_picker(sl, ttl, k, arr, vtv, cb)
                                return _SelC()

                            row.setOnClickListener(_make_sel_click())
                    else:
                        on_cl = getattr(it, "on_click", None)
                        if on_cl is not None:
                            def _make_txt_click(cb=on_cl, lv=lbl_v):
                                class _TxtC(dynamic_proxy(OnClickListener)):
                                    def onClick(self_cb, v):
                                        try:
                                            cb(lv)
                                        except Exception:
                                            pass
                                return _TxtC()
                            row.setOnClickListener(_make_txt_click())

                    col_ref.addView(row)
                    rendered += 1

                if rendered == 0:
                    ok_tv = TextView(activity)
                    ok_tv.setText("✅ Модуль активен. Используй .trolhelp в чате для команд.")
                    ok_tv.setTextColor(_safe_color("#4F9AA0"))
                    ok_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11.8)
                    col_ref.addView(ok_tv)

                col_ref.setAlpha(0.0)
                if slide_dir != 0:
                    col_ref.setTranslationX(float(dp(36) * slide_dir))
                    col_ref.setTranslationY(0.0)
                    col_ref.animate().alpha(1.0).translationX(0.0).setDuration(240).setInterpolator(smooth_open).start()
                else:
                    col_ref.setTranslationX(0.0)
                    col_ref.setTranslationY(float(dp(10)))
                    col_ref.animate().alpha(1.0).translationY(0.0).setDuration(220).start()

            def _update_slot2_pager_ui():
                cnt = len(menu_state["slot2_pages"])
                if cnt > 1:
                    ar_pager_tv.setText(f"◀ {menu_state['slot2_idx'] + 1}/{cnt} ▶")
                    ar_pager_tv.setVisibility(View.VISIBLE)
                else:
                    ar_pager_tv.setVisibility(View.GONE)
                    ar_hint_banner.setVisibility(View.GONE)

            def _flip_slot2_page(delta):
                pages = menu_state["slot2_pages"]
                if len(pages) < 2:
                    return
                menu_state["slot2_idx"] = (menu_state["slot2_idx"] + delta) % len(pages)
                ar_hint_banner.setVisibility(View.GONE)
                if menu_state["picker_slot"] == 2:
                    _close_picker()
                _update_slot2_pager_ui()
                _fill_module_col(pages[menu_state["slot2_idx"]], ar_title_tv, ar_content_col, 2, slide_dir=(1 if delta > 0 else -1))

            # Свайп влево/вправо в нижнем окне (Slot 2) для перелистывания между 2-м и 3-м модулем
            sw_s2 = {"sx": 0.0, "sy": 0.0, "swiped": False}

            class _Slot2SwipeListener(dynamic_proxy(OnTouchListener)):
                def onTouch(self_cb, v, ev):
                    try:
                        if len(menu_state["slot2_pages"]) < 2:
                            return False
                        act_m = int(ev.getActionMasked())
                        if act_m == MotionEvent.ACTION_DOWN:
                            sw_s2["sx"] = float(ev.getRawX())
                            sw_s2["sy"] = float(ev.getRawY())
                            sw_s2["swiped"] = False
                            return False
                        elif act_m == MotionEvent.ACTION_MOVE:
                            if sw_s2["swiped"]:
                                return True
                            dx = float(ev.getRawX()) - sw_s2["sx"]
                            dy = float(ev.getRawY()) - sw_s2["sy"]
                            if abs(dx) > float(dp(44)) and abs(dx) > abs(dy) * 1.35:
                                sw_s2["swiped"] = True
                                _flip_slot2_page(1 if dx < 0 else -1)
                                return True
                            return False
                    except Exception:
                        pass
                    return False

            ar_scroll.setOnTouchListener(_Slot2SwipeListener())

            class _PagerTapClick(dynamic_proxy(OnClickListener)):
                def onClick(self_cb, v):
                    _flip_slot2_page(1)

            ar_pager_tv.setOnClickListener(_PagerTapClick())

            # Закрытие Slot 1 (Trololo и др.): если открыт Slot 2, он переезжает наверх в Slot 1!
            class _CloseSlot1Click(dynamic_proxy(OnClickListener)):
                def onClick(self_cb, v):
                    menu_state["picker_slot"] = None
                    menu_state["picker_key"] = None
                    if len(menu_state["slot2_pages"]) > 0:
                        promoted = menu_state["slot2_pages"].pop(menu_state["slot2_idx"])
                        menu_state["slot1_mod"] = promoted
                        _fill_module_col(promoted, tr_title_tv, tr_content_col, 1)
                        if len(menu_state["slot2_pages"]) > 0:
                            menu_state["slot2_idx"] = 0
                            _fill_module_col(menu_state["slot2_pages"][0], ar_title_tv, ar_content_col, 2)
                        _update_slot2_pager_ui()
                    else:
                        menu_state["slot1_mod"] = None
                    _recalc_bento_layout()

            class _CloseSlot2Click(dynamic_proxy(OnClickListener)):
                def onClick(self_cb, v):
                    if menu_state["picker_slot"] == 2:
                        menu_state["picker_slot"] = None
                        menu_state["picker_key"] = None
                    if len(menu_state["slot2_pages"]) > 0:
                        menu_state["slot2_pages"].pop(menu_state["slot2_idx"])
                        if len(menu_state["slot2_pages"]) > 0:
                            menu_state["slot2_idx"] = 0
                            _fill_module_col(menu_state["slot2_pages"][0], ar_title_tv, ar_content_col, 2)
                    _update_slot2_pager_ui()
                    _recalc_bento_layout()

            tr_close_tv.setOnClickListener(_CloseSlot1Click())
            ar_close_tv.setOnClickListener(_CloseSlot2Click())

            def _open_module_smart(bento_id):
                # 1. Если Slot 1 пуст -> открываем в Slot 1
                if menu_state["slot1_mod"] is None:
                    menu_state["slot1_mod"] = bento_id
                    _fill_module_col(bento_id, tr_title_tv, tr_content_col, 1)
                    _recalc_bento_layout()
                    return

                # 2. Если уже открыт в Slot 1 -> обновляем
                if menu_state["slot1_mod"] == bento_id:
                    _fill_module_col(bento_id, tr_title_tv, tr_content_col, 1)
                    return

                # 3. Если Slot 2 пуст -> открываем в Slot 2 (State 3)
                if len(menu_state["slot2_pages"]) == 0:
                    menu_state["slot2_pages"] = [bento_id]
                    menu_state["slot2_idx"] = 0
                    _update_slot2_pager_ui()
                    _fill_module_col(bento_id, ar_title_tv, ar_content_col, 2)
                    _recalc_bento_layout()
                    return

                # 4. Если уже есть в Slot 2 -> показываем его или напоминаем про перелистывание
                if bento_id in menu_state["slot2_pages"]:
                    idx_found = menu_state["slot2_pages"].index(bento_id)
                    if idx_found != menu_state["slot2_idx"]:
                        ar_hint_banner.setText(f"👈 Свайпни в этом окне, чтобы открыть «{BENTO_META[bento_id]['name']}»")
                        ar_hint_banner.setVisibility(View.VISIBLE)
                        ar_hint_banner.setAlpha(0.0)
                        ar_hint_banner.animate().alpha(1.0).setDuration(220).start()
                    else:
                        _fill_module_col(bento_id, ar_title_tv, ar_content_col, 2)
                    return

                # 5. ОТКРЫТ 3-Й МОДУЛЬ! Добавляем его в ближайшее окно (Slot 2) и показываем подсказку перелистывания!
                menu_state["slot2_pages"].append(bento_id)
                _update_slot2_pager_ui()
                ar_hint_banner.setText(f"👈 Перелистни в этом окне, чтобы открыть «{BENTO_META[bento_id]['name']}»")
                ar_hint_banner.setVisibility(View.VISIBLE)
                ar_hint_banner.setAlpha(0.0)
                ar_hint_banner.animate().alpha(1.0).setDuration(240).start()
                boxAR_shell.animate().translationX(-float(dp(10))).setDuration(110).start()

                class _BounceBackS2(dynamic_proxy(Runnable)):
                    def run(self_r):
                        boxAR_shell.animate().translationX(0.0).setDuration(160).start()

                menu_overlay.postDelayed(_BounceBackS2(), 115)

            # ================= НАПОЛНЕНИЕ БЛОКА [1] (nullcore v3.8.0 + 3 МОДУЛЯ) =================
            b1_header = LinearLayout(activity)
            b1_header.setOrientation(LinearLayout.HORIZONTAL)
            b1_header.setGravity(Gravity.CENTER_VERTICAL)

            b1_title = TextView(activity)
            b1_title.setText(f"nullcore  ·  v{__version__}")
            b1_title.setTypeface(Typeface.MONOSPACE, Typeface.BOLD)
            b1_title.setTextColor(Color.WHITE)
            b1_title.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.8)
            b1_title.setLayoutParams(LinearLayout.LayoutParams(0, -2, 1.0))
            b1_header.addView(b1_title)

            workspace_tv = TextView(activity)
            workspace_tv.setText("Workspace")
            workspace_tv.setTextColor(_safe_color("#00A896"))
            workspace_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 10.5)
            workspace_tv.setPadding(dp(4), dp(3), dp(4), dp(3))
            class _WorkspaceClick(dynamic_proxy(OnClickListener)):
                def onClick(self_cb, view):
                    self._open_module_workspace()
            workspace_tv.setOnClickListener(_WorkspaceClick())
            b1_header.addView(workspace_tv)

            toggle_layout_tv = TextView(activity)
            toggle_layout_tv.setText("◫")
            toggle_layout_tv.setTextColor(_safe_color("#8A8A96"))
            toggle_layout_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15.0)
            toggle_layout_tv.setPadding(dp(6), dp(2), dp(5), dp(2))
            b1_header.addView(toggle_layout_tv)

            close_tv = TextView(activity)
            close_tv.setText("✕")
            close_tv.setTextColor(_safe_color("#00A896"))
            close_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15.0)
            close_tv.setPadding(dp(5), dp(2), dp(2), dp(2))
            b1_header.addView(close_tv)
            box1_body.addView(b1_header)

            b1_sub_row = LinearLayout(activity)
            b1_sub_row.setOrientation(LinearLayout.HORIZONTAL)
            b1_sub_row.setGravity(Gravity.CENTER_VERTICAL)
            b1_sub_row.setPadding(0, dp(1), 0, dp(5))
            if int(self._get_my_id()) == 8180485366:
                owner_badge = TextView(activity)
                owner_badge.setText("OWNER")
                owner_badge.setTextColor(Color.WHITE)
                owner_badge.setTypeface(Typeface.MONOSPACE, Typeface.BOLD)
                owner_badge.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 9.0)
                owner_badge.setGravity(Gravity.CENTER)
                owner_badge.setPadding(dp(7), dp(2), dp(7), dp(2))
                owner_badge_bg = GradientDrawable()
                owner_badge_bg.setShape(GradientDrawable.RECTANGLE)
                owner_badge_bg.setOrientation(GradientOrientation.LEFT_RIGHT)
                owner_badge_bg.setColors(self._to_int_arr([_safe_color("#FF2A5F"), _safe_color("#9D4EDD"), _safe_color("#7C3AED")]))
                owner_badge_bg.setCornerRadius(float(dp(9)))
                owner_badge.setBackground(owner_badge_bg)
                owner_badge_lp = LinearLayout.LayoutParams(-2, -2)
                owner_badge_lp.rightMargin = dp(7)
                b1_sub_row.addView(owner_badge, owner_badge_lp)
            b1_sub = TextView(activity)
            b1_sub.setTextColor(_safe_color("#8A8A96"))
            b1_sub.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 9.8)
            b1_sub.setText("• Тап по модулям открывает окна" if int(self._get_my_id()) == 8180485366 else (("PRO 💎" if self._is_pro_activated() else "LITE ⚡") + " • Тап по модулям открывает окна"))
            b1_sub_row.addView(b1_sub, LinearLayout.LayoutParams(-2, -2))
            box1_body.addView(b1_sub_row)

            b1_scroll = ScrollView(activity)
            b1_scroll.setVerticalScrollBarEnabled(False)
            b1_list = LinearLayout(activity)
            b1_list.setOrientation(LinearLayout.VERTICAL)

            mod_card_bgs = {}
            for m_meta in BENTO_MODULES:
                b_id = m_meta["id"]
                c_id = m_meta["cloud_id"]

                m_row = LinearLayout(activity)
                m_row.setOrientation(LinearLayout.HORIZONTAL)
                m_row.setGravity(Gravity.CENTER_VERTICAL)
                m_bg = GradientDrawable()
                m_bg.setShape(GradientDrawable.RECTANGLE)
                m_bg.setColor(_safe_color("#23232F"))
                m_bg.setStroke(dp(1), _safe_color("#23232F"))
                m_bg.setCornerRadius(float(dp(12)))
                m_row.setBackground(m_bg)
                m_row.setPadding(dp(9), dp(6), dp(7), dp(6))
                m_lp = LinearLayout.LayoutParams(-1, -2)
                m_lp.bottomMargin = dp(5)
                m_row.setLayoutParams(m_lp)
                mod_card_bgs[b_id] = m_bg

                m_lbl = TextView(activity)
                m_lbl.setText(m_meta["name"])
                m_lbl.setTextColor(Color.WHITE)
                m_lbl.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.2)
                m_lbl.setLayoutParams(LinearLayout.LayoutParams(0, -2, 1.0))
                m_row.addView(m_lbl)

                if m_meta["has_switch"]:
                    is_on = self._is_mod_enabled(c_id)

                    def _make_mod_switch_cb(b_key=b_id, cl_key=c_id):
                        def _on_sw(new_state):
                            if CLOUD_REGISTRY[cl_key].get("pro_only") and not self._is_pro_activated():
                                self._toast("🔒 Доступно только в PRO-версии!", error=True)
                                _open_module_smart(b_key)
                                return False
                            self._on_toggle_module(new_state, cl_key)
                            _open_module_smart(b_key)
                            return True
                        return _on_sw

                    sw_view, _ = self._create_animated_switch(activity, dp, is_on, _make_mod_switch_cb())
                    m_row.addView(sw_view)
                else:
                    arr_tv = TextView(activity)
                    arr_tv.setText("Открыть ➔")
                    arr_tv.setTextColor(_safe_color("#00A896"))
                    arr_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 10.5)
                    arr_tv.setPadding(dp(6), dp(2), dp(2), dp(2))
                    m_row.addView(arr_tv)

                def _make_row_click(b_key=b_id):
                    class _RowC(dynamic_proxy(OnClickListener)):
                        def onClick(self_cb, v):
                            self._open_module_workspace(b_key)
                    return _RowC()

                m_row.setOnClickListener(_make_row_click())
                b1_list.addView(m_row)

            b1_scroll.addView(b1_list)
            box1_body.addView(b1_scroll)

            # ================= НАПОЛНЕНИЕ БЛОКА [M] (MISC) =================
            m_title_tv = TextView(activity)
            m_title_tv.setText("MISC")
            m_title_tv.setTypeface(Typeface.MONOSPACE, Typeface.BOLD)
            m_title_tv.setTextColor(_safe_color("#00A896"))
            m_title_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11.2)
            m_title_tv.setGravity(Gravity.CENTER)
            m_title_tv.setPadding(0, 0, 0, dp(4))
            boxM_body.addView(m_title_tv)

            misc_btn_bgs = []

            def _add_misc_btn(text_str, primary, fn):
                b = TextView(activity)
                b.setText(text_str)
                b.setTextColor(Color.WHITE if primary else _safe_color("#8A8A96"))
                b.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 10.8)
                b.setGravity(Gravity.CENTER)
                b_bg = GradientDrawable()
                b_bg.setShape(GradientDrawable.RECTANGLE)
                if primary:
                    b_bg.setOrientation(GradientOrientation.LEFT_RIGHT)
                    b_bg.setColors(self._to_int_arr([_safe_color("#00A896"), _safe_color("#007791")]))
                    misc_btn_bgs.append(b_bg)
                else:
                    b_bg.setColor(Color.argb(255, 17, 17, 23))
                    b_bg.setStroke(dp(1), _safe_color("#23232F"))
                b_bg.setCornerRadius(float(dp(10)))
                b.setBackground(b_bg)
                blp = LinearLayout.LayoutParams(-1, 0, 1.0)
                blp.bottomMargin = dp(4)
                b.setLayoutParams(blp)

                class _MC(dynamic_proxy(OnClickListener)):
                    def onClick(self_cb, v):
                        fn(v)

                b.setOnClickListener(_MC())
                self._attach_spring_touch(b)
                boxM_body.addView(b)

            _add_misc_btn("🔒 Шифр", True, lambda _v: self._export_encrypted_bundle(0))
            _add_misc_btn("🔄 Обнова", False, lambda v: self._sync_all_modules(v))

            def _run_anim_again(_v):
                _close_menu()
                self._reset_onboarding_wizard()

            _add_misc_btn("✨ Анимка", False, _run_anim_again)
            _add_misc_btn("📣 Объявление", False, lambda _v: self._show_cloud_notice())
            if int(self._get_my_id()) == 8180485366:
                _add_misc_btn("👑 Admin Panel", True, lambda _v: self._open_admin_panel())
            _add_misc_btn("💎 Купить PRO", True, lambda _v: self._open_purchase_chat(self._promo_discount_label()))

            dashboard = LinearLayout(activity)
            dashboard.setOrientation(LinearLayout.VERTICAL)
            dashboard.setPadding(0, dp(6), 0, dp(2))
            dashboard.setClipChildren(False)
            dashboard.setClipToPadding(False)
            dashboard.setLayoutParams(FrameLayout.LayoutParams(-1, -1))
            neon_spots = self._create_neon_spot_layer(activity, dp, -1, -1)
            if neon_spots is not None:
                bento_stage.addView(neon_spots, FrameLayout.LayoutParams(-1, -1))
            bento_stage.addView(dashboard, FrameLayout.LayoutParams(-1, -1))
            if neon_spots is not None:
                dashboard.bringToFront()
            dashboard_tiles = []
            parallax_controller = None

            def _dash_text(value):
                label = TextView(activity)
                label.setText(str(value))
                label.setTextColor(_safe_color("#8A8A96"))
                label.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 10.5)
                label.setPadding(0, dp(2), 0, dp(2))
                return label

            def _dash_shape(fill, stroke="#23232F", radius=14):
                bg = GradientDrawable()
                bg.setShape(GradientDrawable.RECTANGLE)
                bg.setColor(_safe_color(fill))
                bg.setStroke(dp(1), _safe_color(stroke))
                bg.setCornerRadius(float(dp(radius)))
                return bg

            def _dash_card(title_text, subtitle_text=""):
                shell = LinearLayout(activity)
                shell.setOrientation(LinearLayout.VERTICAL)
                shell.setPadding(dp(12), dp(11), dp(12), dp(11))
                glass_bg = self._make_liquid_glass_bg(dp, 14, False, 14)
                shell.setBackground(glass_bg if glass_bg is not None else _dash_shape("#111117", "#262634", 14))
                try:
                    self._apply_neon_card_style(shell, dp, 14)
                except Exception:
                    pass
                heading = TextView(activity)
                heading.setText(title_text)
                if title_text == "nullcore v5.1":
                    heading.setTextColor(_safe_color("#D9FFF8"))
                    try:
                        heading.setShadowLayer(float(dp(9)), 0.0, 0.0, _safe_color("#6600D2B8"))
                    except Exception:
                        pass
                else:
                    heading.setTextColor(Color.WHITE)
                heading.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15.3)
                heading.setTypeface(None, Typeface.BOLD)
                shell.addView(heading)
                if subtitle_text:
                    sub = TextView(activity)
                    sub.setText(subtitle_text)
                    sub.setTextColor(_safe_color("#8A8A96"))
                    sub.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 9.5)
                    sub.setPadding(0, dp(2), 0, dp(3))
                    shell.addView(sub)
                dashboard_tiles.append(shell)
                self._post_glass_sheen(shell, 280)
                return shell

            def _dash_row(left, right, height_dp):
                row = LinearLayout(activity)
                row.setOrientation(LinearLayout.HORIZONTAL)
                row.setGravity(Gravity.TOP)
                row.setClipChildren(False)
                row.setClipToPadding(False)
                lp = LinearLayout.LayoutParams(-1, 0, 1.0)
                lp.bottomMargin = dp(8)
                dashboard.addView(row, lp)
                for index, card in enumerate((left, right)):
                    child_lp = LinearLayout.LayoutParams(0, -1, 1.0)
                    if index == 0:
                        child_lp.rightMargin = dp(3)
                    else:
                        child_lp.leftMargin = dp(3)
                    row.addView(card, child_lp)

            def _dash_action(parent, label, action, primary=False):
                button = TextView(activity)
                button.setText(label)
                button.setTextColor(Color.WHITE if primary else _safe_color("#8A8A96"))
                button.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 13.0)
                button.setGravity(Gravity.CENTER)
                button.setPadding(dp(6), dp(6), dp(6), dp(6))
                button.setBackground(_dash_shape("#171720" if primary else "#111117", "#23232F", 10))
                lp = LinearLayout.LayoutParams(-1, -2)
                lp.bottomMargin = dp(4)
                parent.addView(button, lp)
                class DashAction(dynamic_proxy(OnClickListener)):
                    def onClick(self_cb, view):
                        action()
                button.setOnClickListener(DashAction())
                self._attach_spring_touch(button)
                return button

            # 1. Tools.
            tools_card = _dash_card("ИНСТРУМЕНТЫ")
            _dash_action(tools_card, "🔐  Шифр / Криптер", lambda: self._export_encrypted_bundle(0), True)
            _dash_action(tools_card, "↻  Обновление модулей (OTA)", lambda: self._sync_all_modules())
            _dash_action(tools_card, "⚙  Настройки ядра", lambda: self._open_core_settings_dialog(activity))
            try:
                owner_user = int(self._get_my_id()) == 8180485366
            except Exception:
                owner_user = False
            admin_module = None
            for loaded_id, loaded_obj in list(self.loaded_modules.items()):
                marker = " ".join((str(loaded_id), str(getattr(loaded_obj, "__name__", "")), str(getattr(loaded_obj, "plugin_id", "")), type(loaded_obj).__name__)).lower()
                if "nullcore-admin" in marker or "nullcore_admin" in marker:
                    admin_module = loaded_obj
                    break
            if owner_user or admin_module is not None:
                def _admin_action():
                    if owner_user:
                        self._open_admin_panel()
                        return
                    for method in ("open_admin_panel", "open_panel", "show_admin_panel"):
                        callback = getattr(admin_module, method, None)
                        if callable(callback):
                            callback()
                            return
                    self._toast("Откройте настройки nullcore-admin для панели управления")
                _dash_action(tools_card, "👑  Admin", _admin_action, True)

            # 2. Compact module toggles and tier badge.
            tier = "OWNER" if owner_user else ("PRO" if self._is_pro_activated() else "LITE")
            modules_card = _dash_card("МОДУЛИ")
            modules_bg = modules_card.getBackground()
            modules_pulse = self._attach_breathing_stroke(modules_card, modules_bg, dp, 2400)
            modules_card.setClipChildren(False)
            modules_card.setClipToPadding(False)
            tier_badge = TextView(activity)
            tier_badge.setText(tier)
            tier_badge.setTextColor(Color.WHITE)
            tier_badge.setTypeface(Typeface.MONOSPACE, Typeface.BOLD)
            tier_badge.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 8.5)
            tier_badge.setGravity(Gravity.CENTER)
            tier_badge.setPadding(dp(8), dp(3), dp(8), dp(3))
            tier_bg = GradientDrawable()
            tier_bg.setShape(GradientDrawable.RECTANGLE)
            if tier == "OWNER":
                tier_bg.setOrientation(GradientOrientation.LEFT_RIGHT)
                tier_bg.setColors(self._to_int_arr([_safe_color("#FF2A5F"), _safe_color("#9D4EDD"), _safe_color("#7C3AED")]))
            else:
                tier_bg.setColor(_safe_color("#007791" if tier == "PRO" else "#171720"))
            tier_bg.setCornerRadius(float(dp(9)))
            tier_badge.setBackground(tier_bg)
            if tier == "OWNER":
                tier_badge.setLayerType(View.LAYER_TYPE_HARDWARE, None)
                tier_badge.animate().alpha(0.88).setDuration(260).withLayer().start()
            tier_lp = LinearLayout.LayoutParams(-2, -2)
            tier_lp.topMargin = dp(3)
            tier_lp.bottomMargin = dp(3)
            modules_card.addView(tier_badge, tier_lp)
            module_scroll = ScrollView(activity)
            module_scroll.setVerticalScrollBarEnabled(False)
            module_col = LinearLayout(activity)
            module_col.setOrientation(LinearLayout.VERTICAL)
            module_scroll.addView(module_col)
            modules_card.addView(module_scroll, LinearLayout.LayoutParams(-1, 0, 1.0))
            for module_meta in BENTO_MODULES:
                module_id = str(module_meta.get("id", ""))
                cloud_id = str(module_meta.get("cloud_id", module_id))
                module_row = LinearLayout(activity)
                module_row.setOrientation(LinearLayout.HORIZONTAL)
                module_row.setGravity(Gravity.CENTER_VERTICAL)
                module_row.setPadding(dp(3), dp(4), dp(3), dp(4))
                module_label = TextView(activity)
                module_label.setText(str(module_meta.get("name", module_id)))
                module_label.setTextColor(Color.WHITE)
                module_label.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11.1)
                module_label.setLayoutParams(LinearLayout.LayoutParams(0, -2, 1.0))
                module_row.addView(module_label)
                if module_meta.get("has_switch"):
                    def _make_dash_toggle(cloud=cloud_id):
                        def _toggle(value):
                            meta = CLOUD_REGISTRY.get(cloud, {})
                            if meta.get("pro_only") and not self._is_pro_activated():
                                self._toast("🔒 Доступно только в PRO-версии", error=True)
                                return False
                            self._on_toggle_module(value, cloud)
                            return True
                        return _toggle
                    sw, _apply = self._create_animated_switch(activity, dp, self._is_mod_enabled(cloud_id), _make_dash_toggle())
                    module_row.addView(sw)
                else:
                    open_text = TextView(activity)
                    open_text.setText("ОТКРЫТЬ")
                    open_text.setTextColor(_safe_color("#00A896"))
                    open_text.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 8.0)
                    module_row.addView(open_text)
                def _make_module_open(mid=module_id):
                    class OpenModule(dynamic_proxy(OnClickListener)):
                        def onClick(self_cb, view):
                            self._open_module_workspace(mid)
                    return OpenModule()
                module_row.setOnClickListener(_make_module_open())
                module_col.addView(module_row)
            layout_scale = max(0.92, min(1.08, (float(avail_h) / density) / 600.0))
            _dash_row(tools_card, modules_card, int(258 * layout_scale))

            # 3. Wide version, Worker health and global announcement.
            status_card = _dash_card("nullcore v5.1")
            status_bg = self._make_liquid_glass_bg(dp, 14, True, 12)
            if status_bg is not None:
                status_card.setBackground(status_bg)

            connection = TextView(activity)
            connection.setText("◌  API • Синхронизация...")
            connection.setTextColor(_safe_color("#8A8A96"))
            connection.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 10.0)
            status_card.addView(connection)
            announcement = str(self.get_setting("nc_global_announcement", "") or self.get_setting("nc_global_banner", "") or "").strip()
            banner = TextView(activity)
            banner.setText(("📣  " + announcement) if announcement else "📣  Объявлений пока нет")
            banner.setTextColor(Color.WHITE)
            banner.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 10.5)
            banner.setMaxLines(2)
            banner.setPadding(0, dp(5), 0, 0)
            status_card.addView(banner)
            self._bento_announcement_view = banner
            self._bento_connection_view = connection
            status_lp = LinearLayout.LayoutParams(-1, 0, 1.0)
            status_lp.bottomMargin = dp(7)
            dashboard.addView(status_card, status_lp)
            def _ping_worker():
                endpoint = str(self._worker_url() or "").rstrip("/")
                if not endpoint.startswith("https://"):
                    result = ("◌  API • Синхронизация...", "#8A8A96")
                else:
                    try:
                        request = urllib.request.Request(endpoint + "/health", headers={"Accept": "application/json"})
                        with urllib.request.urlopen(request, timeout=5) as response:
                            ok = 200 <= int(response.getcode()) < 400
                        result = (("●  API • Online", "#00D2B8") if ok else ("◌  API • Синхронизация...", "#8A8A96"))
                    except Exception:
                        result = ("◌  API • Синхронизация...", "#8A8A96")
                def _update_ping():
                    connection.setText(result[0])
                    connection.setTextColor(_safe_color(result[1]))
                try:
                    client_utils.run_on_ui_thread(_update_ping)
                except Exception:
                    _update_ping()
            threading.Thread(target=_ping_worker, daemon=True).start()

            # 4. Profile, remaining subscription and quick activation.
            profile = _dash_card("ПРОФИЛЬ")
            try:
                account_id = int(self._get_my_id())
            except Exception:
                account_id = 0
            if owner_user:
                profile.addView(_dash_text("Статус: OWNER • Безлимит"))
            else:
                profile.addView(_dash_text("Тариф  " + ("PRO" if self._is_pro_activated() else "LITE")))
            expiry = 0
            try:
                expiry = int(self._expiry_seconds(self.get_setting("nc_license_expires_at", 0)))
            except Exception:
                pass
            days_left = max(0, (expiry - int(time.time()) + 86399) // 86400) if expiry else 0
            if not owner_user:
                profile.addView(_dash_text("Осталось  " + (str(days_left) + " дн." if expiry else ("Без срока" if self._is_pro_activated() else "—"))))
            def _quick_activate():
                try:
                    Builder = jclass("org.telegram.ui.ActionBar.AlertDialog$Builder")
                    Edit = jclass("android.widget.EditText")
                    Button = jclass("org.telegram.ui.ActionBar.AlertDialog$OnButtonClickListener")
                    field = Edit(activity)
                    field.setSingleLine(True)
                    field.setHint("PRO-ключ")
                    class ActivateKey(dynamic_proxy(Button)):
                        def onClick(self_cb, dialog, which):
                            value = str(field.getText()).strip()
                            if value:
                                self._activate_license_remote(value, "", lambda: self._toast("💎 PRO активирован"))
                            else:
                                self._toast("Введите ключ", error=True)
                    Builder(activity).setTitle("Активация PRO").setView(field).setPositiveButton("Активировать", ActivateKey()).setNegativeButton("Отмена", None).show()
                except Exception as exc:
                    self._toast("Не удалось открыть активацию: " + str(exc), error=True)
            if not owner_user:
                _dash_action(profile, "🔑  Активировать ключ", _quick_activate, True)

            # 5. NullToast, swipe sensitivity and core source.
            behavior = _dash_card("УВЕДОМЛЕНИЯ И ПОВЕДЕНИЕ")
            behavior_row = LinearLayout(activity)
            behavior_row.setOrientation(LinearLayout.HORIZONTAL)
            behavior_row.setGravity(Gravity.CENTER_VERTICAL)
            behavior_label = _dash_text("NullToast")
            behavior_label.setLayoutParams(LinearLayout.LayoutParams(0, -2, 1.0))
            behavior_row.addView(behavior_label)
            toast_switch, _toast_apply = self._create_animated_switch(activity, dp, bool(self.get_setting("nc_nulltoast_enabled", True)), lambda value: (self.set_setting("nc_nulltoast_enabled", bool(value)) or True))
            behavior_row.addView(toast_switch)
            behavior.addView(behavior_row)
            sensitivity = TextView(activity)
            def _refresh_sensitivity():
                value = max(0, min(2, int(self.get_setting("nc_swipe_sensitivity", 1) or 1)))
                sensitivity.setText("Свайп  ·  " + ("мягкий" if value == 2 else ("точный" if value == 0 else "обычный")))
            sensitivity.setTextColor(_safe_color("#00A896"))
            sensitivity.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 10.0)
            sensitivity.setPadding(0, dp(7), 0, dp(5))
            _refresh_sensitivity()
            class SensitivityClick(dynamic_proxy(OnClickListener)):
                def onClick(self_cb, view):
                    value = (int(self.get_setting("nc_swipe_sensitivity", 1) or 1) + 1) % 3
                    self.set_setting("nc_swipe_sensitivity", value)
                    _refresh_sensitivity()
            sensitivity.setOnClickListener(SensitivityClick())
            self._attach_spring_touch(sensitivity)
            behavior.addView(sensitivity)
            source = TextView(activity)
            source.setText("Источник  ·  " + ("Local Dev" if int(self.get_setting("nc_core_source_mode", 0) or 0) == 1 else "GitHub"))
            source.setTextColor(_safe_color("#8A8A96"))
            source.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 9.5)
            class SourceClick(dynamic_proxy(OnClickListener)):
                def onClick(self_cb, view):
                    value = 0 if int(self.get_setting("nc_core_source_mode", 0) or 0) == 1 else 1
                    self._set_core_source_mode(value)
                    source.setText("Источник  ·  " + ("Local Dev" if value else "GitHub"))
            source.setOnClickListener(SourceClick())
            self._attach_spring_touch(source)
            behavior.addView(source)

            # 6. Liquid Glass AI assistant card.
            promo = _dash_card("ИИ-АССИСТЕНТ")
            promo_bg = self._make_liquid_glass_bg(dp, 16, True, 18)
            if promo_bg is not None:
                promo.setBackground(promo_bg)
            promo.setClipChildren(False)
            promo.setClipToPadding(False)
            try:
                promo.setOutlineSpotShadowColor(_safe_color("#6600D2B8"))
                promo.setElevation(float(dp(8)))
            except Exception:
                pass
            ai_name = self._ai_name() if hasattr(self, "_ai_name") else "Володя"
            ai_tier, ai_limit = self._ai_tier_quota() if hasattr(self, "_ai_tier_quota") else (("PRO" if self._is_pro_activated() else "LITE"), 50)
            ai_title = _dash_text("●  " + ai_name + "  ·  онлайн")
            ai_title.setTextColor(_safe_color("#8DF8ED"))
            promo.addView(ai_title)
            ai_used = self._ai_used_today() if hasattr(self, "_ai_used_today") else 0
            quota_text = "OWNER • ∞" if ai_tier == "OWNER" else (ai_tier + " • " + str(ai_used) + "/" + str(ai_limit) if ai_tier != "LITE" else "Доступно в PRO/ULTRA")
            quota = _dash_text(quota_text)
            quota.setTextColor(_safe_color("#C5C6D0"))
            promo.addView(quota)
            ai_actions = LinearLayout(activity)
            ai_actions.setOrientation(LinearLayout.HORIZONTAL)
            ai_actions.setGravity(Gravity.CENTER_VERTICAL)
            def _ai_button(label, callback):
                button = TextView(activity)
                button.setText(label)
                button.setTextColor(Color.WHITE)
                button.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 10.0)
                button.setGravity(Gravity.CENTER)
                button.setSingleLine(True)
                button.setMaxLines(1)
                button.setPadding(dp(5), dp(3), dp(5), dp(3))
                glass = self._make_liquid_glass_bg(dp, 12, False, 10)
                if glass is not None: button.setBackground(glass)
                class AIButtonClick(dynamic_proxy(OnClickListener)):
                    def onClick(self_cb, view):
                        callback()
                button.setOnClickListener(AIButtonClick())
                try: self._attach_liquid_press(button)
                except Exception: self._attach_spring_touch(button)
                lp = LinearLayout.LayoutParams(0, dp(30), 1.0)
                lp.rightMargin = dp(5)
                ai_actions.addView(button, lp)
            _ai_button("✨ Чат", lambda: self._ai_open_chat(activity))
            _ai_button("✂️ Экран", lambda: self._ai_select_screen(activity))
            promo.addView(ai_actions)
            always_listen_button = TextView(activity)
            def _refresh_always_listen_button():
                is_listening = bool(self.get_setting("nc_ai_always_listen", False))
                always_listen_button.setText("🎙 Всегда слушать: " + ("ВКЛ" if is_listening else "ВЫКЛ"))
                always_listen_button.setTextColor(_safe_color("#D9FFF8" if is_listening else "#C5C6D0"))
            always_listen_button.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11.0)
            always_listen_button.setGravity(Gravity.CENTER)
            always_listen_button.setPadding(dp(8), dp(7), dp(8), dp(7))
            always_listen_button.setBackground(_dash_shape("#171F29", "#386B7D", 11))
            listen_lp = LinearLayout.LayoutParams(-1, dp(34))
            listen_lp.topMargin = dp(5)
            promo.addView(always_listen_button, listen_lp)
            _refresh_always_listen_button()
            class AlwaysListenToggle(dynamic_proxy(OnClickListener)):
                def onClick(self_cb, view):
                    enabled = not bool(self.get_setting("nc_ai_always_listen", False))
                    self._ai_set_always_listen(enabled, activity)
                    _refresh_always_listen_button()
            always_listen_button.setOnClickListener(AlwaysListenToggle())
            self._attach_spring_touch(always_listen_button)

            profanity_button = TextView(activity)
            def _refresh_profanity_button():
                enabled = bool(self.get_setting("nc_ai_profanity", False))
                profanity_button.setText("🤬 Матерный режим: " + ("ВКЛ" if enabled else "ВЫКЛ"))
                profanity_button.setTextColor(_safe_color("#D9FFF8" if enabled else "#C5C6D0"))
                glass = self._make_liquid_glass_bg(dp, 12, enabled, 10)
                profanity_button.setBackground(glass if glass is not None else _dash_shape("#17352F" if enabled else "#171F29", "#00A896" if enabled else "#386B7D", 11))
            profanity_button.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11.0)
            profanity_button.setGravity(Gravity.CENTER)
            profanity_button.setPadding(dp(8), dp(5), dp(8), dp(5))
            profanity_lp = LinearLayout.LayoutParams(-1, dp(34))
            profanity_lp.topMargin = dp(4)
            promo.addView(profanity_button, profanity_lp)
            _refresh_profanity_button()
            class ProfanityToggle(dynamic_proxy(OnClickListener)):
                def onClick(self_cb, view):
                    self.set_setting("nc_ai_profanity", not bool(self.get_setting("nc_ai_profanity", False)))
                    _refresh_profanity_button()
            profanity_button.setOnClickListener(ProfanityToggle())
            self._attach_spring_touch(profanity_button)

            # 7. Workspace, confirmed cache cleanup and close.
            management = _dash_card("УПРАВЛЕНИЕ")
            _dash_action(management, "▦  Открыть Workspace", lambda: self._open_module_workspace(), True)
            def _confirm_clear_cache():
                try:
                    Builder = jclass("org.telegram.ui.ActionBar.AlertDialog$Builder")
                    Button = jclass("org.telegram.ui.ActionBar.AlertDialog$OnButtonClickListener")
                    class ConfirmClear(dynamic_proxy(Button)):
                        def onClick(self_cb, dialog, which):
                            removed = 0
                            try:
                                for filename in os.listdir(self.modules_dir):
                                    if filename.startswith("nc_") and filename.endswith(".bin"):
                                        os.remove(os.path.join(self.modules_dir, filename))
                                        removed += 1
                            except Exception as exc:
                                self._toast("Очистка кэша: " + str(exc), error=True)
                                return
                            self._toast("Кэш модулей очищен (" + str(removed) + ")")
                    Builder(activity).setTitle("Очистить кэш модулей?").setMessage("Будут удалены только локальные файлы nc_*.bin. Настройки не затрагиваются.").setPositiveButton("Очистить", ConfirmClear()).setNegativeButton("Отмена", None).show()
                except Exception as exc:
                    self._toast("Не удалось запросить очистку: " + str(exc), error=True)
            _dash_action(management, "⌫  Очистить кэш", _confirm_clear_cache)
            _dash_action(management, "Закрыть меню", _close_menu)
            _dash_row(profile, behavior, int(176 * layout_scale))
            _dash_row(promo, management, int(184 * layout_scale))

            bottom_spacer = View(activity)
            bottom_spacer.setClickable(True)
            bottom_spacer.setBackgroundColor(Color.TRANSPARENT)
            bottom_spacer.setLayoutParams(LinearLayout.LayoutParams(-1, 0))
            class BottomSpacerClick(dynamic_proxy(OnClickListener)):
                def onClick(self_cb, view):
                    _close_menu()
            bottom_spacer.setOnClickListener(BottomSpacerClick())
            dashboard.addView(bottom_spacer)

            # The older detailed panes stay available in source and hidden by default.
            bento_stage.addView(picker_shell)
            bento_stage.addView(boxAR_shell)
            bento_stage.addView(boxTR_shell)
            bento_stage.addView(boxM_shell)
            bento_stage.addView(box1_shell)
            for old_box in (picker_shell, boxAR_shell, boxTR_shell, boxM_shell, box1_shell):
                old_box.setVisibility(View.GONE)
            menu_overlay.addView(bento_stage)
            root_group.addView(menu_overlay, FrameLayout.LayoutParams(-1, -1))
            self._bento_overlay = menu_overlay
            menu_overlay.bringToFront()
            self._attach_overlay_back(menu_overlay, _close_menu)

            class _ToggleBentoClick(dynamic_proxy(OnClickListener)):
                def onClick(self_cb, v):
                    if menu_state["slot1_mod"] is not None:
                        menu_state["slot1_mod"] = None
                        menu_state["slot2_pages"] = []
                        menu_state["picker_slot"] = None
                        menu_state["picker_key"] = None
                        _recalc_bento_layout()
                    else:
                        _open_module_smart("trololo")

            class _CloseClick(dynamic_proxy(OnClickListener)):
                def onClick(self_cb, v):
                    _close_menu()

            toggle_layout_tv.setOnClickListener(_ToggleBentoClick())
            close_tv.setOnClickListener(_CloseClick())
            self._attach_spring_touch(toggle_layout_tv)
            self._attach_spring_touch(close_tv)
            menu_overlay.setOnClickListener(_CloseClick())
            self._attach_overlay_back(menu_overlay, _close_menu)

            try:
                bento_stage.setLayerType(View.LAYER_TYPE_HARDWARE, None)
            except Exception:
                pass

            bento_stage.setPivotX(float(grid_w) * 0.5)
            bento_stage.setPivotY(0.0)
            bento_stage.setAlpha(1.0)
            parallax_controller = self._attach_parallax_controller(activity, [bento_stage], dp)
            menu_overlay.setLayerType(View.LAYER_TYPE_HARDWARE, None)
            class _MenuIntroEnd(dynamic_proxy(Runnable)):
                def run(self_end):
                    try:
                        menu_overlay.setLayerType(View.LAYER_TYPE_NONE, None)
                        menu_overlay.requestLayout()
                    except Exception:
                        pass
            menu_overlay.animate().alpha(1.0).setDuration(260).setInterpolator(smooth_open).withLayer().withEndAction(_MenuIntroEnd()).start()
            if bool(self.get_setting("nc_ai_voice_wake", True)):
                try:
                    self._ai_start_menu_wake()
                except Exception:
                    pass
            class _FlyBentoTiles(dynamic_proxy(Runnable)):
                def run(self_r):
                    try:
                        cx, cy = float(grid_w) * 0.5, float(avail_h) * 0.5
                        for tile_index, tile in enumerate(dashboard_tiles):
                            px = float(tile.getX()) + float(tile.getWidth()) * 0.5
                            py = float(tile.getY()) + float(tile.getHeight()) * 0.5
                            dx, dy = (px - cx) * 1.75, (py - cy) * 1.75
                            tile.setPivotX(float(tile.getWidth()) * 0.5)
                            tile.setPivotY(float(tile.getHeight()) * 0.5)
                            tile.setScaleX(0.90)
                            tile.setScaleY(0.90)
                            tile.setAlpha(0.0)
                            tile.setTranslationX(0.0)
                            tile.setTranslationY(float(dp(48)))
                            tile.setTranslationZ(float(dp(18)))
                            tile.setRotationX(10.0)
                            tile.setCameraDistance(float(dp(1200)))
                            class _TileEnd(dynamic_proxy(Runnable)):
                                def run(self_end):
                                    try:
                                        tile.setLayerType(View.LAYER_TYPE_NONE, None)
                                        tile.requestLayout()
                                    except Exception:
                                        pass
                            tile.setLayerType(View.LAYER_TYPE_HARDWARE, None)
                            tile.animate().translationY(0.0).translationZ(0.0).scaleX(1.0).scaleY(1.0).rotationX(0.0).alpha(1.0).setStartDelay(tile_index * 28).setDuration(340).setInterpolator(smooth_open).withLayer().withEndAction(_TileEnd()).start()
                    except Exception:
                        pass
            bento_stage.post(_FlyBentoTiles())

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

            class _ReleaseHw(dynamic_proxy(Runnable)):
                def run(self_r):
                    try:
                        bento_stage.setLayerType(View.LAYER_TYPE_NONE, None)
                    except Exception:
                        pass

            menu_overlay.postDelayed(_ReleaseHw(), 360)

        except Exception as e:
            self.hub_menu_open = False
            self._toast(f"Ошибка меню: {e}", error=True)

    def _build_trololo_subpage(self):
        items = []
        if "trololo" not in self.loaded_modules:
            if Text is not None:
                msg = "🔒 Доступно только в PRO-версии (.ncsetup)" if not self._is_pro_activated() else "⚠️ Модуль Trololo выключен в главном меню"
                items.append(Text(text=msg))
            return items

        mod_t = self.loaded_modules["trololo"]
        if hasattr(mod_t, "get_settings_items"):
            raw_items = mod_t.get_settings_items()
            for it in raw_items:
                txt = str(getattr(it, "text", "") or "")
                if "Френдлист" in txt:
                    break
                items.append(it)
            if items and Divider is not None and isinstance(items[-1], Divider):
                items.pop()
        return items

    def _build_friends_subpage(self):
        items = []
        if "trololo" not in self.loaded_modules:
            if Text is not None:
                msg = "🔒 Доступно только в PRO-версии (.ncsetup)" if not self._is_pro_activated() else "⚠️ Модуль Trololo + Friends выключен"
                items.append(Text(text=msg))
            return items

        mod_t = self.loaded_modules["trololo"]
        if hasattr(mod_t, "_load_friends"):
            mod_t._load_friends()
        if hasattr(mod_t, "get_settings_items"):
            raw_items = mod_t.get_settings_items()
            in_friends = False
            for it in raw_items:
                txt = str(getattr(it, "text", "") or "")
                if "Френдлист" in txt:
                    in_friends = True
                if in_friends:
                    items.append(it)
        return items

    def _build_autoroll_subpage(self):
        items = []
        if "autoroll" not in self.loaded_modules:
            if Text is not None:
                items.append(Text(text="⚠️ Модуль AutoRoll 777 выключен в главном меню"))
            return items

        mod_a = self.loaded_modules["autoroll"]
        if hasattr(mod_a, "_load_roll_stats"):
            mod_a._load_roll_stats()
        if hasattr(mod_a, "get_settings_items"):
            items.extend(mod_a.get_settings_items())
        return items

    def _make_folder_button(self, title_str, page_key, builder_fn):
        try:
            return Text(
                text=title_str,
                icon="msg_folder",
                create_sub_fragment=builder_fn
            )
        except Exception:
            pass
        try:
            return Text(
                text=title_str,
                create_sub_fragment=builder_fn
            )
        except Exception:
            pass
        return Text(
            text=title_str,
            on_click=lambda _v=None: self._navigate_to_page(page_key)
        )

    def _navigate_to_page(self, page_key):
        self.current_page = page_key

        def _open_sub_screen():
            try:
                frag = None
                if hasattr(client_utils, "get_last_fragment"):
                    frag = client_utils.get_last_fragment()
                else:
                    LaunchActivity = jclass("org.telegram.ui.LaunchActivity")
                    frag = LaunchActivity.getLastFragment()

                if frag is None:
                    return

                frag_cls = frag.getClass()
                plugin_arg = None
                for field in frag_cls.getDeclaredFields():
                    field.setAccessible(True)
                    val = field.get(frag)
                    if val is not None and ("Plugin" in str(val.getClass().getName()) or val == self):
                        plugin_arg = val
                        break

                if plugin_arg is not None:
                    for ctor in frag_cls.getDeclaredConstructors():
                        ctor.setAccessible(True)
                        if len(ctor.getParameterTypes()) == 1:
                            new_screen = ctor.newInstance(plugin_arg)
                            if page_key == "main" and hasattr(frag, "finishFragment"):
                                frag.finishFragment()
                            else:
                                frag.presentFragment(new_screen)
                            return
            except Exception:
                pass

        try:
            client_utils.run_on_ui_thread(_open_sub_screen)
        except Exception:
            pass

    def create_settings(self):
        items = []
        try:
            if self.current_page == "trololo":
                self.current_page = "main"
                if Text is not None:
                    items.append(Text(text="⬅️ Назад", on_click=lambda _v=None: self._navigate_to_page("main")))
                if Divider is not None:
                    items.append(Divider())
                items.extend(self._build_trololo_subpage())
                return items

            if self.current_page == "friends":
                self.current_page = "main"
                if Text is not None:
                    items.append(Text(text="⬅️ Назад", on_click=lambda _v=None: self._navigate_to_page("main")))
                if Divider is not None:
                    items.append(Divider())
                items.extend(self._build_friends_subpage())
                return items

            if self.current_page == "autoroll":
                self.current_page = "main"
                if Text is not None:
                    items.append(Text(text="⬅️ Назад", on_click=lambda _v=None: self._navigate_to_page("main")))
                if Divider is not None:
                    items.append(Divider())
                items.extend(self._build_autoroll_subpage())
                return items

            tier_badge = f"💎 nullcore v{__version__} • PRO" if self._is_pro_activated() else f"⚡ nullcore v{__version__} • LITE"
            if Header is not None:
                items.append(Header(text=tier_badge))
            if Switch is not None:
                items.append(Switch(
                    key="nc_force_lite_test",
                    text="🧪 Режим проверки LITE",
                    default=False,
                    subtext="Блокирует PRO, включая триалы; используйте для тестирования",
                    on_change=lambda val=None: self._set_lite_test_mode(val)
                ))
            if Text is not None:
                items.append(Text(text="☁️ Worker URL: " + (self._worker_url() or "локальный режим"), on_click=self._prompt_worker_url))
            if Selector is not None:
                items.append(Selector(
                    key="nc_core_source_mode",
                    text="Источник ядра",
                    default=0,
                    items=["GitHub · ncore-split/main", "Локально · ncore_split"],
                    on_change=lambda val=None: self._set_core_source_mode(val)
                ))
                items.append(Selector(
                    key="nc_module_source_mode",
                    text="Источник модулей",
                    default=0,
                    items=["GitHub · nullcore-modules/main", "GitHub · тестовая ветка", "Локально · modules_new"]
                ))
                items.append(Selector(
                    key="nc_module_source_branch",
                    text="Ветка тестового источника",
                    default=0,
                    items=["main", "v4.0", "testing"]
                ))
            elif Text is not None:
                items.append(Text(text="Источник модулей настраивается в поддерживаемой сборке ExteraGram"))

            for mod_id, meta in CLOUD_REGISTRY.items():
                is_locked = meta.get("pro_only", False) and not self._is_pro_activated()
                title_txt = f"🔒 {meta['full_name']} [Только PRO]" if is_locked else meta["full_name"]
                if Switch is not None:
                    items.append(
                        Switch(
                            key=f"mod_enable_{mod_id}",
                            text=title_txt,
                            default=False if is_locked else meta.get("default_enabled", True),
                            subtext=meta.get("subtext", ""),
                            on_change=lambda val=None, m=mod_id: self._on_toggle_module(val, m)
                        )
                    )

            if Divider is not None:
                items.append(Divider())
            if Header is not None:
                items.append(Header(text="📂 Настройки модулей"))
            if int(self._get_my_id()) == 8180485366 and Text is not None:
                items.append(Text(text="👑 Admin Panel", on_click=lambda _v=None:self._open_admin_panel()))

            if Text is not None:
                items.append(
                    self._make_folder_button(
                        "Настройки Trololo",
                        "trololo",
                        self._build_trololo_subpage
                    )
                )
                items.append(
                    self._make_folder_button(
                        "Френдлист (Иммунитет)",
                        "friends",
                        self._build_friends_subpage
                    )
                )
                items.append(
                    self._make_folder_button(
                        "Настройки AutoRoll 777",
                        "autoroll",
                        self._build_autoroll_subpage
                    )
                )

            if Divider is not None:
                items.append(Divider())
            if Header is not None:
                items.append(Header(text="🔧 Обслуживание и Защита"))
            if Text is not None:
                items.append(
                    Text(
                        text="🔒 Зашифровать плагин и модули (.ncpack)",
                        on_click=lambda _v=None: self._export_encrypted_bundle(0)
                    )
                )
                items.append(
                    Text(
                        text="✨ Запустить начальную анимацию и ввод ключа",
                        on_click=lambda view=None: self._reset_onboarding_wizard(view)
                    )
                )
                items.append(
                    Text(
                        text="🔄 Обновить модули",
                        on_click=lambda view=None: self._sync_all_modules(view)
                    )
                )
                items.append(Text(text=f"💡 Свайп вверх от ника/заголовка — меню nullcore v{__version__}"))
        except Exception:
            pass
        return items

    def _open_core_settings_dialog(self, activity=None):
        activity = activity or self._get_active_activity()[0]
        if activity is None:
            self._toast("Нет активного окна", error=True)
            return
        try:
            Frame = jclass("android.widget.FrameLayout")
            Linear = jclass("android.widget.LinearLayout")
            Text = jclass("android.widget.TextView")
            View = jclass("android.view.View")
            Gravity = jclass("android.view.Gravity")
            Color = jclass("android.graphics.Color")
            TypedValue = jclass("android.util.TypedValue")
            OnClickListener = jclass("android.view.View$OnClickListener")
            Shape = jclass("android.graphics.drawable.GradientDrawable")
            Builder = jclass("android.app.AlertDialog$Builder")
            density = float(activity.getResources().getDisplayMetrics().density)
            dp = lambda value: int(float(value) * density)
            panel = Linear(activity)
            panel.setOrientation(Linear.VERTICAL)
            panel.setPadding(dp(14), dp(10), dp(14), dp(10))
            glass = Shape()
            glass.setShape(Shape.RECTANGLE)
            glass.setColor(_safe_color("#E6101520"))
            glass.setCornerRadius(float(dp(24)))
            glass.setStroke(dp(1), _safe_color("#38FFFFFF"))
            panel.setBackground(glass)
            dialog = Builder(activity).setTitle("⚙ Настройки ядра").setView(panel).create()

            def add_action(label, callback):
                item = Text(activity)
                item.setText(label)
                item.setTextColor(Color.WHITE)
                item.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 14)
                item.setGravity(Gravity.CENTER_VERTICAL)
                item.setPadding(dp(13), dp(13), dp(13), dp(13))
                shape = Shape()
                shape.setShape(Shape.RECTANGLE)
                shape.setColor(_safe_color("#331F2A38"))
                shape.setCornerRadius(float(dp(16)))
                shape.setStroke(dp(1), _safe_color("#2638FFFFFF"))
                item.setBackground(shape)
                params = Linear.LayoutParams(-1, -2)
                params.bottomMargin = dp(7)
                panel.addView(item, params)
                class ActionClick(dynamic_proxy(OnClickListener)):
                    def onClick(self_cb, view):
                        try:
                            dialog.dismiss()
                        except Exception:
                            pass
                        callback()
                item.setOnClickListener(ActionClick())

            def restart_setup():
                try:
                    self.set_setting("nc_onboarding_done_v13", False)
                    self.onboarding_showing = False
                    self._reset_onboarding_wizard()
                except Exception as exc:
                    self._toast("Не удалось запустить .ncsetup: " + str(exc), error=True)

            def ping_worker():
                def task():
                    endpoint = str(self._worker_url() or "").rstrip("/")
                    if not endpoint.startswith("https://"):
                        self._toast("Проверка связи: Worker URL должен использовать HTTPS", error=True)
                        return
                    started = time.monotonic()
                    try:
                        request = urllib.request.Request(endpoint + "/health", headers={"Accept": "application/json"})
                        with urllib.request.urlopen(request, timeout=8) as response:
                            status = int(response.getcode())
                            elapsed_ms = int((time.monotonic() - started) * 1000)
                            if status == 200:
                                self._toast("● Worker на связи • " + str(elapsed_ms) + " мс")
                            else:
                                self._toast("⚠️ Worker ответил HTTP " + str(status) + " • " + str(elapsed_ms) + " мс", error=True)
                    except urllib.error.HTTPError as exc:
                        elapsed_ms = int((time.monotonic() - started) * 1000)
                        self._toast("⚠️ Ошибка сервера (HTTP " + str(exc.code) + ") • " + str(elapsed_ms) + " мс", error=True)
                    except Exception as exc:
                        self._toast("⚠️ Worker недоступен: " + str(exc), error=True)
                threading.Thread(target=task, daemon=True).start()

            def clear_module_cache():
                removed = 0
                try:
                    for filename in os.listdir(self.modules_dir):
                        if filename.startswith("nc_") and filename.endswith(".bin"):
                            os.remove(os.path.join(self.modules_dir, filename))
                            removed += 1
                    self._toast("Кэш обновлений очищен (" + str(removed) + ")")
                except Exception as exc:
                    self._toast("Не удалось очистить кэш: " + str(exc), error=True)

            add_action("🎓 Пройти обучение заново", restart_setup)
            add_action("🔄 Проверить связь с сервером", ping_worker)
            add_action("🧹 Очистить кэш обновлений", clear_module_cache)
            add_action("✕ Закрыть", lambda: None)
            dialog.show()
            try:
                window = dialog.getWindow()
                if window is not None:
                    window.setBackgroundDrawableResource(17170445)
            except Exception:
                pass
            self._core_settings_dialog = dialog
        except Exception as exc:
            self._toast("Не удалось открыть настройки ядра: " + str(exc), error=True)

    def _force_rebuild_settings(self):
        pass


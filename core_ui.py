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
                (56, 189, 248),
                (0, 216, 255),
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
            menu_overlay.setBackgroundColor(Color.argb(224, 5, 5, 7))
            menu_overlay.setAlpha(0.0)

            edge_views = []

            try:
                menu_overlay.setElevation(float(dp(36)))
                menu_overlay.setTranslationZ(float(dp(36)))
            except Exception:
                pass

            sb_h = self._get_status_bar_height(activity, decor_view, dp)
            safe_top = sb_h + dp(8)
            safe_bot = dp(24)
            avail_h = max(dp(520), sh - safe_top - safe_bot)
            grid_w = min(sw - dp(22), dp(366))
            gap = dp(8)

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

            def _make_neon_box(init_w, init_h, init_x, init_y, corner_dp=19):
                shell = FrameLayout(activity)
                sh_bg = GradientDrawable()
                sh_bg.setShape(GradientDrawable.RECTANGLE)
                sh_bg.setColor(_safe_color("#D90B0B0F"))
                sh_bg.setStroke(dp(1), _safe_color("#33FFFFFF"))
                sh_bg.setCornerRadius(float(dp(corner_dp)))
                shell.setBackground(sh_bg)
                try:
                    shell.setElevation(float(dp(14)))
                    shell.setOutlineSpotShadowColor(_safe_color("#6600D8FF"))
                    shell.setOutlineAmbientShadowColor(_safe_color("#4438BDF8"))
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
                b_bg.setColor(_safe_color("#B314141B"))
                b_bg.setCornerRadius(float(dp(corner_dp - 2)))
                body.setBackground(b_bg)
                body.setLayoutParams(FrameLayout.LayoutParams(-1, -1))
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
                if not menu_state["alive"] or menu_state["closing"]:
                    return
                menu_state["closing"] = True
                menu_state["alive"] = False
                try:
                    animator = menu_state.get("glow_animator")
                    if animator is not None:
                        animator.cancel()

                except Exception:
                    pass

                try:
                    bento_stage.setLayerType(View.LAYER_TYPE_HARDWARE, None)
                except Exception:
                    pass

                class _RemMenuRun(dynamic_proxy(Runnable)):
                    def run(self_r):
                        try:
                            root_group.removeView(menu_overlay)
                        except Exception:
                            pass
                        self.hub_menu_open = False
                        if self.gesture_zone is not None and not self.onboarding_showing:
                            self.gesture_zone.setVisibility(View.VISIBLE)

                bento_stage.setPivotX(float(grid_w) * 0.5)
                bento_stage.setPivotY(0.0)
                bento_stage.animate().translationY(-float(dp(42))).scaleX(0.28).scaleY(0.10).alpha(0.0).setDuration(240).setInterpolator(smooth_close).start()
                menu_overlay.animate().alpha(0.0).setDuration(220).start()
                menu_overlay.postDelayed(_RemMenuRun(), 250)

            # ================= ВЫДВИЖНАЯ ПАНЕЛЬ ВЫБОРА (ДЛЯ SELECTOR-ЭЛЕМЕНТОВ) =================
            pk_hdr = LinearLayout(activity)
            pk_hdr.setOrientation(LinearLayout.HORIZONTAL)
            pk_hdr.setGravity(Gravity.CENTER_VERTICAL)

            pk_title_tv = TextView(activity)
            pk_title_tv.setText("Выбор")
            pk_title_tv.setTextColor(_safe_color("#00D8FF"))
            pk_title_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.2)
            pk_title_tv.setTypeface(None, Typeface.BOLD)
            pk_title_tv.setLayoutParams(LinearLayout.LayoutParams(0, -2, 1.0))
            pk_hdr.addView(pk_title_tv)

            pk_close_tv = TextView(activity)
            pk_close_tv.setText("✕")
            pk_close_tv.setTextColor(_safe_color("#8E8E98"))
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
                    chip.setTextColor(Color.WHITE if is_active else _safe_color("#8E8E98"))
                    chip.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.2)
                    chip.setGravity(Gravity.CENTER)
                    chip.setPadding(dp(14), dp(8), dp(14), dp(8))

                    c_bg = GradientDrawable()
                    c_bg.setShape(GradientDrawable.RECTANGLE)
                    if is_active:
                        c_bg.setColor(_safe_color("#38BDF8"))
                        c_bg.setStroke(dp(1.3), _safe_color("#00D8FF"))
                    else:
                        c_bg.setColor(Color.argb(215, 22, 19, 40))
                        c_bg.setStroke(dp(1), _safe_color("#0D0D11"))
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
                    pager_tv.setTextColor(_safe_color("#8E8E98"))
                    pager_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11.0)
                    pager_tv.setPadding(dp(6), dp(2), dp(8), dp(2))
                    pager_tv.setVisibility(View.GONE)
                    hdr.addView(pager_tv)

                close_btn = TextView(activity)
                close_btn.setText("▲ Свернуть")
                close_btn.setTextColor(_safe_color("#00D8FF"))
                close_btn.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 10.5)
                close_btn.setPadding(dp(6), dp(2), dp(2), dp(2))
                hdr.addView(close_btn)
                parent_body.addView(hdr)

                hint_banner = None
                if is_second_slot:
                    hint_banner = TextView(activity)
                    hint_banner.setText("👈 Свайпни влево в этом окне для 3-го модуля")
                    hint_banner.setTextColor(_safe_color("#00D8FF"))
                    hint_banner.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 10.8)
                    hint_banner.setGravity(Gravity.CENTER)
                    hb_bg = GradientDrawable()
                    hb_bg.setShape(GradientDrawable.RECTANGLE)
                    hb_bg.setColor(Color.argb(180, 20, 42, 62))
                    hb_bg.setStroke(dp(1), _safe_color("#00D8FF"))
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
                    lock_tv.setTextColor(_safe_color("#00D8FF"))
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
                    off_tv.setTextColor(_safe_color("#9A9AA6"))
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
                        h_tv.setTextColor(_safe_color("#00D8FF"))
                        h_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11.0)
                        h_tv.setPadding(dp(2), dp(4), dp(2), dp(3))
                        col_ref.addView(h_tv)
                        continue

                    row = LinearLayout(activity)
                    row.setOrientation(LinearLayout.HORIZONTAL)
                    row.setGravity(Gravity.CENTER_VERTICAL)
                    r_bg = GradientDrawable()
                    r_bg.setShape(GradientDrawable.RECTANGLE)
                    r_bg.setColor(Color.argb(190, 21, 18, 38))
                    r_bg.setStroke(dp(1), _safe_color("#1F1F26"))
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
                            val_tv.setTextColor(_safe_color("#00D8FF"))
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
                    ok_tv.setTextColor(_safe_color("#80D8FF"))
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
            b1_title.setText(f"nullcore v{__version__}")
            b1_title.setTypeface(Typeface.MONOSPACE, Typeface.BOLD)
            b1_title.setTextColor(Color.WHITE)
            b1_title.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.8)
            b1_header.addView(b1_title)

            toggle_layout_tv = TextView(activity)
            toggle_layout_tv.setText("◫")
            toggle_layout_tv.setTextColor(_safe_color("#8E8E98"))
            toggle_layout_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15.0)
            toggle_layout_tv.setPadding(dp(6), dp(2), dp(5), dp(2))
            b1_header.addView(toggle_layout_tv)

            close_tv = TextView(activity)
            close_tv.setText("✕")
            close_tv.setTextColor(_safe_color("#00D8FF"))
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
            b1_sub.setTextColor(_safe_color("#9AA0AA"))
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
                m_bg.setColor(_safe_color("#0D0D11"))
                m_bg.setStroke(dp(1), _safe_color("#1F1F26"))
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
                    arr_tv.setTextColor(_safe_color("#00D8FF"))
                    arr_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 10.5)
                    arr_tv.setPadding(dp(6), dp(2), dp(2), dp(2))
                    m_row.addView(arr_tv)

                def _make_row_click(b_key=b_id):
                    class _RowC(dynamic_proxy(OnClickListener)):
                        def onClick(self_cb, v):
                            _open_module_smart(b_key)
                    return _RowC()

                m_row.setOnClickListener(_make_row_click())
                b1_list.addView(m_row)

            b1_scroll.addView(b1_list)
            box1_body.addView(b1_scroll)

            # ================= НАПОЛНЕНИЕ БЛОКА [M] (MISC) =================
            m_title_tv = TextView(activity)
            m_title_tv.setText("MISC")
            m_title_tv.setTypeface(Typeface.MONOSPACE, Typeface.BOLD)
            m_title_tv.setTextColor(_safe_color("#00D8FF"))
            m_title_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11.2)
            m_title_tv.setGravity(Gravity.CENTER)
            m_title_tv.setPadding(0, 0, 0, dp(4))
            boxM_body.addView(m_title_tv)

            misc_btn_bgs = []

            def _add_misc_btn(text_str, primary, fn):
                b = TextView(activity)
                b.setText(text_str)
                b.setTextColor(Color.WHITE if primary else _safe_color("#8E8E98"))
                b.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 10.8)
                b.setGravity(Gravity.CENTER)
                b_bg = GradientDrawable()
                b_bg.setShape(GradientDrawable.RECTANGLE)
                if primary:
                    b_bg.setOrientation(GradientOrientation.LEFT_RIGHT)
                    b_bg.setColors(self._to_int_arr([_safe_color("#00D8FF"), _safe_color("#38BDF8")]))
                    misc_btn_bgs.append(b_bg)
                else:
                    b_bg.setColor(Color.argb(200, 22, 19, 38))
                    b_bg.setStroke(dp(1), _safe_color("#0D0D11"))
                b_bg.setCornerRadius(float(dp(10)))
                b.setBackground(b_bg)
                blp = LinearLayout.LayoutParams(-1, 0, 1.0)
                blp.bottomMargin = dp(4)
                b.setLayoutParams(blp)

                class _MC(dynamic_proxy(OnClickListener)):
                    def onClick(self_cb, v):
                        fn(v)

                b.setOnClickListener(_MC())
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

            # Порядок слоев: picker_shell под окнами, чтобы красиво выезжал из-под модуля!
            bento_stage.addView(picker_shell)
            bento_stage.addView(boxAR_shell)
            bento_stage.addView(boxTR_shell)
            bento_stage.addView(boxM_shell)
            bento_stage.addView(box1_shell)
            menu_overlay.addView(bento_stage)
            root_group.addView(menu_overlay)
            menu_overlay.bringToFront()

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
            menu_overlay.setOnClickListener(_CloseClick())

            try:
                bento_stage.setLayerType(View.LAYER_TYPE_HARDWARE, None)
            except Exception:
                pass

            bento_stage.setPivotX(float(grid_w) * 0.5)
            bento_stage.setPivotY(0.0)
            bento_stage.setTranslationY(float(dp(36)))
            bento_stage.setScaleX(0.32)
            bento_stage.setScaleY(0.14)
            bento_stage.setAlpha(0.0)

            menu_overlay.animate().alpha(1.0).setDuration(260).setInterpolator(smooth_open).start()
            bento_stage.animate().translationY(0.0).scaleX(1.0).scaleY(1.0).alpha(1.0).setDuration(340).setInterpolator(smooth_open).start()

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

            menu_overlay.postDelayed(_ReleaseHw(), 350)

            rgb_tick = {"last_rgb": 0.0}
            bento_anim = {"value": 0.0, "listeners": []}
            try:
                ValueAnimator = jclass("android.animation.ValueAnimator")
                bento_animator = ValueAnimator.ofFloat(0.0, 8.0)
                bento_animator.setDuration(4800)
                bento_animator.setRepeatCount(ValueAnimator.INFINITE)
                bento_animator.setInterpolator(LinearInterpolator())
                class _BentoGlowUpdate(dynamic_proxy(AnimatorListener)):
                    def onAnimationUpdate(self_cb, animator):
                        bento_anim["value"] = float(animator.getAnimatedValue())
                        menu_overlay.invalidate()
                bento_animator.addUpdateListener(_BentoGlowUpdate())
                bento_animator.start()
                menu_state["glow_animator"] = bento_animator
            except Exception:
                pass

            class _BentoTicker(dynamic_proxy(Runnable)):
                def run(self_r):
                    if not menu_state["alive"] or not self.running:
                        return
                    try:
                        now_t = time.time()
                        el = now_t - menu_state["start_t"]

                        cur = menu_state["morph_cur"]
                        tgt = menu_state["morph_target"]
                        if abs(cur - tgt) > 0.005:
                            cur += (tgt - cur) * 0.22
                            if abs(cur - tgt) <= 0.005:
                                cur = tgt
                            menu_state["morph_cur"] = cur

                            lp1 = box1_shell.getLayoutParams()
                            lp1.width = int(s1_w + (s2_1_w - s1_w) * cur)
                            lp1.height = int(s1_h + (top_h - s1_h) * cur)
                            lp1.leftMargin = max(0, int(s1_x + (0 - s1_x) * cur))
                            box1_shell.setLayoutParams(lp1)

                        if el > 0.35 and (now_t - rgb_tick["last_rgb"]) >= 0.032:
                            rgb_tick["last_rgb"] = now_t
                            fl = bento_anim["value"]
                            c0 = get_flow(fl)
                            c1 = get_flow(fl + 1.25)
                            c2 = get_flow(fl + 2.50)
                            c3 = get_flow(fl + 3.75)
                            orient = orientations[int(el * 2.8) % len(orientations)]

                            for sh_v, sh_bg in (
                                (box1_shell, box1_bg),
                                (boxM_shell, boxM_bg),
                                (boxTR_shell, boxTR_bg),
                                (boxAR_shell, boxAR_bg),
                                (picker_shell, picker_bg),
                            ):
                                if sh_v.getVisibility() == View.VISIBLE:
                                    sh_bg.setColor(_safe_color("#D90B0B0F"))
                                    sh_bg.setStroke(dp(1), _safe_color("#33FFFFFF"))

                            for m_id_k, m_bg in mod_card_bgs.items():
                                is_sel = (menu_state["slot1_mod"] == m_id_k) or (m_id_k in menu_state["slot2_pages"])
                                m_bg.setStroke(dp(1), _safe_color("#38BDF8" if is_sel else "#1F1F26"))

                            for mb_bg in misc_btn_bgs:
                                mb_bg.setColors(self._to_int_arr([_safe_color("#38BDF8"), _safe_color("#00D8FF")]))
                                mb_bg.invalidateSelf()
                    except Exception:
                        pass

                    if menu_state["alive"]:
                        menu_overlay.postOnAnimation(self_r)

            menu_overlay.postOnAnimation(_BentoTicker())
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

    def _force_rebuild_settings(self):
        pass


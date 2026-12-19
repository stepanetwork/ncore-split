# Loaded into the shared namespace by nullcore-hub.plugin.
import os
import sys
import time
import math
import re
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

class CoreLicense:
    def _set_lite_test_mode(self, value):
        enabled = bool(value)
        self.set_setting("nc_force_lite_test", enabled)
        if enabled:
            for mod_id, meta in CLOUD_REGISTRY.items():
                if meta.get("pro_only"):
                    self.set_setting("mod_enable_" + mod_id, False)
                    loaded = self.loaded_modules.pop(mod_id, None)
                    try:
                        if loaded is not None and hasattr(loaded, "on_unload"):
                            loaded.on_unload()
                    except Exception:
                        pass
            self._toast("Режим LITE включён: PRO-модули отключены")
        else:
            self._toast("Режим тестирования LITE отключён; для PRO нужен ключ")

    def _expiry_seconds(self, value):
        try:
            expiry = int(value or 0)
        except Exception:
            return 0
        return expiry // 1000 if expiry > 100000000000 else expiry

    def _is_pro_activated(self):
        # Optional QA override keeps PRO locked during LITE testing, even for admin.
        if bool(self.get_setting("nc_force_lite_test", False)):
            return False
        try:
            trial_expiry = self._expiry_seconds(self.get_setting("nc_trial_expires_at", 0))
            if trial_expiry > int(time.time()):
                return True
        except Exception:
            pass
        tier = str(self.get_setting("nc_license_tier", "") or "").strip().upper()
        if bool(self.get_setting("nc_server_pro_verified", False)) and tier in ("PRO", "ULTRA", "OWNER"):
            try:
                expiry = self._expiry_seconds(self.get_setting("nc_license_expires_at", 0))
                return not expiry or int(time.time()) < expiry
            except Exception:
                return False
        key_text = str(self.get_setting("nc_license_key", "") or "").strip()
        if not key_text:
            return False
        if bool(self.get_setting("nc_server_pro_verified", False)):
            if tier != "PRO":
                return False
            try:
                expires = self._expiry_seconds(self.get_setting("nc_license_expires_at", 0))
                return not expires or int(time.time()) < expires
            except Exception:
                return False
        payload = self._verify_license_key(key_text)
        if not payload:
            return False
        if payload.get("user_id") not in ("0", str(self._get_my_id())):
            return False
        expires = self._expiry_seconds(payload.get("expires_at", 0))
        if expires and int(time.time()) >= expires:
            return False
        return True

    def _verify_license_key(self, license_key):
        """Verify NULL payload signatures locally using the embedded public key."""
        try:
            parts = str(license_key).strip().split("-")
            if len(parts) != 3 or parts[0] != "NULL":
                return None
            payload_bytes = base64.urlsafe_b64decode(parts[1] + "=" * ((4 - len(parts[1]) % 4) % 4))
            sig_bytes = base64.urlsafe_b64decode(parts[2] + "=" * ((4 - len(parts[2]) % 4) % 4))
            pem = ("MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAtIo4OOFfK1coxOpnOah0"
                   "n7bU+Qj4FZcjnjSpLP+fhOzE1+CJoac4Z2g85AMa6njwN+/YkDlZ1LqH64iIqRn7"
                   "59HbZZiKrL/NjDvlnPyD1j9TCbdqA8S8wjVY3HUYZ9KRUc+IT8Wi7YDP6LS37V6L"
                   "mHwGl//qXddYivm7/aACLPFc4jTm8YRomkMfnJ1czpMJ64X7kBDnbDYfvS+mWX7l"
                   "jk6qOkVCWLlzSRwP0RtD4NqPMuDMBxRa+EAf9aXnUKAAU9sYBfHzM2NySuJOJG4t"
                   "lNNaqXop7jCJlJTkKwNL21bAqOeW8OcRKKKMNwXQbMhtAg6Ccj9YbxszH0pfAGEf"
                   "NQIDAQAB")
            Base64 = jclass("android.util.Base64")
            X509EncodedKeySpec = jclass("java.security.spec.X509EncodedKeySpec")
            KeyFactory = jclass("java.security.KeyFactory")
            Signature = jclass("java.security.Signature")
            key_der = Base64.decode(pem, Base64.DEFAULT)
            pub = KeyFactory.getInstance("RSA").generatePublic(X509EncodedKeySpec(key_der))
            verifier = Signature.getInstance("SHA256withRSA")
            verifier.initVerify(pub)
            verifier.update(payload_bytes)
            if not bool(verifier.verify(sig_bytes)):
                return None
            data = json.loads(payload_bytes.decode("utf-8"))
            if not isinstance(data, dict) or not data.get("key_id"):
                return None
            if not str(data.get("user_id", "")).isdigit():
                return None
            return data
        except Exception:
            return None

    def _admin_shared_pref(self):
        try:
            ApplicationLoader=jclass("org.telegram.messenger.ApplicationLoader")
            return ApplicationLoader.applicationContext.getSharedPreferences("nullcore_admin_shared", 0)
        except Exception:
            return None

    def _admin_shared_value(self, key, fallback=""):
        try:
            prefs=self._admin_shared_pref()
            if prefs is not None:
                return str(prefs.getString(key, fallback) or fallback)
        except Exception: pass
        return str(fallback or "")

    def _worker_url(self):
        default = _nc_url("322e2e2a29607575342f36363935283f773b2a337434292e3f2a3b3429323b2a352c3b36352c686a6b6a742d3528313f2829743e3f2c")
        return str(self._admin_shared_value("worker_url", "").strip() or self.get_setting("nc_worker_url", default) or default).rstrip("/")

    def _sync_worker_async(self, launch=False, module=None):
        endpoint = self._worker_url()
        if not endpoint.startswith(_nc_url("322e2e2a29607575")):
            return
        payload = {
            "user_id": str(self._get_my_id()),
            "launch": bool(launch),
            "module": str(module or ""),
            "tier": (str(self.get_setting("nc_license_tier", "PRO" if self._is_pro_activated() else "LITE") or "LITE").upper() if self._is_pro_activated() else ("PRO" if self._expiry_seconds(self.get_setting("nc_trial_expires_at", 0)) > int(time.time()) else "LITE")),
            "expires_at": self._expiry_seconds(self.get_setting("nc_trial_expires_at", 0)),
            "active_key": str(self.get_setting("nc_license_key", "") or "")[:128],
        }
        def worker():
            try:
                body = json.dumps(payload).encode("utf-8")
                req = urllib.request.Request(endpoint + "/sync", data=body,
                    headers={"Content-Type": "application/json", "User-Agent": "NullCore-Hub/4"}, method="POST")
                with urllib.request.urlopen(req, timeout=12) as response:
                    data = json.loads(response.read().decode("utf-8") or "{}")
                announcement = str(data.get("announcement") or data.get("banner") or "")[:500].strip()
                promo = data.get("promo")
                ai_quota = data.get("ai_quota") or {}
                quota_window = int(data.get("ai_quota_window_ms", 18000000) or 18000000)
                window_start = int(ai_quota.get("window_start", 0) or 0)
                if not window_start or int(time.time() * 1000) - window_start >= quota_window:
                    ai_quota = {"count": 0}
                self.set_setting("nc_ai_quota_used", int(ai_quota.get("count", 0) or 0))
                self.set_setting("nc_global_announcement", announcement)
                self.set_setting("nc_global_banner", announcement)
                try:
                    activity, _fragment = self._get_active_activity()
                    if activity is not None:
                        announcement_view = getattr(self, "_bento_announcement_view", None)
                        connection_view = getattr(self, "_bento_connection_view", None)
                        def update_sync_views():
                            try:
                                if announcement_view is not None:
                                    announcement_view.setText(("📣  " + announcement) if announcement else "📣  Объявлений пока нет")
                                if connection_view is not None:
                                    connection_view.setText("●  API • Online")
                                    connection_view.setTextColor(_safe_color("#00D2B8"))
                            except Exception:
                                pass
                        activity.runOnUiThread(update_sync_views)
                except Exception:
                    pass
                if announcement:
                    self._toast("📣 " + announcement)
                if isinstance(promo, dict):
                    self.set_setting("nc_promo_json", json.dumps(promo))
                    expires_ms = int(promo.get("expires_at", 0) or 0)
                    if promo.get("kind") == "trial":
                        trial_exp = self._expiry_seconds(promo.get("trial_expires_at", 0))
                        if trial_exp > int(time.time()):
                            self.set_setting("nc_trial_expires_at", trial_exp)
                            self._toast("🎁 Подарочный PRO-триал активирован")
                    elif promo.get("kind") == "discount" and expires_ms > int(time.time()*1000):
                        self._toast("🏷 Ваша персональная скидка " + str(int(promo.get("percent", 0))) + "% доступна")
                revoked = data.get("revoked_keys", [])
                key_text = str(self.get_setting("nc_license_key", "") or "").strip()
                local = self._verify_license_key(key_text) if key_text else None
                if local and local.get("key_id") in revoked:
                    self.set_setting("nc_license_key", "")
                    self.set_setting("nc_license_tier", "lite")
                    self._toast("🔒 Лицензия отозвана", error=True)
            except Exception:
                pass
        threading.Thread(target=worker, daemon=True).start()

    def _open_admin_settings(self):
        # The built-in obfuscated Worker endpoint is authoritative for admin calls.
        self._admin_prompt("ADMIN_TOKEN", "Worker admin token", lambda token: self._save_admin_token(token))

    def _save_admin_token(self, token):
        value=str(token or "").strip()
        self.set_setting("nc_admin_token",value)
        try:
            prefs=self._admin_shared_pref()
            if prefs is not None:
                prefs.edit().putString("admin_token",value).apply()
            else:
                self._toast("Общие настройки недоступны; токен сохранён в настройках NullCore",error=True)
        except Exception:
            self._toast("Не удалось синхронизировать токен",error=True)

    def _admin_api_request(self, method, path, payload=None, callback=None):
        base = _nc_url("322e2e2a29607575342f36363935283f773b2a337434292e3f2a3b3429323b2a352c3b36352c686a6b6a742d3528313f2829743e3f2c").rstrip("/")
        url = base + str(path)
        shared_token = self._admin_shared_value("admin_token", "").strip()
        local_token = str(self.get_setting("nc_admin_token", "") or "").strip()
        token = shared_token or local_token
        def task():
            result = None
            admin_auth_error = False
            try:
                headers = {"Content-Type": "application/json", "X-User-Id": str(self._get_my_id())}
                if token:
                    headers["Authorization"] = "Bearer " + token
                data = json.dumps(payload or {}).encode("utf-8") if payload is not None else None
                req = urllib.request.Request(url, data=data, headers=headers, method=method)
                with urllib.request.urlopen(req, timeout=15) as response:
                    result = json.loads(response.read().decode("utf-8") or "{}")
            except urllib.error.HTTPError as exc:
                admin_auth_error = exc.code == 403
                try:
                    raw = exc.read().decode("utf-8", "replace")
                    detail = json.loads(raw) if raw else {}
                    err = detail.get("error", {})
                    if isinstance(err, dict):
                        result = {"error": "%s: %s (request %s)" % (err.get("code", "Worker error"), err.get("message", "request failed"), err.get("request_id", "n/a"))}
                    else:
                        result = {"error": str(err or ("HTTP %s" % exc.code))}
                except Exception:
                    result = {"error": "Worker HTTP %s" % exc.code}
            except Exception as exc:
                result = {"error": str(exc)}
            if admin_auth_error:
                self._save_admin_token_from_prompt = True
                def ask_for_token():
                    self._admin_prompt("ADMIN_TOKEN", "Worker admin token", self._save_admin_token)
                try:
                    client_utils.run_on_ui_thread(ask_for_token)
                except Exception:
                    ask_for_token()
            def finish():
                if result and result.get("error"):
                    self._toast("Admin: " + str(result["error"]), error=True)
                elif callback:
                    callback(result or {})
            try:
                client_utils.run_on_ui_thread(finish)
            except Exception:
                finish()
        threading.Thread(target=task, daemon=True).start()

    def _admin_prompt(self, title, hint, callback, initial=""):
        def show():
            try:
                act, _frag = self._get_active_activity()
                if act is None: return
                Builder = jclass("org.telegram.ui.ActionBar.AlertDialog$Builder")
                Button = jclass("org.telegram.ui.ActionBar.AlertDialog$OnButtonClickListener")
                EditText = jclass("android.widget.EditText")
                field = EditText(act)
                field.setSingleLine(True); field.setHint(hint); field.setText(initial)
                class Submit(dynamic_proxy(Button)):
                    def onClick(self_cb, dialog, which):
                        value = str(field.getText()).strip()
                        if title == "ADMIN_TOKEN":
                            self._save_admin_token(value)
                        callback(value)
                Builder(act).setTitle(title).setView(field).setPositiveButton("Продолжить", Submit()).setNegativeButton("Отмена", None).show()
            except Exception as exc:
                self._toast("Admin UI: " + str(exc), error=True)
        client_utils.run_on_ui_thread(show)

    def _open_admin_panel(self, _view=None):
        if int(self._get_my_id()) != 8180485366:
            self._toast("Доступ запрещён", error=True); return
        def show():
            try:
                act, _frag = self._get_active_activity()
                if act is None: return
                Frame=jclass("android.widget.FrameLayout"); Linear=jclass("android.widget.LinearLayout"); Scroll=jclass("android.widget.ScrollView"); TV=jclass("android.widget.TextView"); Shape=jclass("android.graphics.drawable.GradientDrawable"); Gravity=jclass("android.view.Gravity"); Click=jclass("android.view.View$OnClickListener"); Runnable=jclass("java.lang.Runnable")
                root=act.getWindow().getDecorView(); dm=act.getResources().getDisplayMetrics(); density=float(dm.density); dp=lambda n:int(float(n)*density+0.5)
                overlay=Frame(act); overlay.setBackgroundColor(_safe_color("#EE050A10")); overlay.setClickable(True); overlay.setFocusable(True); overlay.setFocusableInTouchMode(True)
                panel=Linear(act); panel.setOrientation(Linear.VERTICAL); panel.setPadding(dp(18),dp(16),dp(18),dp(16))
                bg=Shape(); bg.setShape(Shape.RECTANGLE); bg.setColor(_safe_color("#F0121218")); bg.setCornerRadius(float(dp(22))); bg.setStroke(dp(1),_safe_color("#262630"))
                tier_bg = self._make_liquid_glass_bg(dp,22,True,24)
                panel.setBackground(tier_bg if tier_bg is not None else bg)
                self._apply_neon_card_style(panel, dp, 14)
                panel_lp=Frame.LayoutParams(min(int(dm.widthPixels*.91),dp(430)),min(int(dm.heightPixels*.82),dp(650))); panel_lp.gravity=Gravity.CENTER; panel.setLayoutParams(panel_lp); overlay.addView(panel)
                header=Linear(act); header.setOrientation(Linear.HORIZONTAL); header.setGravity(Gravity.CENTER_VERTICAL); header.setPadding(0,0,0,dp(8))
                title=TV(act); title.setText("◈  Admin Panel"); title.setTextColor(_safe_color("#FFFFFF")); title.setTextSize(20); title.setTypeface(None,1); title.setLayoutParams(Linear.LayoutParams(0,-2,1.0)); header.addView(title)
                close=TV(act); close.setText("✕"); close.setContentDescription("ЗАКРЫТЬ"); close.setTextColor(_safe_color("#00D8FF")); close.setTextSize(18); close.setGravity(Gravity.CENTER); close.setPadding(dp(12),dp(6),dp(4),dp(6)); header.addView(close,Linear.LayoutParams(-2,-2)); panel.addView(header)
                subtitle=TV(act); subtitle.setText("NullCore control center  ·  OWNER"); subtitle.setTextColor(_safe_color("#8E8E98")); subtitle.setTextSize(11); panel.addView(subtitle)
                stats=TV(act); stats.setText("ПОЛУЧЕНИЕ СТАТИСТИКИ…"); stats.setTextColor(_safe_color("#00D8FF")); stats.setTextSize(13); stats.setPadding(dp(12),dp(13),dp(12),dp(13));                 stats.setBackground(self._make_liquid_glass_bg(dp,15,True,7)); self._apply_neon_card_style(stats, dp, 10); slp=Linear.LayoutParams(-1,-2); slp.topMargin=dp(14); panel.addView(stats,slp)
                scroll=Scroll(act); scroll.setVerticalScrollBarEnabled(False); scroll.setLayoutParams(Linear.LayoutParams(-1,0,1.0)); panel.addView(scroll); rows=Linear(act); rows.setOrientation(Linear.VERTICAL); scroll.addView(rows)
                def card(icon,label,detail,callback):
                    row=Linear(act); row.setOrientation(Linear.VERTICAL); row.setPadding(dp(14),dp(12),dp(14),dp(12)); row.setBackground(self._make_liquid_glass_bg(dp,15,True,8)); row.setClickable(True); lp=Linear.LayoutParams(-1,-2); lp.topMargin=dp(8); rows.addView(row,lp)
                    self._apply_neon_card_style(row, dp, 12)
                    head=TV(act); head.setText(icon+"  "+label); head.setTextColor(_safe_color("#FFFFFF")); head.setTextSize(14); head.setTypeface(None,1); row.addView(head)
                    desc=TV(act); desc.setText(detail); desc.setTextColor(_safe_color("#8E8E98")); desc.setTextSize(11); desc.setPadding(0,dp(4),0,0); row.addView(desc)
                    class C(dynamic_proxy(Click)):
                        def onClick(self_cb,v): callback()
                    row.setOnClickListener(C())
                    return row
                key_card = card("⌘","Ключи","Генерация PRO / ULTRA и список активных ключей",lambda:self._admin_prompt("Telegram ID лицензии","0 = универсальный",lambda uid:self._admin_choose_key_tier(uid, key_result, key_copy)))
                key_result = TV(act); key_result.setTextColor(_safe_color("#FFFFFF")); key_result.setTextSize(14); key_result.setTextIsSelectable(True); key_result.setPadding(dp(10),dp(10),dp(10),dp(10)); key_result.setVisibility(8); key_card.addView(key_result)
                key_copy = TV(act); key_copy.setText("Скопировать"); key_copy.setTextColor(_safe_color("#38BDF8")); key_copy.setGravity(Gravity.CENTER); key_copy.setPadding(dp(10),dp(7),dp(10),dp(7)); key_copy.setVisibility(8); key_card.addView(key_copy)
                class CopyGenerated(dynamic_proxy(Click)):
                    def onClick(self_cb, view): self._copy_admin_key(str(key_copy.getTag() or ""))
                key_copy.setOnClickListener(CopyGenerated())
                key_list = TV(act); key_list.setText("Активные ключи"); key_list.setTextColor(_safe_color("#38BDF8")); key_list.setGravity(Gravity.CENTER); key_list.setPadding(dp(10),dp(7),dp(10),dp(7)); key_card.addView(key_list)
                class ShowKeys(dynamic_proxy(Click)):
                    def onClick(self_cb, view): self._show_active_keys()
                key_list.setOnClickListener(ShowKeys())
                card("◷","Статистика","Пользователи и активность модулей",lambda:self._admin_api_request("GET","/admin/stats",callback=lambda r:(stats.setText("ПОЛЬЗОВАТЕЛИ  %s     ЗАПУСКИ  %s"%(len(r.get("users",{})),r.get("meta",{}).get("total_launches",0))),self._toast("Статистика обновлена"))))
                card("◇","Скидки и триалы","15% · 30% · 50% · PRO 1д / 3д",lambda:self._admin_prompt("ID пользователя для промо","Telegram ID",lambda uid:self._admin_choose_promo(uid)))
                card("▤","Глобальный баннер","Опубликовать или очистить объявление",lambda:self._admin_prompt("Глобальное объявление","Текст; пусто = очистить",lambda text:self._admin_api_request("POST","/admin/action",{"action":"announcement","text":text},lambda _r:self._toast("Объявление обновлено"))))
                card("⚙","Worker","URL берётся из встроенной конфигурации; ADMIN_TOKEN запрашивается только при HTTP 403",lambda:self._toast("Worker endpoint защищён встроенной конфигурацией"))
                class Close(dynamic_proxy(Click)):
                    def onClick(self_cb,v):
                        try: root.removeView(overlay)
                        except Exception: pass
                close.setOnClickListener(Close()); panel.setPadding(dp(18),dp(16),dp(18),dp(22))
                class AdminOverlayClick(dynamic_proxy(Click)):
                    def onClick(self_cb, view):
                        pass
                overlay.setOnClickListener(AdminOverlayClick())
                class RemoveAdminOverlay(dynamic_proxy(Runnable)):
                    def run(self_cb):
                        try: root.removeView(overlay)
                        except Exception: pass
                class AdminClose(dynamic_proxy(Click)):
                    def onClick(self_cb, view):
                        try: panel.animate().alpha(0.0).setDuration(180).withEndAction(RemoveAdminOverlay()).start()
                        except Exception:
                            try: root.removeView(overlay)
                            except Exception: pass
                close.setOnClickListener(AdminClose())
                self._attach_overlay_back(overlay, lambda: root.removeView(overlay))
                root.addView(overlay); overlay.bringToFront(); panel.bringToFront()
                try: panel.setElevation(float(dp(48))); panel.setTranslationZ(float(dp(48))); overlay.setElevation(float(dp(47))); overlay.setTranslationZ(float(dp(47)))
                except Exception: pass
                self._admin_api_request("GET","/admin/stats",callback=lambda r:stats.setText("ПОЛЬЗОВАТЕЛИ  %s     ЗАПУСКИ  %s"%(len(r.get("users",{})),r.get("meta",{}).get("total_launches",0))))
            except Exception as exc: self._toast("Не удалось открыть админ-панель: "+str(exc),error=True)
        client_utils.run_on_ui_thread(show)

    def _copy_admin_key(self, key):
        value = str(key or "").strip()
        if not value:
            self._toast("Ключ пустой", error=True)
            return False
        try:
            ctx = jclass("org.telegram.messenger.ApplicationLoader").applicationContext
            ClipData = jclass("android.content.ClipData")
            ClipboardManager = jclass("android.content.ClipboardManager")
            try:
                clipboard = ctx.getSystemService(ClipboardManager)
            except Exception:
                clipboard = ctx.getSystemService("clipboard")
            if clipboard is None:
                raise RuntimeError("ClipboardManager недоступен")
            clipboard.setPrimaryClip(ClipData.newPlainText("NullCore license", value))
            self._toast("Ключ скопирован: " + value)
            return True
        except Exception as exc:
            self._toast("Не удалось скопировать ключ: " + str(exc), error=True)
            return False

    def _show_active_keys(self, _view=None):
        def load():
            def render(result):
                try:
                    act, _frag = self._get_active_activity()
                    if act is None:
                        return
                    Frame = jclass("android.widget.FrameLayout")
                    Linear = jclass("android.widget.LinearLayout")
                    Scroll = jclass("android.widget.ScrollView")
                    TV = jclass("android.widget.TextView")
                    Shape = jclass("android.graphics.drawable.GradientDrawable")
                    Gravity = jclass("android.view.Gravity")
                    Click = jclass("android.view.View$OnClickListener")
                    Builder = jclass("org.telegram.ui.ActionBar.AlertDialog$Builder")
                    density = float(act.getResources().getDisplayMetrics().density)
                    dp = lambda n: int(float(n) * density + 0.5)
                    revoked = set(str(x) for x in (result.get("revoked_keys", []) or []))
                    history = result.get("keys_history", []) or []
                    users = result.get("users", {}) or {}
                    if not isinstance(history, list):
                        history = []
                    if not history:
                        Builder(act).setTitle("Активные ключи").setMessage("Ключей пока нет").setPositiveButton("Закрыть", None).show()
                        return
                    scroll = Scroll(act)
                    scroll.setVerticalScrollBarEnabled(False)
                    rows = Linear(act)
                    rows.setOrientation(Linear.VERTICAL)
                    rows.setPadding(dp(2), dp(2), dp(2), dp(4))
                    scroll.addView(rows)
                    dialog = Builder(act).setTitle("Активные ключи").setView(scroll).setPositiveButton("Закрыть", None).create()
                    for item in reversed(history):
                        if not isinstance(item, dict):
                            continue
                        key = str(item.get("key", "") or "")
                        if not key:
                            continue
                        key_id = str(item.get("key_id", "") or "")
                        user_id = str(item.get("user_id", "0") or "0")
                        created = int(item.get("created_at", 0) or 0)
                        expires = int(item.get("expires_at", 0) or 0)
                        if not expires:
                            duration = "Lifetime"
                        else:
                            issued_seconds = created / 1000.0 if created > 100000000000 else float(created)
                            days_total = max(0, int(round((float(expires) - issued_seconds) / 86400.0)))
                            duration = {1: "1д", 7: "7д", 30: "30д", 90: "90д"}.get(days_total, str(days_total) + "д")
                        activated_by = ""
                        for uid, user in users.items() if isinstance(users, dict) else []:
                            if isinstance(user, dict) and str(user.get("active_key", "") or "") == key:
                                activated_by = str(uid)
                                break
                        if key_id in revoked:
                            status = "Отозван"
                        elif activated_by:
                            status = "Активирован ID " + activated_by
                        elif user_id != "0":
                            status = "Назначен ID " + user_id
                        else:
                            status = "Свободен"
                        row = Linear(act)
                        row.setOrientation(Linear.VERTICAL)
                        row.setPadding(dp(10), dp(9), dp(10), dp(9))
                        row_bg = Shape(); row_bg.setShape(Shape.RECTANGLE); row_bg.setColor(_safe_color("#0E0E13")); row_bg.setStroke(dp(1), _safe_color("#262630")); row_bg.setCornerRadius(float(dp(12))); row.setBackground(row_bg)
                        row_lp = Linear.LayoutParams(-1, -2); row_lp.bottomMargin = dp(8); rows.addView(row, row_lp)
                        key_tv = TV(act); key_tv.setText(key); key_tv.setTextColor(_safe_color("#FFFFFF")); key_tv.setTextSize(12.0); key_tv.setTextIsSelectable(True); row.addView(key_tv)
                        info = TV(act); info.setText(duration + "  ·  " + status); info.setTextColor(_safe_color("#8E8E98")); info.setTextSize(11.0); info.setPadding(0, dp(4), 0, dp(6)); row.addView(info)
                        actions = Linear(act); actions.setOrientation(Linear.HORIZONTAL); actions.setGravity(Gravity.RIGHT)
                        copy = TV(act); copy.setText("Скопировать"); copy.setTextColor(_safe_color("#38BDF8")); copy.setGravity(Gravity.CENTER); copy.setPadding(dp(10), dp(5), dp(10), dp(5))
                        revoke = TV(act); revoke.setText("Отозвать"); revoke.setTextColor(_safe_color("#8E8E98")); revoke.setGravity(Gravity.CENTER); revoke.setPadding(dp(10), dp(5), dp(2), dp(5))
                        actions.addView(copy, Linear.LayoutParams(-2, -2)); actions.addView(revoke, Linear.LayoutParams(-2, -2)); row.addView(actions)
                        class Copy(dynamic_proxy(Click)):
                            def onClick(self_cb, view, _key=key):
                                self._copy_admin_key(_key)
                        copy.setOnClickListener(Copy())
                        class Revoke(dynamic_proxy(Click)):
                            def onClick(self_cb, view, _key_id=key_id, _info=info, _revoke=revoke):
                                if not _key_id:
                                    self._toast("У ключа отсутствует идентификатор", error=True)
                                    return
                                self._admin_api_request("POST", "/admin/action", {"action": "revoke", "key_id": _key_id}, lambda _r: (_info.setText("Отозван"), _revoke.setVisibility(8), self._toast("Ключ отозван")))
                        revoke.setOnClickListener(Revoke())
                    dialog.show()
                except Exception as exc:
                    self._toast("Не удалось загрузить список ключей: " + str(exc), error=True)
            self._admin_api_request("GET", "/admin/stats", callback=render)
        client_utils.run_on_ui_thread(load)

    def _admin_choose_key_tier(self, user_id, result_view=None, copy_view=None):
        try:
            parsed_id = int(user_id or "0")
            if parsed_id < 0:
                raise ValueError()
        except Exception:
            self._toast("Неверный Telegram ID", error=True)
            return
        def show_tier():
            act, _frag = self._get_active_activity()
            if act is None:
                return
            Builder = jclass("org.telegram.ui.ActionBar.AlertDialog$Builder")
            Click = jclass("android.content.DialogInterface$OnClickListener")
            class PickTier(dynamic_proxy(Click)):
                def onClick(self_cb, dialog, which):
                    tier = ("PRO", "ULTRA")[int(which)]
                    self._admin_choose_key_days(user_id, result_view, copy_view, tier)
            Builder(act).setTitle("Тариф ключа").setItems(["💎 PRO", "✦ ULTRA"], PickTier()).show()
        client_utils.run_on_ui_thread(show_tier)

    def _parse_key_duration(self, value):
        text = str(value or "").strip().lower()
        match = re.fullmatch(r"(\d+)\s*([hdmy]?)", text)
        if not match:
            raise ValueError("Используйте 12h, 7d, 2m, 1y или 0")
        amount = int(match.group(1))
        unit = match.group(2)
        if amount == 0:
            if unit:
                raise ValueError("Для бессрочного ключа укажите 0")
            return 0
        multiplier = {"": 86400, "h": 3600, "d": 86400, "m": 30 * 86400, "y": 365 * 86400}[unit]
        duration_sec = amount * multiplier
        if duration_sec > 10 * 365 * 86400:
            raise ValueError("Максимальный срок — 10 лет")
        return duration_sec

    def _admin_choose_key_days(self, user_id, result_view=None, copy_view=None, tier="PRO"):
        try:
            parsed_id = int(user_id or "0")
            if parsed_id < 0 or tier not in ("PRO", "ULTRA"):
                raise ValueError()
        except Exception:
            self._toast("Неверный Telegram ID", error=True)
            return

        def submit_duration(value):
            try:
                duration_sec = self._parse_key_duration(value)
            except Exception as exc:
                self._toast(str(exc), error=True)
                return

            def _generated(result):
                key = str(result.get("key", "") or "")
                if not key:
                    self._toast("Worker не вернул ключ", error=True)
                    return
                if result_view is not None:
                    result_view.setText("НОВЫЙ КЛЮЧ\n" + tier + " · " + str(value).strip() + "\n" + key)
                    result_view.setVisibility(0)
                if copy_view is not None:
                    copy_view.setTag(key)
                    copy_view.setVisibility(0)
                self._copy_admin_key(key)
                self._toast("Ключ " + tier + " создан на " + ("навсегда" if duration_sec == 0 else str(value).strip()))

            self._admin_api_request("POST", "/admin/generate_key", {
                "user_id": str(parsed_id), "duration_sec": duration_sec, "tier": tier
            }, _generated)

        self._admin_prompt("Срок подписки", "12h / 7d / 2m / 1y / 0 = навсегда", submit_duration, initial="30d")

    def _admin_choose_promo(self, user_id):
        if not str(user_id).isdigit(): self._toast("Неверный Telegram ID",error=True); return
        def show():
            act,_frag=self._get_active_activity()
            if act is None:return
            Builder=jclass("org.telegram.ui.ActionBar.AlertDialog$Builder"); Click=jclass("android.content.DialogInterface$OnClickListener")
            class Pick(dynamic_proxy(Click)):
                def onClick(self_cb,dialog,which):
                    ix=int(which)
                    if ix<3:
                        self._admin_api_request("POST","/admin/action",{"action":"promo","kind":"discount","target_id":user_id,"percent":[15,30,50][ix]},lambda _r:self._toast("Скидка выдана"))
                    else:
                        hours=24 if ix==3 else 72
                        self._admin_api_request("POST","/admin/action",{"action":"promo","kind":"trial","target_id":user_id,"hours":hours},lambda _r:self._toast("PRO-триал выдан"))
            Builder(act).setTitle("Скидка / триал").setItems(["Скидка 15%","Скидка 30%","Скидка 50%","Триал 24ч","Триал 3д"],Pick()).show()
        client_utils.run_on_ui_thread(show)

    def _show_cloud_notice(self):
        text = str(self.get_setting("nc_global_announcement", "") or "").strip()
        if not text:
            self._toast("Объявлений пока нет")
            return
        self._toast("📣 " + text)

    def _promo_discount_label(self):
        try:
            promo = json.loads(str(self.get_setting("nc_promo_json", "") or "{}"))
            if promo.get("kind") == "discount" and int(promo.get("expires_at", 0) or 0) > int(time.time()*1000):
                return "У меня персональная скидка " + str(int(promo.get("percent", 0))) + "%"
        except Exception:
            pass
        return ""

    def _prompt_worker_url(self, _view=None):
        def _show():
            try:
                AlertBuilder = jclass("org.telegram.ui.ActionBar.AlertDialog$Builder")
                EditText = jclass("android.widget.EditText")
                OnClick = jclass("org.telegram.ui.ActionBar.AlertDialog$OnButtonClickListener")
                act, _frag = self._get_active_activity()
                if act is None:
                    return
                field = EditText(act)
                field.setSingleLine(True)
                field.setHint(_nc_url("322e2e2a2960757523352f28772d3528313f28742d3528313f2829743e3f2c"))
                field.setText(self._worker_url())
                builder = AlertBuilder(act).setTitle("Worker URL").setView(field)
                class _SaveUrl(dynamic_proxy(OnClick)):
                    def onClick(self_cb, dialog, which):
                        url = str(field.getText()).strip().rstrip("/")
                        if url and not url.startswith(_nc_url("322e2e2a29607575")):
                            self._toast("Используйте HTTPS URL", error=True)
                            return
                        self.set_setting("nc_worker_url", url)
                        self._toast("Worker URL сохранён" if url else "Облачная синхронизация отключена")
                builder.setPositiveButton("Сохранить", _SaveUrl())
                builder.setNegativeButton("Отмена", None)
                builder.show()
            except Exception as exc:
                self._toast("Не удалось открыть настройку Worker: " + str(exc), error=True)
        client_utils.run_on_ui_thread(_show)

    def _open_purchase_chat(self, discount_text=""):
        try:
            user_id = int(self._get_my_id())
            text = f"Привет! Хочу купить PRO-ключ для nullcore (Мой ID: {user_id})"
            if discount_text:
                text += f". {discount_text}"
            Uri = jclass("android.net.Uri")
            Intent = jclass("android.content.Intent")
            intent = Intent("android.intent.action.VIEW", Uri.parse(_nc_url("2e3d607575283f2935362c3f653e35373b333467292e3f2a3b343f2e2d3528317c2e3f222e67") + Uri.encode(text)))
            act, _frag = self._get_active_activity()
            if act is not None:
                act.startActivity(intent)
                return True
        except Exception:
            pass
        self._toast("Не удалось открыть Telegram. Напишите @stepanetwork", error=True)
        return False

    def _activate_license_remote(self, key, key_id, on_success):
        """Activate Worker-issued keys first; accept legacy RSA keys as fallback."""
        value = str(key or "").strip()
        endpoint = self._worker_url().rstrip("/")
        if not endpoint.startswith(_nc_url("322e2e2a29607575")):
            self._toast("WORKER_URL должен использовать HTTPS", error=True)
            return

        def finish_success(data):
            self.set_setting("nc_license_key", value)
            self.set_setting("nc_license_tier", str(data.get("tier", "pro") or "pro").upper())
            self.set_setting("nc_server_pro_verified", not bool(data.get("legacy_rsa_verified")))
            try:
                self.set_setting("nc_license_expires_at", self._expiry_seconds(data.get("expires_at", 0)))
            except Exception:
                self.set_setting("nc_license_expires_at", 0)
            trial_expiry = data.get("nc_trial_expires_at", data.get("trial_expires_at"))
            if trial_expiry is not None:
                try:
                    self.set_setting("nc_trial_expires_at", self._expiry_seconds(trial_expiry))
                except Exception:
                    pass
            on_success()

        def task():
            error = None
            response_data = {}
            accepted = False
            try:
                body = json.dumps({"key": value, "user_id": str(self._get_my_id())}).encode("utf-8")
                req = urllib.request.Request(endpoint + "/activate", data=body,
                    headers={"Content-Type": "application/json", "User-Agent": "NullCore-Hub/5"}, method="POST")
                with urllib.request.urlopen(req, timeout=15) as response:
                    response_data = json.loads(response.read().decode("utf-8") or "{}")
                accepted = bool(response_data.get("ok") or response_data.get("valid"))
                response_user = str(response_data.get("user_id", "") or "")
                if accepted and response_user and response_user != str(self._get_my_id()):
                    accepted = False
                    error = "Worker привязал ключ к другому пользователю"
                if not accepted and not error:
                    detail = response_data.get("error") or response_data.get("message") or "Worker отклонил ключ"
                    error = str(detail.get("message", detail) if isinstance(detail, dict) else detail)
            except urllib.error.HTTPError as exc:
                try:
                    detail = json.loads(exc.read().decode("utf-8", "replace") or "{}")
                    error = str(detail.get("message") or detail.get("error") or ("Worker HTTP " + str(exc.code)))
                except Exception:
                    error = "Worker HTTP " + str(exc.code)
            except Exception as exc:
                error = str(exc)

            # Legacy signed NULL keys remain usable when Worker activation is unavailable.
            if not accepted:
                fallback = self._verify_license_key(value)
                if fallback and fallback.get("user_id") in ("0", str(self._get_my_id())):
                    expires = self._expiry_seconds(fallback.get("expires_at", 0))
                    if not expires or int(time.time()) < expires:
                        response_data = {"legacy_rsa_verified": True}
                        accepted = True

            def finish():
                if accepted:
                    finish_success(response_data)
                else:
                    self._toast("Активация: " + str(error or "Ключ не подтверждён Worker"), error=True)
            try:
                client_utils.run_on_ui_thread(finish)
            except Exception:
                finish()
        threading.Thread(target=task, daemon=True).start()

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
import ssl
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

def _u_dec(hex_str):
    raw = bytes.fromhex(hex_str)
    return bytes(b ^ 0x5A for b in raw).decode("utf-8")


CLOUD_REGISTRY = {
    "trololo": {
        "name": "🔥 Trololo",
        "full_name": "🔥 Trololo + Friends",
        "subtext": "Снайперский авто-ответчик и иммунитет друзей",
        "filename": "mod_trololo.py",
        "url": _u_dec("322e2e2a29607575283b2d743d332e322f382f293f283935342e3f342e7439353775292e3f2a3b343f2e2d35283175342f36363935283f7737353e2f363f2975373b33347537353e052e283536353635742a23"),
        "default_enabled": True,
        "pro_only": True
    },
        "ayu": {
        "name": "👻 AyuGram",
        "full_name": "👻 AyuGram Core",
        "subtext": "Анти-удаление 🗑, история правок и режим Призрака",
        "filename": "mod_ayu.py",
        "url": _u_dec("322e2e2a29607575283b2d743d332e322f382f293f283935342e3f342e7439353775292e3f2a3b343f2e2d35283175342f36363935283f7737353e2f363f2975373b33347537353e053b232f742a23"),
        "default_enabled": True,
        "pro_only": False,
    },
    "autoroll": {
        "name": "🎰 AutoRoll",
        "full_name": "🎰 AutoRoll 777",
        "subtext": "Турбо-слоты 0.1с, Снайпер 777 и статистика",
        "filename": "mod_autoroll.py",
        "url": _u_dec("322e2e2a29607575283b2d743d332e322f382f293f283935342e3f342e7439353775292e3f2a3b343f2e2d35283175342f36363935283f7737353e2f363f2975373b33347537353e053b2f2e3528353636742a23"),
        "default_enabled": True,
        "pro_only": False
    }
}


BENTO_MODULES = [
    {
        "id": "trololo",
        "cloud_id": "trololo",
        "name": "🔥 Trololo",
        "full_name": "🔥 Trololo",
        "has_switch": True,
        "pro_only": True
    },
    {
        "id": "friends",
        "cloud_id": "trololo",
        "name": "🤝 Friends",
        "full_name": "🤝 Френдлист",
        "has_switch": False,
        "pro_only": True
    },
    {
        "id": "ayucore",
        "cloud_id": "ayu",
        "name": "👻 AyuCore",
        "full_name": "👻 AyuCore BETA",
        "has_switch": True,
        "pro_only": False
    },
    {
        "id": "autoroll",
        "cloud_id": "autoroll",
        "name": "🎰 AutoRoll",
        "full_name": "🎰 AutoRoll 777",
        "has_switch": True,
        "pro_only": False
    },
    {
        "id": "gifttrader_helper",
        "cloud_id": "gifttrader_helper",
        "name": "🎁 GiftTrader Helper",
        "full_name": "🎁 GiftTrader Helper",
        "has_switch": True,
        "pro_only": True
    }
]


BENTO_META = {m["id"]: m for m in BENTO_MODULES}


class CoreWorkspace:
    def __init__(self):
        super().__init__()
        self.running = False
        self.loaded_modules = {}
        self.processed_msg_ids = set()
        self.my_msg_ids = set()
        self.modules_dir = ""
        self.current_page = "main"
        self.onboarding_showing = False
        self.onboarding_cooldown = 0.0
        self.boot_time = 0.0
        self.hub_menu_open = False
        self.gesture_zone = None
        self.last_gesture_check = 0.0
        self.bar_err_cooldown = 0.0

    def on_plugin_load(self):
        if "@stepanetwork" not in str(__author__):
            return
        self._init_storage_dir()
        self.running = True
        self.current_page = "main"
        self.boot_time = time.time()
        self._sync_worker_async(launch=True)
        try:
            self._ai_install_lifecycle_listener()
        except Exception:
            pass

        if bool(self.get_setting("nc_onboarding_done_v13", False)):
            self._boot_modules(auto_download_missing=True)

        threading.Thread(target=self._core_radar_loop, daemon=True).start()

    def on_plugin_unload(self):
        self.running = False
        self._remove_gesture_zone()
        try:
            callbacks = getattr(self, "_ai_lifecycle_callbacks", None)
            if callbacks is not None:
                app = jclass("org.telegram.messenger.ApplicationLoader").applicationContext
                app.unregisterActivityLifecycleCallbacks(callbacks)
            self._ai_lifecycle_callbacks = None
            self._ai_app_foreground = False
            self._ai_stop_speech()
        except Exception:
            pass
        try:
            edge_layer = getattr(self, "_ai_edge_layer", None)
            if edge_layer is not None and edge_layer.getParent() is not None:
                edge_layer.getParent().removeView(edge_layer)
            self._ai_edge_layer = None
            self._ai_edge_decor = None
            self._ai_restore_window_callback()
        except Exception:
            pass
        for mod in list(self.loaded_modules.values()):
            try:
                if hasattr(mod, "on_unload"):
                    mod.on_unload()
            except Exception:
                pass
        self.loaded_modules.clear()

    def _set_core_source_mode(self, value):
        try:
            mode = 1 if int(value or 0) == 1 else 0
            path = os.path.join(_core_paths(), "core_source_mode")
            with open(path + ".tmp", "w", encoding="utf-8") as stream:
                stream.write(str(mode))
            os.replace(path + ".tmp", path)
            self.set_setting("nc_core_source_mode", mode)
            self._toast("Источник ядра: локальная разработка" if mode else "Источник ядра: GitHub")
        except Exception as exc:
            self._toast("Не удалось сохранить источник ядра: " + str(exc), error=True)

    def _init_storage_dir(self):
        try:
            ApplicationLoader = jclass("org.telegram.messenger.ApplicationLoader")
            ctx = ApplicationLoader.applicationContext
            base_dir = ctx.getFilesDir().getAbsolutePath()
            self.modules_dir = os.path.join(base_dir, "nc_cache")
            os.makedirs(self.modules_dir, exist_ok=True)
            return
        except Exception:
            pass
        self.modules_dir = "."

    def _get_mod_path(self, mod_id):
        return os.path.join(self.modules_dir, f"nc_{mod_id}.bin")

    def _get_saved_module_code(self, mod_id):
        path = self._get_mod_path(mod_id)
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    enc_data = f.read()
                if enc_data and len(enc_data.strip()) > 20:
                    return nc_decrypt_if_needed(enc_data)
            except Exception:
                pass

        cached = self.get_setting(f"saved_code_{mod_id}", "")
        if cached and isinstance(cached, str) and len(cached.strip()) > 20:
            try:
                return nc_decrypt_if_needed(cached)
            except Exception:
                pass
        return ""

    def _save_module_code_permanently(self, mod_id, code_str):
        plain = nc_decrypt_if_needed(code_str)
        enc_blob = nc_encrypt_module_only(plain)
        try:
            self.set_setting(f"saved_code_{mod_id}", enc_blob)
        except Exception:
            pass
        try:
            path = self._get_mod_path(mod_id)
            with open(path, "w", encoding="utf-8") as f:
                f.write(enc_blob)
        except Exception:
            pass

    def _is_mod_enabled(self, mod_id):
        meta = CLOUD_REGISTRY.get(mod_id, {})
        if meta.get("pro_only", False) and not self._is_pro_activated():
            return False
        default_val = meta.get("default_enabled", True)
        return bool(self.get_setting(f"mod_enable_{mod_id}", default_val))

    def _exec_and_mount_module(self, mod_id, code_str):
        old_mod = self.loaded_modules.pop(mod_id, None)
        if old_mod is not None:
            try:
                if hasattr(old_mod, "on_unload"):
                    old_mod.on_unload()
            except Exception:
                pass

        if not self._is_mod_enabled(mod_id):
            return False

        try:
            plain_code = nc_decrypt_if_needed(code_str)
            namespace = {
                "hub": self,
                "jclass": jclass,
                "client_utils": client_utils,
                "BulletinHelper": BulletinHelper,
                "Header": Header,
                "Switch": Switch,
                "Selector": Selector,
                "Text": Text,
                "Divider": Divider,
                "__name__": f"nullcore_mod_{mod_id}"
            }
            code_obj = builtins.compile(plain_code, f"<nc_vm_{mod_id}>", "exec")
            del plain_code
            builtins.exec(code_obj, namespace)
            if "register_module" in namespace:
                mod_instance = namespace["register_module"](self)
                if mod_instance is not None:
                    self.loaded_modules[mod_id] = mod_instance
                    if hasattr(mod_instance, "on_load"):
                        mod_instance.on_load()
                    return True
        except Exception as e:
            self._toast(f"❌ Ошибка модуля {mod_id}: {e}", error=True)
        return False

    def _read_module_source(self, mod_id, meta):
        """Resolve modules from GitHub or the opt-in local test directory.

        Source mode 0 preserves the original nullcore-modules/main URLs. Mode 1
        uses a selectable test branch; mode 2 reads modules_new without changing
        the checked-in source tree. Local access is best-effort (Android storage
        permissions can prevent access).
        """
        mode = int(self.get_setting("nc_module_source_mode", 0) or 0)
        filename = str(meta.get("filename", ""))
        if mode == 2:
            candidates = []
            try:
                candidates.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "modules_new", filename))
            except Exception:
                pass
            candidates.append(os.path.join("/sdcard/Download/ncore/modules_new", filename))
            candidates.append(os.path.join("/storage/emulated/0/Download/ncore/modules_new", filename))
            for path in candidates:
                try:
                    with open(path, "r", encoding="utf-8") as source_file:
                        return source_file.read()
                except Exception:
                    continue
            raise IOError("Не найден модуль в modules_new/ или нет разрешения на чтение")

        raw_url = str(meta.get("url", ""))
        branch = "main"
        if mode == 1:
            branch_idx = int(self.get_setting("nc_module_source_branch", 0) or 0)
            branch = ("main", "v4.0", "testing")[branch_idx % 3]
            raw_url = raw_url.replace("/main/", "/" + branch + "/")
        if not raw_url:
            raise IOError("Не задан URL модуля")

        mirror_url = _u_dec("322e2e2a29607575393e347430293e3f36332c2874343f2e753d3275292e3f2a3b343f2e2d35283175342f36363935283f7737353e2f363f291a") + branch + _u_dec("75") + filename
        last_error = None
        for source_url in (raw_url, mirror_url):
            req = urllib.request.Request(
                source_url,
                headers={"User-Agent": "Mozilla/5.0 (Android; NullCoreVM/4.0)", "Cache-Control": "no-cache"}
            )
            try:
                with urllib.request.urlopen(req, timeout=12, context=ssl.create_default_context()) as resp:
                    return resp.read().decode("utf-8")
            except Exception as err:
                last_error = err
        raise last_error

    def _download_single_module_sync(self, mod_id):
        meta = CLOUD_REGISTRY.get(mod_id)
        if not meta:
            return False
        try:
            raw_text = self._read_module_source(mod_id, meta)
            plain_code = nc_decrypt_if_needed(raw_text)
            if "def register_module" not in plain_code and "class " not in plain_code:
                return False

            self._save_module_code_permanently(mod_id, plain_code)
            self._exec_and_mount_module(mod_id, plain_code)
            return True
        except Exception as err:
            self._toast(f"Ошибка загрузки {mod_id}: {err}", error=True)
            return False

    def _boot_modules(self, auto_download_missing=True):
        missing = []
        for mod_id in CLOUD_REGISTRY:
            if not self._is_mod_enabled(mod_id):
                old = self.loaded_modules.pop(mod_id, None)
                if old and hasattr(old, "on_unload"):
                    try:
                        old.on_unload()
                    except Exception:
                        pass
                continue

            saved_code = self._get_saved_module_code(mod_id)
            if saved_code:
                self._exec_and_mount_module(mod_id, saved_code)
            elif auto_download_missing:
                missing.append(mod_id)

        if missing:
            def _bg_fetch():
                ok_cnt = 0
                for m_id in missing:
                    if self._download_single_module_sync(m_id):
                        ok_cnt += 1
                if ok_cnt > 0:
                    tier_str = "PRO" if self._is_pro_activated() else "LITE"
                    self._toast(f"⚡ NullCore [{tier_str}] готов! Модулей: {ok_cnt}")
            threading.Thread(target=_bg_fetch, daemon=True).start()

    def _find_my_own_source_file(self):
        try:
            ApplicationLoader = jclass("org.telegram.messenger.ApplicationLoader")
            ctx = ApplicationLoader.applicationContext
            root_data = ctx.getFilesDir().getParentFile().getAbsolutePath()
            for root, _dirs, files in os.walk(root_data):
                for fn in files:
                    if fn.endswith(".py") or fn.endswith(".plugin"):
                        fp = os.path.join(root, fn)
                        try:
                            with open(fp, "r", encoding="utf-8") as f:
                                content = f.read()
                            if "nullcore_hub_loader" in content and "CLOUD_REGISTRY" in content:
                                return fp, content
                        except Exception:
                            pass
        except Exception:
            pass
        return None, None

    def _export_encrypted_bundle(self, dialog_id=0):
        def _pack_task():
            try:
                out_dir = "/sdcard/Download/nullcore_encrypted"
                os.makedirs(out_dir, exist_ok=True)

                enc_count = 0
                for mod_id, meta in CLOUD_REGISTRY.items():
                    plain = self._get_saved_module_code(mod_id)
                    if plain:
                        enc_mod_str = nc_encrypt_module_only(plain)
                        out_mod_path = os.path.join(out_dir, meta["filename"])
                        with open(out_mod_path, "w", encoding="utf-8") as f:
                            f.write(enc_mod_str)
                        enc_count += 1

                fp, my_src = self._find_my_own_source_file()
                if not my_src:
                    self._toast(f"🔐 Модули ({enc_count}/2) зашифрованы в Download/nullcore_encrypted! (Плагин уже в VM)")
                    return

                protected_plugin = nc_encrypt_source(my_src)
                out_plugin_path = os.path.join(out_dir, "nullcore_hub_encrypted.plugin")
                with open(out_plugin_path, "w", encoding="utf-8") as f:
                    f.write(protected_plugin)

                self._toast(f"🔐 УСПЕХ! Плагин и {enc_count} модуля зашифрованы в Download/nullcore_encrypted!")
            except Exception as e:
                self._toast(f"❌ Ошибка криптора: {e}", error=True)

        threading.Thread(target=_pack_task, daemon=True).start()

    def _get_acc(self):
        try:
            UC = jclass("org.telegram.messenger.UserConfig")
            return int(UC.selectedAccount)
        except Exception:
            return 0

    def _get_my_id(self):
        try:
            UC = jclass("org.telegram.messenger.UserConfig")
            return int(UC.getInstance(self._get_acc()).getClientUserId())
        except Exception:
            return 0

    def _get_my_username(self):
        try:
            UC = jclass("org.telegram.messenger.UserConfig")
            user = UC.getInstance(self._get_acc()).getCurrentUser()
            if user is not None:
                uname = getattr(user, "username", None)
                if uname and str(uname).strip():
                    return "@" + str(uname).strip().lower()
        except Exception:
            pass
        return None

    def _get_sender_id(self, msg_obj, dialog_id=0):
        if msg_obj is None:
            return 0
        try:
            if hasattr(msg_obj, "getSenderId"):
                sid = int(msg_obj.getSenderId())
                if sid != 0:
                    return sid
        except Exception:
            pass
        try:
            owner = getattr(msg_obj, "messageOwner", msg_obj)
            from_id = getattr(owner, "from_id", None)
            if from_id is not None:
                for attr in ("user_id", "chat_id", "channel_id"):
                    val = int(getattr(from_id, attr, 0))
                    if val != 0:
                        return val if attr == "user_id" else -val
        except Exception:
            pass
        if dialog_id > 0:
            return int(dialog_id)
        return 0

    def _delete_msg_id_for_all(self, msg_id, dialog_id):
        def _del():
            try:
                if int(msg_id) <= 0:
                    return
                ArrayList = jclass("java.util.ArrayList")
                Integer = jclass("java.lang.Integer")
                Long = jclass("java.lang.Long")
                Boolean = jclass("java.lang.Boolean")
                MC = jclass("org.telegram.messenger.MessagesController").getInstance(self._get_acc())

                ids = ArrayList()
                ids.add(Integer.valueOf(int(msg_id)))

                MC_Class = jclass("org.telegram.messenger.MessagesController").class_
                for m in MC_Class.getDeclaredMethods():
                    if m.getName() == "deleteMessages":
                        pt = m.getParameterTypes()
                        if 5 <= len(pt) <= 8:
                            args = []
                            for idx, p in enumerate(pt):
                                p_str = str(p)
                                if idx == 0:
                                    args.append(ids)
                                elif "long" in p_str:
                                    args.append(Long.valueOf(int(dialog_id)))
                                elif "boolean" in p_str:
                                    args.append(Boolean.valueOf(True))
                                elif "int" in p_str:
                                    args.append(Integer.valueOf(0))
                                else:
                                    args.append(None)
                            m.invoke(MC, args)
                            break
            except Exception:
                pass
        try:
            client_utils.run_on_ui_thread(_del)
        except Exception:
            pass

    def _send_msg(self, dialog_id, reply_obj, text, mention_user_id=None, mention_name=None):
        def _ui_send():
            try:
                entities = None
                if mention_user_id and mention_name and not str(mention_name).startswith("@"):
                    try:
                        ArrayList = jclass("java.util.ArrayList")
                        TL_inputMessageEntityMentionName = jclass("org.telegram.tgnet.TLRPC$TL_inputMessageEntityMentionName")
                        MC = jclass("org.telegram.messenger.MessagesController").getInstance(self._get_acc())
                        Long = jclass("java.lang.Long")
                        user_obj = MC.getUser(Long.valueOf(int(mention_user_id)))
                        if user_obj is not None:
                            input_user = MC.getInputUser(user_obj)
                            if input_user is not None:
                                ent = TL_inputMessageEntityMentionName()
                                ent.offset = 0
                                ent.length = len(str(mention_name))
                                ent.user_id = input_user
                                entities = ArrayList()
                                entities.add(ent)
                    except Exception:
                        entities = None

                if hasattr(client_utils, "send_message"):
                    params_dict = {"peer": int(dialog_id), "message": str(text)}
                    if reply_obj is not None:
                        params_dict["replyToMsg"] = reply_obj
                    if entities is not None:
                        params_dict["entities"] = entities
                    client_utils.send_message(params_dict)
                    return
            except Exception:
                pass
        try:
            client_utils.run_on_ui_thread(_ui_send)
        except Exception:
            pass

    def _get_instant_commands(self):
        cmds = {".nchelp", ".trolhelp", ".ncmods", ".ncreload", ".ncupdate", ".ncsetup", ".ncpack", ".ncmenu"}
        for mod in list(self.loaded_modules.values()):
            if hasattr(mod, "instant_commands"):
                cmds.update(mod.instant_commands)
        return cmds

    def _get_sent_commands(self):
        cmds = self._get_instant_commands()
        for mod in list(self.loaded_modules.values()):
            if hasattr(mod, "sent_commands"):
                cmds.update(mod.sent_commands)
        return cmds

    def _dispatch_command(self, cmd, reply_obj, dialog_id, messages_list):
        if getattr(self, "_ai_inline_command", None):
            reply_text = ""
            try:
                reply_text = str(getattr(reply_obj, "messageText", "") or "")
            except Exception:
                pass
            def _ai_result(data, error):
                answer = "Ошибка ИИ: " + str(error) if error else str(data.get("reply", ""))
                if answer.strip(): self._send_msg(dialog_id, reply_obj, answer)
            if self._ai_inline_command(cmd, reply_text=reply_text, callback=_ai_result):
                return
        if cmd == ".ncmenu":
            act, _ = self._get_active_activity()
            if act is not None:
                client_utils.run_on_ui_thread(lambda: self._open_bento_hub_menu(act))
            return

        if cmd == ".ncpack":
            self._export_encrypted_bundle(dialog_id)
            return

        if cmd == ".ncsetup":
            self._reset_onboarding_wizard()
            return

        if cmd in (".nchelp", ".trolhelp"):
            tier_txt = "PRO" if self._is_pro_activated() else "LITE"
            lines = [
                f"⚡ NULLCORE v{__version__} [{tier_txt}] | СПИСОК КОМАНД:\n",
                "🔧 Управление:",
                "• Свайп вверх от ника/заголовка — Bento-меню nullcore",
                "• .trolhelp / .nchelp — Список команд",
                "• .ncmenu — Открыть Bento-меню nullcore",
                "• .ncsetup — Запустить анимацию и мастер настройки",
                "• .ncpack — Зашифровать плагин и модули",
                "• .ncmods — Статус модулей",
                "• .ncupdate — Обновить модули"
            ]
            for mod in list(self.loaded_modules.values()):
                if hasattr(mod, "get_help_text"):
                    lines.append("\n" + str(mod.get_help_text()))
            self._send_msg(dialog_id, None, "\n".join(lines))
            self._toast("📋 Список команд отправлен в чат!")
            return

        if cmd == ".ncmods":
            tier_txt = "PRO 💎" if self._is_pro_activated() else "LITE ⚡"
            lines = [f"📦 СТАТУС МОДУЛЕЙ ({tier_txt}):"]
            for mod_id, meta in CLOUD_REGISTRY.items():
                act = mod_id in self.loaded_modules
                if meta.get("pro_only") and not self._is_pro_activated():
                    st = "🔒 ЗАБЛОКИРОВАН (Только PRO)"
                else:
                    st = "🟢 ВКЛЮЧЕН" if act else "⚪️ ВЫКЛЮЧЕН"
                lines.append(f"• {meta['full_name']}: {st}")
            self._send_msg(dialog_id, None, "\n".join(lines))
            return

        if cmd == ".ncreload":
            self._boot_modules(auto_download_missing=True)
            self._toast(f"♻️ Перезагружено! Активно: {len(self.loaded_modules)}")
            return

        if cmd == ".ncupdate":
            self._sync_all_modules()
            return

        for mod in list(self.loaded_modules.values()):
            try:
                if hasattr(mod, "handle_command"):
                    if mod.handle_command(cmd, reply_obj, dialog_id, messages_list):
                        if cmd not in (".tstop", ".trololostop"):
                            return
            except Exception:
                pass

    def _check_input_box(self, frag, dialog_id, messages_list):
        try:
            enter_view = getattr(frag, "chatActivityEnterView", None)
            if enter_view is None and hasattr(frag, "getChatActivityEnterView"):
                enter_view = frag.getChatActivityEnterView()
            if enter_view is None:
                return

            edit_field = getattr(enter_view, "messageEditText", None)
            if edit_field is None and hasattr(enter_view, "getEditField"):
                edit_field = enter_view.getEditField()
            if edit_field is None or not hasattr(edit_field, "getText"):
                return

            raw_txt = str(edit_field.getText()).strip().lower()
            if raw_txt not in self._get_instant_commands():
                return

            reply_obj = getattr(frag, "replyingMessageObject", None)
            if reply_obj is None and hasattr(frag, "getReplyingMessageObject"):
                reply_obj = frag.getReplyingMessageObject()
            if reply_obj is None:
                reply_obj = getattr(enter_view, "replyingMessageObject", None)
                if reply_obj is None and hasattr(enter_view, "getReplyingMessageObject"):
                    reply_obj = enter_view.getReplyingMessageObject()

            def _clear_ui():
                try:
                    edit_field.setText("")
                    if hasattr(enter_view, "hideTopPanel"):
                        enter_view.hideTopPanel()
                except Exception:
                    pass
                try:
                    act, _ = self._get_active_activity()
                    self._hide_keyboard_safely(act, edit_field)
                except Exception:
                    pass
            client_utils.run_on_ui_thread(_clear_ui)

            self._dispatch_command(raw_txt, reply_obj, dialog_id, messages_list)
        except Exception:
            pass

    def _core_radar_loop(self):
        time.sleep(0.8)
        while self.running:
            try:
                self._check_home_screen_onboarding()
                try:
                    activity, _fragment = self._get_active_activity()
                    decor = activity.getWindow().getDecorView() if activity is not None else None
                    if decor is not None and not bool(getattr(self, _ai_back_hooked, False)):
                        listener_cls = jclass(android.view.View)
                        class AIBackListener(dynamic_proxy(listener_cls)):
                            def onKey(self_cb, view, key_code, event):
                                if int(key_code) == 4 and int(event.getAction()) == 1 and self._ai_back_pressed(): return True
                                return False
                        self._ai_back_listener = AIBackListener()
                        decor.setOnKeyListener(self._ai_back_listener)
                        decor.setFocusableInTouchMode(True)
                        self._ai_back_hooked = True
                except Exception:
                    pass
                self._sync_gesture_zone()
                try:
                    activity, _ = self._get_active_activity()
                    if activity is not None:
                        self._ai_install_edge_gesture(activity)
                        self._ai_install_input_double_tap(activity)
                        if self.hub_menu_open and bool(self.get_setting("nc_ai_voice_wake", True)):
                            if bool(getattr(self, "_ai_voice_permission_pending", False)):
                                try:
                                    if int(activity.checkSelfPermission("android.permission.RECORD_AUDIO")) == 0:
                                        self._ai_voice_permission_pending = False
                                        self._ai_start_menu_wake()
                                except Exception:
                                    pass
                            elif getattr(self, "_ai_recognizer", None) is None:
                                self._ai_start_menu_wake()
                except Exception:
                    pass
                self._scan_active_chat()
                for mod in list(self.loaded_modules.values()):
                    if hasattr(mod, "on_tick"):
                        mod.on_tick()
            except Exception:
                pass
            time.sleep(0.12)

    def _scan_active_chat(self):
        frag = None
        if hasattr(client_utils, "get_last_fragment"):
            frag = client_utils.get_last_fragment()
        else:
            LaunchActivity = jclass("org.telegram.ui.LaunchActivity")
            frag = LaunchActivity.getLastFragment()

        if frag is None or "ChatActivity" not in str(frag.getClass().getName()):
            return

        dialog_id = int(frag.getDialogId())
        messages_list = getattr(frag, "messages", None)

        self._check_input_box(frag, dialog_id, messages_list)

        if messages_list is None or not hasattr(messages_list, "size"):
            return

        sent_cmds = self._get_sent_commands()
        count = min(int(messages_list.size()), 35)
        new_incoming = []

        for i in range(count - 1, -1, -1):
            msg_obj = messages_list.get(i)
            if msg_obj is None:
                continue

            msg_id = int(msg_obj.getId())
            if msg_id <= 0:
                continue

            raw_text = getattr(msg_obj, "messageText", None)
            text = str(raw_text).strip() if raw_text is not None else ""
            cmd = text.lower()
            is_out = bool(msg_obj.isOut() or msg_obj.isOutOwner())

            if is_out:
                self.my_msg_ids.add(msg_id)
                for mod in list(self.loaded_modules.values()):
                    if hasattr(mod, "on_outgoing_message"):
                        mod.on_outgoing_message(msg_obj, msg_id, dialog_id)

                ai_command = bool(getattr(self, "_ai_inline_command", None) and (cmd.startswith(".ai ") or cmd.startswith("." + str(self._ai_name()).lower() + " ") or cmd == ".tr" or cmd.startswith(".tr ") or cmd == ".sum" or cmd.startswith(".sum ")))
                if cmd in sent_cmds or ai_command:
                    self._delete_msg_id_for_all(msg_id, dialog_id)
                    if msg_id not in self.processed_msg_ids:
                        self.processed_msg_ids.add(msg_id)
                        reply_obj = getattr(msg_obj, "replyMessageObject", None)
                        self._dispatch_command(cmd, reply_obj, dialog_id, messages_list)
                continue

            if not is_out and msg_id not in self.processed_msg_ids:
                self.processed_msg_ids.add(msg_id)
                new_incoming.append((msg_id, msg_obj, text, cmd))

        if new_incoming:
            for mod in list(self.loaded_modules.values()):
                if hasattr(mod, "on_incoming_messages"):
                    mod.on_incoming_messages(new_incoming, dialog_id, messages_list)



    def _open_module_workspace(self, initial_module=None):
        """Open module settings in movable, resizable floating windows."""
        try:
            act, _frag = self._get_active_activity()
            if act is None:
                self._toast("Workspace недоступен без активного экрана", error=True)
                return
            Frame = jclass("android.widget.FrameLayout")
            Linear = jclass("android.widget.LinearLayout")
            Scroll = jclass("android.widget.ScrollView")
            Horizontal = jclass("android.widget.HorizontalScrollView")
            TV = jclass("android.widget.TextView")
            View = jclass("android.view.View")
            Gravity = jclass("android.view.Gravity")
            Color = jclass("android.graphics.Color")
            Shape = jclass("android.graphics.drawable.GradientDrawable")
            Click = jclass("android.view.View$OnClickListener")
            Touch = jclass("android.view.View$OnTouchListener")
            dm = act.getResources().getDisplayMetrics()
            density = float(dm.density)
            sw, sh = int(dm.widthPixels), int(dm.heightPixels)
            dp = lambda n: int(float(n) * density + 0.5)
            root = act.getWindow().getDecorView()
            try:
                sb_h = int(self._get_status_bar_height(act, root, dp))
            except Exception:
                sb_h = dp(28)
            try:
                nav_h = int(self._get_navigation_bar_height(act, dp))
            except Exception:
                nav_h = dp(24)
            if sb_h <= 0: sb_h = dp(28)
            if nav_h <= 0: nav_h = dp(24)
            overlay = Frame(act)
            overlay.setClickable(True)
            overlay.setFocusable(True)
            overlay.setBackgroundColor(_safe_color("#F708080C"))
            overlay.setFocusableInTouchMode(True)
            overlay.requestFocus()
            overlay.setClipChildren(False)
            overlay.setClipToPadding(False)
            try:
                overlay.setFrameRate(120.0, 0)
            except Exception:
                pass
            self._add_radial_glow(overlay, act, dp, sw, sh)
            try:
                overlay.setElevation(float(dp(44)))
                overlay.setTranslationZ(float(dp(44)))
            except Exception:
                pass
            root.addView(overlay, Frame.LayoutParams(-1, -1))
            overlay.bringToFront()
            if self.hub_menu_open:
                close_bento = getattr(self, "_bento_close_action", None)
                if callable(close_bento):
                    try:
                        close_bento()
                    except Exception:
                        pass

            modules = [
                ("trololo", "Trololo", "trololo"),
                ("ayucore", "AyuCore", "ayu"),
                ("autoroll", "AutoRoll", "autoroll"),
                ("friends", "Friends", "trololo"),
                ("gifttrader_helper", "GiftTrader", "gifttrader_helper"),
            ]
            windows = {}
            dock_tabs = {}
            dock_dots = {}
            dock_labels = {}
            z_order = []
            workspace_state_key = "nc_workspace_state_v1"
            try:
                saved_workspace = json.loads(str(self.get_setting(workspace_state_key, "{}") or "{}"))
                if not isinstance(saved_workspace, dict):
                    saved_workspace = {}
            except Exception:
                saved_workspace = {}
            saved_open_ids = [str(x) for x in saved_workspace.get("open", []) if isinstance(x, str)]
            saved_z_order = [str(x) for x in saved_workspace.get("z", []) if isinstance(x, str)]
            canvas = Frame(act)
            canvas.setClipChildren(False)
            canvas.setClipToPadding(False)
            try:
                canvas.setFrameRate(120.0, 0)
            except Exception:
                pass
            grid_layer = Frame(act)
            grid_layer.setClipChildren(False)
            grid_layer.setClipToPadding(False)
            grid_layer.setBackgroundColor(_safe_color("#F708080C"))
            canvas.addView(grid_layer, Frame.LayoutParams(-1, -1))
            grid_color = _safe_color("#12121A")
            grid_step = max(dp(18), dp(24))
            for grid_x in range(0, sw, grid_step):
                line = View(act)
                line.setBackgroundColor(grid_color)
                line_lp = Frame.LayoutParams(dp(1), -1)
                line_lp.gravity = Gravity.TOP | Gravity.LEFT
                line_lp.leftMargin = grid_x
                grid_layer.addView(line, line_lp)
            for grid_y in range(0, sh, grid_step):
                line = View(act)
                line.setBackgroundColor(grid_color)
                line_lp = Frame.LayoutParams(-1, dp(1))
                line_lp.gravity = Gravity.TOP | Gravity.LEFT
                line_lp.topMargin = grid_y
                grid_layer.addView(line, line_lp)
            overlay.addView(canvas, Frame.LayoutParams(-1, -1))
            parallax_controller = self._attach_parallax_controller(act, [grid_layer], dp)
            top = Linear(act)
            top.setOrientation(Linear.HORIZONTAL)
            top.setGravity(Gravity.CENTER_VERTICAL)
            top.setPadding(dp(14), dp(8), dp(10), dp(8))
            top.setBackgroundColor(_safe_color("#F409090D"))
            title = TV(act)
            title.setText("◈  Module Workspace")
            title.setTextColor(Color.WHITE)
            title.setTextSize(16)
            title.setTypeface(None, 1)
            title.setLayoutParams(Linear.LayoutParams(0, -2, 1.0))
            top.addView(title)
            close = TV(act)
            close.setText("✕")
            close.setTextColor(_safe_color("#8A8A96"))
            close.setTextSize(18)
            close.setPadding(dp(12), dp(4), dp(4), dp(4))
            window_count = TV(act)
            window_count.setText("0 окон")
            window_count.setTextColor(_safe_color("#8A8A96"))
            window_count.setTextSize(10)
            top.addView(window_count)
            cascade = TV(act)
            cascade.setText("⊞ Каскад")
            cascade.setTextColor(_safe_color("#00D2B8"))
            cascade.setTextSize(11)
            cascade.setPadding(dp(8), dp(5), dp(8), dp(5))
            top.addView(cascade)
            top.addView(close)
            top_lp = Frame.LayoutParams(-1, -2, Gravity.TOP)
            top_lp.topMargin = sb_h + dp(10)
            overlay.addView(top, top_lp)

            dock_scroll = Horizontal(act)
            dock_scroll.setHorizontalScrollBarEnabled(False)
            dock = Linear(act)
            dock.setOrientation(Linear.HORIZONTAL)
            dock.setPadding(dp(8), dp(6), dp(8), dp(6))
            dock_scroll.addView(dock)
            dock_lp = Frame.LayoutParams(-1, -2, Gravity.BOTTOM)
            overlay.addView(dock_scroll, dock_lp)

            max_w = max(dp(160), min(dp(360), sw - dp(24)))
            start_w = min(max(0, sw - dp(24)), dp(310))
            usable_h = max(dp(150), sh - sb_h - nav_h - dp(124))
            max_h = max(dp(150), min(dp(430), usable_h))
            min_w, min_h = min(dp(215), max_w), min(dp(165), max_h)

            def _save_geometry(module_id, window):
                try:
                    lp = window.getLayoutParams()
                    self.set_setting("nc_workspace_%s_x" % module_id, int(lp.leftMargin))
                    self.set_setting("nc_workspace_%s_y" % module_id, int(lp.topMargin))
                    self.set_setting("nc_workspace_%s_w" % module_id, int(lp.width))
                    self.set_setting("nc_workspace_%s_h" % module_id, int(lp.height))
                except Exception:
                    pass

            def _save_workspace_state():
                try:
                    state = {"open": list(windows.keys()), "z": [mid for mid in z_order if mid in windows]}
                    self.set_setting(workspace_state_key, json.dumps(state, separators=(",", ":")))
                except Exception:
                    pass
                try:
                    window_count.setText(str(len(windows)) + (" окно" if len(windows) == 1 else " окна" if 2 <= len(windows) <= 4 else " окон"))
                    for tab_id, dot in dock_dots.items():
                        dot.setVisibility(View.VISIBLE if tab_id in windows else View.INVISIBLE)
                    for tab_id, label_view in dock_labels.items():
                        label_view.setTextColor(_safe_color("#00D2B8" if tab_id in windows else "#FFFFFF"))
                except Exception:
                    pass

            def _focus(module_id):
                item = windows.get(module_id)
                if item:
                    try:
                        item["view"].bringToFront()
                        item["view"].setElevation(float(dp(18)))
                        item["view"].setTranslationZ(float(dp(18)))
                    except Exception:
                        pass
                    if module_id in z_order:
                        z_order.remove(module_id)
                    z_order.append(module_id)
                _save_workspace_state()
                for tab_id, tab in list(dock_tabs.items()):
                    try:
                        bg = tab.getBackground()
                        bg.setStroke(dp(1.5) if tab_id in windows else dp(1), _safe_color("#00A896" if tab_id in windows else "#23232F"))
                        bg.invalidateSelf()
                    except Exception:
                        pass

            def _close_window(module_id):
                item = windows.pop(module_id, None)
                if item is not None:
                    window_view = item["view"]
                    try:
                        _save_geometry(module_id, window_view)
                        pulse = item.get("pulse")
                        if pulse is not None:
                            pulse.cancel()
                        class RemoveWindow(dynamic_proxy(jclass("java.lang.Runnable"))):
                            def run(self_end):
                                try: canvas.removeView(window_view)
                                except Exception: pass
                        window_view.animate().translationY(float(dp(160))).scaleX(0.35).scaleY(0.35).alpha(0.0).setDuration(200).withLayer().withEndAction(RemoveWindow()).start()
                    except Exception:
                        try: canvas.removeView(window_view)
                        except Exception: pass
                if module_id in z_order:
                    z_order.remove(module_id)
                _save_workspace_state()
                if z_order:
                    _focus(z_order[-1])

            def _cascade_windows():
                start_x, start_y = dp(12), sb_h + dp(62)
                step = dp(26)
                for index, module_id in enumerate(list(z_order)):
                    item = windows.get(module_id)
                    if not item:
                        continue
                    view = item["view"]
                    lp = view.getLayoutParams()
                    lp.leftMargin = min(max(0, sw - int(lp.width)), start_x + index * step)
                    lp.topMargin = min(max(sb_h + dp(56), sh - nav_h - dp(68) - int(lp.height)), start_y + index * step)
                    view.setLayoutParams(lp)
                    _save_geometry(module_id, view)
                if z_order:
                    _focus(z_order[-1])

            class CascadeWindows(dynamic_proxy(Click)):
                def onClick(self_cb, view):
                    _cascade_windows()
            cascade.setOnClickListener(CascadeWindows())
            self._attach_spring_touch(cascade)

            def _open_window(module_id, label, cloud_id):
                if module_id in windows:
                    _focus(module_id)
                    return
                mod = self.loaded_modules.get(cloud_id)
                if module_id == "friends" and mod is not None and hasattr(mod, "_load_friends"):
                    try:
                        mod._load_friends()
                    except Exception:
                        pass
                elif module_id == "autoroll" and mod is not None and hasattr(mod, "_load_roll_stats"):
                    try:
                        mod._load_roll_stats()
                    except Exception:
                        pass
                shell = Frame(act)
                shell_bg = Shape()
                shell_bg.setShape(Shape.RECTANGLE)
                shell_bg.setColor(_safe_color("#FF111117"))
                shell_bg.setCornerRadius(float(dp(15)))
                shell_bg.setStroke(dp(1), _safe_color("#262634"))
                glass_bg = self._make_glass_background(dp, 15, True)
                shell.setBackground(glass_bg if glass_bg is not None else shell_bg)
                shell_glow = self._attach_breathing_stroke(shell, shell.getBackground(), dp, 1900)
                try:
                    shell.setFrameRate(120.0, 0)
                except Exception:
                    pass
                shell.setClipToOutline(True)
                try:
                    shell.setElevation(float(dp(18)))
                except Exception:
                    pass
                w = int(self.get_setting("nc_workspace_%s_w" % module_id, start_w))
                h = int(self.get_setting("nc_workspace_%s_h" % module_id, min(max_h, dp(340))))
                w = max(min_w, min(max_w, w))
                h = max(min_h, min(max_h, h))
                x = int(self.get_setting("nc_workspace_%s_x" % module_id, dp(12)))
                y = int(self.get_setting("nc_workspace_%s_y" % module_id, max(dp(60), (sh - h) // 2)))
                x = max(0, min(max(0, sw - w), x))
                y = max(sb_h + dp(56), min(max(sb_h + dp(56), sh - nav_h - dp(68) - h), y))
                shell_lp = Frame.LayoutParams(w, h)
                shell_lp.gravity = Gravity.TOP | Gravity.LEFT
                shell_lp.leftMargin, shell_lp.topMargin = x, y
                shell.setLayoutParams(shell_lp)

                body = Linear(act)
                body.setOrientation(Linear.VERTICAL)
                body.setPadding(dp(10), dp(8), dp(10), dp(8))
                shell.addView(body, Frame.LayoutParams(-1, -1))
                bar = Linear(act)
                bar.setOrientation(Linear.HORIZONTAL)
                bar.setGravity(Gravity.CENTER_VERTICAL)
                heading = TV(act)
                heading.setText(label)
                heading.setTextColor(Color.WHITE)
                heading.setTextSize(14)
                heading.setTypeface(None, 1)
                heading.setLayoutParams(Linear.LayoutParams(0, -2, 1.0))
                bar.addView(heading)
                minimize = TV(act)
                minimize.setText("—")
                minimize.setTextColor(_safe_color("#8A8A96"))
                minimize.setPadding(dp(8), dp(3), dp(8), dp(3))
                bar.addView(minimize)
                window_close = TV(act)
                window_close.setText("✕")
                window_close.setTextColor(_safe_color("#8A8A96"))
                window_close.setPadding(dp(8), dp(3), dp(2), dp(3))
                bar.addView(window_close)
                body.addView(bar)

                scroll = Scroll(act)
                scroll.setVerticalScrollBarEnabled(False)
                scroll.setLayoutParams(Linear.LayoutParams(-1, 0, 1.0))
                contents = Linear(act)
                contents.setOrientation(Linear.VERTICAL)
                scroll.addView(contents)
                body.addView(scroll)
                resize = TV(act)
                resize.setText("◢")
                resize.setTextColor(_safe_color("#00A896"))
                resize.setGravity(Gravity.RIGHT | Gravity.CENTER_VERTICAL)
                resize.setPadding(0, dp(2), dp(2), 0)
                body.addView(resize, Linear.LayoutParams(-1, dp(20)))
                windows[module_id] = {"view": shell, "scroll": scroll, "contents": contents, "minimize": minimize, "pulse": shell_glow}
                canvas.addView(shell)
                shell.setAlpha(0.0)
                shell.setTranslationY(float(dp(160)))
                shell.setScaleX(0.35)
                shell.setScaleY(0.35)
                Overshoot = jclass("android.view.animation.OvershootInterpolator")
                shell.animate().translationY(0.0).alpha(1.0).scaleX(1.0).scaleY(1.0).setDuration(260).setInterpolator(Overshoot(0.85)).withLayer().start()
                _focus(module_id)

                if mod is None or not hasattr(mod, "get_settings_items"):
                    info = TV(act)
                    info.setText("Модуль выключен или ещё не загружен. Включите его в Bento и откройте Workspace снова.")
                    info.setTextColor(_safe_color("#8A8A96"))
                    info.setTextSize(12)
                    info.setPadding(dp(6), dp(12), dp(6), dp(8))
                    contents.addView(info)
                else:
                    try:
                        raw_items = list(mod.get_settings_items() or [])
                        if module_id == "trololo":
                            raw_items = [it for it in raw_items if "Френдлист" not in str(getattr(it, "text", "") or "")]
                        elif module_id == "friends":
                            selected, started = [], False
                            for it in raw_items:
                                if "Френдлист" in str(getattr(it, "text", "") or ""):
                                    started = True
                                if started:
                                    selected.append(it)
                            raw_items = selected
                        rendered = 0
                        for setting in raw_items:
                            text = str(getattr(setting, "text", "") or "").strip()
                            kind = type(setting).__name__
                            if not text or kind == "Divider":
                                continue
                            if kind == "Header":
                                row = TV(act)
                                row.setText(text)
                                row.setTextColor(_safe_color("#00A896"))
                                row.setTextSize(12)
                                row.setPadding(dp(4), dp(10), dp(4), dp(4))
                                contents.addView(row)
                                continue
                            row = Linear(act)
                            row.setOrientation(Linear.HORIZONTAL)
                            row.setGravity(Gravity.CENTER_VERTICAL)
                            row.setPadding(dp(8), dp(7), dp(8), dp(7))
                            row_bg = Shape()
                            row_bg.setShape(Shape.RECTANGLE)
                            row_bg.setColor(_safe_color("#111117"))
                            row_bg.setStroke(dp(1), _safe_color("#23232F"))
                            row_bg.setCornerRadius(float(dp(10)))
                            row.setBackground(row_bg)
                            row_lp = Linear.LayoutParams(-1, -2)
                            row_lp.bottomMargin = dp(5)
                            contents.addView(row, row_lp)
                            label_tv = TV(act)
                            label_tv.setText(text)
                            label_tv.setTextColor(Color.WHITE)
                            label_tv.setTextSize(12)
                            label_tv.setLayoutParams(Linear.LayoutParams(0, -2, 1.0))
                            row.addView(label_tv)
                            if kind == "Switch":
                                key = getattr(setting, "key", None)
                                default = bool(getattr(setting, "default", False))
                                current = bool(self.get_setting(key, default)) if key else default
                                callback = getattr(setting, "on_change", None)
                                def _make_toggle(k=key, initial=current, cb=callback):
                                    state = {"on": initial}
                                    value = TV(act)
                                    def update():
                                        value.setText("ON" if state["on"] else "OFF")
                                        value.setTextColor(_safe_color("#00A896" if state["on"] else "#8A8A96"))
                                    update()
                                    class Toggle(dynamic_proxy(Click)):
                                        def onClick(self_cb, view):
                                            new_value = not state["on"]
                                            try:
                                                if cb is not None and cb(bool(new_value)) is False:
                                                    return
                                                if k:
                                                    self.set_setting(k, bool(new_value))
                                                state["on"] = new_value
                                                update()
                                            except Exception as exc:
                                                self._toast("Настройка: " + str(exc), error=True)
                                    value.setOnClickListener(Toggle())
                                    self._attach_spring_touch(value)
                                    return value
                                row.addView(_make_toggle())
                            elif kind == "Selector":
                                key = getattr(setting, "key", None)
                                options = list(getattr(setting, "items", []) or [])
                                default = int(getattr(setting, "default", 0) or 0)
                                idx = int(self.get_setting(key, default)) if key else default
                                if options:
                                    idx %= len(options)
                                    selector = TV(act)
                                    def update_selector(v=selector, i=idx, opts=options):
                                        v.setText(str(opts[i]) + "  ›")
                                        v.setTextColor(_safe_color("#00A896"))
                                        v.setTextSize(11)
                                    update_selector()
                                    callback = getattr(setting, "on_change", None)
                                    def _make_select_next(setting_key=key, setting_default=default, choices=options, view_ref=selector, on_change=callback):
                                        class SelectNext(dynamic_proxy(Click)):
                                            def onClick(self_cb, view):
                                                idx = (int(self.get_setting(setting_key, setting_default)) + 1) % len(choices) if setting_key else (setting_default + 1) % len(choices)
                                                if setting_key:
                                                    self.set_setting(setting_key, idx)
                                                update_selector(view_ref, idx, choices)
                                                try:
                                                    if on_change is not None:
                                                        on_change(idx)
                                                except Exception:
                                                    pass
                                        return SelectNext()
                                    selector.setOnClickListener(_make_select_next())
                                    self._attach_spring_touch(selector)
                                    row.addView(selector)
                            else:
                                callback = getattr(setting, "on_click", None)
                                if callback is not None:
                                    class ItemClick(dynamic_proxy(Click)):
                                        def onClick(self_cb, view):
                                            try:
                                                callback(label_tv)
                                            except Exception as exc:
                                                self._toast("Действие: " + str(exc), error=True)
                                    row.setOnClickListener(ItemClick())
                                    row.setClickable(True)
                            rendered += 1
                        if not rendered:
                            empty = TV(act)
                            empty.setText("Для этого модуля нет доступных настроек.")
                            empty.setTextColor(_safe_color("#8A8A96"))
                            empty.setTextSize(12)
                            contents.addView(empty)
                    except Exception as exc:
                        error = TV(act)
                        error.setText("Не удалось загрузить настройки: " + str(exc))
                        error.setTextColor(_safe_color("#8A8A96"))
                        error.setTextSize(12)
                        contents.addView(error)

                class FocusWindow(dynamic_proxy(Touch)):
                    def onTouch(self_cb, view, event):
                        try:
                            if int(event.getActionMasked()) == 0:
                                _focus(module_id)
                        except Exception:
                            pass
                        return False
                shell.setClickable(True)
                shell.setOnTouchListener(FocusWindow())
                drag = {"sx": 0.0, "sy": 0.0, "x": x, "y": y}
                class DragWindow(dynamic_proxy(Touch)):
                    def onTouch(self_cb, view, event):
                        try:
                            action = int(event.getActionMasked())
                            if action == 0:
                                _focus(module_id)
                                drag["sx"], drag["sy"] = float(event.getRawX()), float(event.getRawY())
                                lp = shell.getLayoutParams()
                                drag["x"], drag["y"] = int(lp.leftMargin), int(lp.topMargin)
                                return True
                            if action == 2:
                                dx = int(float(event.getRawX()) - drag["sx"])
                                dy = int(float(event.getRawY()) - drag["sy"])
                                lp = shell.getLayoutParams()
                                lp.leftMargin = max(0, min(max(0, sw - int(lp.width)), drag["x"] + dx))
                                lp.topMargin = max(sb_h + dp(56), min(max(sb_h + dp(56), sh - nav_h - dp(68) - int(lp.height)), drag["y"] + dy))
                                shell.setLayoutParams(lp)
                                return True
                            if action == 1:
                                lp = shell.getLayoutParams()
                                edge = dp(8)
                                max_x = max(0, sw - int(lp.width))
                                min_y = sb_h + dp(56)
                                max_y = max(min_y, sh - nav_h - dp(68) - int(lp.height))
                                if lp.leftMargin <= edge:
                                    lp.leftMargin = 0
                                elif max_x - lp.leftMargin <= edge:
                                    lp.leftMargin = max_x
                                if lp.topMargin - min_y <= edge:
                                    lp.topMargin = min_y
                                elif max_y - lp.topMargin <= edge:
                                    lp.topMargin = max_y
                                lp.leftMargin = max(0, min(max_x, int(lp.leftMargin)))
                                lp.topMargin = max(min_y, min(max_y, int(lp.topMargin)))
                                shell.setLayoutParams(lp)
                                _save_geometry(module_id, shell)
                                return True
                        except Exception:
                            return False
                        return True
                bar.setOnTouchListener(DragWindow())

                size_state = {"sx": 0.0, "sy": 0.0, "w": w, "h": h}
                class ResizeWindow(dynamic_proxy(Touch)):
                    def onTouch(self_cb, view, event):
                        try:
                            action = int(event.getActionMasked())
                            if action == 0:
                                _focus(module_id)
                                size_state["sx"], size_state["sy"] = float(event.getRawX()), float(event.getRawY())
                                lp = shell.getLayoutParams()
                                size_state["w"], size_state["h"] = int(lp.width), int(lp.height)
                                return True
                            if action == 2:
                                dx = int(float(event.getRawX()) - size_state["sx"])
                                dy = int(float(event.getRawY()) - size_state["sy"])
                                lp = shell.getLayoutParams()
                                lp.width = max(min_w, min(sw - dp(16), size_state["w"] + dx))
                                lp.height = max(min_h, min(sh - sb_h - nav_h - dp(124), size_state["h"] + dy))
                                lp.leftMargin = max(0, min(max(0, sw - int(lp.width)), int(lp.leftMargin)))
                                min_y = sb_h + dp(56)
                                max_y = max(min_y, sh - nav_h - dp(68) - int(lp.height))
                                lp.topMargin = max(min_y, min(max_y, int(lp.topMargin)))
                                shell.setLayoutParams(lp)
                                return True
                            if action == 1:
                                lp = shell.getLayoutParams()
                                edge = dp(8)
                                max_x = max(0, sw - int(lp.width))
                                min_y = sb_h + dp(56)
                                max_y = max(min_y, sh - nav_h - dp(68) - int(lp.height))
                                if lp.leftMargin <= edge:
                                    lp.leftMargin = 0
                                elif max_x - lp.leftMargin <= edge:
                                    lp.leftMargin = max_x
                                if lp.topMargin - min_y <= edge:
                                    lp.topMargin = min_y
                                elif max_y - lp.topMargin <= edge:
                                    lp.topMargin = max_y
                                lp.leftMargin = max(0, min(max_x, int(lp.leftMargin)))
                                lp.topMargin = max(min_y, min(max_y, int(lp.topMargin)))
                                shell.setLayoutParams(lp)
                                _save_geometry(module_id, shell)
                                return True
                        except Exception:
                            return False
                        return True
                resize.setOnTouchListener(ResizeWindow())

                class Minimize(dynamic_proxy(Click)):
                    def onClick(self_cb, view):
                        _close_window(module_id)
                minimize.setOnClickListener(Minimize())
                class CloseWindow(dynamic_proxy(Click)):
                    def onClick(self_cb, view):
                        _close_window(module_id)
                window_close.setOnClickListener(CloseWindow())
                self._attach_spring_touch(minimize)
                self._attach_spring_touch(window_close)

            def _make_open_tab(mid, tab_label, cid):
                class OpenTab(dynamic_proxy(Click)):
                    def onClick(self_cb, view):
                        if mid in windows: _close_window(mid)
                        else: _open_window(mid, tab_label, cid)
                return OpenTab()

            for module_id, label, cloud_id in modules:
                tab = Linear(act)
                tab.setOrientation(Linear.HORIZONTAL)
                tab.setGravity(Gravity.CENTER)
                tab.setPadding(dp(14), dp(9), dp(14), dp(9))
                tab_bg = Shape()
                tab_bg.setShape(Shape.RECTANGLE)
                tab_bg.setColor(_safe_color("#111117"))
                tab_bg.setStroke(dp(1), _safe_color("#23232F"))
                tab_bg.setCornerRadius(float(dp(12)))
                tab.setBackground(tab_bg)
                tab_label = TV(act)
                tab_label.setText(label)
                tab_label.setTextColor(_safe_color("#FFFFFF"))
                tab_label.setTextSize(12)
                tab_label.setGravity(Gravity.CENTER)
                tab.addView(tab_label)
                dot = View(act)
                dot.setBackgroundColor(_safe_color("#00D2B8"))
                dot_lp = Linear.LayoutParams(dp(5), dp(5))
                dot_lp.leftMargin = dp(6)
                tab.addView(dot, dot_lp)
                dot.setVisibility(View.INVISIBLE)
                tab_lp = Linear.LayoutParams(-2, -2)
                tab_lp.rightMargin = dp(6)
                dock.addView(tab, tab_lp)
                dock_tabs[module_id] = tab
                dock_dots[module_id] = dot
                dock_labels[module_id] = tab_label
                tab.setOnClickListener(_make_open_tab(module_id, label, cloud_id))
                self._attach_spring_touch(tab)

            class CloseWorkspace(dynamic_proxy(Click)):
                def onClick(self_cb, view):
                    for module_id, item in list(windows.items()):
                        _save_geometry(module_id, item["view"])
                    _save_workspace_state()
                    self._stop_parallax_controller(parallax_controller)
                    for window_item in list(windows.values()):
                        try:
                            pulse = window_item.get("pulse")
                            if pulse is not None:
                                pulse.cancel()
                        except Exception:
                            pass
                    try:
                        root.removeView(overlay)
                    except Exception:
                        pass
            close.setOnClickListener(CloseWorkspace())
            self._attach_spring_touch(close)
            top.bringToFront()
            dock_scroll.bringToFront()
            restore_order = saved_z_order + [mid for mid in saved_open_ids if mid not in saved_z_order]
            for restore_id in restore_order:
                for module_id, label, cloud_id in modules:
                    if module_id == restore_id:
                        _open_window(module_id, label, cloud_id)
                        break
            if initial_module:
                for module_id, label, cloud_id in modules:
                    if module_id == initial_module or cloud_id == initial_module:
                        _open_window(module_id, label, cloud_id)
                        break
            if not windows:
                _open_window("trololo", "Trololo", "trololo")
            _save_workspace_state()
            return overlay
        except Exception as exc:
            self._toast("Не удалось открыть Workspace: " + str(exc), error=True)
            return None

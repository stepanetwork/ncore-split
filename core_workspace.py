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

        if bool(self.get_setting("nc_onboarding_done_v13", False)):
            self._boot_modules(auto_download_missing=True)

        threading.Thread(target=self._core_radar_loop, daemon=True).start()

    def on_plugin_unload(self):
        self.running = False
        self._remove_gesture_zone()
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
                self._sync_gesture_zone()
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

                if cmd in sent_cmds:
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


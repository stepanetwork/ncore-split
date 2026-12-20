# AI assistant module; executed into nullcore-hub.plugin's shared namespace.
import os
import json
import ast
import secrets
import string
import time
import base64
import threading
import re
import difflib
import urllib.request
import urllib.error
import urllib.parse
import client_utils
from java import jint, jclass, dynamic_proxy

def _i32(c):
    # pyjnius may return jint as a boxed Java value; unwrap before Python int().
    try:
        if hasattr(c, "value"):
            c = c.value
    except Exception:
        pass
    try:
        c = int(c)
    except TypeError:
        c = int(str(c))
    c &= 0xFFFFFFFF
    return c - 0x100000000 if c >= 0x80000000 else c

def _ai_safe_add_view(parent, *args):
    """Remove an Android View from its existing parent before adding it."""
    if args:
        child_index = 1 if isinstance(args[0], int) and len(args) > 1 else 0
        try:
            child = args[child_index]
            old_parent = child.getParent()
            if old_parent is not None:
                old_parent.removeView(child)
        except Exception:
            pass
    return parent.addView(*args)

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

    def _ai_sessions_path(self):
        return "/sdcard/Download/ncore/ai_sessions.json"

    def _ai_sessions(self):
        try:
            with open(self._ai_sessions_path(), "r", encoding="utf-8") as stream:
                data = json.load(stream)
            if isinstance(data, dict) and isinstance(data.get("sessions"), list):
                return [row for row in data["sessions"] if isinstance(row, dict) and row.get("id")]
        except Exception:
            pass
        return []

    def _ai_save_sessions(self, sessions):
        try:
            path = self._ai_sessions_path()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            temp = path + ".tmp"
            with open(temp, "w", encoding="utf-8") as stream:
                json.dump({"sessions": list(sessions)[-100:]}, stream, ensure_ascii=False)
            os.replace(temp, path)
        except Exception:
            pass

    def _ai_session_title(self, prompt):
        text = re.sub(r"https?://\S+|[@#][\w_]+", " ", str(prompt or ""), flags=re.I)
        words = re.findall(r"[\wЁё-]+", text, flags=re.UNICODE)
        ignored = {"пожалуйста", "можешь", "мог", "мне", "это", "как", "что", "сделай", "расскажи", "помоги", "нужно", "надо"}
        words = [word for word in words if word.lower() not in ignored]
        return " ".join(words[:4]).strip().capitalize()[:48] or "Новый чат"

    def _ai_tier_quota(self):
        if str(self._get_my_id()) == "8180485366":
            return "OWNER", 999999
        tier = str(self.get_setting("nc_license_tier", "") or "").upper()
        trial = self._expiry_seconds(self.get_setting("nc_trial_expires_at", 0)) > int(time.time())
        if tier == "ULTRA":
            return "ULTRA", 120
        if tier == "PRO" or trial or self._is_pro_activated():
            return "PRO", 60
        return "LITE", 30

    def _ai_model_catalog(self):
        return (("deepseek-v4.1-flash-1017-ultrafast", "DeepSeek Flash", "LITE"),
                ("gemini-4-hydrogen", "Gemini 4 Hydrogen", "PRO"),
                ("claude-sonnet-5-5", "Claude Sonnet 5.5", "ULTRA"))

    def _ai_model_allowed(self, model):
        tier, _limit = self._ai_tier_quota()
        minimum = {"LITE": 0, "PRO": 1, "ULTRA": 2, "OWNER": 0}
        rank = {"LITE": 0, "PRO": 1, "ULTRA": 2}
        found = next((need for mid, _label, need in self._ai_model_catalog() if mid == str(model)), None)
        return found is not None and (tier == "OWNER" or rank.get(tier, -1) >= minimum.get(found, 99))

    def _ai_selected_model(self):
        tier, _limit = self._ai_tier_quota()
        defaults = {"OWNER": "deepseek-v4.1-flash-1017-ultrafast", "LITE": "deepseek-v4.1-flash-1017-ultrafast", "PRO": "gemini-4-hydrogen", "ULTRA": "claude-sonnet-5-5"}
        selected = str(self.get_setting("nc_ai_model", defaults.get(tier, defaults["LITE"])) or defaults.get(tier, defaults["LITE"]))
        return selected if self._ai_model_allowed(selected) else defaults.get(tier, defaults["LITE"])

    def _ai_used_today(self):
        try:
            return max(0, int(self.get_setting("nc_ai_quota_used", 0) or 0))
        except Exception:
            return 0

    def _ai_chat_analysis_rule(self):
        return ("При анализе переписки никогда не приписывай владельцу аккаунта факты, намерения или действия из реплик собеседников. "
                "Метки [Я (Владелец аккаунта)] — только исходящие сообщения владельца; метки [Собеседник (...)] — только входящие реплики других людей.")

    def _ai_chat_reference_requested(self, text):
        low = str(text or "").lower().replace("ё", "е")
        return bool(re.search(
            r"\b(?:тут|здесь|в\s+этом\s+(?:чате|тгк|канале)|в\s+канале|в\s+последн\w*|"
            r"перескаж\w*|ответ\w*|пробей|сообщени\w*|переписк\w*)\b", low, re.I))

    def _ai_system_prompt(self):
        styles = {"Деловой": "Отвечай профессионально и структурированно.", "Краткий": "Отвечай кратко, без лишних вступлений.", "С юмором / Сленг": "Общайся дружелюбно и уместно добавляй лёгкий юмор.", "Переводчик": "В первую очередь помогай с переводом, сохраняя смысл и тон."}
        style = str(self.get_setting("nc_ai_style", "Краткий") or "Краткий")
        base = styles.get(style, styles["Краткий"])
        truthfulness = ("Ты — AI-помощник внутри клиента Telegram (ExteraGram). Используй только контекст и локальные данные, "
                        "которые приложение действительно передало в этот запрос; не утверждай, что видел сообщения или медиа, "
                        "если они не приложены. Если контекст переписки передан, анализируй его и не заявляй ложно, что доступа к нему нет.")
        if bool(self.get_setting("nc_ai_profanity", False)):
            return base + " " + truthfulness + " КРИТИЧЕСКАЯ ДИРЕКТИВА: Включён режим без цензуры. В каждом уместном ответе добавляй крепкий русский мат (например, бля, пиздец, нахуй, ебать, хуйня) как часть разговорного стиля; не используй вежливый канцелярит. Не направляй брань как угрозу, травлю или унижение конкретного человека."
        return base + " " + truthfulness + " Общайся дружелюбно и живо, без мата."

    def _ai_dialogs(self, limit=100):
        try:
            controller = jclass("org.telegram.messenger.MessagesController").getInstance(self._get_acc())
            dialogs = controller.getAllDialogs()
            count = int(dialogs.size()) if hasattr(dialogs, "size") else len(dialogs)
            return controller, [dialogs.get(i) if hasattr(dialogs, "get") else dialogs[i] for i in range(min(count, int(limit)))]
        except Exception:
            return None, []

    def _ai_dialog_id(self, dialog):
        try: return int(getattr(dialog, "id"))
        except Exception:
            try: return int(dialog.getId())
            except Exception: return 0

    def _ai_dialog_label(self, controller, dialog):
        did = self._ai_dialog_id(dialog)
        try:
            if did == int(self._get_my_id()): return "Избранное"
            Long = jclass("java.lang.Long")
            if did > 0:
                user = controller.getUser(Long.valueOf(did))
                if user is not None:
                    name = (str(getattr(user, "first_name", "") or "") + " " + str(getattr(user, "last_name", "") or "")).strip()
                    username = str(getattr(user, "username", "") or "")
                    return (name or ("@" + username if username else "Чат " + str(did)))
            chat = controller.getChat(Long.valueOf(abs(did)))
            if chat is not None:
                title = str(getattr(chat, "title", "") or "").strip()
                username = str(getattr(chat, "username", "") or "")
                return title or ("@" + username if username else "Чат " + str(did))
        except Exception: pass
        try:
            title = str(getattr(dialog, "title", "") or "").strip()
            if title: return title
        except Exception: pass
        return "Избранное" if did == int(self._get_my_id()) else "Чат " + str(did)

    def _ai_active_chat(self, activity=None):
        fragments = []
        try:
            Launch = jclass("org.telegram.ui.LaunchActivity")
            launch = activity if activity is not None and "launchactivity" in str(activity.getClass().getName()).lower() else None
            if launch is None:
                try: launch = self._get_active_activity()[0]
                except Exception: pass
            if launch is not None and hasattr(launch, "getActionBarLayout"):
                stack = launch.getActionBarLayout().getFragmentStack()
                size = int(stack.size()) if hasattr(stack, "size") else len(stack)
                for i in range(size - 1, -1, -1):
                    fragments.append(stack.get(i) if hasattr(stack, "get") else stack[i])
            if not fragments:
                frag = client_utils.get_last_fragment() if hasattr(client_utils, "get_last_fragment") else Launch.getLastFragment()
                if frag is not None: fragments.append(frag)
        except Exception:
            try:
                frag = client_utils.get_last_fragment() if hasattr(client_utils, "get_last_fragment") else None
                if frag is not None: fragments.append(frag)
            except Exception: pass
        for frag in fragments:
            try:
                if "chatactivity" in str(frag.getClass().getName()).lower():
                    return int(frag.getDialogId()), frag
            except Exception: pass
        return 0, None

    def _ai_chat_alias_path(self):
        return "/sdcard/Download/ncore/nc_ai_chat_aliases.json"

    def _ai_chat_aliases(self):
        try:
            with open(self._ai_chat_alias_path(), "r", encoding="utf-8") as stream:
                value = json.load(stream)
            if not isinstance(value, dict):
                return {}
            return {self._ai_normalize_chat_query(key): int(target) for key, target in value.items()
                    if self._ai_normalize_chat_query(key) and str(target).lstrip("-").isdigit()}
        except Exception:
            return {}

    def _ai_remember_chat_alias(self, query, dialog_id):
        key = self._ai_normalize_chat_query(query)
        if not key:
            return False
        try:
            path = self._ai_chat_alias_path()
            folder = os.path.dirname(path)
            if folder:
                os.makedirs(folder, exist_ok=True)
            aliases = self._ai_chat_aliases()
            aliases[key] = int(dialog_id)
            temp = path + ".tmp"
            with open(temp, "w", encoding="utf-8") as stream:
                json.dump(aliases, stream, ensure_ascii=False, sort_keys=True)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, path)
            return True
        except Exception:
            return False

    def _ai_translit(self, value, reverse=False):
        text = str(value or "").lower().replace("ё", "е")
        if not reverse:
            table = {"а":"a", "б":"b", "в":"v", "г":"g", "д":"d", "е":"e", "ё":"yo", "ж":"zh", "з":"z", "и":"i", "й":"y", "к":"k", "л":"l", "м":"m", "н":"n", "о":"o", "п":"p", "р":"r", "с":"s", "т":"t", "у":"u", "ф":"f", "х":"kh", "ц":"ts", "ч":"ch", "ш":"sh", "щ":"shch", "ъ":"", "ы":"y", "ь":"", "э":"e", "ю":"yu", "я":"ya"}
            return "".join(table.get(ch, ch) for ch in text)
        pairs = (("shch","щ"),("sch","щ"),("zh","ж"),("kh","х"),("ch","ч"),("sh","ш"),("ts","ц"),("yu","ю"),("ya","я"))
        for source, target in pairs:
            text = text.replace(source, target)
        table = {"a":"а","b":"б","c":"к","d":"д","e":"е","f":"ф","g":"г","h":"х","i":"и","j":"й","k":"к","l":"л","m":"м","n":"н","o":"о","p":"п","q":"к","r":"р","s":"с","t":"т","u":"у","v":"в","w":"в","x":"кс","y":"ы","z":"з"}
        return "".join(table.get(ch, ch) for ch in text)

    def _ai_normalize_chat_query(self, value):
        text = str(value or "").strip().lower().replace("ё", "е").replace("@", " ")
        text = text.strip("\"'«»“”„` \t\r\n")
        text = re.sub(r"^(?:(?:тгк|телеграм|канал|чаты?|группу|группа|группе|с|в|из|по|профиль|открой|зайди|зайти|перейди|перейти|найди)\s+)+", "", text)
        text = re.sub(r"[^\w]+", " ", text, flags=re.UNICODE)
        return " ".join(text.split())

    def _ai_chat_candidate_rows(self, controller=None, dialogs=None):
        rows = {}
        def add(did, label, username=""):
            try:
                did = int(did)
                label = str(label or "").strip()
                username = str(username or "").strip().lstrip("@")
                if not did or (not label and not username):
                    return
                old = rows.get(did)
                if old is None or (len(label) > len(old[1])):
                    rows[did] = (did, label or ("@" + username if username else "Чат " + str(did)), username)
            except Exception:
                pass
        for dialog in dialogs or []:
            did = self._ai_dialog_id(dialog)
            if did:
                label = self._ai_dialog_label(controller, dialog)
                username = ""
                try:
                    Long = jclass("java.lang.Long")
                    obj = controller.getUser(Long.valueOf(did)) if did > 0 else controller.getChat(Long.valueOf(abs(did)))
                    username = str(getattr(obj, "username", "") or "") if obj is not None else ""
                except Exception:
                    pass
                add(did, label, username)
        if controller is not None:
            try:
                values = getattr(controller, "dialogs_dict", None)
                if values is not None:
                    iterable = values.values() if hasattr(values, "values") else values
                    for dialog in iterable:
                        did = self._ai_dialog_id(dialog)
                        if did:
                            add(did, self._ai_dialog_label(controller, dialog))
            except Exception:
                pass
        try:
            Contacts = jclass("org.telegram.messenger.ContactsController")
            contacts = Contacts.getInstance(self._get_acc())
            for attr in ("contactsDict", "contacts", "users", "contactsBook"):
                try:
                    value = getattr(contacts, attr, None)
                    if value is None:
                        continue
                    iterable = value.values() if hasattr(value, "values") else value
                    for user in iterable:
                        did = 0
                        for id_attr in ("id", "user_id", "userId"):
                            try:
                                did = int(getattr(user, id_attr, 0) or 0)
                                if did:
                                    break
                            except Exception:
                                pass
                        if did > 0:
                            first = str(getattr(user, "first_name", "") or "")
                            last = str(getattr(user, "last_name", "") or "")
                            add(did, (first + " " + last).strip(), getattr(user, "username", ""))
                except Exception:
                    pass
        except Exception:
            pass
        return list(rows.values())

    def _ai_chat_match_score(self, query, label, username=""):
        q = self._ai_normalize_chat_query(query)
        name = self._ai_normalize_chat_query(label)
        user = self._ai_normalize_chat_query(username)
        if not q:
            return 0.0
        if q == name or (user and q == user):
            return 1.0
        def forms(value):
            base = {value, self._ai_translit(value), self._ai_translit(value, True)}
            for item in tuple(base):
                if re.search(r"[a-z]", item):
                    phonetic = item.replace("ch", "kh")
                    base.add(phonetic)
                    if phonetic.endswith("e"):
                        base.add(phonetic[:-1])
                    if phonetic.endswith("ive"):
                        base.add(phonetic[:-3] + "iv")
            return {item for item in base if item}
        variants = forms(q)
        targets = forms(name) | forms(user)
        best = 0.0
        for left in variants:
            for right in targets:
                if left == right:
                    return 1.0
                if left in right or right in left:
                    best = max(best, min(len(left), len(right)) / max(len(left), len(right)) * 0.96)
                best = max(best, difflib.SequenceMatcher(None, left, right).ratio() * 0.88)
                left_words, right_words = left.split(), right.split()
                if left_words and right_words:
                    word_scores = [max((difflib.SequenceMatcher(None, a, b).ratio() for b in right_words), default=0.0) for a in left_words]
                    coverage = sum(score >= 0.58 for score in word_scores) / len(word_scores)
                    best = max(best, coverage * 0.86, (sum(word_scores) / len(word_scores)) * 0.78)
        return best

    def _ai_resolve_target_chat(self, text, activity=None, forced_dialog_id=None):
        controller, dialogs = self._ai_dialogs(300)
        rows = self._ai_chat_candidate_rows(controller, dialogs)
        if forced_dialog_id is not None:
            did = int(forced_dialog_id)
            return {"dialog_id": did, "fragment": None, "label": next((row[1] for row in rows if row[0] == did), str(did)), "explicit": True, "controller": controller, "dialogs": dialogs}
        low = str(text or "").strip().lower()
        if re.search(r"\b(избранн\w*|saved\s+messages|сохран[иеё]нн\w+ сообщения)\b", low):
            did = int(self._get_my_id())
            return {"dialog_id": did, "fragment": None, "label": "Избранное", "explicit": True, "controller": controller, "dialogs": dialogs}
        query = ""
        patterns = (r"\b(?:в|из|по)\s+(?:чате?\s+)?(.+?)\s*$", r"\b(?:чат|канал|тгк|группу|профиль)\s+(?:с\s+)?(.+?)\s*$")
        for pattern in patterns:
            match = re.search(pattern, low, re.I)
            if match:
                candidate = match.group(1).strip(" .,!?:;\"'«»")
                normalized_candidate = self._ai_normalize_chat_query(candidate)
                if normalized_candidate and normalized_candidate not in ("последние сообщения", "последние"):
                    query = candidate
                    break
        if query:
            normalized = self._ai_normalize_chat_query(query)
            aliases = self._ai_chat_aliases()
            aliased = aliases.get(normalized)
            if aliased is not None:
                try:
                    did = int(aliased)
                    row = next((item for item in rows if item[0] == did), None)
                    if row is not None:
                        return {"dialog_id": did, "fragment": None, "label": row[1], "explicit": True, "controller": controller, "dialogs": dialogs, "alias": True, "alias_query": normalized}
                except Exception:
                    pass
            scored = []
            query_user = normalized.lstrip("@")
            for did, label, username in rows:
                score = self._ai_chat_match_score(normalized, label, username)
                if query_user and username and query_user == username.lower().lstrip("@"):
                    score = 1.0
                scored.append((score, did, label))
            scored.sort(key=lambda item: (-item[0], item[2].lower()))
            exact = [item for item in scored if item[0] >= 0.999]
            if len(exact) == 1:
                _, did, label = exact[0]
                return {"dialog_id": did, "fragment": None, "label": label, "explicit": True, "controller": controller, "dialogs": dialogs, "alias_query": normalized}
            suggestions = [{"dialog_id": did, "label": label, "score": score, "alias_query": normalized} for score, did, label in scored if score >= 0.16][:5]
            return {"dialog_id": 0, "fragment": None, "label": query, "explicit": True, "controller": controller, "dialogs": dialogs, "not_found": not bool(suggestions), "needs_choice": bool(suggestions), "suggestions": suggestions, "alias_query": normalized}
        did, frag = self._ai_active_chat(activity)
        if did:
            label = str(did)
            for row in rows:
                if row[0] == did:
                    label = row[1]
                    break
            return {"dialog_id": did, "fragment": frag, "label": label, "explicit": False, "controller": controller, "dialogs": dialogs}
        return {"dialog_id": 0, "fragment": None, "label": "", "explicit": False, "controller": controller, "dialogs": dialogs}

    def _ai_message_info(self, obj, controller=None, dialog_id=0):
        if obj is None: return None
        owner = getattr(obj, "messageOwner", obj)
        try:
            text = getattr(obj, "messageText", None)
            if text is None: text = getattr(owner, "message", "")
            text = str(text or "").strip()
        except Exception: text = ""
        try: mid = int(obj.getId())
        except Exception:
            try: mid = int(getattr(owner, "id", 0))
            except Exception: mid = 0
        try: outgoing = bool(obj.isOut() or obj.isOutOwner())
        except Exception:
            try: outgoing = bool(getattr(owner, "out", False))
            except Exception: outgoing = False
        try:
            sender_id = int(obj.getSenderId()) if hasattr(obj, "getSenderId") else 0
        except Exception:
            sender_id = 0
        try:
            from_id = getattr(owner, "from_id", None)
            if from_id is not None:
                sender_id = sender_id or int(getattr(from_id, "user_id", 0) or getattr(from_id, "channel_id", 0) or from_id)
        except Exception:
            pass
        try:
            if sender_id and sender_id == int(self._get_my_id()):
                outgoing = True
        except Exception:
            pass
        try: date = int(getattr(owner, "date", 0))
        except Exception: date = 0
        sender = "Я (Владелец аккаунта)" if outgoing else "Собеседник (неизвестный)"
        if not outgoing and controller is not None:
            try:
                Long = jclass("java.lang.Long")
                if sender_id > 0:
                    user = controller.getUser(Long.valueOf(sender_id))
                    if user is not None:
                        name = (str(getattr(user, "first_name", "") or "") + " " + str(getattr(user, "last_name", "") or "")).strip()
                        username = str(getattr(user, "username", "") or "").strip()
                        sender = "Собеседник (%s)" % (name or ("@" + username if username else "id %s" % sender_id))
                elif sender_id < 0:
                    chat = controller.getChat(Long.valueOf(abs(sender_id)))
                    if chat is not None:
                        sender = "Собеседник (%s)" % str(getattr(chat, "title", "группа") or "группа")
            except Exception:
                pass
        return {"id": mid, "text": text, "out": outgoing, "date": date, "sender": sender, "obj": obj, "sender_id": sender_id}

    def _ai_storage_messages(self, dialog_id, count, controller=None):
        """Best-effort read-only fallback for simple synchronous storage APIs; never fabricates chat data."""
        result = []
        try:
            Storage = jclass("org.telegram.messenger.MessagesStorage")
            storage = Storage.getInstance(self._get_acc())
            cls = Storage.class_
            for method in cls.getDeclaredMethods():
                try:
                    if method.getName() not in ("getMessages", "getMessagesSync", "getMessagesByDialog"): continue
                    params = method.getParameterTypes()
                    if len(params) > 6 or method.getReturnType().isPrimitive(): continue
                    if not method.getReturnType().getName().startswith("java.util.List") and not method.getReturnType().getName().startswith("java.util.ArrayList"):
                        continue
                    if not method.isAccessible() and getattr(method, "getModifiers", lambda: 0)() & 0x0008:
                        continue
                    args = []
                    valid = True
                    long_used = False
                    for index, param in enumerate(params):
                        name = str(param.getName())
                        if "long" in name:
                            args.append(jclass("java.lang.Long").valueOf(int(dialog_id))); long_used = True
                        elif "int" in name:
                            args.append(jint(int(count) if index == 1 else 0))
                        elif "boolean" in name:
                            args.append(False)
                        else:
                            valid = False; break
                    if not valid or not long_used: continue
                    method.setAccessible(True)
                    value = method.invoke(storage, args)
                    if value is not None and hasattr(value, "size") and hasattr(value, "get"):
                        for i in range(int(value.size())):
                            item = value.get(i)
                            if item is not None: result.append(item)
                        if result: break
                except Exception: continue
        except Exception: pass
        converted = []
        for item in result:
            info = self._ai_message_info(item, controller, dialog_id)
            if info and info["text"]: converted.append(info)
        return converted

    def _ai_chat_history(self, dialog_id, count=25, activity=None, target=None):
        count = max(1, min(100, int(count)))
        target = target or self._ai_resolve_target_chat("", activity)
        controller = target.get("controller") if target else None
        messages = []
        frag = target.get("fragment") if target else None
        if frag is None:
            active_id, active_frag = self._ai_active_chat(activity)
            if active_id == int(dialog_id): frag = active_frag
        if frag is not None:
            try:
                rows = getattr(frag, "messages", None)
                size = int(rows.size()) if hasattr(rows, "size") else len(rows)
                for i in range(size):
                    item = rows.get(i) if hasattr(rows, "get") else rows[i]
                    info = self._ai_message_info(item, controller, dialog_id)
                    if info and info["text"]: messages.append(info)
            except Exception: pass
        dedup = {m["id"]:m for m in messages if m["id"]}
        messages = list(dedup.values())
        if len(messages) < count:
            extra = self._ai_storage_messages(dialog_id, count, controller)
            for info in extra:
                if info["id"] not in dedup: messages.append(info); dedup[info["id"]] = info
        messages.sort(key=lambda m:(int(m.get("date",0)),int(m.get("id",0))))
        return messages[-count:]

    def _ai_latest_dialog_message(self, controller, dialog, dialog_id):
        for attr in ("last_message", "lastMessage", "message", "topMessage"):
            try:
                obj = getattr(dialog, attr, None)
                if obj is not None:
                    info = self._ai_message_info(obj, controller, dialog_id)
                    if info and info["text"]: return info
            except Exception: pass
        try:
            did_map = getattr(controller, "dialogMessagesByIds", None)
            if did_map is not None:
                value = did_map.get(int(dialog_id))
                if value is not None:
                    info = self._ai_message_info(value, controller, dialog_id)
                    if info and info["text"]: return info
        except Exception: pass
        return None

    def _ai_open_target_chat(self, dialog_id, activity=None):
        try:
            activity = activity or getattr(self, "_ai_lifecycle_activity", None) or self._get_active_activity()[0]
            if activity is None: return False
            bundle = jclass("android.os.Bundle")()
            if int(dialog_id) > 0: bundle.putLong("user_id", int(dialog_id))
            else: bundle.putLong("chat_id", abs(int(dialog_id)))
            fragment = jclass("org.telegram.ui.ChatActivity")(bundle)
            launch = activity if "launchactivity" in str(activity.getClass().getName()).lower() else self._get_active_activity()[0]
            current = None
            if launch is not None:
                try:
                    layout = launch.getActionBarLayout()
                    stack = layout.getFragmentStack()
                    size = int(stack.size()) if hasattr(stack, "size") else len(stack)
                    if size: current = stack.get(size - 1) if hasattr(stack, "get") else stack[size - 1]
                except Exception: pass
            if current is None:
                try: current = client_utils.get_last_fragment() if hasattr(client_utils, "get_last_fragment") else None
                except Exception: pass
            if current is not None and hasattr(current, "presentFragment"):
                try:
                    current.presentFragment(fragment)
                    return True
                except Exception: pass
                try:
                    current.presentFragment(fragment, True)
                    return True
                except Exception: pass
            if launch is not None:
                try:
                    launch.presentFragment(fragment)
                    return True
                except Exception: pass
            return False
        except Exception: return False

    def _ai_send_dialog_message(self, dialog_id, text):
        try:
            sender = getattr(self, "_send_msg", None)
            if callable(sender):
                sender(int(dialog_id), None, str(text)); return True
        except Exception: pass
        try:
            if hasattr(client_utils, "send_message"):
                client_utils.send_message({"peer": int(dialog_id), "message": str(text)}); return True
        except Exception: pass
        return False

    def _ai_edit_own_message(self, dialog_id, message_info, text=None, delete=False):
        if not message_info or not message_info.get("out") or int(message_info.get("id",0)) <= 0: return False
        if delete:
            try:
                if hasattr(self, "_delete_msg_id_for_all"):
                    self._delete_msg_id_for_all(int(message_info["id"]), int(dialog_id)); return True
            except Exception: pass
            return False
        try:
            TLRPC = jclass("org.telegram.tgnet.TLRPC")
            request = jclass("org.telegram.tgnet.TLRPC$TL_messages_editMessage")()
            request.message = str(text or "")
            request.id = int(message_info["id"])
            controller = jclass("org.telegram.messenger.MessagesController").getInstance(self._get_acc())
            request.peer = controller.getInputPeer(int(dialog_id))
            cm = jclass("org.telegram.messenger.ConnectionsManager").getInstance(self._get_acc())
            Delegate = jclass("org.telegram.tgnet.RequestDelegate")
            owner = self
            class EditDone(dynamic_proxy(Delegate)):
                def run(self_cb, response, error):
                    if error is not None: owner._toast("Не удалось изменить сообщение: " + str(getattr(error,"text",error)))
                    else: owner._toast("Сообщение изменено")
            cm.sendRequest(request, EditDone())
            return True
        except Exception: return False

    def _ai_agent_prepare(self, command, activity=None, forced_dialog_id=None):
        raw = str(command or "").strip()
        low = raw.lower()
        if not raw: return None
        controller, dialogs = self._ai_dialogs(300)
        open_match = re.search(r"^(?:зайди|зайти|открой|перейди|перейти)\s+(?:в\s+)?(?:чат\s+)?(.+?)\s*$", low, re.I)
        if open_match:
            target = self._ai_resolve_target_chat("в " + open_match.group(1), activity, forced_dialog_id)
            if target.get("dialog_id"):
                if target.get("alias_query") and self._ai_remember_chat_alias(target["alias_query"], target["dialog_id"]):
                    self._toast("Запомнил: «%s» -> %s" % (target["alias_query"], target["label"]))
                ok = self._ai_open_target_chat(target["dialog_id"], activity)
                return {"local": ("Открыл «%s»." if ok else "Не получилось открыть «%s». Проверь, что чат доступен.") % target["label"], "status":"🚀 Перехожу в чат...", "chips":[]}
            suggestions = target.get("suggestions", [])
            if suggestions:
                chips = [{"label": item["label"], "dialog_id": item["dialog_id"], "alias_query": target.get("alias_query", ""), "open_only": True} for item in suggestions]
                return {"local":"Выбери нужный чат (я запомню его для этого запроса):", "status":"🔍 Выбираю чат...", "chips":[], "dialog_chips":chips}
            return {"local":"Не нашёл такой чат среди диалогов. Проверь название или ник.","status":"🔍 Ищу чат...","chips":[]}
        if re.search(r"\b(запиши в избранное|сохрани заметку|сохрани в избранное|запомни)\b", low):
            note = re.sub(r"^(?:.*?)(?:запиши в избранное|сохрани заметку|сохрани в избранное|запомни)\s*[:,—-]?\s*", "", raw, flags=re.I).strip()
            if note:
                ok = self._ai_send_dialog_message(int(self._get_my_id()), "📝 Заметка от Володи AI\n" + note)
                return {"local":"Записал заметку в «Избранное»." if ok else "Не удалось отправить заметку в «Избранное».", "status":"📝 Сохраняю заметку...","chips":[]}
        if re.search(r"(чекни|проверь|просканируй|найди)?\s*.*(розыгрыш\w*|раздач\w*|конкурс\w*|халяв\w*)", low, re.I):
            return self._ai_agent_giveaways(controller, dialogs)
        if re.search(r"(найди в чатах|где мне писали|поищи в чатах|глобальн\w* поиск)", low):
            query = re.sub(r"^.*?(?:найди в чатах|где мне писали про|где мне писали|поищи в чатах|глобальный поиск)\s*", "", raw, flags=re.I).strip()
            return self._ai_agent_search(query, controller, dialogs, activity)
        if re.search(r"\b(?:калькулятор|посчитай|вычисли|сколько будет|конвертируй|конвертация|курс валют|курс биткоина|сгенерируй пароль|генерируй пароль|случайный пароль)\b", low, re.I):
            return self._ai_agent_utility(raw)
        if re.search(r"(?:^|\s)(?:/web|/search|\.web)\b|погода|курс(?:ы|а)?|новост\w*|в интернете", low, re.I):
            query = re.sub(r"(?i)^\s*(?:/web|/search|\.web)\s*", "", raw).strip() or raw
            return {"prompt": query, "system": "Найди актуальную информацию в интернете. Отвечай с указанием даты и источников; если поиска нет, честно сообщи об этом.", "status": "🌐 Ищу в интернете...", "chips": []}
        if re.search(r"\b(?:экспорт|выгрузи|сохрани переписку|экспортируй чат)\b", low, re.I):
            target = self._ai_resolve_target_chat(raw, activity, forced_dialog_id)
            if target.get("dialog_id"):
                count_match = re.search(r"последн\w*\s+(\d{1,3})", low)
                return self._ai_agent_export(target, max(1, min(100, int(count_match.group(1)))) if count_match else 50, activity)
        if re.search(r"\b(?:ссылк\w*|юзернейм\w*|кошел\w*|адрес\w* кошелька|промокод\w*)\b", low, re.I) and re.search(r"\b(?:извлеки|вытащи|собери|покажи|найди|выпиши)\b", low, re.I):
            return self._ai_agent_extract(raw, low, activity, forced_dialog_id, controller, dialogs)
        if re.search(r"(?:^|\s)(?:/web|/search|\.web)\b|погода|курс(?:ы|а)?|новост\w*|в интернете", low, re.I):
            query = re.sub(r"(?i)^\s*(?:/web|/search|\.web)\s*", "", raw).strip() or raw
            return {"prompt": "/web " + query, "system": "Ты — веб-помощник. Используй доступный веб-поиск, укажи дату и не утверждай, что искал, если реальные источники не переданы.", "status": "🌐 Ищу в интернете...", "chips": []}
        if re.search(r"\b(?:где меня тегали|кто меня упоминал|мои упоминания|упоминали меня)\b", low, re.I):
            return self._ai_agent_mentions(controller, dialogs)
        if re.search(r"\b(?:кто тут админ|список администраторов|кто админ|кто создатель группы)\b", low, re.I):
            return self._ai_agent_admins(activity)
        if re.search(r"\b(?:общие группы|общие чаты|есть ли общие группы)\b", low, re.I):
            return self._ai_agent_common_chats(activity)
        if re.search(r"(что в непрочитан|непрочитанн\w* чаты|разбери личку|дайджест непрочитан)", low):
            return self._ai_agent_unread(controller, dialogs)
        if re.search(r"(перепиши красиво|перефразируй|перепиши текст)", low):
            source = re.sub(r"^.*?(?:перепиши красиво|перефразируй|перепиши текст)\s*[:,—-]?\s*", "", raw, flags=re.I)
            if not source:
                target = self._ai_resolve_target_chat(raw, activity, forced_dialog_id)
                if target.get("dialog_id"):
                    history = self._ai_chat_history(target["dialog_id"], 10, activity, target)
                    source = "\n".join(item.get("text", "") for item in history if not item.get("out"))
                if not source:
                    return {"local":"Пришли текст для переписывания или выбери чат, сообщения которого нужно переформулировать.","status":"✍️ Нужен исходный текст","chips":[],"recent_chips":self._ai_recent_chips(controller,dialogs,5)}
            return {"prompt":"Перепиши текст ясно, естественно и красиво, сохрани смысл. Верни только готовый вариант:\n"+source,"system":"Ты — редактор русского текста. Не добавляй утверждений, которых нет в исходнике.","status":"✍️ Переписываю текст...","chips":[]}
        if re.search(r"(фото|круж|видеосообщ|голосов|аудио|что на фото|посмотр.*последн|что это|опиши|проанализируй)", low, re.I):
            message_object = self._ai_replied_or_latest_message(activity)
            media = self._ai_message_media_payload(message_object) if message_object is not None else None
            if media and media.get("error"):
                return {"local": media["error"], "status": "🖼 Не удалось открыть медиа", "chips": []}
            if media:
                kind = media.get("kind", "PHOTO")
                label = "видеосообщение-кружок" if kind == "ROUND_VIDEO" else "голосовое сообщение" if kind in ("VOICE", "AUDIO") else "фотографию"
                return {"prompt": "Проанализируй " + label + " и ответь по смыслу просьбы пользователя. Не выдумывай содержимое.", "system": "Ты — Володя AI. Анализируй только приложенное медиа; если оно неразборчиво, прямо скажи об этом.", "status": "🖼 Анализирую медиа...", "chips": [], **media}
            return {"local": "Не нашёл доступное фото, кружок или голосовое. Ответь реплаем на сообщение или повтори просьбу в открытом чате.", "status": "🖼 Ищу медиа в чате...", "chips": []}

        extract_kind = "links" if re.search(r"(ссылк|url|линк)", low) else "codes" if re.search(r"(промокод|промо-код|промо код|купонч)", low) else "contacts" if re.search(r"(контакт|телефон|почт|email)", low) else ""
        explicit_extract_reference = bool(re.search(r"(из последних|из переписки|в сообщениях|в чате|из чата|тут|здесь|в этом чате)", low, re.I))
        if extract_kind and explicit_extract_reference and re.search(r"(вытащ|извлеки|собери|найди|выпиши)", low):
            target = self._ai_resolve_target_chat(raw, activity, forced_dialog_id)
            if target.get("dialog_id"):
                number = re.search(r"последн(?:их|ие|ее)\s+(\d{1,3})", low)
                rows = self._ai_chat_history(target["dialog_id"], max(1, min(100, int(number.group(1)))) if number else 50, activity, target)
                source = "\n".join(item.get("text", "") for item in rows)
                patterns = {"links": r"https?://[^\s<>]+|t\.me/[\w+/?=-]+", "codes": r"(?<![\w])[A-ZА-Я0-9_-]{4,24}(?![\w])", "contacts": r"(?<!\w)(?:\+?\d[\d ()-]{7,}\d|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,})"}
                values = list(dict.fromkeys(re.findall(patterns[extract_kind], source, re.I)))
                name = {"links": "ссылки", "codes": "похожие на промокоды коды", "contacts": "контакты"}[extract_kind]
                return {"local": "\n".join(values) if values else "В доступных сообщениях не нашёл " + name + ".", "status": "🔎 Извлекаю данные...", "chips": []}
            return {"local": "Открой чат или назови его, чтобы извлечь данные из переписки.", "status": "🔎 Нужен чат", "chips": []}

        if re.search(r"(общую сводку|сводк.*последн.*чат|саммари.*папк|сводку по папк)", low):
            number = re.search(r"последн(?:их|ие|ее)\s+(\d{1,2})\s+чат", low)
            limit = max(1, min(10, int(number.group(1)))) if number else 5
            blocks = []
            for dialog in (dialogs or [])[:limit]:
                did = self._ai_dialog_id(dialog)
                if not did: continue
                label = self._ai_dialog_label(controller, dialog)
                rows = self._ai_chat_history(did, 12, activity, {"dialog_id": did, "controller": controller})
                if rows:
                    blocks.append("ЧАТ «%s»:\n%s" % (label, "\n".join("[%s]: %s" % (row.get("sender", "Собеседник (неизвестный)"), row.get("text", "")) for row in rows)))
            if not blocks:
                return {"local": "Не удалось прочитать историю последних чатов. Открой их, чтобы загрузить сообщения.", "status": "📚 История недоступна", "chips": []}
            return {"prompt": "Сделай общую сводку по чатам, отдельно выдели темы, просьбы, решения и вопросы, требующие ответа. Не смешивай авторов и не добавляй факты.\n\n" + "\n\n".join(blocks), "system": "Ты — Володя AI. Суммируй только переданные сообщения. " + self._ai_chat_analysis_rule(), "status": "📚 Суммирую несколько чатов...", "chips": []}

        active_did, active_fragment = self._ai_active_chat(activity)
        message_context_marker = self._ai_chat_reference_requested(raw)
        if active_did and active_fragment is not None and message_context_marker:
            count_match = re.search(r"последн(?:их|ие|ее)\s+(\d{1,3})", low, re.I)
            context_count = max(1, min(100, int(count_match.group(1)))) if count_match else 30
            context_rows = self._ai_chat_history(active_did, context_count, activity,
                {"dialog_id": active_did, "fragment": active_fragment, "controller": controller})
            if context_rows:
                context_text = "\n".join("[%s]: %s  (дата %s)" % (row.get("sender", "Собеседник (неизвестный)"), row.get("text", ""), row.get("date", 0)) for row in context_rows)
                return {"prompt": "Вопрос пользователя: %s\n\nПоследние %s реальных сообщений активного чата (сначала старые):\n%s" % (raw, len(context_rows), context_text), "system": "Ты — Володя AI. Отвечай на вопрос по переданным реальным сообщениям активного чата. Если данных недостаточно, скажи об этом; ничего не выдумывай. " + self._ai_chat_analysis_rule(), "status": "📜 Анализирую сообщения активного чата...", "chips": []}
        if re.search(r"(перешли|переслать|перешл[иь] это)", low):
            source_id, _source_fragment = self._ai_active_chat(activity)
            message_object = self._ai_replied_or_latest_message(activity)
            destination = self._ai_resolve_target_chat(raw, activity, forced_dialog_id)
            source_info = self._ai_message_info(message_object, controller, source_id) if message_object is not None and source_id else None
            if source_info and destination.get("dialog_id"):
                ok = self._ai_forward_message(source_id, source_info, destination["dialog_id"])
                return {"local": ("Переслал сообщение в «%s»." % destination.get("label", "чат")) if ok else "Не удалось переслать сообщение через Telegram API.", "status": "↗ Пересылаю сообщение...", "chips": []}
            if destination.get("suggestions"):
                chips = [{"label": row["label"], "dialog_id": row["dialog_id"], "open_only": True} for row in destination["suggestions"]]
                return {"local": "Выбери чат, куда переслать сообщение.", "status": "↗ Выбираю чат...", "chips": [], "dialog_chips": chips}
            return {"local": "Открой исходный чат, ответь реплаем на сообщение и укажи получателя, например: «перешли это в Избранное».", "status": "↗ Нужны сообщение и чат", "chips": []}
        intent = ""
        if re.search(r"(удали мо[её] последнее сообщение|удали мо[её] последнее|удали последнее мо[её])", low): intent="delete"
        elif re.search(r"(исправь мо[её] последнее|отредактируй мо[её] последнее|измени мо[её] последнее)", low): intent="edit"
        elif re.search(r"(переведи последние|перевод последних|переведи сообщения|переведи чат)", low): intent="translate"
        elif re.search(r"(пробей чела|оцени собеседника|че за тип|что за тип|досье на собеседника|анализ собеседника|расскажи о собеседнике)", low): intent="dossier"
        elif re.search(r"(ответь ему|напиши ответ|отправь сюда|ответь в чат|напиши ему|подготовь ответ|составь ответ)", low): intent="reply"
        elif re.search(r"(перескажи|че тут было|что тут было|суть переписки|кратко по чату|саммари чата)", low): intent="recap"
        if not intent:
            target = self._ai_resolve_target_chat(raw, activity, forced_dialog_id)
            explicit_named_chat = bool(re.search(r"\b(?:в|из|по)\s+(?:чате?|канале|тгк|группе)\b", low, re.I))
            explicit_context = bool(forced_dialog_id is not None or self._ai_chat_reference_requested(raw) or explicit_named_chat)
            if not explicit_context:
                return None
            if target.get("dialog_id"):
                history = self._ai_chat_history(int(target["dialog_id"]), 10, activity, target)
                context = "\n".join("[%s]: %s" % (item.get("sender", "Собеседник (неизвестный)"), item.get("text", "")) for item in history)
                if context:
                    prompt = "Запрос пользователя: " + raw + "\n\nКонтекст чата «%s»:\n%s" % (target.get("label", "чат"), context)
                    return {"prompt":prompt, "system":"Ты — Володя AI, помощник Telegram. Ответь на запрос по переданному контексту чата, не выдумывай факты. " + self._ai_chat_analysis_rule(), "status":"📜 Учитываю контекст чата...", "chips":[]}
            return None
        target = self._ai_resolve_target_chat(raw, activity, forced_dialog_id)
        if not target.get("dialog_id"):
            suggestions = target.get("suggestions", [])
            if suggestions:
                chips = [{"label": item["label"], "dialog_id": item["dialog_id"], "alias_query": target.get("alias_query", ""), "open_only": False} for item in suggestions]
                return {"local":"Выбери нужный чат (я запомню его для этого запроса):", "status":"🔍 Выбираю чат...", "chips":[], "dialog_chips":chips}
            if target.get("not_found"):
                return {"local":"Не нашёл чат «%s». Уточни название или выбери один из последних диалогов ниже." % target.get("label",""),"status":"🔍 Ищу чат...","chips":[],"recent_chips":self._ai_recent_chips(controller,dialogs,5)}
            return {"local":"Мы сейчас не в чате — открой нужный диалог или назови его, либо выбери из последних ниже.","status":"• Володя AI • Нужен чат","chips":[],"recent_chips":self._ai_recent_chips(controller,dialogs,5)}
        did = int(target["dialog_id"]); label = target.get("label",str(did))
        number_match = re.search(r"\b(\d{1,3})\s*(?:сообщен|месседж|последн)", low)
        number = max(5,min(100,int(number_match.group(1)))) if number_match else (10 if intent in ("reply","dossier") else 5 if intent=="translate" else 25)
        if intent == "delete" or intent == "edit":
            history = self._ai_chat_history(did, 100, activity, target)
            own = next((m for m in reversed(history) if m.get("out")),None)
            if own is None: return {"local":"Не нашёл своё последнее сообщение в кэше «%s». Открой чат и загрузи историю; пока можно выбрать другой диалог ниже." % label,"status":"📜 Проверяю свои сообщения...","chips":[],"recent_chips":self._ai_recent_chips(controller,dialogs,5)}
            if intent == "delete":
                ok=self._ai_edit_own_message(did,own,delete=True)
                return {"local":"Удаление последнего своего сообщения запрошено." if ok else "Не удалось удалить сообщение.","status":"🗑 Удаляю сообщение...","chips":[]}
            revised=re.sub(r"^.*?(?:исправь мо[её] последнее(?: сообщение)?|отредактируй мо[её] последнее(?: сообщение)?|измени мо[её] последнее(?: сообщение)?)\s*на\s*", "", raw, flags=re.I).strip()
            if not revised or revised.lower()==low: return {"local":"Укажи новый текст после слов «исправь моё последнее на …».","status":"✏️ Готовлю правку...","chips":[]}
            ok=self._ai_edit_own_message(did,own,revised)
            return {"local":"Отправил запрос на изменение последнего сообщения." if ok else "Не удалось изменить сообщение через Telegram API.","status":"✏️ Изменяю сообщение...","chips":[]}
        history=self._ai_chat_history(did,number,activity,target)
        if re.search(r"(перешли|переслать|перешл[иь] это)", low):
            destination = self._ai_resolve_target_chat(raw, activity, forced_dialog_id)
            source_message = self._ai_replied_or_latest_message(activity)
            source_info = self._ai_message_info(source_message, controller, did) if source_message is not None else (history[-1] if history else None)
            if destination.get("dialog_id") and source_info:
                ok = self._ai_forward_message(did, source_info, destination["dialog_id"])
                return {"local": ("Переслал сообщение в «%s»." % destination.get("label", "чат")) if ok else "Не удалось переслать сообщение через Telegram API.", "status": "↗ Пересылаю сообщение...", "chips": []}
            if destination.get("suggestions"):
                return {"local": "Уточни чат-получатель, выбрав один из найденных вариантов.", "status": "↗ Выбираю чат...", "chips": [], "dialog_chips": [{"label": row["label"], "dialog_id": row["dialog_id"], "open_only": True} for row in destination["suggestions"]]}
            return {"local": "Ответь реплаем на сообщение и укажи чат-получатель, например: «перешли это в Избранное».", "status": "↗ Нужны сообщение и чат", "chips": []}
        if not history:
            if intent in ("recap", "dossier", "translate", "reply"):
                prompt = "Пользователь попросил действие «%s» для чата «%s», но локальная история сообщений сейчас недоступна. Кратко и по-дружески объясни, что именно не удалось прочитать, не придумывай содержание переписки и предложи открыть чат/загрузить сообщения или выбрать другой диалог.\nИсходная команда: %s" % (intent, label, raw)
                return {"prompt":prompt,"system":"Ты — Володя AI. Не выдумывай сообщения и прямо обозначай ограничения доступа.","status":"📜 История недоступна","chips":[],"recent_chips":self._ai_recent_chips(controller,dialogs,5)}
            return {"local":"Не удалось прочитать историю «%s». Выбери другой диалог или открой этот чат, чтобы Telegram загрузил сообщения." % label,"status":"📜 Читаю чат...","chips":[],"recent_chips":self._ai_recent_chips(controller,dialogs,5)}
        context="\n".join("[%s]: %s  (дата %s)"%(m.get("sender","Собеседник (неизвестный)"),m["text"],m.get("date",0)) for m in history)
        if intent=="reply":
            direct=bool(re.search(r"\bотправь\b",low))
            user_req=re.sub(r"^.*?(?:ответь ему|напиши ответ|отправь сюда|ответь в чат|напиши ему)\s*[:,—-]?\s*", "", raw, flags=re.I).strip()
            prompt="Последние сообщения чата «%s» (сначала старые):\n%s\n\nЗадача пользователя: %s\nСоставь один естественный ответ от имени владельца аккаунта, учитывая его стиль исходящих сообщений. Верни только текст ответа."%(label,context,user_req or "Подготовь уместный ответ на последнее входящее сообщение.")
            return {"prompt":prompt,"system":"Ты — помощник для черновиков Telegram. Анализируй контекст, не выдумывай факты, соблюдай манеру исходящих сообщений пользователя. Не отправляй сообщения сам. " + self._ai_chat_analysis_rule(),"status":"📜 Читаю чат...","post_action":{"kind":"send" if direct else "insert","dialog_id":did},"chips":[]}
        if intent=="dossier":
            prompt="Оцени собеседника по переписке ниже. Отделяй наблюдения от предположений; проверь конкретные признаки давления, просьб о деньгах, ссылок/кодов, выдачи себя за другого и других признаков мошенничества. Не объявляй человека мошенником без доказательств.\nЧат: %s\n%s"%(label,context)
            return {"prompt":prompt,"system":"Ты — осторожный помощник по анализу переписки. Не делай выводов о личности или намерениях сверх наблюдаемого текста; отметь неопределённость и риски. " + self._ai_chat_analysis_rule(),"status":"📜 Читаю чат...","chips":[]}
        if intent=="translate":
            prompt="Переведи последние сообщения чата «%s» на русский язык, сохраняя автора для каждой реплики и исходный порядок. Верни компактный перевод без выдумывания.\n%s"%(label,context)
            return {"prompt":prompt,"system":"Ты — переводчик переписки. Сохраняй смысл, тон и имена авторов. " + self._ai_chat_analysis_rule(),"status":"📜 Перевожу сообщения...","chips":[]}
        prompt="Сделай структурированный пересказ последних сообщений чата «%s» (до %s реплик): основные темы, решения/вопросы и что требует ответа. Не добавляй отсутствующие факты.\n%s"%(label,len(history),context)
        return {"prompt":prompt,"system":"Ты — помощник по краткому анализу переписки. Суммируй только предоставленный контекст, укажи если данных мало. " + self._ai_chat_analysis_rule(),"status":"📜 Читаю чат...","chips":[]}

    def _ai_recent_chips(self, controller=None, dialogs=None, limit=5):
        if controller is None or dialogs is None:
            controller,dialogs=self._ai_dialogs(30)
        result=[]
        for dialog in dialogs or []:
            did=self._ai_dialog_id(dialog)
            if not did: continue
            result.append({"label":self._ai_dialog_label(controller,dialog),"dialog_id":did})
            if len(result)>=max(1,int(limit)): break
        return result

    def _ai_agent_utility(self, command):
        raw = str(command or "").strip()
        if re.search(r"парол", raw, re.I):
            match = re.search(r"\b(\d{1,3})\b", raw)
            length = max(8, min(64, int(match.group(1)))) if match else 20
            alphabet = string.ascii_letters + string.digits + "!@#$%^&*_-+=?"
            password = "".join(secrets.choice(alphabet) for _ in range(length))
            return {"local": "Случайный пароль (%d символов):\n%s" % (length, password), "status": "🔐 Пароль готов", "chips": []}
        if re.search(r"курс|конверт", raw, re.I):
            return {"prompt": "/web " + raw,
                    "system": "Ты — помощник по валютам и криптовалютам. Указывай источник и время курса; не выдавай оценку за актуальный курс.", "status": "🌐 Проверяю курс...", "chips": []}
        expression = re.sub(r"(?i)^.*?\b(?:посчитай|вычисли|калькулятор|сколько будет)\b", "", raw).strip(" :=? ")
        expression = re.sub(r"(?i)(?:\s+(?:плюс|минус|умножить на|разделить на)\s+)", lambda m: {"плюс": "+", "минус": "-", "умножить на": "*", "разделить на": "/"}[m.group(0).strip().lower()], expression)
        try:
            tree = ast.parse(expression, mode="eval")
            allowed = (ast.Expression, ast.Constant, ast.BinOp, ast.UnaryOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow, ast.UAdd, ast.USub)
            if any(not isinstance(node, allowed) for node in ast.walk(tree)):
                raise ValueError("unsupported expression")
            for node in ast.walk(tree):
                if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
                    if not isinstance(node.right, ast.Constant) or not isinstance(node.right.value, (int, float)) or abs(node.right.value) > 100:
                        raise ValueError("power out of range")
            if any(isinstance(node, ast.Constant) and (not isinstance(node.value, (int, float)) or abs(float(node.value)) > 1e100) for node in ast.walk(tree)):
                raise ValueError("number out of range")
            value = eval(compile(tree, "<calculator>", "eval"), {"__builtins__": {}}, {})
            if isinstance(value, complex) or abs(float(value)) > 1e100:
                raise ValueError("result out of range")
            return {"local": "= " + str(value), "status": "🧮 Посчитал", "chips": []}
        except Exception:
            return {"local": "Не удалось безопасно разобрать выражение. Пример: «посчитай (17 + 5) * 3».", "status": "🧮 Калькулятор", "chips": []}

    def _ai_agent_export(self, target, count, activity=None):
        try:
            rows = self._ai_chat_history(target["dialog_id"], count, activity, target)
            if not rows:
                return {"local": "Нет доступных сообщений для экспорта.", "status": "📄 Экспорт", "chips": []}
            folder = "/sdcard/Download/ncore/exports"
            os.makedirs(folder, exist_ok=True)
            safe = re.sub(r"[^\w.-]+", "_", str(target.get("label", "chat")), flags=re.UNICODE).strip("_.")[:48] or "chat"
            output = os.path.join(folder, "%s_%d.txt" % (safe, int(time.time())))
            with open(output, "w", encoding="utf-8") as stream:
                for item in rows:
                    stream.write("[%s] [%s] %s\n" % (item.get("date", 0), item.get("sender", "Собеседник (неизвестный)"), item.get("text", "")))
            return {"local": "Экспортировано %d сообщений: %s" % (len(rows), output), "status": "📄 Экспорт готов", "chips": []}
        except Exception as exc:
            return {"local": "Не удалось экспортировать переписку: " + str(exc)[:180], "status": "📄 Ошибка экспорта", "chips": []}

    def _ai_agent_extract(self, raw, low, activity, forced_dialog_id, controller, dialogs):
        target = self._ai_resolve_target_chat(raw, activity, forced_dialog_id)
        if not target.get("dialog_id"):
            return {"local": "Укажи чат или открой переписку для извлечения данных.", "status": "🔎 Нужен чат", "chips": []}
        count_match = re.search(r"последн\w*\s+(\d{1,3})", low)
        rows = self._ai_chat_history(target["dialog_id"], max(1, min(100, int(count_match.group(1)))) if count_match else 50, activity, target)
        source = "\n".join(row.get("text", "") for row in rows)
        pattern = r"https?://[^\s<>]+|t\.me/[\w+/?=-]+|@[\w\d_]{3,}|(?:0x[a-fA-F0-9]{40}|[13][a-km-zA-HJ-NP-Z1-9]{25,34}|bc1[ac-hj-np-z02-9]{11,71})|(?<![\w])[A-ZА-Я0-9_-]{5,24}(?![\w])"
        values = list(dict.fromkeys(re.findall(pattern, source, re.I)))
        return {"local": "\n".join(values) if values else "Подходящих ссылок, юзернеймов, адресов и промокодов не нашёл в доступных сообщениях.", "status": "🔎 Извлекаю данные...", "chips": []}

    def _ai_agent_mentions(self, controller, dialogs):
        since = int(time.time()) - 24 * 3600
        username = str(self.get_setting("nc_ai_username", "") or "").strip().lstrip("@").lower()
        if not username:
            try:
                Long = jclass("java.lang.Long")
                me = controller.getUser(Long.valueOf(int(self._get_my_id()))) if controller is not None else None
                username = str(getattr(me, "username", "") or "").strip().lstrip("@").lower()
            except Exception:
                username = ""
        hits = []
        hit_dialogs = {}
        for dialog in (dialogs or [])[:100]:
            did = self._ai_dialog_id(dialog)
            if not did:
                continue
            rows = self._ai_chat_history(did, 60, target={"dialog_id": did, "controller": controller})
            my_message_ids = {int(row.get("id", 0) or 0) for row in rows if row.get("out")}
            for item in rows:
                if item.get("out") or int(item.get("date", 0) or 0) < since:
                    continue
                text = item.get("text", "")
                owner = getattr(item.get("obj"), "messageOwner", item.get("obj"))
                mention = bool(username and re.search(r"(?<!\w)@" + re.escape(username) + r"\b", text, re.I))
                reply_to = 0
                try:
                    reply_to = int(getattr(owner, "reply_to_msg_id", 0) or getattr(getattr(owner, "reply_to", None), "reply_to_msg_id", 0) or 0)
                except Exception:
                    pass
                if mention or (reply_to and reply_to in my_message_ids):
                    label = self._ai_dialog_label(controller, dialog)
                    hits.append((label, did, item))
        lines = ["Упоминания за последние 24 часа:"]
        for label, _did, item in hits[:25]:
            lines.append("• %s — %s" % (label, item.get("text", "")[:220]))
        chips = list({did: {"label": label, "dialog_id": did, "open_only": True} for label, did, _item in hits}.values())[:8]
        return {"local": "\n".join(lines) if hits else "Не нашёл доступных сообщений с упоминанием username за последние 24 часа. Задай username в настройке профиля, если он не определился.", "status": "🔔 Ищу упоминания...", "chips": [], "dialog_chips": chips}

    def _ai_agent_admins(self, activity=None):
        did, fragment = self._ai_active_chat(activity)
        if not did or fragment is None:
            return {"local": "Открой группу или канал, чтобы запросить список администраторов.", "status": "👥 Нужна группа", "chips": []}
        try:
            info = fragment.getCurrentChatInfo() if hasattr(fragment, "getCurrentChatInfo") else None
            participants = getattr(info, "participants", None) if info is not None else None
            items = getattr(participants, "participants", participants)
            count = int(items.size()) if hasattr(items, "size") else len(items or [])
            lines = []
            controller = jclass("org.telegram.messenger.MessagesController").getInstance(self._get_acc())
            Long = jclass("java.lang.Long")
            creator_id = int(getattr(participants, "admin_id", 0) or 0) if participants is not None else 0
            for index in range(count):
                row = items.get(index) if hasattr(items, "get") else items[index]
                kind = str(row.getClass().getName()).lower()
                if "admin" not in kind and "creator" not in kind and not bool(getattr(row, "admin_rights", None)):
                    continue
                uid = int(getattr(row, "user_id", 0) or getattr(row, "userId", 0) or 0)
                user = controller.getUser(Long.valueOf(uid)) if uid else None
                name = (str(getattr(user, "first_name", "") or "") + " " + str(getattr(user, "last_name", "") or "")).strip() if user else "id %s" % uid
                role = "создатель" if uid == creator_id or "creator" in kind else "администратор"
                lines.append("• %s — %s" % (name, role))
            return {"local": "\n".join(lines) if lines else "Список участников/прав не загружен локально. Откройте экран участников и повторите запрос.", "status": "👥 Администраторы", "chips": []}
        except Exception:
            return {"local": "Telegram не предоставил локальный список администраторов для этой группы.", "status": "👥 Администраторы недоступны", "chips": []}

    def _ai_agent_common_chats(self, activity=None):
        did, fragment = self._ai_active_chat(activity)
        if not did or fragment is None or did < 0:
            return {"local": "Открой личный чат с собеседником, чтобы проверить общие группы.", "status": "👥 Нужен личный чат", "chips": []}
        try:
            controller, dialogs = self._ai_dialogs(300)
            me = int(self._get_my_id())
            Long = jclass("java.lang.Long")
            both = []
            for dialog in dialogs:
                chat_id = self._ai_dialog_id(dialog)
                if chat_id >= 0 or chat_id == did:
                    continue
                chat = controller.getChat(Long.valueOf(abs(chat_id)))
                if chat is None:
                    continue
                for attr in ("participants", "participants_count", "participantsCount"):
                    value = getattr(chat, attr, None)
                    if value is not None and (str(did) in str(value) and str(me) in str(value)):
                        both.append(self._ai_dialog_label(controller, dialog)); break
            return {"local": "Общие группы, которые видны в загруженных данных:\n" + "\n".join("• " + name for name in both) if both else "Не нашёл общих групп в уже загруженных локальных данных; Telegram может не раскрывать полный список.", "status": "👥 Проверяю общие группы...", "chips": []}
        except Exception:
            return {"local": "Список общих групп не доступен через текущий локальный API клиента.", "status": "👥 Общие группы недоступны", "chips": []}

    def _ai_agent_giveaways(self, controller, dialogs):
        hits=[]; now=int(time.time()); keywords=re.compile(r"\b(розыгрыш\w*|раздач\w*|giveaway)\b",re.I)
        soft_keywords=re.compile(r"\b(конкурс\w*|приз\w*|итоги|халява|бонус\w*)\b",re.I)
        spam=re.compile(r"(подпишись на 100 канал|гарантированн\w+ выигрыш|введи код|seed phrase|сид-фраз|казино|удвоим депозит)",re.I)
        seen_messages=set()
        for dialog in (dialogs or [])[:100]:
            did=self._ai_dialog_id(dialog)
            if not did: continue
            label=self._ai_dialog_label(controller,dialog)
            rows=self._ai_chat_history(did,30,target={"dialog_id":did,"controller":controller})
            for info in reversed(rows):
                if info.get("id") in seen_messages: continue
                seen_messages.add(info.get("id"))
                if info.get("date") and now-int(info["date"])>7*86400: continue
                text=info.get("text","")
                if len(text)<12 or not keywords.search(text) or spam.search(text): continue
                if re.search(r"(итоги объявлены|розыгрыш заверш[её]н|победител[ьи] выбран|giveaway ended)",text,re.I): continue
                hits.append({"label":label,"dialog_id":did,"text":text[:500]})
                if len(hits)>=12: break
            if len(hits)>=12: break
        soft_pass = False
        if not hits:
            soft_pass = True
            for dialog in (dialogs or [])[:100]:
                did=self._ai_dialog_id(dialog)
                if not did: continue
                label=self._ai_dialog_label(controller,dialog)
                rows=self._ai_chat_history(did,30,target={"dialog_id":did,"controller":controller})
                for info in reversed(rows):
                    if info.get("date") and now-int(info["date"])>7*86400: continue
                    text=info.get("text", "")
                    if len(text)<12 or not soft_keywords.search(text) or spam.search(text): continue
                    if re.search(r"(итоги объявлены|конкурс заверш[её]н|победител[ьи] выбран|раздача завершена)",text,re.I): continue
                    hits.append({"label":label,"dialog_id":did,"text":text[:500]})
                    if len(hits)>=12: break
                if len(hits)>=12: break
        if not hits: return {"local":"В последних сообщениях доступных диалогов не нашёл активных розыгрышей или похожих конкурсов за 7 дней.","status":"🔍 Сканирую каналы...","chips":[]}
        lines=["Я проверил мягкие маркеры (конкурс, приз, итоги, раздача, халява, бонус); проверь условия и сроки:" if soft_pass else "Нашёл возможные активные розыгрыши (проверь условия и сроки):"]
        for i,item in enumerate(hits,1): lines.append("%s. %s — %s"%(i,item["label"],re.sub(r"\s+"," ",item["text"])))
        return {"local":"\n".join(lines),"status":"🔍 Сканирую каналы...","chips":[],"dialog_chips":[{"label":x["label"],"dialog_id":x["dialog_id"],"open_only":True} for x in hits]}

    def _ai_agent_search(self, query, controller, dialogs, activity=None):
        needle=str(query or "").strip()
        if not needle: return {"local":"Напиши, что искать в чатах.","status":"🔍 Ищу в чатах...","chips":[]}
        matches=[]; terms=[t.lower() for t in re.findall(r"[\w@-]{2,}",needle,re.UNICODE)]
        for dialog in (dialogs or [])[:100]:
            did=self._ai_dialog_id(dialog)
            if not did: continue
            label=self._ai_dialog_label(controller,dialog)
            rows=self._ai_chat_history(did,50,target={"dialog_id":did,"controller":controller})
            for info in reversed(rows):
                text=info.get("text","")
                if terms and all(term in text.lower() for term in terms):
                    matches.append({"label":label,"dialog_id":did,"text":text[:240]})
                if len(matches)>=12: break
            if len(matches)>=12: break
        if not matches: return {"local":"Совпадений в доступных последних сообщениях не нашёл. Для поиска по полной истории открой нужный чат и загрузи сообщения.","status":"🔍 Ищу в чатах...","chips":[]}
        lines=["Совпадения по «%s»:"%needle]
        for item in matches: lines.append("• %s — %s"%(item["label"],re.sub(r"\s+"," ",item["text"])))
        return {"local":"\n".join(lines),"status":"🔍 Ищу в чатах...","chips":[],"dialog_chips":[{"label":x["label"],"dialog_id":x["dialog_id"],"open_only":True} for x in matches]}

    def _ai_agent_unread(self, controller, dialogs):
        items=[]
        for dialog in (dialogs or [])[:300]:
            try: unread=int(getattr(dialog,"unread_count",getattr(dialog,"unreadCount",0)) or 0)
            except Exception: unread=0
            if unread<=0: continue
            did=self._ai_dialog_id(dialog)
            label=self._ai_dialog_label(controller,dialog)
            rows=self._ai_chat_history(did,30,target={"dialog_id":did,"controller":controller}) if did else []
            info=rows[-1] if rows else self._ai_latest_dialog_message(controller,dialog,did)
            items.append((label,unread,info.get("text","")[:220] if info else "Последнее сообщение недоступно",did))
            if len(items)>=30: break
        if not items:
            cutoff=int(time.time())-24*3600
            recent=[]
            for dialog in (dialogs or [])[:300]:
                did=self._ai_dialog_id(dialog)
                if not did: continue
                rows=self._ai_chat_history(did,30,target={"dialog_id":did,"controller":controller})
                info=rows[-1] if rows else self._ai_latest_dialog_message(controller,dialog,did)
                if info is None or int(info.get("date",0) or 0)<cutoff: continue
                recent.append((int(info.get("date",0) or 0),self._ai_dialog_label(controller,dialog),info.get("text","")[:220],did))
            recent.sort(key=lambda row:row[0],reverse=True)
            recent=recent[:5]
            if not recent: return {"local":"Непрочитанных чатов нет, и свежих сообщений за последние 24 часа не видно.","status":"📬 Проверяю непрочитанное...","chips":[],"recent_chips":self._ai_recent_chips(controller,dialogs,5)}
            lines=["Непрочитанных чатов нет — вот краткая сводка 5 самых свежих диалогов за последние 24 часа:"]
            for _,label,text,_did in recent: lines.append("• %s: %s"%(label,re.sub(r"\s+"," ",text)))
            return {"local":"\n".join(lines),"status":"📬 Свежие диалоги за 24 часа","chips":[],"dialog_chips":[{"label":row[1],"dialog_id":row[3],"open_only":True} for row in recent]}
        lines=["Непрочитанные диалоги:"]
        for label,count,text,_did in items: lines.append("• %s (%d): %s"%(label,count,re.sub(r"\s+"," ",text)))
        return {"local":"\n".join(lines),"status":"📬 Разбираю непрочитанное...","chips":[],"dialog_chips":[{"label":x[0],"dialog_id":x[3],"open_only":True} for x in items[:8]]}

    def _ai_message_media_kind(self, message_object):
        try:
            owner = getattr(message_object, "messageOwner", message_object)
            media = getattr(owner, "media", None)
            if media is None:
                return ""
            if getattr(media, "photo", None) is not None:
                return "PHOTO"
            document = getattr(media, "document", None)
            if document is None:
                return ""
            attrs = getattr(document, "attributes", None)
            count = int(attrs.size()) if hasattr(attrs, "size") else len(attrs or [])
            for index in range(count):
                attr = attrs.get(index) if hasattr(attrs, "get") else attrs[index]
                attr_name = str(attr.getClass().getName()).lower()
                if "video" in attr_name and bool(getattr(attr, "round_message", False)):
                    return "ROUND_VIDEO"
                if "audio" in attr_name and bool(getattr(attr, "voice", False)):
                    return "VOICE"
                if "audio" in attr_name:
                    return "AUDIO"
            mime = str(getattr(document, "mime_type", "") or "").lower()
            if "audio" in mime or mime == "application/ogg":
                return "AUDIO"
            if "video" in mime:
                try:
                    if bool(message_object.isRoundVideo()):
                        return "ROUND_VIDEO"
                except Exception:
                    pass
                return "VIDEO"
        except Exception:
            pass
        return ""

    def _ai_message_media_payload(self, message_object):
        kind = self._ai_message_media_kind(message_object)
        if not kind:
            return None
        try:
            loader = jclass("org.telegram.messenger.FileLoader").getInstance(self._get_acc())
            file_path = loader.getPathToMessage(message_object)
            path = str(file_path.getAbsolutePath() if hasattr(file_path, "getAbsolutePath") else file_path)
            if not os.path.isfile(path):
                return {"error": "Файл сообщения ещё не загружен на устройство."}
            if kind in ("VOICE", "AUDIO"):
                if os.path.getsize(path) > 4 * 1024 * 1024:
                    return {"error": "Голосовое больше 4 МБ — выбери другое сообщение."}
                with open(path, "rb") as stream:
                    raw = stream.read(4 * 1024 * 1024 + 1)
                if len(raw) > 4 * 1024 * 1024:
                    return {"error": "Голосовое больше 4 МБ — выбери другое сообщение."}
                return {"kind": kind, "audio_base64": base64.b64encode(raw).decode("ascii"), "audio_mime": "audio/ogg"}
            Bitmap = jclass("android.graphics.Bitmap")
            if kind == "ROUND_VIDEO":
                Retriever = jclass("android.media.MediaMetadataRetriever")
                retriever = Retriever()
                try:
                    retriever.setDataSource(path)
                    duration_ms = int(retriever.extractMetadata(Retriever.METADATA_KEY_DURATION) or 0)
                    frame_time_us = max(0, duration_ms // 2) * 1000
                    bitmap = retriever.getFrameAtTime(frame_time_us)
                finally:
                    try: retriever.release()
                    except Exception: pass
            else:
                bitmap = jclass("android.graphics.BitmapFactory").decodeFile(path)
            if bitmap is None:
                return {"error": "Не удалось прочитать медиафайл сообщения."}
            width, height = int(bitmap.getWidth()), int(bitmap.getHeight())
            scale = min(1.0, 1024.0 / max(width, height))
            if scale < 1.0:
                bitmap = Bitmap.createScaledBitmap(bitmap, max(1, int(width * scale)), max(1, int(height * scale)), True)
            output = jclass("java.io.ByteArrayOutputStream")()
            bitmap.compress(Bitmap.CompressFormat.JPEG, 75, output)
            return {"kind": kind, "image_base64": base64.b64encode(bytes(output.toByteArray())).decode("ascii")}
        except Exception as exc:
            return {"error": "Не удалось подготовить медиа: " + str(exc)[:180]}

    def _ai_replied_or_latest_message(self, activity=None):
        _dialog_id, fragment = self._ai_active_chat(activity)
        if fragment is None:
            return None
        try:
            enter = getattr(fragment, "chatActivityEnterView", None)
            if enter is None and hasattr(fragment, "getChatActivityEnterView"):
                enter = fragment.getChatActivityEnterView()
            for name in ("replyingMessageObject", "replyingMessageObjectForEdit"):
                item = getattr(enter, name, None) if enter is not None else None
                if item is not None:
                    return item
        except Exception:
            pass
        try:
            messages = getattr(fragment, "messages", None)
            count = int(messages.size()) if hasattr(messages, "size") else len(messages or [])
            for index in range(count - 1, max(-1, count - 16), -1):
                item = messages.get(index) if hasattr(messages, "get") else messages[index]
                if self._ai_message_media_kind(item):
                    return item
        except Exception:
            pass
        return None

    def _ai_forward_message(self, from_dialog_id, message_info, to_dialog_id):
        """Forward one real Telegram message through the account's MTProto API."""
        try:
            message_id = int((message_info or {}).get("id", 0))
            if message_id <= 0:
                return False
            message_object = (message_info or {}).get("obj")
            if message_object is not None:
                try:
                    Helper = jclass("org.telegram.messenger.SendMessagesHelper")
                    helper = Helper.getInstance(self._get_acc())
                    object_class = message_object.getClass()
                    for method in Helper.class_.getDeclaredMethods():
                        if method.getName() != "sendMessage":
                            continue
                        params = method.getParameterTypes()
                        if len(params) < 2 or not params[0].isAssignableFrom(object_class):
                            continue
                        if "long" not in str(params[1].getName()).lower():
                            continue
                        args = [message_object, jclass("java.lang.Long").valueOf(int(to_dialog_id))]
                        supported = True
                        for param in params[2:]:
                            name = str(param.getName()).lower()
                            if "boolean" in name: args.append(False)
                            elif "int" in name or "short" in name or "byte" in name: args.append(jint(0))
                            elif "long" in name: args.append(jclass("java.lang.Long").valueOf(0))
                            elif "float" in name: args.append(0.0)
                            elif "double" in name: args.append(0.0)
                            elif "char" in name: args.append("\x00")
                            elif param.isPrimitive(): supported = False; break
                            else: args.append(None)
                        if supported:
                            method.setAccessible(True)
                            method.invoke(helper, args)
                            return True
                except Exception:
                    pass
            request = jclass("org.telegram.tgnet.TLRPC$TL_messages_forwardMessages")()
            controller = jclass("org.telegram.messenger.MessagesController").getInstance(self._get_acc())
            request.from_peer = controller.getInputPeer(int(from_dialog_id))
            request.to_peer = controller.getInputPeer(int(to_dialog_id))
            ArrayList = jclass("java.util.ArrayList")
            ids, random_ids = ArrayList(), ArrayList()
            ids.add(jclass("java.lang.Integer").valueOf(message_id))
            random_ids.add(jclass("java.lang.Long").valueOf(int(time.time() * 1000000)))
            request.id = ids
            request.random_id = random_ids
            jclass("org.telegram.messenger.ConnectionsManager").getInstance(self._get_acc()).sendRequest(request, None)
            return True
        except Exception:
            return False

    def _ai_post(self, prompt, image_base64="", history=None, callback=None, assistant_name=None, system_prompt=None, activity=None, audio_base64="", audio_mime="audio/ogg"):
        endpoint = str(self._worker_url() or "").rstrip("/")
        def deliver(data, error):
            if callback:
                self._ai_run_ui(activity, lambda: callback(data, error))
        if not endpoint.startswith("https://"):
            deliver(None, "WORKER_URL должен использовать HTTPS")
            return
        effective_system_prompt = str(system_prompt if system_prompt is not None else self._ai_system_prompt())
        if bool(self.get_setting("nc_ai_profanity", False)):
            profanity_instruction = "Включён режим ненормативной лексики: добавляй заметный русский мат в ответ, если это уместно, без угроз, травли или унижения людей."
            if profanity_instruction not in effective_system_prompt:
                effective_system_prompt = (effective_system_prompt.rstrip() + " " + profanity_instruction).strip()
        prompt_text = str(prompt or "")
        force_web = bool(re.search(r"(?:^|\\s)(?:/web|/search|\\.web)\\b|погода|курс(?:ы|а)?|новост\\w*|в интернете", prompt_text, re.I))
        payload = {"user_id": str(self._get_my_id()), "prompt": prompt_text[:16000], "force_web": force_web, "image_base64": str(image_base64 or ""), "model": self._ai_selected_model(), "assistant_name": assistant_name or self._ai_name(), "system_prompt": effective_system_prompt, "profanity": bool(self.get_setting("nc_ai_profanity", False)), "profanity_mode": bool(self.get_setting("nc_ai_profanity", False)), "history": (history if history is not None else self._ai_history())[-8:], "audio_base64": str(audio_base64 or ""), "audio_mime": str(audio_mime or "audio/ogg")}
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
            state = {"x": 0.0, "y": 0.0, "t": 0, "armed": False, "shown": False, "kind": "", "capsule_y": None, "capsule_start_y": None, "capsule_expanded": False}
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
                                state["capsule_start_y"] = y
                                state["capsule_expanded"] = False
                            else:
                                state["capsule_y"] = None
                                state["capsule_start_y"] = None
                                state["capsule_expanded"] = False
                        elif action == MotionEvent.ACTION_MOVE and state.get("capsule_y") is not None:
                            start_y = float(state.get("capsule_start_y", state["capsule_y"]))
                            if y - start_y < -int(50.0 * density):
                                expand_callback = getattr(owner, "_ai_expand_callback", None)
                                if callable(expand_callback): owner._ai_run_ui(activity, expand_callback)
                                state["capsule_expanded"] = True
                                state["capsule_y"] = None
                                state["capsule_start_y"] = None
                        elif action == MotionEvent.ACTION_UP and state.get("capsule_y") is not None:
                            start_y = float(state.get("capsule_start_y", state["capsule_y"]))
                            close_capsule = y - start_y > int(35.0 * density)
                            state["capsule_expanded"] = False
                            state["capsule_y"] = None
                            state["capsule_start_y"] = None
                        elif action == MotionEvent.ACTION_CANCEL:
                            state["capsule_y"] = None
                            state["capsule_start_y"] = None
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
                    except Exception as e:
                        try:
                            owner._toast("Ошибка жеста AI-капсулы: " + str(e), error=True)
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
            shape = Shape(); shape.setShape(Shape.OVAL); shape.setColor(jint(_i32(0x6630E8D6))); shape.setStroke(dp(1), jint(_i32(0xAA62FFF1))); label.setBackground(shape)
            _ai_safe_add_view(drop, label, Frame.LayoutParams(dp(54), dp(54)))
            lp = Frame.LayoutParams(dp(58), dp(58), Gravity.TOP|Gravity.RIGHT); lp.topMargin=max(dp(8),int(y-dp(27)))
            _ai_safe_add_view(decor, drop, lp); drop.setAlpha(.78); drop.setScaleX(.65); drop.setScaleY(.65)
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

    def _ai_long_click_listener(self, callback):
        Listener = jclass("android.view.View$OnLongClickListener")
        class LongClickHandler(dynamic_proxy(Listener)):
            def onLongClick(self_cb, view):
                return bool(callback(view))
        return LongClickHandler()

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
                _ai_safe_add_view(frame, strip, Frame.LayoutParams(width, height, gravity))
            _ai_safe_add_view(decor, frame, Frame.LayoutParams(-1, -1))
            frame.setAlpha(0.0)
            frame.animate().alpha(0.92).setDuration(850).start()
            self._ai_neon_frame = frame
        except Exception:
            self._ai_neon_frame = None

    def _ai_load_gallery_uri(self, activity, uri):
        stream = None
        try:
            if activity is None or uri is None:
                return False
            overlay = getattr(self, "_ai_chat_overlay", None)
            callback = getattr(self, "_ai_gallery_result_callback", None)
            if overlay is None or callback is None or overlay.getParent() is None:
                self._toast("Окно ИИ уже закрыто — откройте его и выберите изображение снова")
                return False
            resolver = activity.getContentResolver()
            BitmapFactory = jclass("android.graphics.BitmapFactory")
            options = jclass("android.graphics.BitmapFactory$Options")()
            options.inJustDecodeBounds = True
            stream = resolver.openInputStream(uri)
            BitmapFactory.decodeStream(stream, None, options)
            try: stream.close()
            except Exception: pass
            stream = None
            width, height = int(options.outWidth), int(options.outHeight)
            if width <= 0 or height <= 0:
                raise ValueError("Формат изображения не распознан")
            sample = 1
            while max(width // sample, height // sample) > 2048:
                sample *= 2
            options.inJustDecodeBounds = False
            options.inSampleSize = sample
            stream = resolver.openInputStream(uri)
            bitmap = BitmapFactory.decodeStream(stream, None, options)
            if bitmap is None:
                raise ValueError("Не удалось прочитать выбранное изображение")
            callback(bitmap)
            return True
        except Exception as exc:
            self._toast("Не удалось загрузить изображение: " + str(exc)[:120], error=True)
            return False
        finally:
            if stream is not None:
                try: stream.close()
                except Exception: pass

    def _ai_on_activity_result(self, request_code, result_code, data, activity=None):
        try:
            if int(request_code) != int(getattr(self, "_ai_pending_gallery_request", -1)):
                return False
            self._ai_pending_gallery_request = None
            self._ai_pending_gallery_overlay = None
            if int(result_code) != -1 or data is None:
                return True
            activity = activity or getattr(self, "_ai_pending_gallery_activity", None) or self._get_active_activity()[0]
            uri = data.getData()
            if uri is not None:
                self._ai_load_gallery_uri(activity, uri)
            return True
        except Exception as exc:
            self._toast("Не удалось получить выбранный файл: " + str(exc)[:100], error=True)
            return True

    def onActivityResult(self, *args):
        try:
            if len(args) >= 4:
                return self._ai_on_activity_result(args[-3], args[-2], args[-1], args[0])
            if len(args) == 3:
                return self._ai_on_activity_result(args[0], args[1], args[2])
        except Exception:
            pass
        return False

    def on_activity_result(self, *args):
        return self.onActivityResult(*args)

    def _ai_open_chat(self, activity=None, initial_prompt=""):
        try:
            activity = activity or self._get_active_activity()[0]
        except Exception as exc:
            try: self._toast("ИИ: невозможно получить активное окно: " + str(exc), error=True)
            except Exception: pass
            return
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
            PorterDuff = jclass("android.graphics.PorterDuff")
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

            def _safe_add(parent, child, *args):
                try:
                    old_parent = child.getParent()
                    if old_parent is not None:
                        old_parent.removeView(child)
                except Exception:
                    pass
                if not args:
                    try:
                        parent_name = str(parent.getClass().getName())
                        if parent_name == "android.widget.LinearLayout":
                            return _ai_safe_add_view(parent, child, LinearLayout.LayoutParams(-2, -2))
                        if parent_name in ("android.widget.FrameLayout", "android.widget.ScrollView", "android.widget.HorizontalScrollView"):
                            return _ai_safe_add_view(parent, child, FrameLayout.LayoutParams(-2, -2))
                    except Exception:
                        pass
                    return _ai_safe_add_view(parent, child)
                if len(args) == 1:
                    return _ai_safe_add_view(parent, child, args[0])
                if len(args) == 2:
                    return _ai_safe_add_view(parent, child, int(args[0]), args[1])
                raise TypeError("Unsupported addView overload")

            def _ai_medium_typeface():
                try:
                    return jclass("org.telegram.messenger.AndroidUtilities").getTypeface("fonts/rmedium.ttf")
                except Exception:
                    Typeface = jclass("android.graphics.Typeface")
                    return Typeface.create("sans-serif-medium", Typeface.NORMAL)

            # Bottom-only diffuse glow, behind the capsule.
            overlay = FrameLayout(activity)
            overlay.setBackgroundColor(jint(_i32(0x00000000)))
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
            _safe_add(overlay, glow, FrameLayout.LayoutParams(-1, dp(230), Gravity.BOTTOM))

            def shape(color, radius, stroke_color=0, stroke_width=0):
                bg = GradientDrawable()
                bg.setShape(GradientDrawable.RECTANGLE)
                bg.setColor(jint(_i32(color)))
                bg.setCornerRadius(float(dp(radius)))
                if stroke_width:
                    bg.setStroke(dp(stroke_width), jint(_i32(stroke_color)))
                return bg

            def capsule_glass_bg():
                try:
                    outer = GradientDrawable()
                    outer.setShape(GradientDrawable.RECTANGLE)
                    outer.setOrientation(Orientation.TL_BR)
                    outer.setColors(self._to_int_arr([_i32(0x4500D2B8), _i32(0x35FFFFFF), _i32(0x459D4EDD)]))
                    outer.setCornerRadius(float(dp(29)))
                    inner = GradientDrawable()
                    inner.setShape(GradientDrawable.RECTANGLE)
                    inner.setColor(jint(_i32(0xF20C1017)))
                    inner.setCornerRadius(float(dp(28)))
                    Array = jclass("java.lang.reflect.Array")
                    Drawable = jclass("android.graphics.drawable.Drawable")
                    layers = Array.newInstance(Drawable.class_, 2)
                    Array.set(layers, 0, outer)
                    Array.set(layers, 1, inner)
                    result = jclass("android.graphics.drawable.LayerDrawable")(layers)
                    inset = max(1, dp(1))
                    result.setLayerInset(1, inset, inset, inset, inset)
                    return result
                except Exception:
                    return self._make_liquid_glass_bg(dp, 29, True, 18) or shape(0xF20C1017, 29, 0x4500D2B8, 1)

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
                elif kind == "photo":
                    canvas.drawRoundRect(RectF(3.5, 5.0, 20.5, 19.0), 2.0, 2.0, paint)
                    canvas.drawCircle(8.5, 9.5, 1.5, paint)
                    line(5, 17, 10, 12); line(10, 12, 13, 15); line(13, 15, 16, 12); line(16, 12, 19, 16)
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
                elif kind == "equals":
                    line(5, 8, 19, 8); line(5, 16, 19, 16)
                elif kind == "expand":
                    line(5, 10, 5, 5); line(5, 5, 10, 5)
                    line(14, 5, 19, 5); line(19, 5, 19, 10)
                    line(19, 14, 19, 19); line(19, 19, 14, 19)
                    line(10, 19, 5, 19); line(5, 19, 5, 14)
                elif kind == "collapse":
                    line(5, 9, 9, 9); line(9, 9, 9, 5)
                    line(15, 5, 15, 9); line(15, 9, 19, 9)
                    line(19, 15, 15, 15); line(15, 15, 15, 19)
                    line(9, 19, 9, 15); line(9, 15, 5, 15)
                elif kind == "search":
                    canvas.drawCircle(10.5, 10.5, 6.5, paint); line(15.5, 15.5, 21, 21)
                elif kind == "pin":
                    line(8, 4, 16, 4); line(8, 4, 8, 11); line(16, 4, 16, 11)
                    line(8, 11, 6, 14); line(16, 11, 18, 14); line(6, 14, 18, 14); line(12, 14, 12, 22)
                elif kind == "pencil":
                    line(5, 18, 6, 14); line(6, 14, 16, 4); line(16, 4, 20, 8); line(20, 8, 10, 18); line(10, 18, 5, 18)
                    line(13, 7, 17, 11)
                return BitmapDrawable(activity.getResources(), bitmap)

            def apply_shadow(view, color, elevation_dp):
                try:
                    view.setElevation(float(dp(elevation_dp)))
                    view.setOutlineSpotShadowColor(jint(_i32(color)))
                except Exception:
                    try: view.setElevation(float(dp(elevation_dp)))
                    except Exception: pass

            def spring_button(button):
                try:
                    button.setLayerType(View.LAYER_TYPE_HARDWARE, None)
                    Decelerate = jclass("android.view.animation.DecelerateInterpolator")
                    Overshoot = jclass("android.view.animation.OvershootInterpolator")
                    down_interpolator = Decelerate(1.8)
                    up_interpolator = Overshoot(1.4)
                    class SpringTouch(dynamic_proxy(TouchListener)):
                        def onTouch(self_cb, view, event):
                            try:
                                action = int(event.getActionMasked())
                                if action == MotionEvent.ACTION_DOWN:
                                    view.animate().cancel()
                                    view.animate().scaleX(0.91).scaleY(0.91).alpha(0.85).setDuration(90).setInterpolator(down_interpolator).withLayer().start()
                                elif action in (MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL):
                                    view.animate().cancel()
                                    view.animate().scaleX(1.0).scaleY(1.0).alpha(1.0).setDuration(180).setInterpolator(up_interpolator).withLayer().start()
                            except Exception:
                                pass
                            return False
                    button.setOnTouchListener(SpringTouch())
                except Exception:
                    pass
                return button
            _bind_spring_touch = spring_button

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
                _safe_add(overlay, sheen, lp)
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
                    circle.setColor(jint(_i32(bg_color)))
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
            capsule.setPadding(dp(12), 0, dp(12), 0)
            capsule.setBackground(capsule_glass_bg())
            capsule.setElevation(float(dp(18)))
            try: capsule.setOutlineSpotShadowColor(jint(_i32(0x8800D2B8)))
            except Exception: pass
            capsule.setMinimumHeight(dp(58))
            capsule.setClipToOutline(True)
            capsule.setAlpha(0.0)
            capsule.setTranslationY(float(dp(85)))
            capsule.setScaleX(0.93)
            capsule.setScaleY(0.93)
            _safe_add(overlay, capsule, FrameLayout.LayoutParams(-1, dp(58), Gravity.BOTTOM | Gravity.LEFT | Gravity.RIGHT))

            header = LinearLayout(activity)
            header.setOrientation(LinearLayout.HORIZONTAL); header.setGravity(Gravity.CENTER_VERTICAL)
            header.setPadding(dp(6), dp(3), dp(6), dp(3))
            header.setBackground(self._make_liquid_glass_bg(dp, 20, True, 12) or shape(0xF20C1017, 20, 0x45FFFFFF, 1)); header.setElevation(float(dp(12)))
            header_lp = FrameLayout.LayoutParams(-1, dp(48), Gravity.TOP | Gravity.LEFT | Gravity.RIGHT)
            header_lp.leftMargin = dp(10); header_lp.rightMargin = dp(10); header_lp.topMargin = self._get_status_bar_height(activity, decor, dp) + dp(7)
            header.setVisibility(View.GONE)
            _safe_add(overlay, header, header_lp)
            chats_button = ImageView(activity); chats_button.setImageDrawable(vector_icon("equals", 22)); chats_button.setScaleType(ImageView.ScaleType.CENTER_INSIDE); chats_button.setContentDescription("Список чатов")
            _safe_add(header, chats_button, LinearLayout.LayoutParams(dp(40), -1))
            chat_title_view = TextView(activity); chat_title_view.setText(self._ai_name() + " ▾"); chat_title_view.setTextColor(_i32(0xFFF3F5F8)); chat_title_view.setTextSize(TypedValue.COMPLEX_UNIT_SP, 18); chat_title_view.setSingleLine(True); chat_title_view.setEllipsize(jclass("android.text.TextUtils$TruncateAt").END)
            _safe_add(header, chat_title_view, LinearLayout.LayoutParams(0, -1, 1.0))
            model_quick_chip = TextView(activity); model_quick_chip.setTextColor(_i32(0xFF8DF8ED)); model_quick_chip.setTextSize(TypedValue.COMPLEX_UNIT_SP, 9); model_quick_chip.setGravity(Gravity.CENTER); model_quick_chip.setSingleLine(True); model_quick_chip.setPadding(dp(5), 0, dp(5), 0); model_quick_chip.setVisibility(View.GONE)
            _safe_add(header, model_quick_chip, LinearLayout.LayoutParams(-2, dp(30)))
            header_buttons = LinearLayout(activity); header_buttons.setOrientation(LinearLayout.HORIZONTAL); header_buttons.setGravity(Gravity.CENTER_VERTICAL)
            _safe_add(header, header_buttons, LinearLayout.LayoutParams(-2, -1))
            sessions_drawer = LinearLayout(activity); sessions_drawer.setOrientation(LinearLayout.VERTICAL); sessions_drawer.setPadding(dp(9), self._get_status_bar_height(activity, decor, dp) + dp(8), dp(9), nav_h + dp(8)); sessions_drawer.setBackground(self._make_liquid_glass_bg(dp, 20, True, 16) or shape(0xF50E131D, 20, 0x4000D2B8, 1)); sessions_drawer.setElevation(float(dp(14))); sessions_drawer.setVisibility(View.GONE)
            sessions_lp = FrameLayout.LayoutParams(-1, -1, Gravity.TOP | Gravity.LEFT); sessions_lp.leftMargin = 0; sessions_lp.topMargin = 0; sessions_drawer.setTranslationX(float(-screen_w)); _safe_add(overlay, sessions_drawer, sessions_lp)
            header_model_menu = LinearLayout(activity); header_model_menu.setOrientation(LinearLayout.VERTICAL); header_model_menu.setPadding(dp(12), dp(12), dp(12), dp(12)); header_model_menu.setBackground(self._make_liquid_glass_bg(dp, 22, True, 16) or shape(0xF50E131D, 22, 0x4000D2B8, 1)); header_model_menu.setElevation(float(dp(18))); header_model_menu.setVisibility(View.GONE)
            model_menu_lp = FrameLayout.LayoutParams(-2, -2, Gravity.TOP | Gravity.RIGHT); model_menu_lp.rightMargin = dp(12); model_menu_lp.topMargin = header_lp.topMargin + dp(52); _safe_add(overlay, header_model_menu, model_menu_lp)
            def add_top_action(label, action, width=38, color=0xFFE8EAF0):
                button = TextView(activity)
                button.setText(label)
                button.setTextColor(jint(_i32(color)))
                button.setTextSize(TypedValue.COMPLEX_UNIT_SP, 10 if width >= 46 else 16)
                button.setGravity(Gravity.CENTER)
                button.setSingleLine(True)
                button.setPadding(dp(4), 0, dp(4), 0)
                if width >= 46:
                    button.setBackground(shape(0x3316202B, 12, 0x4400D2B8, 1))
                try:
                    button.setTypeface(_ai_medium_typeface())
                    button.setLetterSpacing(0.015)
                except Exception:
                    pass
                _safe_add(header_buttons, button, LinearLayout.LayoutParams(dp(width), -1))
                button.setOnClickListener(self._ai_click_listener(action))
                spring_button(button)
                return button
            def add_top_icon(kind, description, action, width=38):
                button = ImageView(activity)
                button.setImageDrawable(vector_icon(kind, 20))
                button.setScaleType(ImageView.ScaleType.CENTER_INSIDE)
                button.setContentDescription(description)
                _safe_add(header_buttons, button, LinearLayout.LayoutParams(dp(width), -1))
                button.setOnClickListener(self._ai_click_listener(action))
                spring_button(button)
                return button
            add_top_icon("pencil", "Новый чистый чат", lambda: start_new_session(), 38)
            tier_name = self._ai_tier_quota()[0]
            tier_label = "OWNER • ∞" if tier_name == "OWNER" else tier_name
            add_top_action(tier_label, lambda: self._toast("Тариф: " + self._ai_tier_quota()[0]), 54, 0xFF8DF8ED)
            add_top_icon("close", "Закрыть", lambda: self._ai_close_sheet(activity, overlay), 34)
            star_size = max(2, int(dp(72)))
            star_bitmap = Bitmap.createBitmap(max(2, int(star_size)), max(2, int(star_size)), Bitmap.Config.ARGB_8888)
            star_canvas = Canvas(star_bitmap)
            star_path = jclass("android.graphics.Path")()
            star_paint = Paint(Paint.ANTI_ALIAS_FLAG)
            star_paint.setColor(jint(_i32(0xFF00D2B8)))
            star_paint.setShader(jclass("android.graphics.LinearGradient")(0.0, 0.0, float(star_size), float(star_size), self._to_int_arr([_i32(0xFF00D2B8), _i32(0xFF9D4EDD), _i32(0xFF3B82F6)]), None, jclass("android.graphics.Shader$TileMode").CLAMP))
            star_paint.setStyle(Paint.Style.FILL)
            star_center = star_size / 2.0
            star_inner = star_size * 0.14
            star_outer = star_size * 0.47
            star_path.moveTo(float(star_center), float(star_center - star_outer))
            star_path.lineTo(float(star_center + star_inner), float(star_center - star_inner))
            star_path.lineTo(float(star_center + star_outer), float(star_center))
            star_path.lineTo(float(star_center + star_inner), float(star_center + star_inner))
            star_path.lineTo(float(star_center), float(star_center + star_outer))
            star_path.lineTo(float(star_center - star_inner), float(star_center + star_inner))
            star_path.lineTo(float(star_center - star_outer), float(star_center))
            star_path.lineTo(float(star_center - star_inner), float(star_center - star_inner))
            star_path.close()
            star_canvas.drawPath(star_path, star_paint)
            welcome_star = ImageView(activity)
            welcome_star.setImageBitmap(star_bitmap)
            welcome_star.setScaleType(ImageView.ScaleType.FIT_CENTER)
            welcome_star.setLayerType(View.LAYER_TYPE_HARDWARE, None)
            welcome_title = TextView(activity)
            first_name = ""
            try:
                me = jclass("org.telegram.messenger.MessagesController").getInstance(self._get_acc()).getUser(jclass("java.lang.Long").valueOf(int(self._get_my_id())))
                first_name = str(getattr(me, "first_name", "") or "").strip()
            except Exception:
                pass
            welcome_lines = ["%s, что дальше?", "%s, чем займёмся?", "%s, кого разносим?", "%s, погнали?"]
            welcome_title.setText((welcome_lines[int(time.time()) % len(welcome_lines)] % (first_name or "что дальше")))
            welcome_title.setTextColor(_i32(0xFFF1F1F4))
            welcome_title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 25)
            welcome_title.setTypeface(_ai_medium_typeface())
            try: welcome_title.setLetterSpacing(0.015)
            except Exception: pass
            welcome_title.setGravity(Gravity.CENTER)
            welcome_title.setPadding(dp(20), dp(8), dp(20), 0)
            welcome_block = LinearLayout(activity)
            welcome_block.setOrientation(LinearLayout.VERTICAL)
            welcome_block.setGravity(Gravity.CENTER)
            _safe_add(welcome_block, welcome_star, LinearLayout.LayoutParams(-1, dp(72)))
            _safe_add(welcome_block, welcome_title, LinearLayout.LayoutParams(-1, -2))
            welcome_lp = FrameLayout.LayoutParams(-1, -2, Gravity.CENTER)
            welcome_lp.bottomMargin = dp(48)
            _safe_add(overlay, welcome_block, welcome_lp)
            welcome_block.setVisibility(View.GONE)

            mode_row = LinearLayout(activity)
            mode_row.setOrientation(LinearLayout.HORIZONTAL)
            mode_row.setGravity(Gravity.CENTER)
            def mode_pill(label, selected=False):
                pill = TextView(activity)
                pill.setText(label)
                pill.setTextColor(_i32(0xFFECECF0))
                pill.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14)
                pill.setGravity(Gravity.CENTER)
                pill.setPadding(dp(18), dp(7), dp(18), dp(7))
                pill.setBackground((self._make_liquid_glass_bg(dp, 22, True, 8) or shape(0xFF16222B, 22, 0xFF00D2B8, 1)) if selected else shape(0x55111720, 22, 0x223FFFFFF, 1))
                pill.setOnClickListener(self._ai_click_listener(lambda: set_agent_mode(label == "Агент")))
                spring_button(pill)
                try: pill.setTypeface(_ai_medium_typeface()); pill.setLetterSpacing(0.015)
                except Exception: pass
                return pill
            chat_mode_pill = mode_pill("Чат", not bool(self.get_setting("nc_ai_agent_mode", False)))
            agent_mode_pill = mode_pill("Агент", bool(self.get_setting("nc_ai_agent_mode", False)))
            _safe_add(mode_row, chat_mode_pill, LinearLayout.LayoutParams(-2, dp(40)))
            _safe_add(mode_row, agent_mode_pill, LinearLayout.LayoutParams(-2, dp(40)))
            mode_lp = FrameLayout.LayoutParams(-2, dp(42), Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL)
            mode_lp.bottomMargin = nav_h + dp(78)
            _safe_add(overlay, mode_row, mode_lp)
            mode_row.setVisibility(View.GONE)

            # Captured screen snippets appear above the capsule as a removable file thumbnail.
            attachment_row = LinearLayout(activity)
            attachment_row.setOrientation(LinearLayout.HORIZONTAL)
            attachment_row.setGravity(Gravity.CENTER_VERTICAL)
            attachment_row.setPadding(dp(6), dp(5), dp(8), dp(5))
            attachment_row.setBackground(shape(0xF21E2128, 14, 0x35FFFFFF, 1))
            attachment_row.setVisibility(View.GONE)
            attachment_preview = ImageView(activity)
            attachment_preview.setScaleType(ImageView.ScaleType.CENTER_CROP)
            _safe_add(attachment_row, attachment_preview, LinearLayout.LayoutParams(dp(48), dp(42)))
            attachment_close = TextView(activity)
            attachment_close.setText("✕")
            attachment_close.setTextColor(_i32(0xFFE7E7EA))
            attachment_close.setGravity(Gravity.CENTER)
            _safe_add(attachment_row, attachment_close, LinearLayout.LayoutParams(dp(30), dp(42)))
            attachment_lp = FrameLayout.LayoutParams(-2, dp(52), Gravity.BOTTOM | Gravity.LEFT)
            attachment_lp.leftMargin = dp(18)
            attachment_lp.bottomMargin = nav_h + dp(10) + dp(58) + dp(8)
            _safe_add(overlay, attachment_row, attachment_lp)
            capsule_lp = capsule.getLayoutParams()
            capsule_lp.leftMargin = dp(16)
            capsule_lp.rightMargin = dp(16)
            capsule_lp.bottomMargin = nav_h + dp(10)
            capsule.setLayoutParams(capsule_lp)
            apply_shadow(capsule, 0xAA202A42, 16)
            self._ai_attachment_image = ""
            def attach_capture(bitmap):
                try:
                    width, height = int(bitmap.getWidth()), int(bitmap.getHeight())
                    factor = min(1.0, 1024.0 / max(width, height))
                    if factor < 1.0:
                        bitmap = Bitmap.createScaledBitmap(bitmap, max(1, int(width * factor)), max(1, int(height * factor)), True)
                    output = jclass("java.io.ByteArrayOutputStream")()
                    bitmap.compress(Bitmap.CompressFormat.JPEG, 80, output)
                    self._ai_attachment_image = base64.b64encode(bytes(output.toByteArray())).decode("ascii")
                    attachment_preview.setImageBitmap(bitmap)
                    attachment_row.setVisibility(View.VISIBLE)
                except Exception as exc:
                    self._toast("Не удалось прикрепить изображение: " + str(exc)[:100])
            self._ai_attach_capture_callback = attach_capture
            self._ai_gallery_activity = activity
            self._ai_gallery_result_callback = attach_capture

            def choose_gallery():
                try:
                    launcher = getattr(self, "_ai_picker_launcher", None)
                    if launcher is not None and getattr(self, "_ai_picker_activity", None) is activity:
                        launcher.launch("image/*")
                        return
                    try:
                        registry = activity.getActivityResultRegistry()
                        ActivityResultCallback = jclass("androidx.activity.result.ActivityResultCallback")
                        GetContent = jclass("androidx.activity.result.contract.ActivityResultContracts$GetContent")
                        owner = self
                        class GalleryResult(dynamic_proxy(ActivityResultCallback)):
                            def onActivityResult(self_cb, uri):
                                if uri is not None:
                                    owner._ai_load_gallery_uri(activity, uri)
                        launcher = registry.register("nullcore-ai-gallery-%s" % id(self), GetContent(), GalleryResult())
                        self._ai_picker_launcher = launcher
                        self._ai_picker_activity = activity
                        launcher.launch("image/*")
                        return
                    except Exception:
                        pass
                    Intent = jclass("android.content.Intent")
                    intent = Intent(Intent.ACTION_GET_CONTENT)
                    intent.setType("image/*")
                    intent.addCategory(Intent.CATEGORY_OPENABLE)
                    intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                    chooser = Intent.createChooser(intent, "Выберите изображение")
                    self._ai_pending_gallery_activity = activity
                    self._ai_pending_gallery_overlay = overlay
                    self._ai_pending_gallery_request = 9147
                    activity.startActivityForResult(chooser, 9147)
                except Exception as first_exc:
                    try:
                        Intent = jclass("android.content.Intent")
                        intent = Intent(Intent.ACTION_PICK, jclass("android.provider.MediaStore$Images$Media").EXTERNAL_CONTENT_URI)
                        intent.setType("image/*")
                        self._ai_pending_gallery_activity = activity
                        self._ai_pending_gallery_overlay = overlay
                        self._ai_pending_gallery_request = 9147
                        activity.startActivityForResult(intent, 9147)
                    except Exception as exc:
                        self._toast("Не удалось открыть галерею: " + str(exc or first_exc)[:120], error=True)

            self._ai_choose_gallery = choose_gallery
            attachment_close.setOnClickListener(self._ai_click_listener(lambda: (setattr(self, "_ai_attachment_image", ""), attachment_row.setVisibility(View.GONE))))
            spring_button(attachment_close)

            # Layered aurora outline sits beneath the glass capsule and softly breathes.
            aurora = View(activity)
            aurora.setClickable(False)
            aurora.setFocusable(False)
            aurora_bg = GradientDrawable()
            aurora_bg.setShape(GradientDrawable.RECTANGLE)
            aurora_bg.setOrientation(Orientation.LEFT_RIGHT)
            aurora_bg.setColors(self._to_int_arr([_i32(0xCC00D2B8), _i32(0xCC9D4EDD), _i32(0xCC2563EB)]))
            aurora_bg.setCornerRadius(float(dp(33)))
            aurora.setBackground(aurora_bg)
            aurora.setAlpha(0.65)
            aurora.setScaleX(0.96)
            aurora.setScaleY(0.96)
            aurora.setLayerType(View.LAYER_TYPE_HARDWARE, None)
            aurora_lp = FrameLayout.LayoutParams(-1, dp(62), Gravity.BOTTOM | Gravity.LEFT | Gravity.RIGHT)
            aurora_lp.leftMargin = dp(12)
            aurora_lp.rightMargin = dp(12)
            aurora_lp.bottomMargin = nav_h + dp(8)
            _safe_add(overlay, aurora, 1, aurora_lp)
            apply_shadow(aurora, 0xFF8A5CFF, 12)

            capsule_sheen_lp = FrameLayout.LayoutParams(int(screen_w * 0.62), dp(58), Gravity.BOTTOM | Gravity.LEFT)
            capsule_sheen_lp.leftMargin = dp(20)
            capsule_sheen_lp.bottomMargin = nav_h + dp(9)
            capsule_sheen = make_sheen(None, capsule_sheen_lp, 26)

            field = EditText(activity)
            field.setSingleLine(True)
            field.setHint("Спросить Володю")
            field.setTextColor(_i32(0xFFF4F5F8))
            field.setHintTextColor(_i32(0xFFB4B7C1))
            field.setTextSize(TypedValue.COMPLEX_UNIT_SP, 17)
            field.setBackgroundColor(Color.TRANSPARENT)
            field.setPadding(dp(7), dp(4), dp(4), dp(4))
            field.setImeOptions(jclass("android.view.inputmethod.EditorInfo").IME_ACTION_SEND)
            if initial_prompt:
                field.setText(str(initial_prompt))
            _safe_add(capsule, icon_button("plus", lambda: toggle_menu()), LinearLayout.LayoutParams(dp(40), dp(50)))
            field_lp = LinearLayout.LayoutParams(0, dp(56), 1.0)
            _safe_add(capsule, field, field_lp)
            mic = icon_button("mic", lambda: self._ai_start_speech(activity, field), 42, 46)
            _safe_add(capsule, mic)
            send = icon_button("up", lambda: send_prompt(), 42, 42, 0xFF252A35)
            send.setLayoutParams(LinearLayout.LayoutParams(dp(40), dp(40)))
            send_lp = send.getLayoutParams()
            send_lp.width = dp(38); send_lp.height = dp(38)
            send.setLayoutParams(send_lp)
            _safe_add(capsule, send)

            # Actions popover is intentionally compact and sits directly above the capsule.
            mini_menu = LinearLayout(activity)
            mini_menu.setOrientation(LinearLayout.VERTICAL)
            mini_menu.setPadding(dp(5), dp(5), dp(5), dp(5))
            mini_menu.setBackground(shape(0xF214171F, 18, 0x38FFFFFF, 1))
            mini_menu.setElevation(float(dp(8)))
            menu_actions = (("crop", "Выделить экран", lambda: self._ai_select_screen(activity)),
                            ("photo", "Фото / файл", lambda: choose_gallery()),
                            ("gear", "Настройки Володи", lambda: self._ai_settings(activity)))
            for kind, label, action in menu_actions:
                row = LinearLayout(activity)
                row.setOrientation(LinearLayout.HORIZONTAL)
                row.setGravity(Gravity.CENTER_VERTICAL)
                icon_view = ImageView(activity)
                icon_view.setImageDrawable(vector_icon(kind))
                icon_view.setScaleType(ImageView.ScaleType.CENTER_INSIDE)
                _safe_add(row, icon_view, LinearLayout.LayoutParams(dp(28), dp(28)))
                text = TextView(activity)
                text.setText(label)
                text.setTextColor(_i32(0xFFE6E8EE))
                text.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14)
                text.setPadding(dp(8), dp(6), dp(16), dp(6))
                _safe_add(row, text)
                row.setOnClickListener(self._ai_click_listener(action))
                spring_button(row)
                _safe_add(mini_menu, row, LinearLayout.LayoutParams(-1, dp(40)))
            profanity_menu_row = LinearLayout(activity)
            profanity_menu_row.setOrientation(LinearLayout.HORIZONTAL)
            profanity_menu_row.setGravity(Gravity.CENTER_VERTICAL)
            profanity_menu_row.setPadding(dp(8), 0, dp(8), 0)
            profanity_menu_text = TextView(activity)
            profanity_menu_text.setTextColor(_i32(0xFFE6E8EE))
            profanity_menu_text.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13)
            profanity_menu_text.setSingleLine(True)
            _safe_add(profanity_menu_row, profanity_menu_text, LinearLayout.LayoutParams(-1, -1))
            def refresh_profanity_menu():
                enabled = bool(self.get_setting("nc_ai_profanity", False))
                profanity_menu_text.setText("Матерный режим  ·  " + ("ВКЛ" if enabled else "ВЫКЛ"))
                profanity_menu_row.setBackground(shape(0x5530A98E if enabled else 0x331F2A38, 12, 0xAA35E8D2 if enabled else 0x5538FFFFFF, 1))
            refresh_profanity_menu()
            def toggle_profanity_menu():
                self.set_setting("nc_ai_profanity", not bool(self.get_setting("nc_ai_profanity", False)))
                refresh_profanity_menu()
            profanity_menu_row.setOnClickListener(self._ai_click_listener(toggle_profanity_menu))
            spring_button(profanity_menu_row)
            _safe_add(mini_menu, profanity_menu_row, LinearLayout.LayoutParams(-1, dp(40)))
            mini_menu.setVisibility(View.GONE)
            menu_lp = FrameLayout.LayoutParams(-2, -2, Gravity.BOTTOM | Gravity.LEFT)
            menu_lp.leftMargin = dp(14)
            menu_lp.bottomMargin = nav_h + dp(10) + dp(58) + dp(8)
            _safe_add(overlay, mini_menu, menu_lp)

            # Glass response card, revealed only after a request (or history expansion).
            response_card = LinearLayout(activity)
            response_card.setOrientation(LinearLayout.VERTICAL)
            response_card.setPadding(dp(16), dp(16), dp(16), dp(16))
            response_bg = self._make_liquid_glass_bg(dp, 20, True, 18) or shape(0xF00D121B, 20, 0x4000D2B8, 1)
            response_card.setBackground(response_bg)
            response_card.setAlpha(0.0)
            response_card.setTranslationY(float(dp(28)))
            response_card.setElevation(float(dp(18)))
            response_card.setVisibility(View.GONE)
            card_lp = FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM | Gravity.LEFT | Gravity.RIGHT)
            card_lp.leftMargin = dp(14); card_lp.rightMargin = dp(14)
            card_lp.bottomMargin = nav_h + dp(10) + dp(58) + dp(9)
            card_frame = FrameLayout(activity)
            card_frame.setPadding(dp(2), dp(2), dp(2), dp(2))
            card_frame.setClipChildren(False)
            card_frame.setClipToPadding(False)
            border_bg = GradientDrawable()
            border_bg.setShape(GradientDrawable.RECTANGLE)
            border_bg.setOrientation(Orientation.LEFT_RIGHT)
            border_bg.setColors(self._to_int_arr([_i32(0xCC00D2B8), _i32(0xCC9D4EDD), _i32(0xCC2563EB)]))
            border_bg.setCornerRadius(float(dp(22)))
            card_frame.setBackground(border_bg)
            card_frame.setVisibility(View.GONE)
            _safe_add(card_frame, response_card, FrameLayout.LayoutParams(-1, -2))
            _safe_add(overlay, card_frame, card_lp)
            apply_shadow(card_frame, 0xAA00D2B8, 18)
            card_sheen_lp = FrameLayout.LayoutParams(int(screen_w * 0.72), dp(78), Gravity.BOTTOM | Gravity.LEFT)
            card_sheen_lp.leftMargin = dp(20)
            card_sheen_lp.bottomMargin = card_lp.bottomMargin + dp(2)
            card_sheen = make_sheen(None, card_sheen_lp, 19)
            card_sheen.setVisibility(View.GONE)

            question_row = LinearLayout(activity)
            question_row.setOrientation(LinearLayout.HORIZONTAL)
            question_row.setGravity(Gravity.RIGHT | Gravity.CENTER_VERTICAL)
            status_label = TextView(activity)
            status_label.setText("• Володя AI • Готов")
            status_label.setTextColor(_i32(0xFF87EBDD))
            status_label.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11)
            status_label.setPadding(dp(3), 0, dp(3), dp(4))
            tier_now, quota_limit_now = self._ai_tier_quota()
            cached_quota = self._ai_used_today()
            status_label.setText("• Володя AI • OWNER · ∞" if tier_now == "OWNER" else "• Володя AI • %s · 5ч %s/%s" % (tier_now, cached_quota, quota_limit_now))
            _safe_add(response_card, status_label, LinearLayout.LayoutParams(-1, -2))

            # Compact model selector in the response-card header.
            model_scroll = jclass("android.widget.HorizontalScrollView")(activity)
            model_scroll.setHorizontalScrollBarEnabled(False)
            model_scroll.setOverScrollMode(View.OVER_SCROLL_NEVER)
            model_row = LinearLayout(activity)
            model_row.setOrientation(LinearLayout.HORIZONTAL)
            model_chips = []
            def refresh_model_chips():
                selected_model = self._ai_selected_model()
                for model_id, label, chip in model_chips:
                    allowed = self._ai_model_allowed(model_id)
                    chip.setText(("" if allowed else "ЗАКРЫТО · ") + label)
                    chip.setTextColor(_i32(0xFFF4F5F8 if selected_model == model_id else (0xFF8DF8ED if allowed else 0xFF858895)))
                    chip.setBackground(shape(0xFF123D42 if selected_model == model_id else (0x332F8F89 if allowed else 0xFF171A21), 11, 0xAA35E8D2 if selected_model == model_id else 0x5535E8D2, 1))
            for model_id, label, _required_tier in self._ai_model_catalog():
                chip = TextView(activity)
                chip.setTextSize(TypedValue.COMPLEX_UNIT_SP, 10.5)
                chip.setGravity(Gravity.CENTER)
                chip.setSingleLine(True)
                chip.setPadding(dp(9), dp(5), dp(9), dp(5))
                chip_lp = LinearLayout.LayoutParams(-2, dp(30))
                chip_lp.rightMargin = dp(6)
                _safe_add(model_row, chip, chip_lp)
                model_chips.append((model_id, label, chip))
                def select_model(model=model_id):
                    if not self._ai_model_allowed(model):
                        self._toast("🔒 Эта модель доступна на более высоком тарифе")
                        return
                    self.set_setting("nc_ai_model", model)
                    refresh_model_chips()
                    self._toast("Модель: " + next((name for mid, name, _ in self._ai_model_catalog() if mid == model), model))
                chip.setOnClickListener(self._ai_click_listener(select_model))
            _safe_add(model_scroll, model_row)
            model_row_lp = LinearLayout.LayoutParams(-1, dp(34))
            model_row_lp.bottomMargin = dp(4)
            _safe_add(response_card, model_scroll, model_row_lp)
            refresh_model_chips()
            bevel = View(activity)
            bevel_bg = GradientDrawable()
            bevel_bg.setShape(GradientDrawable.RECTANGLE)
            bevel_bg.setOrientation(Orientation.LEFT_RIGHT)
            bevel_bg.setColors(self._to_int_arr([_i32(0x55FFFFFF), _i32(0x332C7E83), _i32(0x2200D2B8)]))
            bevel.setBackground(bevel_bg)
            _safe_add(response_card, bevel, LinearLayout.LayoutParams(-1, dp(2)))
            _safe_add(response_card, question_row, LinearLayout.LayoutParams(-1, -2))
            question_pill = TextView(activity)
            question_pill.setTextColor(_i32(0xFFF4F5F8))
            question_pill.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13)
            question_pill.setPadding(dp(11), dp(7), dp(11), dp(7))
            question_pill.setBackground(shape(0xFF15202E, 20, 0x3300D2B8, 1))
            question_pill.setMaxWidth(int(screen_w * 0.72))
            _safe_add(question_row, question_pill, LinearLayout.LayoutParams(-2, -2, 1.0))
            fullscreen_button = ImageView(activity)
            fullscreen_button.setImageDrawable(vector_icon("expand", 20))
            fullscreen_button.setScaleType(ImageView.ScaleType.CENTER_INSIDE)
            fullscreen_button.setContentDescription("Развернуть в полноэкранный чат")
            _safe_add(question_row, fullscreen_button, LinearLayout.LayoutParams(dp(34), dp(34)))
            close = ImageView(activity)
            close.setImageDrawable(vector_icon("close", 18))
            close.setScaleType(ImageView.ScaleType.CENTER_INSIDE)
            close.setOnClickListener(self._ai_click_listener(lambda: self._ai_close_sheet(activity, overlay)))
            spring_button(close)
            _safe_add(question_row, close, LinearLayout.LayoutParams(dp(34), dp(34)))
            answer_bubble = TextView(activity)
            answer_bubble.setTextColor(_i32(0xFFF3F6FA))
            answer_bubble.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15.5)
            answer_bubble.setTypeface(jclass("android.graphics.Typeface").create("sans-serif", 0))
            answer_bubble.setLineSpacing(float(dp(3)), 1.22)
            answer_bubble.setPadding(dp(11), dp(8), dp(11), dp(8))
            answer_bubble.setBackground(shape(0x0015202E, 15, 0x00000000, 0))
            answer_bubble.setText("Володя печатает...")
            answer_bubble.setMaxHeight(int(screen_h * 0.58))
            try:
                answer_bubble.setMovementMethod(jclass("android.text.method.ScrollingMovementMethod").getInstance())
            except Exception:
                pass
            _safe_add(response_card, answer_bubble, LinearLayout.LayoutParams(-1, -2))
            model_caption = TextView(activity); model_caption.setTextColor(_i32(0xFF83B8B2)); model_caption.setTextSize(TypedValue.COMPLEX_UNIT_SP, 10); model_caption.setPadding(dp(4), dp(3), dp(4), dp(6)); model_caption.setVisibility(View.GONE)
            _safe_add(response_card, model_caption, LinearLayout.LayoutParams(-1, -2))
            action_row = LinearLayout(activity)
            action_row.setOrientation(LinearLayout.HORIZONTAL)
            action_row.setVisibility(View.GONE)
            _safe_add(response_card, action_row, LinearLayout.LayoutParams(-1, -2))
            result_chip_row = LinearLayout(activity)
            result_chip_row.setOrientation(LinearLayout.VERTICAL)
            result_chip_row.setVisibility(View.GONE)
            _safe_add(response_card, result_chip_row, LinearLayout.LayoutParams(-1, -2))

            full_history_scroll = jclass("android.widget.ScrollView")(activity)
            full_history_scroll.setFillViewport(True)
            full_history_scroll.setVerticalScrollBarEnabled(True)
            full_history_scroll.setVisibility(View.GONE)
            full_history_list = LinearLayout(activity)
            full_history_list.setOrientation(LinearLayout.VERTICAL)
            full_history_list.setPadding(dp(12), dp(12), dp(12), dp(18))
            _safe_add(full_history_scroll, full_history_list, FrameLayout.LayoutParams(-1, -2))
            _safe_add(response_card, full_history_scroll, LinearLayout.LayoutParams(-1, 0, 1.0))
            clear_history_button = TextView(activity)
            clear_history_button.setText("⌫ Очистить историю диалога")
            clear_history_button.setTextColor(_i32(0xFFFFB6C1))
            clear_history_button.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12)
            clear_history_button.setPadding(dp(4), dp(8), dp(4), dp(5))
            clear_history_button.setVisibility(View.GONE)
            _safe_add(response_card, clear_history_button, LinearLayout.LayoutParams(-1, -2))
            fullscreen_state = {"value": False}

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
                                response_bg.setStroke(dp(1), jint(_i32((stroke_alpha << 24) | 0x62FFF1)))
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
                answer_bubble.setText(str(answer or ""))
                try:
                    answer_bubble.setAlpha(0.0)
                    answer_bubble.setTranslationY(float(dp(8)))
                    answer_bubble.animate().alpha(1.0).translationY(0.0).setDuration(220).withLayer().start()
                except Exception:
                    answer_bubble.setAlpha(1.0)
                if on_complete:
                    on_complete()

            def show_actions(answer, agent_meta=None):
                action_row.removeAllViews()
                for label, action in (("Копировать", lambda value=str(answer): self._ai_copy(value)),
                                      ("В чат", lambda value=str(answer): self._ai_share_to_chat(value, activity))):
                    button = TextView(activity)
                    button.setText(label)
                    button.setTextColor(_i32(0xFFB8E8FF))
                    button.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12)
                    button.setBackground(self._make_liquid_glass_bg(dp, 11, False, 6) or shape(0x2218202E, 11, 0x223FFFFFF, 1))
                    button.setPadding(dp(10), dp(8), dp(14), dp(3))
                    button.setAlpha(0.0)
                    button.setTranslationY(float(dp(7)))
                    button.setOnClickListener(self._ai_click_listener(action))
                    spring_button(button)
                    _safe_add(action_row, button)
                    button.animate().alpha(1.0).translationY(0.0).setDuration(200).withLayer().start()
                action_row.setAlpha(0.0)
                action_row.setVisibility(View.VISIBLE)
                action_row.animate().alpha(1.0).setDuration(200).withLayer().start()
                result_chip_row.removeAllViews()
                chips = (agent_meta or {}).get("recent_chips", []) + (agent_meta or {}).get("dialog_chips", [])
                seen = set()
                for item in chips[:8]:
                    try:
                        did = int(item.get("dialog_id", 0)); label = str(item.get("label", "Чат"))
                        if not did or did in seen: continue
                        seen.add(did)
                        chip = TextView(activity)
                        chip.setText("↗ " + label)
                        chip.setTextColor(_i32(0xFF8DF8ED))
                        chip.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12)
                        chip.setSingleLine(True)
                        chip.setEllipsize(jclass("android.text.TextUtils$TruncateAt").END)
                        chip.setGravity(Gravity.CENTER_VERTICAL | Gravity.LEFT)
                        chip.setPadding(dp(11), dp(8), dp(11), dp(8))
                        chip.setBackground(shape(0x332F8F89, 12, 0x5535E8D2, 1))
                        def choose(target_id=did, open_only=bool(item.get("open_only", False)), alias_query=str(item.get("alias_query", "")), selected_label=label):
                            if alias_query:
                                if self._ai_remember_chat_alias(alias_query, target_id):
                                    self._toast("Запомнил: «%s» -> %s" % (alias_query, selected_label))
                            if open_only:
                                self._ai_open_target_chat(target_id, activity)
                            else:
                                field.setText(raw_prompt_for_chips[0])
                                send_prompt(None, target_id)
                        chip.setOnClickListener(self._ai_click_listener(choose))
                        spring_button(chip)
                        chip_lp = LinearLayout.LayoutParams(-1, -2)
                        chip_lp.topMargin = dp(4)
                        _safe_add(result_chip_row, chip, chip_lp)
                    except Exception: pass
                result_chip_row.setVisibility(View.VISIBLE if seen else View.GONE)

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

            raw_prompt_for_chips = [""]
            menu_open = {"value": False}
            def toggle_menu():
                menu_open["value"] = not menu_open["value"]
                if menu_open["value"]:
                    refresh_profanity_menu()
                    mini_menu.setAlpha(0.0)
                    mini_menu.setScaleX(0.7)
                    mini_menu.setScaleY(0.7)
                    mini_menu.setVisibility(View.VISIBLE)
                    Overshoot = jclass("android.view.animation.OvershootInterpolator")
                    mini_menu.animate().alpha(1.0).scaleX(1.0).scaleY(1.0).setInterpolator(Overshoot(1.0)).setDuration(200).withLayer().start()
                else:
                    def hide_menu(): mini_menu.setVisibility(View.GONE)
                    mini_menu.animate().alpha(0.0).scaleX(0.7).scaleY(0.7).setDuration(130).withEndAction(self._ai_runnable(hide_menu)).start()

            sessions = self._ai_sessions()
            active_id = str(self.get_setting("nc_ai_active_session", "") or "")
            session = next((item for item in sessions if str(item.get("id")) == active_id), None)
            if session is None:
                session = {"id": str(int(time.time() * 1000)), "title": "Новый чат", "updated_at": int(time.time()), "messages": self._ai_history()}
                sessions.append(session); self.set_setting("nc_ai_active_session", session["id"])
            history = session.setdefault("messages", [])
            for item in history:
                if isinstance(item, dict) and item.get("role") == "assistant":
                    item.setdefault("model", self._ai_selected_model())
            temporary_state = {"active": False, "saved_id": str(session.get("id", ""))}
            def persist_session():
                session["messages"] = history
                session["updated_at"] = int(time.time())
                if not temporary_state["active"]:
                    if session not in sessions: sessions.append(session)
                    self._ai_save_sessions(sessions); self._ai_save_history(history)
                chat_title_view.setText(self._ai_name() + " ▾")
                tier, limit = self._ai_tier_quota(); used = self._ai_used_today()
                model_name = next((label for mid, label, _ in self._ai_model_catalog() if mid == self._ai_selected_model()), "ИИ")
                quota = "OWNER • ∞" if tier == "OWNER" else "%s/%s • 5ч" % (used, limit)
                model_quick_chip.setText(model_name + " · " + quota)
            def start_new_session():
                nonlocal session, history
                temporary_state["active"] = False
                self.set_setting("nc_ai_temporary_chat", False)
                session = {"id": str(int(time.time() * 1000)), "title": "Новый чат", "updated_at": int(time.time()), "messages": []}
                history = session["messages"]
                if session not in sessions: sessions.append(session)
                self.set_setting("nc_ai_active_session", session["id"]); persist_session()
                refresh_full_history(); question_pill.setText(""); answer_bubble.setText("Новый диалог готов."); model_caption.setVisibility(View.GONE); action_row.setVisibility(View.GONE); result_chip_row.setVisibility(View.GONE); close_sessions_drawer()
            def close_sessions_drawer():
                if sessions_drawer.getVisibility() != View.VISIBLE:
                    return
                sessions_drawer.animate().translationX(float(-screen_w)).setDuration(220).withLayer().withEndAction(self._ai_runnable(lambda: sessions_drawer.setVisibility(View.GONE))).start()
            def refresh_session_drawer(filter_text=""):
                sessions_drawer.removeAllViews()
                title_row = LinearLayout(activity); title_row.setOrientation(LinearLayout.HORIZONTAL); title_row.setGravity(Gravity.CENTER_VERTICAL)
                drawer_title = TextView(activity); drawer_title.setText(self._ai_name()); drawer_title.setTextColor(_i32(0xFFF2F3F6)); drawer_title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 24); drawer_title.setPadding(dp(10), dp(8), dp(10), dp(8)); drawer_title.setTypeface(_ai_medium_typeface()); drawer_title.setLetterSpacing(0.015); _safe_add(title_row, drawer_title, LinearLayout.LayoutParams(0, dp(58), 1.0))
                drawer_close = ImageView(activity); drawer_close.setImageDrawable(vector_icon("close", 18)); drawer_close.setScaleType(ImageView.ScaleType.CENTER_INSIDE); drawer_close.setContentDescription("Закрыть список чатов"); _safe_add(title_row, drawer_close, LinearLayout.LayoutParams(dp(52), dp(52))); drawer_close.setOnClickListener(self._ai_click_listener(close_sessions_drawer)); spring_button(drawer_close)
                _safe_add(sessions_drawer, title_row, LinearLayout.LayoutParams(-1, dp(58)))
                search_row = LinearLayout(activity); search_row.setOrientation(LinearLayout.HORIZONTAL); search_row.setGravity(Gravity.CENTER_VERTICAL); search_row.setPadding(dp(12), 0, dp(10), 0); search_row.setBackground(shape(0xFF1B1D22, 18, 0x333FFFFFF, 1))
                search_icon = ImageView(activity); search_icon.setImageDrawable(vector_icon("search", 20)); search_icon.setScaleType(ImageView.ScaleType.CENTER_INSIDE); _safe_add(search_row, search_icon, LinearLayout.LayoutParams(dp(28), dp(42)))
                search = EditText(activity); search.setSingleLine(True); search.setHint("Поиск чатов"); search.setContentDescription("Поиск чатов"); search.setTextColor(_i32(0xFFE7E8ED)); search.setHintTextColor(_i32(0xFF91949D)); search.setPadding(dp(8), 0, dp(4), 0); search.setBackgroundColor(jint(_i32(0x00000000))); search.setCompoundDrawablesWithIntrinsicBounds(vector_icon("search", 18), None, None, None); search.setCompoundDrawablePadding(dp(7))
                search_lp = LinearLayout.LayoutParams(-1, dp(48)); search_lp.leftMargin = dp(12); search_lp.rightMargin = dp(12); search_lp.bottomMargin = dp(8); _safe_add(sessions_drawer, search_row, search_lp)
                new_chat = TextView(activity); new_chat.setText("＋ Новый чат"); new_chat.setTextColor(_i32(0xFF8AB4F8)); new_chat.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16); new_chat.setPadding(dp(16), dp(12), dp(16), dp(12)); _safe_add(sessions_drawer, new_chat, LinearLayout.LayoutParams(-1, dp(48))); new_chat.setOnClickListener(self._ai_click_listener(start_new_session))
                scroll = jclass("android.widget.ScrollView")(activity); scroll.setFillViewport(False); scroll.setVerticalScrollBarEnabled(False)
                rows = LinearLayout(activity); rows.setOrientation(LinearLayout.VERTICAL); rows.setPadding(dp(10), dp(4), dp(10), dp(8)); _safe_add(scroll, rows, jclass("android.widget.FrameLayout$LayoutParams")(-1, -2))
                _safe_add(sessions_drawer, scroll, LinearLayout.LayoutParams(-1, 0, 1.0))
                def add_section(label):
                    heading = TextView(activity); heading.setText(label); heading.setTextColor(_i32(0xFF9AA0AA)); heading.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13); heading.setPadding(dp(8), dp(12), dp(8), dp(6)); _safe_add(rows, heading, LinearLayout.LayoutParams(-1, -2))
                all_items = sorted(sessions, key=lambda row: int(row.get("updated_at", 0) or 0), reverse=True)
                needle = str(filter_text or "").strip().lower()
                if needle: all_items = [item for item in all_items if needle in str(item.get("title", "")).lower()]
                pinned = [item for item in all_items if bool(item.get("pinned", False))]
                add_section("Закреплённые")
                add_items(pinned)
                add_section("Все")
                add_items([item for item in all_items if item not in pinned])
                footer = LinearLayout(activity); footer.setOrientation(LinearLayout.HORIZONTAL); footer.setGravity(Gravity.CENTER_VERTICAL); footer.setPadding(dp(10), dp(8), dp(10), dp(12))
                gear = ImageView(activity); gear.setImageDrawable(vector_icon("gear", 22)); gear.setScaleType(ImageView.ScaleType.CENTER_INSIDE); gear.setContentDescription("Настройки имени и всегда слушать"); _ai_safe_add_view(footer, gear, LinearLayout.LayoutParams(dp(56), dp(52))); gear.setOnClickListener(self._ai_click_listener(lambda: self._ai_settings(activity))); spring_button(gear)
                footer_chat = TextView(activity); footer_chat.setText("✎  Новый чат"); footer_chat.setTextColor(_i32(0xFFFFFFFF)); footer_chat.setGravity(Gravity.CENTER); footer_chat.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15); footer_chat.setBackground(self._make_liquid_glass_bg(dp, 24, True, 12) or shape(0xFF3478F6, 24)); _ai_safe_add_view(footer, footer_chat, LinearLayout.LayoutParams(0, dp(48), 1.0)); footer_chat.setOnClickListener(self._ai_click_listener(start_new_session)); spring_button(footer_chat)
                _safe_add(sessions_drawer, footer, LinearLayout.LayoutParams(-1, dp(68)))
                class DrawerSearchWatcher(dynamic_proxy(TextWatcher)):
                    def beforeTextChanged(self_cb, s, start, count, after): pass
                    def onTextChanged(self_cb, s, start, before, count):
                        value = str(s)
                        if value != needle: refresh_session_drawer(value)
                    def afterTextChanged(self_cb, editable): pass
                search.addTextChangedListener(DrawerSearchWatcher())
                if needle: search.setText(needle); search.setSelection(search.getText().length())
            def add_items(items):
                for saved in items:
                    line = LinearLayout(activity); line.setOrientation(LinearLayout.HORIZONTAL); line.setGravity(Gravity.CENTER_VERTICAL)
                    if saved.get("pinned"):
                        pin = ImageView(activity); pin.setImageDrawable(vector_icon("pin", 18)); pin.setScaleType(ImageView.ScaleType.CENTER_INSIDE); pin.setContentDescription("Закреплённый чат"); _ai_safe_add_view(line, pin, LinearLayout.LayoutParams(dp(30), dp(44)))
                    title = TextView(activity); title.setText(str(saved.get("title", "Новый чат"))); title.setTextColor(_i32(0xFFE9EDF2)); title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15); title.setSingleLine(True); title.setEllipsize(jclass("android.text.TextUtils$TruncateAt").END); _ai_safe_add_view(line, title, LinearLayout.LayoutParams(0, dp(48), 1.0))
                    delete = TextView(activity); delete.setText("×"); delete.setTextColor(_i32(0xFFB0B2B9)); delete.setGravity(Gravity.CENTER); _safe_add(line, delete, LinearLayout.LayoutParams(dp(42), dp(48)))
                    def select_session(item=saved):
                        nonlocal session, history
                        session = item; history = list(session.get("messages", [])); session["messages"] = history
                        temporary_state["active"] = False; self.set_setting("nc_ai_temporary_chat", False)
                        self.set_setting("nc_ai_active_session", str(session.get("id", ""))); persist_session(); refresh_full_history(); close_sessions_drawer()
                        latest_question = next((str(message.get("content", "")) for message in reversed(history) if message.get("role") == "user"), "")
                        question_pill.setText(latest_question); answer_bubble.setText("Диалог загружен. Продолжай общение."); model_caption.setVisibility(View.GONE)
                    def delete_session(item=saved):
                        if len(sessions) == 1:
                            item.update({"title": "Новый чат", "messages": [], "updated_at": int(time.time())})
                            if item is session: history[:] = []
                        else:
                            try: sessions.remove(item)
                            except ValueError: pass
                            if item is session: start_new_session()
                        self._ai_save_sessions(sessions); refresh_session_drawer()
                    def pin_session(view, item=saved):
                        item["pinned"] = not bool(item.get("pinned", False)); self._ai_save_sessions(sessions); refresh_session_drawer(); return True
                    line.setOnClickListener(self._ai_click_listener(select_session)); line.setOnLongClickListener(self._ai_long_click_listener(pin_session)); delete.setOnClickListener(self._ai_click_listener(delete_session)); spring_button(line); spring_button(delete); _safe_add(rows, line, LinearLayout.LayoutParams(-1, dp(48)))
            def refresh_header_model_menu():
                header_model_menu.removeAllViews()
                descriptions = {0: "Быстрые ответы на каждый день", 1: "Умный анализ и работа с чатами", 2: "Максимум интеллекта и сложные задачи"}
                selected_id = self._ai_selected_model()
                for index, (model_id, label, _required) in enumerate(self._ai_model_catalog()):
                    allowed = self._ai_model_allowed(model_id)
                    option = TextView(activity); option.setText(("✓  " if selected_id == model_id else "") + ("" if allowed else "ЗАКРЫТО  ·  ") + label + "\n" + descriptions[index]); option.setTextColor(_i32(0xFFE9EDF2 if allowed else 0xFF858895)); option.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13); option.setPadding(dp(12), dp(10), dp(12), dp(10)); option.setBackground(shape(0x2218202E, 14, 0x1CFFFFFF, 1)); option.setTypeface(_ai_medium_typeface()); option.setLetterSpacing(0.015); _safe_add(header_model_menu, option, LinearLayout.LayoutParams(-1, -2))
                    def choose_model(mid=model_id):
                        if not self._ai_model_allowed(mid): self._toast("🔒 Эта модель доступна на более высоком тарифе"); return
                        self.set_setting("nc_ai_model", mid); refresh_model_chips(); persist_session(); refresh_header_model_menu(); header_model_menu.setVisibility(View.GONE)
                    option.setOnClickListener(self._ai_click_listener(choose_model))
                divider = View(activity); divider.setBackgroundColor(_i32(0x44383B43)); _safe_add(header_model_menu, divider, LinearLayout.LayoutParams(-1, dp(1)))
                profanity = TextView(activity)
                profanity.setText("Матерный режим (nc_ai_profanity)\nДерзкий стиль без цензуры  ·  " + ("ВКЛ" if bool(self.get_setting("nc_ai_profanity", False)) else "ВЫКЛ"))
                profanity.setTextColor(_i32(0xFFE9EDF2)); profanity.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12); profanity.setPadding(dp(10), dp(10), dp(10), dp(10))
                def toggle_header_profanity():
                    self.set_setting("nc_ai_profanity", not bool(self.get_setting("nc_ai_profanity", False)))
                    refresh_header_model_menu()
                profanity.setOnClickListener(self._ai_click_listener(toggle_header_profanity))
                spring_button(profanity)
                try: profanity.setTypeface(_ai_medium_typeface()); profanity.setLetterSpacing(0.015)
                except Exception: pass
                _safe_add(header_model_menu, profanity, LinearLayout.LayoutParams(-1, -2))
            def toggle_model_menu():
                if header_model_menu.getVisibility() == View.VISIBLE:
                    header_model_menu.animate().alpha(0.0).scaleY(0.85).setDuration(150).withLayer().withEndAction(self._ai_runnable(lambda: header_model_menu.setVisibility(View.GONE))).start()
                else:
                    refresh_header_model_menu(); header_model_menu.setAlpha(0.0); header_model_menu.setScaleX(0.94); header_model_menu.setScaleY(0.85); header_model_menu.setVisibility(View.VISIBLE)
                    header_model_menu.animate().alpha(1.0).scaleX(1.0).scaleY(1.0).setInterpolator(jclass("android.view.animation.OvershootInterpolator")(0.8)).setDuration(240).withLayer().start()
            chat_title_view.setOnClickListener(self._ai_click_listener(toggle_model_menu))
            try: chat_title_view.setTypeface(_ai_medium_typeface()); chat_title_view.setLetterSpacing(0.015)
            except Exception: pass
            spring_button(chat_title_view)
            def toggle_sessions_drawer():
                if sessions_drawer.getVisibility() == View.VISIBLE:
                    close_sessions_drawer()
                else:
                    refresh_session_drawer()
                    sessions_drawer.setTranslationX(float(-screen_w)); sessions_drawer.setVisibility(View.VISIBLE)
                    sessions_drawer.animate().translationX(0.0).setDuration(240).withLayer().start()
            chats_button.setOnClickListener(self._ai_click_listener(toggle_sessions_drawer))
            spring_button(chats_button)
            model_quick_chip.setOnClickListener(self._ai_click_listener(lambda: (refresh_header_model_menu(), header_model_menu.setVisibility(View.GONE if header_model_menu.getVisibility() == View.VISIBLE else View.VISIBLE))))
            persist_session(); refresh_header_model_menu()
            def refresh_full_history():
                try:
                    full_history_list.removeAllViews()
                    for item in history[-100:]:
                        role = str(item.get("role", "user"))
                        text = str(item.get("content", "") or "").strip()
                        if not text:
                            continue
                        row = LinearLayout(activity)
                        row.setOrientation(LinearLayout.HORIZONTAL)
                        row.setGravity(Gravity.RIGHT if role == "user" else Gravity.LEFT)
                        bubble = LinearLayout(activity)
                        bubble.setOrientation(LinearLayout.VERTICAL)
                        bubble.setPadding(dp(14), dp(10), dp(14), dp(10))
                        bubble.setBackground(shape(0xFF15202E, 20, 0x3300D2B8, 1) if role == "user" else (self._make_liquid_glass_bg(dp, 20, False, 12) or shape(0xF00D121B, 20, 0x22FFFFFF, 1)))
                        bubble.setAlpha(0.0)
                        bubble.setTranslationY(float(dp(18)))
                        bubble.setScaleX(0.96)
                        bubble.setScaleY(0.96)
                        if role == "assistant":
                            head = TextView(activity)
                            head.setText(next((label for mid, label, _ in self._ai_model_catalog() if mid == self._ai_selected_model()), self._ai_name()))
                            head.setTextColor(_i32(0xFF8DF8ED))
                            head.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11)
                            try: head.setTypeface(_ai_medium_typeface()); head.setLetterSpacing(0.015)
                            except Exception: pass
                            _safe_add(bubble, head, LinearLayout.LayoutParams(-1, -2))
                        body = TextView(activity)
                        body.setText(text)
                        body.setTextColor(_i32(0xFFFFFFFF if role == "user" else 0xFFF3F6FA))
                        body.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15.5)
                        body.setTypeface(jclass("android.graphics.Typeface").create("sans-serif", 0))
                        body.setLineSpacing(float(dp(3)), 1.22)
                        body.setTextIsSelectable(True)
                        body.setAutoLinkMask(1)
                        try: body.setMovementMethod(jclass("android.text.method.LinkMovementMethod").getInstance())
                        except Exception: pass
                        if role == "user": body.setMaxWidth(int(screen_w * 0.78))
                        _safe_add(bubble, body, LinearLayout.LayoutParams(-1, -2))
                        if role == "assistant":
                            actions = LinearLayout(activity)
                            actions.setOrientation(LinearLayout.HORIZONTAL)
                            for label, callback in (("Копировать", lambda value=text: self._ai_copy(value)), ("В чат", lambda value=text: self._ai_share_to_chat(value, activity))):
                                button = TextView(activity)
                                button.setText(label)
                                button.setTextColor(_i32(0xFF8DF8ED))
                                button.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12)
                                button.setPadding(dp(4), dp(8), dp(14), 0)
                                button.setOnClickListener(self._ai_click_listener(callback))
                                spring_button(button)
                                _safe_add(actions, button, LinearLayout.LayoutParams(-2, -2))
                            _safe_add(bubble, actions, LinearLayout.LayoutParams(-1, -2))
                        bubble_width = int(screen_w * 0.78) if role == "user" else -1
                        _safe_add(row, bubble, LinearLayout.LayoutParams(bubble_width, -2))
                        row_lp = LinearLayout.LayoutParams(-1, -2)
                        row_lp.bottomMargin = dp(10)
                        _safe_add(full_history_list, row, row_lp)
                        bubble.animate().translationY(0.0).alpha(1.0).scaleX(1.0).scaleY(1.0).setDuration(220).withLayer().start()
                    if not history:
                        empty = TextView(activity)
                        empty.setText("Начните новый диалог")
                        empty.setTextColor(_i32(0xFF8A94A6))
                        empty.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14)
                        empty.setGravity(Gravity.CENTER)
                        _safe_add(full_history_list, empty, LinearLayout.LayoutParams(-1, dp(80)))
                    full_history_scroll.post(self._ai_runnable(lambda: full_history_scroll.fullScroll(View.FOCUS_DOWN)))
                except Exception as exc:
                    try:
                        fallback = TextView(activity)
                        fallback.setText("Не удалось показать историю: " + str(exc))
                        fallback.setTextColor(_i32(0xFFFFB6C1))
                        full_history_list.removeAllViews()
                        _safe_add(full_history_list, fallback, LinearLayout.LayoutParams(-1, -2))
                    except Exception:
                        pass

            def set_fullscreen(enabled):
                enabled = bool(enabled)
                fullscreen_state["value"] = enabled
                try:
                    flp = card_frame.getLayoutParams()
                    if enabled:
                        overlay.setBackgroundColor(jint(_i32(0xFF080B10)))
                        header.setVisibility(View.VISIBLE)
                        welcome_block.setVisibility(View.VISIBLE if not history else View.GONE)
                        mode_row.setVisibility(View.VISIBLE)
                        flp.width = -1
                        flp.height = -1
                        flp.gravity = Gravity.TOP | Gravity.LEFT | Gravity.RIGHT
                        flp.topMargin = self._get_status_bar_height(activity, decor, dp) + dp(6)
                        flp.bottomMargin = nav_h + dp(58) + dp(10)
                        flp.leftMargin = dp(8)
                        flp.rightMargin = dp(8)
                        card_frame.setLayoutParams(flp)
                        response_card.setLayoutParams(FrameLayout.LayoutParams(-1, -1))
                        model_scroll.setVisibility(View.GONE)
                        bevel.setVisibility(View.GONE)
                        question_pill.setVisibility(View.GONE)
                        answer_bubble.setVisibility(View.GONE)
                        action_row.setVisibility(View.GONE)
                        result_chip_row.setVisibility(View.GONE)
                        full_history_scroll.setVisibility(View.VISIBLE)
                        clear_history_button.setVisibility(View.VISIBLE)
                        fullscreen_button.setImageDrawable(vector_icon("collapse", 20))
                        fullscreen_button.setContentDescription("Свернуть мини-карточку")
                        refresh_full_history()
                    else:
                        overlay.setBackgroundColor(jint(_i32(0x00000000)))
                        header.setVisibility(View.GONE)
                        welcome_block.setVisibility(View.GONE)
                        mode_row.setVisibility(View.GONE)
                        flp.width = -1
                        flp.height = -2
                        flp.gravity = Gravity.BOTTOM | Gravity.LEFT | Gravity.RIGHT
                        flp.topMargin = 0
                        flp.bottomMargin = nav_h + dp(14) + dp(60) + dp(9)
                        flp.leftMargin = dp(14)
                        flp.rightMargin = dp(14)
                        card_frame.setLayoutParams(flp)
                        response_card.setLayoutParams(FrameLayout.LayoutParams(-1, -2))
                        model_scroll.setVisibility(View.VISIBLE)
                        bevel.setVisibility(View.VISIBLE)
                        question_pill.setVisibility(View.VISIBLE)
                        answer_bubble.setVisibility(View.VISIBLE)
                        full_history_scroll.setVisibility(View.GONE)
                        clear_history_button.setVisibility(View.GONE)
                        fullscreen_button.setImageDrawable(vector_icon("expand", 20))
                        fullscreen_button.setContentDescription("Развернуть в полноэкранный чат")
                        action_row.setVisibility(View.VISIBLE if action_row.getChildCount() else View.GONE)
                        result_chip_row.setVisibility(View.VISIBLE if result_chip_row.getChildCount() else View.GONE)
                    if enabled and not history:
                        card_frame.setVisibility(View.GONE)
                    elif enabled and card_frame.getVisibility() != View.VISIBLE:
                        card_frame.setVisibility(View.VISIBLE); response_card.setVisibility(View.VISIBLE)
                    if not enabled:
                        card_frame.setVisibility(View.VISIBLE if response_card.getVisibility() == View.VISIBLE else View.GONE)
                    if enabled and welcome_block.getVisibility() == View.VISIBLE:
                        welcome_block.setAlpha(0.0); welcome_block.setTranslationY(float(dp(18)))
                        welcome_block.animate().alpha(1.0).translationY(0.0).setStartDelay(70).setDuration(260).withLayer().start()
                        welcome_star.setScaleX(0.6); welcome_star.setScaleY(0.6); welcome_star.setRotation(-18.0)
                        welcome_star.animate().scaleX(1.0).scaleY(1.0).rotation(0.0).setStartDelay(70).setDuration(420).withLayer().start()
                    card_frame.setScaleY(0.97)
                    card_frame.setAlpha(0.88)
                    card_frame.animate().scaleY(1.0).alpha(1.0).setDuration(220).withLayer().start()
                except Exception as exc:
                    self._toast("Не удалось изменить режим карточки: " + str(exc), error=True)

            def toggle_fullscreen():
                try:
                    if fullscreen_state["value"]:
                        set_fullscreen(False)
                    else:
                        _ai_expand_fullscreen()
                except Exception as e:
                    self._toast("Не удалось развернуть полноэкранный чат: " + str(e), error=True)
            fullscreen_button.setOnClickListener(self._ai_click_listener(toggle_fullscreen))
            spring_button(fullscreen_button)
            def _ai_expand_fullscreen():
                try:
                    try:
                        try:
                            if history:
                                expand_sheet()
                                set_fullscreen(True)
                            else:
                                set_fullscreen(True)
                                welcome_block.setVisibility(View.VISIBLE)
                                mode_row.setVisibility(View.VISIBLE)
                            welcome_block.setAlpha(0.0); welcome_block.setTranslationY(float(dp(18)))
                            welcome_block.animate().alpha(1.0).translationY(0.0).setStartDelay(70).setDuration(260).withLayer().start()
                            welcome_star.setScaleX(0.6); welcome_star.setScaleY(0.6); welcome_star.setRotation(-18.0)
                            welcome_star.animate().scaleX(1.0).scaleY(1.0).rotation(0.0).setStartDelay(70).setDuration(420).withLayer().start()
                            try:
                                glow.setVisibility(View.VISIBLE); glow.setAlpha(0.75); glow.setTranslationY(0.0)
                                glow.setBackground(GradientDrawable(Orientation.BOTTOM_TOP, self._to_int_arr([_i32(0xFF090B0F), _i32(0xFF101B3A), _i32(0xFF1D3478)])))
                            except Exception:
                                pass
                        except Exception as e:
                            self._toast("Не удалось развернуть полноэкранный чат: " + str(e), error=True)
                    except Exception as exc:
                        try:
                            self._toast('Не удалось развернуть полноэкранный чат: ' + str(exc), error=True)
                        except Exception:
                            pass
                except Exception as exc:
                    try:
                        self._toast('Не удалось развернуть полноэкранный чат: ' + str(exc), error=True)
                    except Exception:
                        pass
            def set_agent_mode(enabled):
                enabled = bool(enabled)
                self.set_setting("nc_ai_agent_mode", enabled)
                chat_mode_pill.setBackground((self._make_liquid_glass_bg(dp, 22, True, 8) or shape(0xFF16222B, 22, 0xFF00D2B8, 1)) if not enabled else shape(0x55111720, 22, 0x223FFFFFF, 1))
                agent_mode_pill.setBackground((self._make_liquid_glass_bg(dp, 22, True, 8) or shape(0xFF16222B, 22, 0xFF00D2B8, 1)) if enabled else shape(0x55111720, 22, 0x223FFFFFF, 1))
            def toggle_temporary_chat():
                nonlocal session, history
                if temporary_state["active"]:
                    target_id = temporary_state["saved_id"]
                    session = next((item for item in sessions if str(item.get("id")) == target_id), {"id": target_id, "title": "Новый чат", "updated_at": int(time.time()), "messages": []})
                    history = session.setdefault("messages", [])
                    temporary_state["active"] = False
                    self.set_setting("nc_ai_temporary_chat", False)
                    self.set_setting("nc_ai_active_session", str(session.get("id", "")))
                    persist_session(); refresh_full_history(); self._toast("Временный чат выключен")
                else:
                    temporary_state["saved_id"] = str(session.get("id", ""))
                    session = {"id": "temp-%d" % int(time.time() * 1000), "title": "Временный чат", "updated_at": int(time.time()), "messages": []}
                    history = session["messages"]
                    temporary_state["active"] = True
                    self.set_setting("nc_ai_temporary_chat", True)
                    refresh_full_history(); self._toast("Временный чат: история не сохраняется")
            def clear_conversation_history():
                history[:] = []
                session["messages"] = history
                session["title"] = "Новый чат"
                question_pill.setText("")
                model_caption.setVisibility(View.GONE)
                persist_session()
                refresh_session_drawer()
                refresh_full_history()
                self._toast("История диалога очищена")
            clear_history_button.setOnClickListener(self._ai_click_listener(clear_conversation_history))
            def expand_sheet():
                card_frame.setVisibility(View.VISIBLE)
                response_card.setVisibility(View.VISIBLE)
                card_sheen.setVisibility(View.VISIBLE)
                mini_menu.setVisibility(View.GONE)
                menu_open["value"] = False
                response_card.requestLayout()
                card_frame.animate().translationY(0.0).alpha(1.0).setInterpolator(jclass("android.view.animation.DecelerateInterpolator")()).setDuration(240).withLayer().start()
                response_card.animate().translationY(0.0).alpha(1.0).setInterpolator(jclass("android.view.animation.DecelerateInterpolator")()).setDuration(240).withLayer().start()
                run_sheen(card_sheen)

            def update_send_state(*args):
                enabled = bool(str(field.getText().toString()).strip())
                send.setEnabled(enabled)
                send_bg = GradientDrawable()
                send_bg.setShape(GradientDrawable.OVAL)
                if enabled:
                    send_bg.setColors(self._to_int_arr([_i32(0xFF00D2B8), _i32(0xFF2563EB)]))
                    send_bg.setOrientation(Orientation.TL_BR)
                else:
                    send_bg.setColor(jint(_i32(0xFF252A35)))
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

            def send_prompt(_view=None, _forced_dialog_id=None):
                try:
                    try:
                        try:
                            prompt = str(field.getText().toString()).strip()
                        except Exception:
                            prompt = str(field.getText()).strip()
                        if not prompt:
                            return
                        if not fullscreen_state["value"]:
                            _ai_expand_fullscreen()
                        raw_prompt_for_chips[0] = prompt
                        first_user = not any(isinstance(item, dict) and item.get("role") == "user" for item in history)
                        field.setText("")
                        question_pill.setText(prompt)
                        if fullscreen_state["value"]:
                            welcome_block.setVisibility(View.GONE)
                            mode_row.setVisibility(View.GONE)
                            card_frame.setVisibility(View.VISIBLE)
                            response_card.setVisibility(View.VISIBLE)
                            full_history_scroll.setVisibility(View.VISIBLE)
                            refresh_full_history()
                        cancel_typewriter()
                        answer_bubble.setText("Володя печатает...")
                        answer_bubble.setAlpha(1.0)
                        action_row.setVisibility(View.GONE)
                        result_chip_row.setVisibility(View.GONE)
                        start_typing_pulse()
                        history.append({"role": "user", "content": prompt})
                        refresh_full_history()
                        if first_user or str(session.get("title", "")) == "Новый чат":
                            session["title"] = self._ai_session_title(prompt)
                        persist_session(); refresh_session_drawer()
                        send.setEnabled(False)
                        live = {"stopped": False, "step": 0, "handler": None, "runnable": None}
                        selected_label = next((label for mid, label, _ in self._ai_model_catalog() if mid == self._ai_selected_model()), "ИИ")
                        stages = ["Ищу контекст в чате...", "Анализирую вложения...", "Думаю (%s)..." % selected_label, "Пишу ответ..."]
                        try:
                            Handler = jclass("android.os.Handler"); live["handler"] = Handler(jclass("android.os.Looper").getMainLooper())
                            class LiveStatus(dynamic_proxy(jclass("java.lang.Runnable"))):
                                def run(self_cb):
                                    if live["stopped"] or getattr(self, "_ai_overlay", None) is not overlay: return
                                    live["step"] += 1
                                    status_label.setText(("◐", "◓", "◑", "◒")[live["step"] % 4] + " " + stages[min((live["step"] - 1) // 3, len(stages) - 1)])
                                    if live["step"] < 48: live["handler"].postDelayed(self_cb, 350)
                            live["runnable"] = LiveStatus(); live["handler"].post(live["runnable"])
                        except Exception:
                            status_label.setText("◌ 🔍 Ищу контекст в чате...")
                        attachment_image = str(getattr(self, "_ai_attachment_image", "") or "")
                        if attachment_image:
                            self._ai_attachment_image = ""
                            attachment_row.setVisibility(View.GONE)
                        agent_meta = self._ai_agent_prepare(prompt, activity, _forced_dialog_id)
                        def finished(data, error):
                            def update():
                                try:
                                    live["stopped"] = True
                                    if live.get("handler") is not None and live.get("runnable") is not None:
                                        try: live["handler"].removeCallbacks(live["runnable"])
                                        except Exception: pass
                                    stop_typing_pulse()
                                    send.setEnabled(True)
                                    if error:
                                        status_label.setText("• Володя AI • Ошибка")
                                        answer_bubble.setText(str(error))
                                        reveal_answer(answer_bubble)
                                        return
                                    meta = (data or {}).get("_agent", agent_meta) or {}
                                    answer = str((data or {}).get("reply", ""))
                                    post_action = meta.get("post_action", {})
                                    if post_action.get("kind") == "insert":
                                        self._ai_share_to_chat(answer, activity)
                                    elif post_action.get("kind") == "send":
                                        ok = self._ai_send_dialog_message(post_action.get("dialog_id", 0), answer)
                                        answer += "\n\n" + ("✅ Отправил в чат." if ok else "⚠️ Не удалось отправить автоматически — готовый текст выше можно скопировать или вставить вручную.")
                                    if meta.get("status"):
                                        status_label.setText(str(meta["status"]))
                                    else:
                                        status_label.setText("• Володя AI • Готов")
                                    result_tier = str((data or {}).get("tier", "") or "")
                                    if result_tier == "OWNER":
                                        status_label.setText("• Володя AI • OWNER · ∞")
                                    elif result_tier:
                                        used_now = int((data or {}).get("used", 0) or 0)
                                        limit_now = int((data or {}).get("limit", quota_limit_now) or quota_limit_now)
                                        self.set_setting("nc_ai_quota_used", used_now)
                                        status_label.setText("• Володя AI • %s · 5ч %s/%s" % (result_tier, used_now, limit_now))
                                    answer_bubble.setText("")
                                    used_model = str((data or {}).get("model", "") or "")
                                    used_label = next((label for mid, label, _ in self._ai_model_catalog() if mid == used_model), used_model)
                                    model_caption.setText("• " + used_label if used_label else "")
                                    model_caption.setVisibility(View.VISIBLE if used_label and not meta.get("local") else View.GONE)
                                    persist_session(); refresh_session_drawer()
                                    reveal_answer(answer_bubble)
                                    if not meta.get("local"):
                                        history.append({"role": "assistant", "content": answer, "model": used_model})
                                        persist_session()
                                        refresh_full_history()
                                    typewriter_reveal(answer, lambda: show_actions(answer, meta))
                                except Exception as exc:
                                    try:
                                        stop_typing_pulse()
                                        answer_bubble.setText("Не удалось обновить ответ: " + str(exc))
                                        answer_bubble.setTextColor(_i32(0xFFFFB6C1))
                                        answer_bubble.setVisibility(View.VISIBLE)
                                        reveal_answer(answer_bubble)
                                    except Exception: pass
                            self._ai_run_ui(activity, update)
                        try:
                            if agent_meta is not None and "local" in agent_meta:
                                finished({"reply":str(agent_meta.get("local","")),"_agent":agent_meta}, None)
                            elif agent_meta is not None and agent_meta.get("prompt"):
                                status_label.setText(str(agent_meta.get("status","📜 Читаю чат...")))
                                self._ai_post(agent_meta["prompt"], image_base64=agent_meta.get("image_base64", "") or attachment_image, history=history[:-1], callback=finished, activity=activity, system_prompt=agent_meta.get("system"), audio_base64=agent_meta.get("audio_base64", ""), audio_mime=agent_meta.get("audio_mime", "audio/ogg"))
                            else:
                                self._ai_post(prompt, image_base64=attachment_image, history=history[:-1], callback=finished, activity=activity)
                        except Exception as exc:
                            finished(None, "⚠️ " + str(exc))
                    except Exception as exc:
                        try:
                            stop_typing_pulse()
                            answer_bubble.setText("Не удалось отправить запрос: " + str(exc))
                            answer_bubble.setTextColor(_i32(0xFFFFB6C1))
                            answer_bubble.setVisibility(View.VISIBLE)
                            card_frame.setVisibility(View.VISIBLE)
                            response_card.setVisibility(View.VISIBLE)
                            reveal_answer(answer_bubble)
                        except Exception:
                            try: self._toast("Не удалось отправить запрос: " + str(exc), error=True)
                            except Exception: pass
                except Exception as exc:
                    try:
                        stop_typing_pulse()
                        answer_bubble.setText("Не удалось отправить запрос: " + str(exc))
                        answer_bubble.setTextColor(_i32(0xFFFFB6C1))
                        answer_bubble.setVisibility(View.VISIBLE)
                        card_frame.setVisibility(View.VISIBLE)
                        response_card.setVisibility(View.VISIBLE)
                        reveal_answer(answer_bubble)
                    except Exception:
                        try: self._toast("Не удалось отправить запрос: " + str(exc), error=True)
                        except Exception: pass

            class SendOnEditorAction(dynamic_proxy(EditorActionListener)):
                def onEditorAction(self_cb, view, action_id, event):
                    send_prompt()
                    return True
            field.setOnEditorActionListener(SendOnEditorAction())
            send.setOnClickListener(self._ai_click_listener(send_prompt))

            def close_overlay():
                self._ai_close_sheet(activity, overlay)
            gesture = {"x": 0.0, "y": 0.0, "last_x": 0.0, "last_y": 0.0, "moved": False, "valid": False, "lasso": False, "points": [], "path": None, "canvas": None, "draw_bitmap": None}
            touch_layer = View(activity)
            touch_layer.setBackgroundColor(jint(_i32(0x00000000)))
            touch_layer.setClickable(False)
            touch_layer.setFocusable(False)
            touch_layer.setVisibility(View.GONE)
            gesture["touch_layer"] = touch_layer
            glow_paint = Paint(Paint.ANTI_ALIAS_FLAG)
            glow_paint.setColor(jint(_i32(0x8800D2B8)))
            glow_paint.setStyle(Paint.Style.STROKE)
            glow_paint.setStrokeWidth(float(dp(14)))
            glow_paint.setStrokeCap(Paint.Cap.ROUND)
            glow_paint.setStrokeJoin(Paint.Join.ROUND)
            trail_paint = Paint(Paint.ANTI_ALIAS_FLAG)
            trail_paint.setColor(jint(_i32(0xFF9BFFF4)))
            trail_paint.setStyle(Paint.Style.STROKE)
            trail_paint.setStrokeWidth(float(dp(3)))
            trail_paint.setStrokeCap(Paint.Cap.ROUND)
            trail_paint.setStrokeJoin(Paint.Join.ROUND)
            selection_paint = Paint(Paint.ANTI_ALIAS_FLAG)
            selection_paint.setColor(jint(_i32(0xFFE8FFFC)))
            selection_paint.setStyle(Paint.Style.STROKE)
            selection_paint.setStrokeWidth(float(dp(2)))
            selection_paint.setShadowLayer(float(dp(10)), 0.0, 0.0, jint(_i32(0xFF00D2B8)))
            def ensure_lasso_layer():
                width, height = max(1, int(screen_w)), max(1, int(screen_h))
                try:
                    current = gesture.get("draw_bitmap")
                    if current is None or int(current.getWidth()) != width or int(current.getHeight()) != height:
                        gesture["draw_bitmap"] = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
                        gesture["canvas"] = Canvas(gesture["draw_bitmap"])
                        touch_layer.setBackground(BitmapDrawable(activity.getResources(), gesture["draw_bitmap"]))
                except Exception:
                    pass
                touch_layer.setVisibility(View.VISIBLE)
                touch_layer.bringToFront()
                def front_capsule():
                    try: capsule.bringToFront()
                    except Exception: pass
                touch_layer.post(self._ai_runnable(front_capsule))
            class OverlayGesture(dynamic_proxy(TouchListener)):
                def onTouch(self_cb, view, event):
                    try:
                        action = int(event.getActionMasked()); x = float(event.getX()); y = float(event.getY())
                        capsule_rect = jclass("android.graphics.Rect")()
                        capsule.getGlobalVisibleRect(capsule_rect)
                        if action == MotionEvent.ACTION_DOWN:
                            valid = not fullscreen_state["value"] and y < float(capsule_rect.top)
                            gesture.update(x=x, y=y, last_x=x, last_y=y, moved=False, valid=valid, lasso=False, points=[(x, y)], path=jclass("android.graphics.Path")())
                            if not valid:
                                return False
                            ensure_lasso_layer()
                            return True
                        if action == MotionEvent.ACTION_MOVE and gesture["valid"]:
                            dx, dy = x - gesture["x"], y - gesture["y"]
                            if not gesture["moved"] and (dx * dx + dy * dy) > float(dp(9) ** 2):
                                gesture["moved"] = True
                                gesture["lasso"] = True
                                gesture["path"].moveTo(float(gesture["x"]), float(gesture["y"]))
                            if gesture["lasso"]:
                                gesture["points"].append((x, y))
                                gesture["path"].lineTo(x, y)
                                drawing_canvas = gesture.get("canvas")
                                if drawing_canvas is not None:
                                    drawing_canvas.drawColor(Color.TRANSPARENT, jclass("android.graphics.PorterDuff$Mode").CLEAR)
                                    drawing_canvas.drawPath(gesture["path"], glow_paint)
                                    drawing_canvas.drawPath(gesture["path"], trail_paint)
                                touch_layer.invalidate()
                            gesture["last_x"], gesture["last_y"] = x, y
                            return True
                        if action in (MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL) and gesture["valid"]:
                            was_lasso = bool(gesture["lasso"] and action == MotionEvent.ACTION_UP)
                            if was_lasso:
                                gesture["points"].append((x, y))
                                overlay.setAlpha(0.0)
                                try:
                                    bitmap = self._ai_capture_screen(decor)
                                finally:
                                    overlay.setAlpha(1.0)
                                xs = [p[0] for p in gesture["points"]]
                                ys = [p[1] for p in gesture["points"]]
                                selection = jclass("android.graphics.RectF")(max(0.0, min(xs)), max(0.0, min(ys)), min(float(screen_w), max(xs)), min(float(screen_h), max(ys)))
                                if selection.width() >= dp(12) and selection.height() >= dp(12):
                                    try:
                                        drawing_canvas = gesture.get("canvas")
                                        if drawing_canvas is not None:
                                            drawing_canvas.drawColor(Color.TRANSPARENT, PorterDuff.Mode.CLEAR)
                                            drawing_canvas.drawRoundRect(selection, float(dp(12)), float(dp(12)), glow_paint)
                                            drawing_canvas.drawRoundRect(selection, float(dp(12)), float(dp(12)), selection_paint)
                                            touch_layer.invalidate()
                                            touch_layer.setAlpha(0.55)
                                            touch_layer.animate().alpha(1.0).setDuration(90).withLayer().start()
                                    except Exception:
                                        pass
                                    self._ai_capture_base_overlay = overlay
                                    factor = float(getattr(self, "_ai_capture_scale", 1.0))
                                    class FinishInlineLasso(dynamic_proxy(jclass("java.lang.Runnable"))):
                                        def run(self_end):
                                            try: self._ai_finish_lasso(activity, bitmap, touch_layer, selection, factor)
                                            except Exception as exc: self._toast("Не удалось добавить выделение: " + str(exc), error=True)
                                    touch_layer.postDelayed(FinishInlineLasso(), 170)
                            elif action == MotionEvent.ACTION_UP:
                                self._ai_close_sheet(activity, overlay)
                            gesture.update(valid=False, lasso=False, moved=False, points=[])
                            try:
                                if touch_layer.getParent() is not None:
                                    touch_layer.setVisibility(View.GONE)
                            except Exception: pass
                            return True
                    except Exception as e:
                        try: self._toast("Ошибка жеста AI-окна: " + str(e), error=True)
                        except Exception: pass
                        try: touch_layer.setVisibility(View.GONE)
                        except Exception: pass
                        gesture.update(valid=False, lasso=False, moved=False)
                        return False
                    return False
            _safe_add(overlay, touch_layer, FrameLayout.LayoutParams(-1, -1))
            overlay.setOnTouchListener(OverlayGesture())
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

            _safe_add(decor, overlay, FrameLayout.LayoutParams(-1, -1))
            self._ai_overlay = overlay
            self._ai_chat_overlay = overlay
            self._ai_sheet = capsule
            self._ai_response_card = response_card
            self._ai_card_frame = card_frame
            self._ai_input_field = field
            self._ai_history_runtime = history
            self._ai_glow_view = glow
            self._ai_open_dialog = True
            self._ai_expand_callback = lambda: _ai_expand_fullscreen()
            self._ai_last_kb_h = 0
            self._ai_keyboard_active = False
            def apply_keyboard_lift(animate=True):
                try:
                    Rect = jclass("android.graphics.Rect")
                    visible = Rect()
                    decor.getWindowVisibleDisplayFrame(visible)
                    root_height = int(decor.getRootView().getHeight())
                    visible_height = max(0, int(visible.bottom) - int(visible.top))
                    kb_height = max(0, root_height - visible_height)
                    lift = kb_height if kb_height > dp(100) else 0
                    previous = int(getattr(self, "_ai_last_kb_h", 0) or 0)
                    keyboard_active = lift > 0
                    max_h = max(dp(120), min(int(screen_h * 0.58), screen_h - lift - dp(150)))
                    try:
                        answer_bubble.setMaxHeight(max_h)
                        if keyboard_active:
                            capsule.setAlpha(1.0)
                    except Exception: pass
                    if abs(lift - previous) > dp(4):
                        for target_view in (header, sessions_drawer, header_model_menu, capsule, aurora, glow, card_frame, mini_menu, capsule_sheen, card_sheen):
                            if target_view is None: continue
                            value = float(-lift)
                            if animate:
                                target_view.animate().translationY(value).setDuration(150).withLayer().start()
                            else:
                                target_view.setTranslationY(value)
                        self._ai_last_kb_h = lift
                    was_keyboard_active = bool(getattr(self, "_ai_keyboard_active", False))
                    if keyboard_active and not was_keyboard_active:
                        pulse = getattr(self, "_ai_glow_breathe_animator", None)
                        if pulse is not None:
                            try: pulse.cancel()
                            except Exception: pass
                    self._ai_keyboard_active = keyboard_active
                except Exception: pass
            def schedule_keyboard_checks():
                try:
                    Handler = jclass("android.os.Handler")
                    handler = Handler(jclass("android.os.Looper").getMainLooper())
                    state = {"count":0}
                    class KeyboardPoll(dynamic_proxy(jclass("java.lang.Runnable"))):
                        def run(self_cb):
                            if getattr(self, "_ai_overlay", None) is not overlay: return
                            apply_keyboard_lift(True)
                            state["count"] += 1
                            if state["count"] < 15: handler.postDelayed(self_cb, 35)
                    poll = KeyboardPoll()
                    old_handler = getattr(self, "_ai_keyboard_poll_handler", None)
                    old_runnable = getattr(self, "_ai_keyboard_poll_runnable", None)
                    if old_handler is not None and old_runnable is not None:
                        try: old_handler.removeCallbacks(old_runnable)
                        except Exception: pass
                    self._ai_keyboard_poll_handler, self._ai_keyboard_poll_runnable = handler, poll
                    handler.post(poll)
                except Exception: pass
            try:
                Focus = jclass("android.view.View$OnFocusChangeListener")
                class InputFocus(dynamic_proxy(Focus)):
                    def onFocusChange(self_cb, view, has_focus):
                        if bool(has_focus): schedule_keyboard_checks()
                        else: apply_keyboard_lift(True)
                field.setOnFocusChangeListener(InputFocus())
                field.setOnClickListener(self._ai_click_listener(schedule_keyboard_checks))
                Observer = jclass("android.view.ViewTreeObserver$OnGlobalLayoutListener")
                class KeyboardLayout(dynamic_proxy(Observer)):
                    def onGlobalLayout(self_cb): apply_keyboard_lift(False)
                keyboard_observer = decor.getViewTreeObserver()
                keyboard_listener = KeyboardLayout()
                keyboard_observer.addOnGlobalLayoutListener(keyboard_listener)
                self._ai_keyboard_observer, self._ai_keyboard_listener = keyboard_observer, keyboard_listener
            except Exception: pass
            def animate_capsule_entrance():
                Overshoot = jclass("android.view.animation.OvershootInterpolator")
                capsule.animate().alpha(1.0).translationY(0.0).scaleX(1.0).scaleY(1.0).setInterpolator(Overshoot(0.85)).setDuration(300).withLayer().start()
            Runnable = jclass("java.lang.Runnable")
            class CapsuleEntrance(dynamic_proxy(Runnable)):
                def run(self_cb):
                    animate_capsule_entrance()
            capsule.post(CapsuleEntrance())
            try:
                glow.setLayerType(View.LAYER_TYPE_HARDWARE, None)
                glow.setVisibility(View.VISIBLE)
                glow.setAlpha(0.0)
                glow.setTranslationY(float(dp(70)))
                glow.setScaleY(0.7)
                entrance = glow.animate().translationY(0.0).scaleY(1.08).alpha(1.0).setDuration(320).withLayer()
                class GlowSettle(dynamic_proxy(jclass("java.lang.Runnable"))):
                    def run(self_cb):
                        if getattr(self, "_ai_overlay", None) is not overlay: return
                        glow.animate().scaleY(1.0).setDuration(110).withLayer().start()
                entrance.withEndAction(GlowSettle()).start()
                Handler = jclass("android.os.Handler")
                glow_handler = Handler(jclass("android.os.Looper").getMainLooper())
                class GlowFade(dynamic_proxy(jclass("java.lang.Runnable"))):
                    def run(self_cb):
                        if getattr(self, "_ai_overlay", None) is not overlay: return
                        if bool(getattr(self, "_ai_keyboard_active", False)):
                            # Keep the same final fade while the IME is visible; no pulse/geometry reset.
                            pass
                        fade = glow.animate().alpha(0.0).translationY(float(dp(40))).setDuration(650).withLayer()
                        class GlowGone(dynamic_proxy(jclass("java.lang.Runnable"))):
                            def run(self_end):
                                try: glow.setVisibility(View.GONE)
                                except Exception: pass
                        fade.withEndAction(GlowGone()).start()
                fade_task = GlowFade()
                self._ai_glow_fade_handler, self._ai_glow_fade_runnable = glow_handler, fade_task
                glow_handler.postDelayed(fade_task, 2200)
                self._ai_glow_breathe_animator = None
                self._ai_glow_animators.append(entrance)
            except Exception:
                pass
            try:
                aura_anim = jclass("android.animation.ValueAnimator").ofFloat(0.0, 1.0)
                Update = jclass("android.animation.ValueAnimator$AnimatorUpdateListener")
                aura_anim.setDuration(900)
                class AuroraEntrance(dynamic_proxy(Update)):
                    def onAnimationUpdate(self_cb, animator):
                        try:
                            value = float(animator.getAnimatedValue())
                            aurora.setScaleX(0.96 + 0.04 * value)
                            aurora.setScaleY(0.96 + 0.04 * value)
                            aurora.setAlpha(0.45 + 0.2 * value)
                        except Exception: pass
                aura_anim.addUpdateListener(AuroraEntrance())
                aura_anim.setStartDelay(100)
                aura_anim.start()
                self._ai_glow_animators.append(aura_anim)
            except Exception: pass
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
        fade_handler = getattr(self, "_ai_glow_fade_handler", None)
        fade_runnable = getattr(self, "_ai_glow_fade_runnable", None)
        if fade_handler is not None and fade_runnable is not None:
            try: fade_handler.removeCallbacks(fade_runnable)
            except Exception: pass
        self._ai_glow_fade_handler = None
        self._ai_glow_fade_runnable = None
        try:
            handler = getattr(self, "_ai_typewriter_handler", None)
            runnable = getattr(self, "_ai_typewriter_runnable", None)
            if handler is not None and runnable is not None: handler.removeCallbacks(runnable)
        except Exception: pass
        self._ai_typewriter_handler = None
        self._ai_typewriter_runnable = None
        try:
            poll_handler = getattr(self, "_ai_keyboard_poll_handler", None)
            poll_runnable = getattr(self, "_ai_keyboard_poll_runnable", None)
            if poll_handler is not None and poll_runnable is not None: poll_handler.removeCallbacks(poll_runnable)
        except Exception: pass
        self._ai_keyboard_poll_handler = None
        self._ai_keyboard_poll_runnable = None
        capsule = getattr(self, "_ai_sheet", None)
        card = getattr(self, "_ai_card_frame", None) or getattr(self, "_ai_response_card", None)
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
            self._ai_card_frame = None
            self._ai_last_kb_h = 0
            self._ai_keyboard_active = False
            self._ai_glow_breathe_animator = None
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
            density = float(activity.getResources().getDisplayMetrics().density) if activity is not None else 1.0
            exit_y = float(95.0 * density)
            if capsule is not None:
                exit_anim = capsule.animate().translationY(exit_y).alpha(0.0).setInterpolator(Decelerate()).setDuration(200).withLayer()
                if card is not None:
                    card.animate().translationY(exit_y).alpha(0.0).setInterpolator(Decelerate()).setDuration(200).withLayer().start()
                exit_anim.withEndAction(end_action).start()
            else:
                overlay.animate().translationY(exit_y).alpha(0.0).setInterpolator(Decelerate()).setDuration(200).withLayer().withEndAction(end_action).start()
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
            Shape = jclass("android.graphics.drawable.GradientDrawable")
            TypedValue = jclass("android.util.TypedValue")
            density = float(activity.getResources().getDisplayMetrics().density)
            dp = lambda value: int(float(value) * density)
            panel = Linear(activity)
            panel.setOrientation(Linear.VERTICAL)
            panel.setPadding(dp(18), dp(8), dp(18), dp(4))
            profanity_button = Text(activity)
            profanity_button.setTextColor(_i32(0xFFD9FFF8))
            profanity_button.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 16)
            profanity_button.setGravity(17)
            profanity_button.setPadding(dp(12), dp(15), dp(12), dp(15))
            profanity_lp = Linear.LayoutParams(-1, -2)
            profanity_lp.bottomMargin = dp(9)
            _ai_safe_add_view(panel, profanity_button, profanity_lp)
            def refresh_profanity_button():
                enabled = bool(self.get_setting("nc_ai_profanity", False))
                profanity_button.setText("🤬 Матерный режим: " + ("ВКЛ" if enabled else "ВЫКЛ"))
                background = Shape()
                background.setShape(Shape.RECTANGLE)
                background.setColor(jint(_i32(0xFF17483F if enabled else 0xFF15313A)))
                background.setCornerRadius(float(dp(16)))
                background.setStroke(dp(1), jint(_i32(0xFF00D2B8 if enabled else 0xFF386B7D)))
                profanity_button.setBackground(background)
            refresh_profanity_button()
            class ProfanitySettingsClick(dynamic_proxy(Click)):
                def onClick(self_cb, view):
                    self.set_setting("nc_ai_profanity", not bool(self.get_setting("nc_ai_profanity", False)))
                    refresh_profanity_button()
            profanity_button.setOnClickListener(ProfanitySettingsClick())
            field = Edit(activity)
            field.setSingleLine(True)
            field.setHint("Имя ассистента")
            field.setText(self._ai_name())
            _ai_safe_add_view(panel, field, Linear.LayoutParams(-1, dp(48)))

            always_button = Text(activity)
            always_button.setTextColor(_i32(0xFFD9FFF8))
            always_button.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 16)
            always_button.setGravity(17)
            always_button.setPadding(dp(12), dp(14), dp(12), dp(14))
            always_button.setBackgroundColor(_i32(0xFF15313A))
            always_lp = Linear.LayoutParams(-1, -2)
            always_lp.topMargin = dp(10)
            always_lp.bottomMargin = dp(8)
            _ai_safe_add_view(panel, always_button, always_lp)

            def refresh_always_button():
                state = "ВКЛ" if bool(self.get_setting("nc_ai_always_listen", False)) else "ВЫКЛ"
                always_button.setText("🎙 Всегда слушать в приложении  ·  " + state)

            refresh_always_button()
            class AlwaysListenClick(dynamic_proxy(Click)):
                def onClick(self_cb, view):
                    self._ai_set_always_listen(not bool(self.get_setting("nc_ai_always_listen", False)), activity)
                    refresh_always_button()
            always_button.setOnClickListener(AlwaysListenClick())

            model_title = Text(activity)
            model_title.setText("Модель ответа")
            model_title.setTextColor(_i32(0xFF8DF8ED))
            model_title.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 13)
            model_title.setPadding(0, dp(8), 0, dp(5))
            _ai_safe_add_view(panel, model_title)
            model_grid = Linear(activity)
            model_grid.setOrientation(Linear.HORIZONTAL)
            def refresh_settings_models():
                selected = self._ai_selected_model()
                for model_id, model_label, button in settings_model_buttons:
                    allowed = self._ai_model_allowed(model_id)
                    button.setText(("" if allowed else "🔒 ") + model_label)
                    button.setTextColor(_i32(0xFFFFFFFF if selected == model_id else (0xFF8DF8ED if allowed else 0xFF858895)))
                    button.setBackgroundColor(_i32(0xFF17434A if selected == model_id else 0xFF171C25))
            settings_model_buttons = []
            for model_id, model_label, _required in self._ai_model_catalog():
                button = Text(activity)
                button.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 10)
                button.setGravity(17)
                button.setPadding(dp(4), dp(10), dp(4), dp(10))
                button.setSingleLine(True)
                lp = Linear.LayoutParams(0, -2, 1.0)
                lp.rightMargin = dp(4)
                _ai_safe_add_view(model_grid, button, lp)
                settings_model_buttons.append((model_id, model_label, button))
                def choose_setting_model(model=model_id):
                    if not self._ai_model_allowed(model):
                        self._toast("🔒 Эта модель доступна на более высоком тарифе")
                        return
                    self.set_setting("nc_ai_model", model)
                    refresh_settings_models()
                button.setOnClickListener(self._ai_click_listener(choose_setting_model))
            _ai_safe_add_view(panel, model_grid, Linear.LayoutParams(-1, -2))
            refresh_settings_models()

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
                _ai_safe_add_view(panel, option, option_lp)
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
        elif which == 4:
            self.set_setting("nc_ai_profanity", not bool(self.get_setting("nc_ai_profanity", False)))
        if activity is not None:
            self._ai_settings(activity)

    def _ai_select_screen(self, activity=None):
        activity=activity or self._get_active_activity()[0]
        if activity is None:return
        try:
            self._ai_capture_base_overlay = getattr(self, "_ai_chat_overlay", None)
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
        FrameLayout = jclass("android.widget.FrameLayout")
        ImageView = jclass("android.widget.ImageView")
        TextView = jclass("android.widget.TextView")
        View = jclass("android.view.View")
        MotionEvent = jclass("android.view.MotionEvent")
        Color = jclass("android.graphics.Color")
        Bitmap = jclass("android.graphics.Bitmap")
        Config = jclass("android.graphics.Bitmap$Config")
        Canvas = jclass("android.graphics.Canvas")
        Paint = jclass("android.graphics.Paint")
        Path = jclass("android.graphics.Path")
        RectF = jclass("android.graphics.RectF")
        PorterDuff = jclass("android.graphics.PorterDuff")
        Gravity = jclass("android.view.Gravity")
        OnTouchListener = jclass("android.view.View$OnTouchListener")
        density = float(activity.getResources().getDisplayMetrics().density)
        decor = activity.getWindow().getDecorView()
        base_overlay = getattr(self, "_ai_capture_base_overlay", None) or getattr(self, "_ai_chat_overlay", None)
        overlay = FrameLayout(activity)
        overlay.setBackgroundColor(_i32(0x66304050))
        width = max(1, int(decor.getWidth()))
        height = max(1, int(decor.getHeight()))
        points = []
        initial = RectF(width * .2, height * .28, width * .8, height * .68)
        rect_state = {"rect": initial, "drag": -1, "start_x": 0.0, "start_y": 0.0, "free": False}

        # Keep drawing state in a mutable ARGB bitmap; ImageView is a concrete Android View.
        drawing_bitmap = Bitmap.createBitmap(width, height, Config.ARGB_8888)
        drawing_canvas = Canvas(drawing_bitmap)
        lasso = ImageView(activity)
        lasso.setScaleType(ImageView.ScaleType.FIT_XY)
        lasso.setImageBitmap(drawing_bitmap)
        lasso.setLayerType(View.LAYER_TYPE_HARDWARE, None)
        trail = Path()
        stroke = Paint(Paint.ANTI_ALIAS_FLAG)
        stroke.setColor(jint(_i32(0xFF00D2B8)))
        stroke.setStrokeWidth(max(3.0, 3.0 * density))
        stroke.setStyle(Paint.Style.STROKE)
        stroke.setStrokeJoin(Paint.Join.ROUND)
        stroke.setStrokeCap(Paint.Cap.ROUND)
        haze = Paint(Paint.ANTI_ALIAS_FLAG)
        haze.setColor(jint(_i32(0x5500D2B8)))
        haze.setStrokeWidth(15.0 * density)
        haze.setStyle(Paint.Style.STROKE)
        haze.setStrokeJoin(Paint.Join.ROUND)
        haze.setStrokeCap(Paint.Cap.ROUND)
        marker = Paint(Paint.ANTI_ALIAS_FLAG)
        marker.setColor(jint(_i32(0xFF9BFFF4)))
        marker.setStyle(Paint.Style.FILL)
        marker.setShadowLayer(12.0 * density, 0.0, 0.0, jint(_i32(0xFF00E8D0)))
        def redraw_lasso():
            drawing_canvas.drawColor(Color.TRANSPARENT, PorterDuff.Mode.CLEAR)
            if points and rect_state["free"]:
                drawing_canvas.drawPath(trail, haze)
                drawing_canvas.drawPath(trail, stroke)
            r = rect_state["rect"]
            drawing_canvas.drawRoundRect(r, 12.0 * density, 12.0 * density, haze)
            drawing_canvas.drawRoundRect(r, 12.0 * density, 12.0 * density, stroke)
            for px, py in ((r.left, r.top), (r.right, r.top), (r.right, r.bottom), (r.left, r.bottom)):
                drawing_canvas.drawCircle(px, py, 7.0 * density, marker)
                drawing_canvas.drawCircle(px, py, 3.0 * density, stroke)
            lasso.invalidate()

        redraw_lasso()

        def touch(view, event):
            action = int(event.getActionMasked())
            x, y = float(event.getX()), float(event.getY())
            r = rect_state["rect"]
            corners = ((r.left, r.top), (r.right, r.top), (r.right, r.bottom), (r.left, r.bottom))
            if action == MotionEvent.ACTION_DOWN:
                points[:] = [(x, y)]
                rect_state["drag"] = -1
                rect_state["free"] = False
                for index, (cx, cy) in enumerate(corners):
                    if (x - cx) ** 2 + (y - cy) ** 2 <= (28.0 * density) ** 2:
                        rect_state["drag"] = index
                        break
                rect_state["start_x"], rect_state["start_y"] = x, y
                if rect_state["drag"] < 0 and not (r.left <= x <= r.right and r.top <= y <= r.bottom):
                    rect_state["free"] = True
                    trail.reset()
                    trail.moveTo(x, y)
                redraw_lasso()
                return True
            if action == MotionEvent.ACTION_MOVE:
                if rect_state["drag"] >= 0:
                    index = rect_state["drag"]
                    vals = [r.left, r.top, r.right, r.bottom]
                    if index in (0, 3): vals[0] = x
                    else: vals[2] = x
                    if index in (0, 1): vals[1] = y
                    else: vals[3] = y
                    rect_state["rect"] = RectF(max(0, min(vals[0], vals[2])), max(0, min(vals[1], vals[3])), min(width, max(vals[0], vals[2])), min(height, max(vals[1], vals[3])))
                elif rect_state["free"]:
                    points.append((x, y))
                    trail.lineTo(x, y)
                else:
                    dx, dy = x - rect_state["start_x"], y - rect_state["start_y"]
                    rect_state["rect"] = RectF(max(0, min(width - (r.right - r.left), r.left + dx)), max(0, min(height - (r.bottom - r.top), r.top + dy)), max(0, min(width, r.right + dx)), max(0, min(height, r.bottom + dy)))
                    rect_state["start_x"], rect_state["start_y"] = x, y
                redraw_lasso()
                return True
            if action in (MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL):
                if action == MotionEvent.ACTION_UP and rect_state["free"] and points:
                    points.append((x, y))
                    xs, ys = [p[0] for p in points], [p[1] for p in points]
                    if max(max(xs) - min(xs), max(ys) - min(ys)) >= 8.0 * density:
                        rect_state["rect"] = RectF(max(0, min(xs)), max(0, min(ys)), min(width, max(xs)), min(height, max(ys)))
                redraw_lasso()
                if action == MotionEvent.ACTION_UP:
                    self._ai_finish_lasso(activity, bitmap, overlay, rect_state["rect"], float(getattr(self, "_ai_capture_scale", 1.0)))
                return True
            return True

        class LassoTouchListener(dynamic_proxy(OnTouchListener)):
            def onTouch(self_cb, view, event):
                return touch(view, event)
        lasso.setOnTouchListener(LassoTouchListener())
        _ai_safe_add_view(overlay, lasso, FrameLayout.LayoutParams(-1, -1))
        preview = ImageView(activity)
        preview.setScaleType(ImageView.ScaleType.FIT_CENTER)
        preview.setBackgroundColor(_i32(0xCC151720))
        preview_lp = FrameLayout.LayoutParams(int(132 * density), int(92 * density), Gravity.BOTTOM | Gravity.RIGHT)
        preview_lp.rightMargin = int(14 * density)
        preview_lp.bottomMargin = int(14 * density)
        _ai_safe_add_view(overlay, preview, preview_lp)

        def update_preview():
            try:
                r = rect_state["rect"]
                factor = float(getattr(self, "_ai_capture_scale", 1.0))
                left = max(0, min(bitmap.getWidth() - 1, int(r.left * factor)))
                top = max(0, min(bitmap.getHeight() - 1, int(r.top * factor)))
                right = max(left + 1, min(bitmap.getWidth(), int(r.right * factor)))
                bottom = max(top + 1, min(bitmap.getHeight(), int(r.bottom * factor)))
                preview.setImageBitmap(Bitmap.createBitmap(bitmap, left, top, right - left, bottom - top))
            except Exception:
                pass
        class LassoPreviewTouchListener(dynamic_proxy(OnTouchListener)):
            def onTouch(self_cb, view, event):
                consumed = touch(view, event)
                try:
                    if int(event.getActionMasked()) in (MotionEvent.ACTION_DOWN, MotionEvent.ACTION_MOVE, MotionEvent.ACTION_UP):
                        update_preview()
                except Exception:
                    pass
                return consumed
        lasso.setOnTouchListener(LassoPreviewTouchListener())
        update_preview()
        cancel = TextView(activity)
        cancel.setText("✕")
        cancel.setTextSize(22)
        cancel.setTextColor(Color.WHITE)
        cancel.setGravity(17)
        cancel.setBackgroundColor(_i32(0x66303038))
        cancel.setOnClickListener(self._ai_click_listener(lambda: self._ai_close_sheet(activity, overlay)))
        lp = FrameLayout.LayoutParams(int(48 * density), int(48 * density), Gravity.TOP | Gravity.RIGHT)
        _ai_safe_add_view(overlay, cancel, lp)
        _ai_safe_add_view(decor, overlay, FrameLayout.LayoutParams(-1, -1))
        self._ai_overlay = overlay

    def _ai_finish_lasso(self, activity, bitmap, overlay, rect, scale):
        try:
            FrameLayout=jclass("android.widget.FrameLayout"); LinearLayout=jclass("android.widget.LinearLayout"); ImageView=jclass("android.widget.ImageView"); Edit=jclass("android.widget.EditText"); TextView=jclass("android.widget.TextView"); View=jclass("android.view.View"); Gravity=jclass("android.view.Gravity"); Color=jclass("android.graphics.Color"); Bitmap=jclass("android.graphics.Bitmap"); Config=jclass("android.graphics.Bitmap$Config"); GradientDrawable=jclass("android.graphics.drawable.GradientDrawable"); OnClickListener=jclass("android.view.View$OnClickListener"); density=float(activity.getResources().getDisplayMetrics().density)
            crop_rect=jclass("android.graphics.Rect")(int(rect.left*scale),int(rect.top*scale),int(rect.right*scale),int(rect.bottom*scale)); crop=Bitmap.createBitmap(bitmap,crop_rect.left,crop_rect.top,max(1,crop_rect.width()),max(1,crop_rect.height())); factor=min(1.0,1024.0/max(crop.getWidth(),crop.getHeight()));
            if factor<1: crop=Bitmap.createScaledBitmap(crop,max(1,int(crop.getWidth()*factor)),max(1,int(crop.getHeight()*factor)),True)
            attach_callback = getattr(self, "_ai_attach_capture_callback", None)
            if callable(attach_callback) and getattr(self, "_ai_chat_overlay", None) is not None:
                attach_callback(crop)
                try:
                    parent = overlay.getParent()
                    if parent is not None: parent.removeView(overlay)
                except Exception: pass
                self._ai_overlay = base_overlay or self._ai_chat_overlay
                self._ai_capture_base_overlay = None
                self._toast("Фрагмент добавлен к запросу")
                return
            sheet=LinearLayout(activity); sheet.setOrientation(LinearLayout.VERTICAL); sheet.setPadding(int(14*density),int(14*density),int(14*density),int(14*density)); bg=GradientDrawable(); bg.setColor(jint(_i32(0xF51B1C28))); bg.setCornerRadii([24*density,24*density,24*density,24*density,0,0,0,0]); sheet.setBackground(bg)
            preview=ImageView(activity); preview.setImageBitmap(crop); preview.setScaleType(ImageView.ScaleType.FIT_CENTER); _ai_safe_add_view(sheet, preview, LinearLayout.LayoutParams(-1,int(112*density)))
            chips=LinearLayout(activity); chips.setOrientation(LinearLayout.HORIZONTAL)
            field=Edit(activity); field.setHint("Задайте вопрос по фрагменту…"); field.setTextColor(Color.WHITE); field.setHintTextColor(_i32(0xFF9999A5)); field.setSingleLine(True)
            def send_question(prompt):
                try:
                    output=jclass("java.io.ByteArrayOutputStream")(); crop.compress(Bitmap.CompressFormat.JPEG,75,output); image=base64.b64encode(bytes(output.toByteArray())).decode("ascii")
                except Exception: image=""
                result=TextView(activity); result.setText("Думаю…"); result.setTextColor(Color.WHITE); result.setPadding(0,int(8*density),0,int(6*density)); _ai_safe_add_view(sheet, result)
                def done(data,error):
                    def update():
                        if error: result.setText("Ошибка: "+str(error)); return
                        answer=str(data.get("reply","")); result.setText(answer)
                        row=LinearLayout(activity); row.setOrientation(LinearLayout.HORIZONTAL)
                        for label,fn in (("📋 Копировать",lambda:self._ai_copy(answer)),("📤 В чат",lambda:self._ai_share_to_chat(answer, activity))):
                            button=TextView(activity); button.setText(label); button.setTextColor(_i32(0xFF8DF8ED)); button.setPadding(int(8*density),int(8*density),int(8*density),int(4*density)); button.setOnClickListener(self._ai_click_listener(fn)); _ai_safe_add_view(row, button)
                        _ai_safe_add_view(sheet, row)
                    self._ai_run_ui(activity, update)
                self._ai_post(prompt,image,callback=done,activity=activity)
            for label in ("Перевести","Объясни суть","Оцени подарок","Реши"):
                chip=TextView(activity); chip.setText(label); chip.setTextColor(_i32(0xFF8DF8ED)); chip.setTextSize(10); chip.setPadding(int(6*density),int(6*density),int(6*density),int(6*density)); chip.setOnClickListener(self._ai_click_listener(lambda prompt=label:send_question(prompt))); _ai_safe_add_view(chips, chip)
            _ai_safe_add_view(sheet, chips); fieldrow=LinearLayout(activity); fieldrow.setOrientation(LinearLayout.HORIZONTAL); _ai_safe_add_view(fieldrow, field, LinearLayout.LayoutParams(0,int(48*density),1.0)); send=TextView(activity); send.setText("➤"); send.setTextSize(21); send.setTextColor(_i32(0xFF00D2B8)); send.setGravity(Gravity.CENTER); _ai_safe_add_view(fieldrow, send, LinearLayout.LayoutParams(int(44*density),int(48*density))); send.setOnClickListener(self._ai_click_listener(lambda:send_question(str(field.getText()).strip()))); _ai_safe_add_view(sheet, fieldrow)
            overlay.removeAllViews(); overlay.setBackgroundColor(_i32(0x55000000)); lp=FrameLayout.LayoutParams(-1,int(290*density),Gravity.BOTTOM); _ai_safe_add_view(overlay, sheet, lp); sheet.setTranslationY(float(40*density)); sheet.animate().translationY(0.0).setDuration(220).start()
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
                    pending_overlay = getattr(owner, "_ai_pending_gallery_overlay", None)
                    if pending_overlay is not None:
                        try:
                            if pending_overlay.getParent() is None:
                                owner._ai_pending_gallery_overlay = None
                                owner._ai_pending_gallery_activity = None
                                owner._ai_pending_gallery_request = None
                        except Exception:
                            pass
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

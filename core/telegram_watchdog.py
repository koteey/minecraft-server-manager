"""Telegram Watchdog Bot for server state notifications, /status, and /players commands."""

import html
import threading
import time
from typing import Callable, Optional

import requests


EMOJI_WARN = ("5276240711795107620", "⚠️")
EMOJI_STOP = ("5278578973595427038", "⛔")
EMOJI_RESTART = ("5276412364458059956", "🔃")
EMOJI_OK = ("5278411813468269386", "✅")
EMOJI_INFO = ("5278753302023004775", "ℹ️")
EMOJI_PLAYERS = ("5298668674532538341", "👥")
EMOJI_PLAYER = ("5275979556308674886", "👤")


class TelegramWatchdog:
    """Background Telegram bot that broadcasts server state changes and handles /status and /players."""

    def __init__(self, backend, on_status_change: Optional[Callable[[str], None]] = None):
        self.backend = backend
        self.on_status_change = on_status_change
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._offset = 0
        self.status_text = "Остановлен"

    @property
    def cfg(self) -> dict:
        return self.backend.config

    def _token(self) -> str:
        return str(self.cfg.get("tg_bot_token", "")).strip()

    def _chat_id(self) -> str:
        return str(self.cfg.get("tg_chat_id", "")).strip()

    def _proxies(self) -> Optional[dict]:
        if not self.cfg.get("tg_use_proxy", False):
            return None
        proxy = str(self.cfg.get("tg_http_proxy", "")).strip()
        if not proxy:
            return None
        if "://" not in proxy:
            proxy = "http://" + proxy
        return {"http": proxy, "https": proxy}

    def _e(self, emoji_pair: tuple[str, str]) -> str:
        emoji_id, fallback = emoji_pair
        if self.cfg.get("tg_use_premium_emoji", True):
            return f'<tg-emoji emoji-id="{emoji_id}">{fallback}</tg-emoji>'
        return fallback

    def _set_status(self, text: str):
        self.status_text = text
        if self.on_status_change:
            try:
                self.on_status_change(text)
            except Exception:
                pass

    # ==================== MESSAGE FORMATTING ====================

    def format_event_message(self, event: str) -> str:
        if event == "crashed":
            return f"{self._e(EMOJI_WARN)} Сервер крашнулся!"
        if event == "stopped":
            return f"{self._e(EMOJI_STOP)} Сервер остановлен!"
        if event == "restarting":
            return f"{self._e(EMOJI_RESTART)} Сервер перезагружается!"
        if event == "started":
            return f"{self._e(EMOJI_OK)} Сервер запущен!"
        return f"{self._e(EMOJI_INFO)} {html.escape(event)}"

    def format_status_message(self) -> str:
        state = getattr(self.backend, "server_state", "stopped")
        if state == "crashed":
            state_str = f"{self._e(EMOJI_WARN)} Крашнут"
        elif state in ("restarting", "stopping"):
            state_str = f"{self._e(EMOJI_RESTART)} Перезагружается"
        elif state in ("running", "starting") and self.backend.is_server_running():
            state_str = f"{self._e(EMOJI_OK)} Работает"
        else:
            state_str = f"{self._e(EMOJI_STOP)} Выключен"

        ver = str(self.cfg.get("selected_version", ""))
        players = self.backend.get_online_players(ver)
        max_players = self.cfg.get("max_players", 20)
        return (
            f"{self._e(EMOJI_INFO)} Состояние сервера: {state_str}\n"
            f"{self._e(EMOJI_PLAYERS)} Игроки: {len(players)}/{max_players}"
        )

    def format_players_message(self) -> str:
        ver = str(self.cfg.get("selected_version", ""))
        players = self.backend.get_online_players(ver)
        max_players = self.cfg.get("max_players", 20)
        lines = [f"{self._e(EMOJI_PLAYERS)} Игроки: {len(players)}/{max_players}"]
        for name, _is_op in players:
            lines.append(f"{self._e(EMOJI_PLAYER)} {html.escape(name)}")
        return "\n".join(lines)

    # ==================== TELEGRAM API ====================

    def send_message(self, text: str, chat_id: Optional[str] = None) -> tuple[bool, str]:
        token = self._token()
        target_chat = (chat_id or self._chat_id()).strip()
        if not token or not target_chat:
            return False, "Не указан Bot Token или Chat ID."
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        payload = {
            "chat_id": target_chat,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        try:
            r = requests.post(url, json=payload, proxies=self._proxies(), timeout=15)
            data = r.json()
            if data.get("ok"):
                return True, "Отправлено"
            return False, data.get("description", f"HTTP {r.status_code}")
        except Exception as exc:
            return False, str(exc)

    def notify_state(self, event: str):
        if not self.cfg.get("tg_enabled", False):
            return
        if not self._token() or not self._chat_id():
            return
        msg = self.format_event_message(event)
        threading.Thread(target=self.send_message, args=(msg,), daemon=True).start()

    # ==================== POLLING LOOP ====================

    def start(self):
        self.stop()
        if not self.cfg.get("tg_enabled", False):
            self._set_status("Выключен")
            return
        token = self._token()
        if not token:
            self._set_status("Нет Bot Token")
            return

        self._stop_event.clear()
        self._thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None
        if not self.cfg.get("tg_enabled", False):
            self._set_status("Выключен")

    def _poll_loop(self):
        self._set_status("Активен (ожидание команд)")
        while not self._stop_event.is_set():
            token = self._token()
            if not token or not self.cfg.get("tg_enabled", False):
                break
            url = f"https://api.telegram.org/bot{token}/getUpdates"
            params = {"offset": self._offset, "timeout": 20, "allowed_updates": '["message"]'}
            try:
                r = requests.get(url, params=params, proxies=self._proxies(), timeout=28)
                data = r.json()
                if not data.get("ok"):
                    self._set_status(f"Ошибка API: {data.get('description', r.status_code)}")
                    time.sleep(5)
                    continue
                self._set_status("Активен (подключен)")
                for upd in data.get("result", []):
                    self._offset = max(self._offset, int(upd.get("update_id", 0)) + 1)
                    self._handle_update(upd)
            except Exception as exc:
                if self._stop_event.is_set():
                    break
                self._set_status(f"Ошибка сети: {exc}")
                time.sleep(5)

        self._set_status("Выключен")

    def _handle_update(self, upd: dict):
        msg = upd.get("message")
        if not isinstance(msg, dict):
            return
        chat = msg.get("chat") or {}
        chat_id = str(chat.get("id", ""))
        allowed_chat = self._chat_id()
        if allowed_chat and chat_id != allowed_chat:
            return

        text = str(msg.get("text", "")).strip()
        if not text.startswith("/"):
            return
        cmd = text.split()[0].split("@")[0].lower()
        if cmd == "/status":
            self.send_message(self.format_status_message(), chat_id=chat_id)
        elif cmd == "/players":
            self.send_message(self.format_players_message(), chat_id=chat_id)

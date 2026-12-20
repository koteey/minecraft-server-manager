"""Velocity proxy installation, configuration, forwarding setup, and lifecycle management."""

import os
import re
import secrets
import string
import subprocess
import threading
import time
import tomllib
from typing import Callable, Optional

import requests
import yaml


FILL_VELOCITY_PROJECT_URL = "https://fill.papermc.io/v3/projects/velocity"
FALLBACK_VELOCITY_VERSIONS = ["3.5.1", "3.4.0-SNAPSHOT", "4.4.1"]
FALLBACK_VELOCITY_URLS = {
    "3.5.1": (
        "https://fill-data.papermc.io/v1/objects/"
        "b4e3164df5377346854dc6cb9e6a78022b1946ff69e89676313f5f6f1c6f0fb3/"
        "velocity-3.5.1-615.jar"
    ),
    "4.4.1": (
        "https://fill-data.papermc.io/v1/objects/"
        "b42e65870c967e066c4ec464fcebfa115658facb676e0cce6077116b094e0b78/"
        "velocity-4.4.1-1.jar"
    ),
}


class VelocityManager:
    """Manages an optional Velocity proxy server alongside the main Minecraft server."""

    def __init__(self, backend):
        self.backend = backend
        self.velocity_dir = os.path.join(backend.servers_dir, "velocity")
        self.jar_path = os.path.join(self.velocity_dir, "velocity.jar")
        self.toml_path = os.path.join(self.velocity_dir, "velocity.toml")
        self.secret_path = os.path.join(self.velocity_dir, "forwarding.secret")
        self.plugins_dir = os.path.join(self.velocity_dir, "plugins")

        self.process: Optional[subprocess.Popen] = None
        self.running = False
        self.logs: list[str] = []

    def is_installed(self) -> bool:
        return os.path.isfile(self.jar_path)

    def is_running(self) -> bool:
        if self.process is not None and self.process.poll() is None:
            return True
        self.running = False
        return False

    # ==================== VERSION DISCOVERY & INSTALL ====================

    def fetch_versions(self) -> list[str]:
        """Fetch available Velocity versions from PaperMC Fill v3 API."""
        try:
            r = requests.get(FILL_VELOCITY_PROJECT_URL, timeout=10)
            r.raise_for_status()
            data = r.json()
            versions_map = data.get("versions", {})
            result: list[str] = []
            for major_group in versions_map.values():
                for v in major_group:
                    if v not in result:
                        result.append(v)

            def _ver_key(ver: str) -> tuple[int, int, int, int]:
                base, _, suffix = ver.partition("-")
                nums = [int(x) if x.isdigit() else 0 for x in base.split(".")]
                while len(nums) < 3:
                    nums.append(0)
                is_stable = 0 if suffix else 1
                return (nums[0], nums[1], nums[2], is_stable)

            result.sort(key=_ver_key, reverse=True)
            return result or list(FALLBACK_VELOCITY_VERSIONS)
        except Exception:
            return list(FALLBACK_VELOCITY_VERSIONS)

    def resolve_download_url(self, version: str) -> tuple[Optional[str], str]:
        """Resolve latest build download URL for a Velocity version."""
        try:
            url = f"{FILL_VELOCITY_PROJECT_URL}/versions/{version}/builds"
            r = requests.get(url, timeout=10)
            r.raise_for_status()
            builds = r.json()
            if isinstance(builds, list) and builds:
                # Prefer RECOMMENDED/STABLE if available, otherwise latest build
                chosen = None
                for b in builds:
                    if b.get("channel") in ("RECOMMENDED", "STABLE"):
                        chosen = b
                        break
                if chosen is None:
                    chosen = builds[0]
                dl = chosen.get("downloads", {}).get("server:default", {})
                if dl.get("url"):
                    return dl["url"], dl.get("name", f"velocity-{version}.jar")
        except Exception:
            pass
        if version in FALLBACK_VELOCITY_URLS:
            return FALLBACK_VELOCITY_URLS[version], f"velocity-{version}.jar"
        return None, ""

    def install_velocity(
        self,
        version: str,
        on_log: Callable[[str], None],
        on_progress: Callable[[float], None],
        on_finish: Callable[[bool, str], None],
    ):
        """Download Velocity JAR and initialize default config files in a background thread."""

        def _worker():
            try:
                os.makedirs(self.velocity_dir, exist_ok=True)
                os.makedirs(self.plugins_dir, exist_ok=True)

                on_log(f"Поиск сборки Velocity {version}...")
                on_progress(0.08)
                dl_url, jar_name = self.resolve_download_url(version)
                if not dl_url:
                    on_finish(False, f"Не удалось получить ссылку для Velocity {version}")
                    return

                on_log(f"Скачивание {jar_name}...")
                ok = self.backend._download_with_progress(
                    dl_url, self.jar_path, 0.1, 0.9, on_progress, on_log
                )
                if not ok:
                    on_finish(False, "Ошибка скачивания Velocity.")
                    return

                self.ensure_default_files()
                on_progress(1.0)
                on_log(f"Velocity {version} готов к работе!")
                on_finish(True, f"Velocity {version} установлен!")
            except Exception as exc:
                on_log(f"Ошибка: {exc}")
                on_finish(False, f"Ошибка установки Velocity: {exc}")

        threading.Thread(target=_worker, daemon=True).start()

    # ==================== CONFIG & FORWARDING ====================

    @staticmethod
    def _random_secret(length: int = 12) -> str:
        alphabet = string.ascii_letters + string.digits
        return "".join(secrets.choice(alphabet) for _ in range(length))

    def get_secret(self) -> str:
        if os.path.isfile(self.secret_path):
            try:
                with open(self.secret_path, "r", encoding="utf-8") as f:
                    s = f.read().strip()
                if s:
                    return s
            except Exception:
                pass
        return ""

    def set_secret(self, secret: str):
        os.makedirs(self.velocity_dir, exist_ok=True)
        with open(self.secret_path, "w", encoding="utf-8") as f:
            f.write(secret.strip())

    def sync_secret_to_linked_servers(self, secret: str):
        """Update proxies.velocity.secret in paper-global.yml for any local server with Velocity enabled."""
        servers_dir = self.backend.servers_dir
        if not os.path.isdir(servers_dir):
            return
        for entry in os.listdir(servers_dir):
            if entry == "velocity":
                continue
            pg_path = os.path.join(servers_dir, entry, "config", "paper-global.yml")
            if not os.path.isfile(pg_path):
                continue
            try:
                with open(pg_path, "r", encoding="utf-8") as f:
                    pdata = yaml.safe_load(f) or {}
                vel = pdata.get("proxies", {}).get("velocity")
                if isinstance(vel, dict) and vel.get("enabled") is True and vel.get("secret") != secret:
                    vel["secret"] = secret
                    with open(pg_path, "w", encoding="utf-8") as f:
                        yaml.safe_dump(pdata, f, allow_unicode=True, sort_keys=False)
            except Exception:
                pass

    def ensure_default_files(self):
        """Create forwarding.secret and velocity.toml if missing."""
        os.makedirs(self.velocity_dir, exist_ok=True)
        os.makedirs(self.plugins_dir, exist_ok=True)
        if not self.get_secret():
            self.set_secret(self._random_secret())
        if not os.path.isfile(self.toml_path):
            main_port = int(self.backend.config.get("server_port", 25565))
            proxy_port = 25577 if main_port == 25565 else 25565
            self.save_settings(
                {
                    "bind": f"0.0.0.0:{proxy_port}",
                    "online_mode": False,
                    "forwarding_mode": "modern",
                    "motd": "<#09add3>Velocity Proxy Server",
                    "servers": {"lobby": f"127.0.0.1:{main_port}"},
                    "try_servers": ["lobby"],
                }
            )

    def load_settings(self) -> dict:
        """Read velocity.toml + forwarding.secret into a clean dict."""
        main_port = int(self.backend.config.get("server_port", 25565))
        default_proxy_port = 25577 if main_port == 25565 else 25565
        defaults = {
            "bind": f"0.0.0.0:{default_proxy_port}",
            "online_mode": False,
            "forwarding_mode": "modern",
            "motd": "<#09add3>Velocity Proxy Server",
            "secret": self.get_secret(),
            "servers": {"lobby": f"127.0.0.1:{main_port}"},
            "try_servers": ["lobby"],
        }
        if not os.path.isfile(self.toml_path):
            return defaults

        try:
            with open(self.toml_path, "rb") as f:
                data = tomllib.load(f)
            servers_raw = data.get("servers", {})
            try_list = []
            servers: dict[str, str] = {}
            if isinstance(servers_raw, dict):
                for k, v in servers_raw.items():
                    if k == "try" and isinstance(v, list):
                        try_list = [str(x) for x in v]
                    elif isinstance(v, str):
                        servers[str(k)] = v
            return {
                "bind": str(data.get("bind", defaults["bind"])),
                "online_mode": bool(data.get("online-mode", defaults["online_mode"])),
                "forwarding_mode": str(
                    data.get("player-info-forwarding-mode", defaults["forwarding_mode"])
                ),
                "motd": str(data.get("motd", defaults["motd"])),
                "secret": self.get_secret(),
                "servers": servers or defaults["servers"],
                "try_servers": try_list or list((servers or defaults["servers"]).keys())[:1],
            }
        except Exception:
            return defaults

    @staticmethod
    def _toml_escape(val: str) -> str:
        return val.replace("\\", "\\\\").replace('"', '\\"')

    def save_settings(self, settings: dict):
        """Write velocity.toml and forwarding.secret cleanly."""
        os.makedirs(self.velocity_dir, exist_ok=True)
        os.makedirs(self.plugins_dir, exist_ok=True)

        secret = settings.get("secret", "").strip()
        if not secret:
            secret = self.get_secret() or self._random_secret()
        self.set_secret(secret)
        self.sync_secret_to_linked_servers(secret)

        bind = self._toml_escape(settings.get("bind", "0.0.0.0:25577").strip() or "0.0.0.0:25577")
        motd = self._toml_escape(settings.get("motd", "<#09add3>Velocity Proxy Server"))
        online_mode = "true" if settings.get("online_mode", False) else "false"
        fwd_mode = self._toml_escape(settings.get("forwarding_mode", "modern"))

        servers: dict[str, str] = settings.get("servers") or {"lobby": "127.0.0.1:25565"}
        try_servers: list[str] = [
            s for s in (settings.get("try_servers") or []) if s in servers
        ]
        if not try_servers and servers:
            try_servers = [next(iter(servers.keys()))]

        # Preserve forced-hosts if present
        forced_hosts: dict[str, list[str]] = {}
        if os.path.isfile(self.toml_path):
            try:
                with open(self.toml_path, "rb") as f:
                    existing = tomllib.load(f)
                fh = existing.get("forced-hosts", {})
                if isinstance(fh, dict):
                    forced_hosts = fh
            except Exception:
                pass

        lines = [
            '# Velocity configuration (managed by Minecraft Server Manager)',
            'config-version = "2.7"',
            f'bind = "{bind}"',
            f'motd = "{motd}"',
            'show-max-players = 500',
            f'online-mode = {online_mode}',
            'force-key-authentication = true',
            'prevent-client-proxy-connections = false',
            f'player-info-forwarding-mode = "{fwd_mode}"',
            'forwarding-secret-file = "forwarding.secret"',
            'announce-forge = false',
            'kick-existing-players = false',
            'ping-passthrough = "DISABLED"',
            '',
            '[servers]',
        ]
        for name, addr in servers.items():
            safe_name = re.sub(r"[^A-Za-z0-9_-]", "_", name.strip()) or "server"
            lines.append(f'{safe_name} = "{self._toml_escape(addr.strip())}"')
        try_formatted = ", ".join(f'"{self._toml_escape(s)}"' for s in try_servers)
        lines.append(f'try = [{try_formatted}]')
        lines.append('')
        lines.append('[forced-hosts]')
        for host, targets in forced_hosts.items():
            if isinstance(targets, list):
                t_fmt = ", ".join(f'"{self._toml_escape(str(t))}"' for t in targets)
                lines.append(f'"{self._toml_escape(str(host))}" = [{t_fmt}]')
        lines.extend([
            '',
            '[advanced]',
            'compression-threshold = 256',
            'compression-level = -1',
            'login-ratelimit = 3000',
            'connection-timeout = 5000',
            'read-timeout = 30000',
            'haproxy-protocol = false',
            'tcp-fast-open = false',
            'bungee-plugin-message-channel = true',
            'show-ping-requests = false',
            'failover-on-unexpected-disconnect = true',
            'announce-proxy-commands = true',
            'log-command-executions = false',
            'log-player-connections = true',
            'accepts-transfers = false',
            '',
            '[query]',
            'enabled = false',
            'port = 25577',
            'map = "Velocity"',
            'show-plugins = false',
            '',
        ])

        with open(self.toml_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))

    def link_main_server(
        self,
        version: str,
        server_alias: str,
        velocity_settings: dict,
    ) -> tuple[bool, str]:
        """Configure the main server (server.properties + paper-global.yml / spigot.yml) for Velocity."""
        s_dir = os.path.join(self.backend.servers_dir, version)
        if not os.path.isdir(s_dir):
            return False, f"Папка сервера для версии {version} не найдена."

        alias = re.sub(r"[^A-Za-z0-9_-]", "_", (server_alias or "lobby").strip()) or "lobby"
        main_port = int(self.backend.config.get("server_port", 25565))

        # Check port collision with Velocity bind port
        bind_str = velocity_settings.get("bind", "0.0.0.0:25577")
        try:
            proxy_port = int(bind_str.rsplit(":", 1)[-1])
        except ValueError:
            proxy_port = 25577

        if proxy_port == main_port:
            return (
                False,
                f"Порт Velocity ({proxy_port}) совпадает с портом основного сервера ({main_port})! Измените один из портов.",
            )

        # Ensure forwarding secret exists
        secret = (velocity_settings.get("secret") or "").strip() or self.get_secret() or self._random_secret()
        velocity_settings["secret"] = secret

        # Add/update this server in velocity.toml [servers]
        servers = dict(velocity_settings.get("servers") or {})
        servers[alias] = f"127.0.0.1:{main_port}"
        try_servers = list(velocity_settings.get("try_servers") or [])
        if alias not in try_servers:
            try_servers.insert(0, alias)
        velocity_settings["servers"] = servers
        velocity_settings["try_servers"] = try_servers
        self.save_settings(velocity_settings)

        # Update server.properties: online-mode=false is required behind Velocity
        props_file = os.path.join(s_dir, "server.properties")
        self.backend.update_properties_file(props_file, {"online-mode": "false"})
        self.backend.config["online_mode"] = False
        self.backend.store.save_config()

        fwd_mode = velocity_settings.get("forwarding_mode", "modern")
        proxy_online = bool(velocity_settings.get("online_mode", False))
        updated_files = ["server.properties (online-mode=false)"]

        # Paper / Purpur: config/paper-global.yml
        paper_global = os.path.join(s_dir, "config", "paper-global.yml")
        if os.path.isfile(paper_global):
            try:
                with open(paper_global, "r", encoding="utf-8") as f:
                    pdata = yaml.safe_load(f) or {}
                proxies = pdata.setdefault("proxies", {})
                vel = proxies.setdefault("velocity", {})
                if fwd_mode == "modern":
                    vel["enabled"] = True
                    vel["online-mode"] = proxy_online
                    vel["secret"] = secret
                else:
                    vel["enabled"] = False
                with open(paper_global, "w", encoding="utf-8") as f:
                    yaml.safe_dump(pdata, f, allow_unicode=True, sort_keys=False)
                updated_files.append("paper-global.yml")
            except Exception as exc:
                return False, f"Ошибка обновления paper-global.yml: {exc}"

        # Spigot / legacy fallback: spigot.yml
        spigot_yml = os.path.join(s_dir, "spigot.yml")
        if fwd_mode == "legacy" and os.path.isfile(spigot_yml):
            try:
                with open(spigot_yml, "r", encoding="utf-8") as f:
                    sdata = yaml.safe_load(f) or {}
                sdata.setdefault("settings", {})["bungeecord"] = True
                with open(spigot_yml, "w", encoding="utf-8") as f:
                    yaml.safe_dump(sdata, f, allow_unicode=True, sort_keys=False)
                updated_files.append("spigot.yml (bungeecord=true)")
            except Exception:
                pass

        return (
            True,
            f"Сервер '{alias}' (127.0.0.1:{main_port}) привязан к Velocity! Обновлено: {', '.join(updated_files)}",
        )

    # ==================== LIFECYCLE ====================

    def start_velocity(
        self,
        on_log: Callable[[str], None],
        on_exit: Callable[[int], None],
        java_args: str = "-Xms512M -Xmx1G -XX:+UseG1GC -XX:G1HeapRegionSize=4M -XX:+UnlockExperimentalVMOptions -XX:+ParallelRefProcEnabled -XX:+AlwaysPreTouch -XX:MaxInlineLevel=15",
    ) -> tuple[bool, str]:
        if not self.is_installed():
            return False, "Velocity не установлен! Сначала нажмите 'Установить / Обновить Velocity'."
        if self.is_running():
            return False, "Velocity уже запущен!"

        self.ensure_default_files()
        cmd = (
            ["java"]
            + java_args.split()
            + ["-Dfile.encoding=UTF-8", "-Dstdout.encoding=UTF-8", "-Dstderr.encoding=UTF-8", "-jar", self.jar_path]
        )
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0

        try:
            self.logs = []
            self.process = subprocess.Popen(
                cmd,
                cwd=self.velocity_dir,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=False,
                bufsize=1,
                universal_newlines=False,
                creationflags=creation_flags,
            )
            self.running = True

            def _reader():
                try:
                    while True:
                        raw = self.process.stdout.readline()
                        if not raw:
                            break
                        line = self.backend.decode_console_bytes(raw)
                        line = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", line)
                        self.logs.append(line)
                        if len(self.logs) > 500:
                            self.logs.pop(0)
                        on_log(line)
                except Exception as exc:
                    on_log(f"Ошибка чтения логов Velocity: {exc}")
                finally:
                    code = self.process.poll() if self.process else 0
                    self.running = False
                    on_exit(code if code is not None else 0)

            threading.Thread(target=_reader, daemon=True).start()
            return True, "Velocity запущен!"
        except Exception as exc:
            self.running = False
            return False, f"Ошибка запуска Velocity: {exc}"

    def send_command(self, command: str) -> bool:
        if not self.is_running() or not self.process or not self.process.stdin:
            return False
        try:
            self.process.stdin.write((command + "\n").encode("utf-8"))
            self.process.stdin.flush()
            return True
        except Exception:
            return False

    def stop_velocity(self, on_done: Optional[Callable[[], None]] = None):
        if not self.is_running() or not self.process:
            if on_done:
                on_done()
            return
        self.send_command("end")

        def _wait():
            for _ in range(10):
                if self.process.poll() is not None:
                    break
                time.sleep(1)
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.process.kill()
            self.running = False
            if on_done:
                on_done()

        threading.Thread(target=_wait, daemon=True).start()

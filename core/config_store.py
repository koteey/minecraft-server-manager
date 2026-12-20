"""Configuration, version catalog, and core definitions."""

from collections import defaultdict
import json
import os


ALL_CORES = {
    "PaperMC (Только плагины)": {
        "type": "paper",
        "supports_plugins": True,
        "supports_mods": False,
        "main_file": "paper.jar",
        "loader": "paper",
    },
    "PaperMC (Плагины) (Mojang)": {
        "type": "paper_mj",
        "supports_plugins": True,
        "supports_mods": False,
        "main_file": "paper_mojang.jar",
        "loader": "paper",
    },
    "Spigot (Плагины)": {
        "type": "spigot",
        "supports_plugins": True,
        "supports_mods": False,
        "main_file": "spigot.jar",
        "loader": "spigot",
    },
    "CraftBukkit (Плагины)": {
        "type": "craftbukkit",
        "supports_plugins": True,
        "supports_mods": False,
        "main_file": "bukkit.jar",
        "loader": "bukkit",
    },
    "Arclight (Плагины + Моды) (Forge)": {
        "type": "arclight",
        "supports_plugins": True,
        "supports_mods": True,
        "main_file": "arclight.jar",
        "loader": "forge",
    },
    "Arclight (Плагины + Моды) (Fabric)": {
        "type": "arclight_fabr",
        "supports_plugins": True,
        "supports_mods": True,
        "main_file": "arclight_fabric.jar",
        "loader": "fabric",
    },
    "Arclight (Плагины + Моды) (NeoForge)": {
        "type": "arclight_neof",
        "supports_plugins": True,
        "supports_mods": True,
        "main_file": "arclight_neoforge.jar",
        "loader": "neoforge",
    },
    "Purpur (Оптимизация)": {
        "type": "purpur",
        "supports_plugins": True,
        "supports_mods": False,
        "main_file": "purpur.jar",
        "loader": "purpur",
    },
    "Vanilla (Оригинал)": {
        "type": "vanilla",
        "supports_plugins": False,
        "supports_mods": False,
        "main_file": "server.jar",
        "loader": None,
    },
}

DEFAULT_CONFIG = {
    "server_ip": "0.0.0.0",
    "server_port": 25565,
    "max_players": 20,
    "view_distance": 10,
    "motd": "My Minecraft Server",
    "online_mode": False,
    "pvp": True,
    "difficulty": "easy",
    "gamemode": "survival",
    "hardcore": False,
    "allow_flight": True,
    "spawn_animals": True,
    "spawn_monsters": True,
    "spawn_npcs": True,
    "generate_structures": True,
    "level_type": "default",
    "seed": "",
    "server_properties": {},
    "game_rules": {},
    "level_name": "world",
    "world_type": "overworld",
    "java_args": "-Xmx2G -Xms1G -XX:+UseG1GC -Dfile.encoding=UTF-8",
    "curseforge_api_key": "",
    "selected_core": "",
    "selected_version": "",
    "tg_enabled": False,
    "tg_bot_token": "",
    "tg_chat_id": "",
    "tg_use_premium_emoji": True,
    "tg_use_proxy": False,
    "tg_http_proxy": "",
}

DEFAULT_APPEARANCE = {
    "server_icon": "",
    "server_motd": "Мой Minecraft Сервер",
    "server_motd_color": "#FFFFFF",
    "server_motd_bold": False,
    "server_motd_italic": False,
    "server_motd_underline": False,
    "max_players_display": "20",
    "version_display": "",
    "custom_favicon": False,
    "enable_resource_pack": False,
    "resource_pack_url": "",
    "resource_pack_hash": "",
}


class ConfigStore:
    """Loads and persists server_config.json, appearance_config.json, and versions.ini."""

    def __init__(self, base_dir: str):
        self.base_dir = base_dir
        self.config_file = os.path.join(base_dir, "server_config.json")
        self.appearance_file = os.path.join(base_dir, "appearance_config.json")
        self.ini_file = os.path.join(base_dir, "versions.ini")

        self.config = self._load_json(self.config_file, DEFAULT_CONFIG)
        self.appearance = self._load_json(self.appearance_file, DEFAULT_APPEARANCE)
        self.save_config()

        self.versions, self.version_urls, self.additional_files = self._load_versions_ini()
        self.server_cores = self._build_available_cores()

    @staticmethod
    def _load_json(path: str, defaults: dict) -> dict:
        data = dict(defaults)
        if os.path.exists(path):
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    data.update(loaded)
            except Exception:
                pass
        return data

    def save_config(self):
        with open(self.config_file, 'w', encoding='utf-8') as f:
            json.dump(self.config, f, indent=4, ensure_ascii=False)

    def save_appearance(self):
        with open(self.appearance_file, 'w', encoding='utf-8') as f:
            json.dump(self.appearance, f, indent=4, ensure_ascii=False)

    def _load_versions_ini(self):
        versions = []
        version_urls = {}
        additional_files = defaultdict(list)

        if os.path.exists(self.ini_file):
            try:
                with open(self.ini_file, 'r', encoding='utf-8') as f:
                    for raw in f:
                        line = raw.strip()
                        if not line or line.startswith('#') or '=' not in line:
                            continue
                        key, value = line.split('=', 1)
                        key = key.strip()
                        value = value.strip().strip('"\'')
                        parts = key.split('_')
                        if len(parts) < 2:
                            continue
                        version, core_type = parts[0], parts[1]
                        if version not in versions:
                            versions.append(version)
                        if len(parts) >= 3 and parts[2].startswith('dop'):
                            additional_files[f"{version}_{core_type}"].append({
                                'url': value,
                                'key': key,
                                'index': parts[2][3:] if len(parts[2]) > 3 else '1',
                            })
                        else:
                            version_urls[key] = value
                versions.sort(key=lambda x: [int(i) for i in x.split('.')], reverse=True)
            except Exception as e:
                print(f"Ошибка загрузки versions.ini: {e}")

        return versions, version_urls, additional_files

    def _build_available_cores(self):
        available = {}
        for core_name, core_info in ALL_CORES.items():
            core_type = core_info["type"]
            if any(f"{v}_{core_type}" in self.version_urls for v in self.versions):
                available[core_name] = core_info
        return available

    def get_versions_for_core(self, core_name: str) -> list[str]:
        if core_name not in self.server_cores:
            return []
        core_type = self.server_cores[core_name]["type"]
        available = [v for v in self.versions if f"{v}_{core_type}" in self.version_urls]
        available.sort(key=lambda x: [int(i) for i in x.split('.')], reverse=True)
        return available

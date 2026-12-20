"""Main Flet desktop application for Minecraft Server Manager."""

import os
import shutil
import threading
import time
import webbrowser
import flet as ft

from core.config_store import ConfigStore
from core.mod_browser import ModBrowserService
from core.server_backend import ServerBackend
from core.telegram_watchdog import TelegramWatchdog
from core.velocity_manager import FALLBACK_VELOCITY_VERSIONS, VelocityManager
from ui.mod_browser_view import ModBrowserView
from ui.world_dialog import open_create_world_dialog


class MinecraftManagerFletApp:
    """Modern Flet UI controller."""

    def __init__(self, page: ft.Page, base_dir: str):
        self.page = page
        self.store = ConfigStore(base_dir)
        self.backend = ServerBackend(self.store)
        self.velocity = VelocityManager(self.backend)
        self.tg_watchdog = TelegramWatchdog(self.backend, on_status_change=self._on_tg_status_change)
        self.mod_service = ModBrowserService()

        self._configure_page()
        self._init_file_pickers()
        self._build_views()
        self._sync_initial_state()

    def _configure_page(self):
        self.page.title = "Minecraft Server Manager"
        self.page.theme_mode = ft.ThemeMode.DARK
        self.page.theme = ft.Theme(color_scheme_seed=ft.Colors.GREEN)
        self.page.window.width = 1360
        self.page.window.height = 860
        self.page.window.min_width = 1040
        self.page.window.min_height = 680
        self.page.padding = 0

    def notify(self, msg: str, error: bool = False):
        snack = ft.SnackBar(
            content=ft.Text(msg, color=ft.Colors.WHITE),
            bgcolor=ft.Colors.RED_700 if error else ft.Colors.GREEN_700,
            duration=3500,
        )
        self.page.open(snack)

    # ==================== FILE PICKERS ====================

    def _init_file_pickers(self):
        self.picker_action = None
        self.file_picker = ft.FilePicker(on_result=self._on_file_picked)
        self.page.overlay.append(self.file_picker)

    def _on_file_picked(self, e: ft.FilePickerResultEvent):
        if not self.picker_action:
            return
        action = self.picker_action
        self.picker_action = None

        if action == "upload_addon" and e.files:
            self._handle_upload_addons([f.path for f in e.files if f.path])
        elif action == "import_zip" and e.files:
            path = e.files[0].path
            if path:
                w_name = os.path.splitext(os.path.basename(path))[0]
                try:
                    self.backend.import_world_zip(self._version(), w_name, path)
                    self.refresh_worlds()
                    self.notify(f"Мир '{w_name}' импортирован!")
                except Exception as ex:
                    self.notify(f"Ошибка импорта: {ex}", error=True)
        elif action == "export_zip" and e.path:
            if self.selected_world:
                try:
                    self.backend.export_world_zip(self._version(), self.selected_world, e.path)
                    self.notify(f"Мир '{self.selected_world}' экспортирован!")
                except Exception as ex:
                    self.notify(f"Ошибка экспорта: {ex}", error=True)
        elif action == "pick_icon" and e.files:
            path = e.files[0].path
            if path:
                try:
                    saved = self.backend.save_server_icon(path)
                    self.icon_preview.src = saved
                    self.icon_preview.visible = True
                    self.icon_placeholder.visible = False
                    self.page.update()
                    self.notify("Иконка сервера загружена (64x64)!")
                except Exception as ex:
                    self.notify(f"Ошибка загрузки иконки: {ex}", error=True)

    # ==================== HELPERS ====================

    def _version(self) -> str:
        return self.version_dd.value or ""

    def _core(self) -> str:
        return self.core_dd.value or ""

    # ==================== BUILD UI ====================

    def _build_views(self):
        # Top status bar
        self.addr_badge = ft.Container(
            bgcolor=ft.Colors.with_opacity(0.12, ft.Colors.WHITE),
            padding=ft.padding.symmetric(horizontal=10, vertical=5),
            border_radius=16,
            content=ft.Text(
                f"IP: {self.backend.config['server_ip']}:{self.backend.config['server_port']}",
                size=12,
            ),
        )
        self.status_badge = ft.Container(
            bgcolor=ft.Colors.RED_900,
            padding=ft.padding.symmetric(horizontal=10, vertical=5),
            border_radius=16,
            content=ft.Text("Остановлен", size=12, weight=ft.FontWeight.BOLD),
        )

        self.start_stop_btn = ft.FilledButton(
            "Запуск",
            icon=ft.Icons.PLAY_ARROW,
            style=ft.ButtonStyle(bgcolor=ft.Colors.GREEN_700, color=ft.Colors.WHITE),
            on_click=self._toggle_server,
        )

        top_bar = ft.Container(
            padding=ft.padding.symmetric(horizontal=16, vertical=10),
            bgcolor=ft.Colors.with_opacity(0.05, ft.Colors.WHITE),
            border=ft.border.only(bottom=ft.BorderSide(1, ft.Colors.with_opacity(0.12, ft.Colors.WHITE))),
            content=ft.Row(
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Icon(ft.Icons.DNS, color=ft.Colors.GREEN_400, size=24),
                    ft.Text("Minecraft Server Manager", size=18, weight=ft.FontWeight.BOLD),
                    ft.Container(width=16),
                    self.start_stop_btn,
                    ft.OutlinedButton("Перезапуск", icon=ft.Icons.REFRESH, on_click=self._restart_server),
                    ft.Container(expand=True),
                    self.addr_badge,
                    self.status_badge,
                ],
            ),
        )

        self.views = [
            self._build_dashboard_view(),
            self._build_worlds_view(),
            self._build_addons_view(),
            self._build_console_view(),
            self._build_properties_view(),
            self._build_gamerules_view(),
            self._build_network_install_view(),
            self._build_appearance_view(),
            self._build_advanced_view(),
            self._build_telegram_view(),
        ]

        self.content_holder = ft.Container(expand=True, padding=16, content=self.views[0])

        self.rail = ft.NavigationRail(
            selected_index=0,
            label_type=ft.NavigationRailLabelType.ALL,
            min_width=92,
            min_extended_width=180,
            on_change=self._on_nav_change,
            destinations=[
                ft.NavigationRailDestination(icon=ft.Icons.DASHBOARD_OUTLINED, selected_icon=ft.Icons.DASHBOARD, label="Главная"),
                ft.NavigationRailDestination(icon=ft.Icons.PUBLIC_OUTLINED, selected_icon=ft.Icons.PUBLIC, label="Миры"),
                ft.NavigationRailDestination(icon=ft.Icons.EXTENSION_OUTLINED, selected_icon=ft.Icons.EXTENSION, label="Моды/Плагины"),
                ft.NavigationRailDestination(icon=ft.Icons.TERMINAL_OUTLINED, selected_icon=ft.Icons.TERMINAL, label="Консоль"),
                ft.NavigationRailDestination(icon=ft.Icons.TUNE_OUTLINED, selected_icon=ft.Icons.TUNE, label="Свойства"),
                ft.NavigationRailDestination(icon=ft.Icons.RULE_OUTLINED, selected_icon=ft.Icons.RULE, label="Game Rules"),
                ft.NavigationRailDestination(icon=ft.Icons.ROUTER_OUTLINED, selected_icon=ft.Icons.ROUTER, label="Сеть/Ядро"),
                ft.NavigationRailDestination(icon=ft.Icons.PALETTE_OUTLINED, selected_icon=ft.Icons.PALETTE, label="Внешний вид"),
                ft.NavigationRailDestination(icon=ft.Icons.SETTINGS_OUTLINED, selected_icon=ft.Icons.SETTINGS, label="Расширенные"),
                ft.NavigationRailDestination(icon=ft.Icons.SEND_OUTLINED, selected_icon=ft.Icons.SEND, label="Telegram"),
            ],
        )

        self.page.add(
            ft.Column(
                expand=True,
                spacing=0,
                controls=[
                    top_bar,
                    ft.Row(
                        expand=True,
                        spacing=0,
                        controls=[
                            self.rail,
                            ft.VerticalDivider(width=1),
                            self.content_holder,
                        ],
                    ),
                ],
            )
        )

    def _on_nav_change(self, e):
        idx = e.control.selected_index
        self.content_holder.content = self.views[idx]
        if idx == 2:
            self.mod_browser.sync_with_server_selection()
        elif idx == 4:
            self.load_server_properties_editor()
        self.page.update()

    # ==================== 1. DASHBOARD ====================

    def _build_dashboard_view(self):
        cfg = self.backend.config
        cores = list(self.store.server_cores.keys()) or ["Нет доступных ядер"]
        saved_core = cfg.get("selected_core", "")
        initial_core = saved_core if saved_core in cores else cores[0]
        self.core_dd = ft.Dropdown(
            label="Ядро сервера",
            value=initial_core,
            options=[ft.dropdown.Option(c) for c in cores],
            on_change=self._on_core_changed,
            expand=True,
        )
        self.version_dd = ft.Dropdown(
            label="Версия Minecraft",
            options=[],
            on_change=self._on_version_changed,
            expand=True,
        )

        self.max_players_tf = ft.TextField(label="Макс. игроков", value=str(cfg["max_players"]), expand=True)
        self.port_tf = ft.TextField(label="Порт сервера", value=str(cfg["server_port"]), expand=True)
        self.diff_dd = ft.Dropdown(
            label="Сложность",
            value=cfg["difficulty"],
            options=[ft.dropdown.Option(x) for x in ("peaceful", "easy", "normal", "hard")],
            expand=True,
        )
        self.gm_dd = ft.Dropdown(
            label="Режим игры",
            value=cfg["gamemode"],
            options=[ft.dropdown.Option(x) for x in ("survival", "creative", "adventure", "spectator")],
            expand=True,
        )
        self.view_dist_tf = ft.TextField(label="Дальность прорисовки", value=str(cfg["view_distance"]), expand=True)
        self.online_mode_sw = ft.Switch(label="Online Mode (лицензия)", value=bool(cfg["online_mode"]))

        self.players_list = ft.ListView(expand=True, spacing=4)
        self.selected_player: str | None = None

        left_card = ft.Card(
            expand=1,
            content=ft.Container(
                padding=16,
                content=ft.Column(
                    scroll=ft.ScrollMode.AUTO,
                    spacing=10,
                    controls=[
                        ft.Text("Конфигурация сервера", size=16, weight=ft.FontWeight.BOLD),
                        self.core_dd,
                        self.version_dd,
                        ft.FilledTonalButton(
                            "Установить / Обновить ядро",
                            icon=ft.Icons.DOWNLOAD,
                            on_click=lambda _e: self._jump_to_tab(6),
                        ),
                        ft.Divider(),
                        ft.Row([self.max_players_tf, self.port_tf], spacing=10),
                        ft.Row([self.diff_dd, self.gm_dd], spacing=10),
                        self.view_dist_tf,
                        self.online_mode_sw,
                        ft.FilledButton(
                            "Сохранить конфиг",
                            icon=ft.Icons.SAVE,
                            on_click=self._save_basic_settings,
                        ),
                    ],
                ),
            ),
        )

        right_card = ft.Card(
            expand=1,
            content=ft.Container(
                padding=16,
                content=ft.Column(
                    expand=True,
                    spacing=10,
                    controls=[
                        ft.Row(
                            [
                                ft.Text("Игроки онлайн", size=16, weight=ft.FontWeight.BOLD),
                                ft.Container(expand=True),
                                ft.IconButton(icon=ft.Icons.REFRESH, tooltip="Обновить", on_click=self._refresh_players),
                            ]
                        ),
                        ft.Container(
                            expand=True,
                            border=ft.border.all(1, ft.Colors.with_opacity(0.15, ft.Colors.WHITE)),
                            border_radius=8,
                            padding=8,
                            content=self.players_list,
                        ),
                        ft.Row(
                            wrap=True,
                            spacing=6,
                            controls=[
                                ft.OutlinedButton("Кикнуть", on_click=lambda _e: self._player_cmd("kick")),
                                ft.OutlinedButton("Забанить", on_click=lambda _e: self._player_cmd("ban")),
                                ft.OutlinedButton("Выдать OP", on_click=lambda _e: self._player_cmd("op")),
                                ft.OutlinedButton("Снять OP", on_click=lambda _e: self._player_cmd("deop")),
                            ],
                        ),
                        ft.Divider(),
                        ft.Row(
                            spacing=8,
                            controls=[
                                ft.FilledTonalButton(
                                    "Папка сервера",
                                    icon=ft.Icons.FOLDER_OPEN,
                                    expand=True,
                                    on_click=lambda _e: self._open_dir(os.path.join(self.backend.servers_dir, self._version())),
                                ),
                                ft.FilledTonalButton(
                                    "Папка миров",
                                    icon=ft.Icons.FOLDER_OPEN,
                                    expand=True,
                                    on_click=lambda _e: self._open_dir(os.path.join(self.backend.worlds_dir, self._version())),
                                ),
                                ft.FilledTonalButton(
                                    "Плагины/Моды",
                                    icon=ft.Icons.FOLDER_OPEN,
                                    expand=True,
                                    on_click=self._open_addons_folder,
                                ),
                            ],
                        ),
                    ],
                ),
            ),
        )

        return ft.Row(expand=True, spacing=12, controls=[left_card, right_card])

    # ==================== 2. WORLDS ====================

    def _build_worlds_view(self):
        self.selected_world: str | None = None
        self.worlds_list = ft.ListView(expand=True, spacing=4)
        self.world_info_text = ft.Text("Выберите мир из списка слева", size=13, color=ft.Colors.GREY_300)

        self.active_world_badge = ft.Container(
            bgcolor=ft.Colors.GREEN_900,
            padding=ft.padding.symmetric(horizontal=8, vertical=3),
            border_radius=12,
            content=ft.Text(
                f"Активный: {self.backend.config.get('level_name', 'world')}",
                size=11,
                weight=ft.FontWeight.W_600,
            ),
        )

        left = ft.Card(
            expand=2,
            content=ft.Container(
                padding=16,
                content=ft.Column(
                    expand=True,
                    spacing=10,
                    controls=[
                        ft.Row(
                            [
                                ft.Text("Доступные миры", size=16, weight=ft.FontWeight.BOLD),
                                self.active_world_badge,
                                ft.Container(expand=True),
                                ft.IconButton(icon=ft.Icons.REFRESH, tooltip="Обновить", on_click=lambda _e: self.refresh_worlds()),
                                ft.FilledButton("Создать мир", icon=ft.Icons.ADD, on_click=self._open_world_creator),
                            ]
                        ),
                        ft.Container(
                            expand=True,
                            border=ft.border.all(1, ft.Colors.with_opacity(0.15, ft.Colors.WHITE)),
                            border_radius=8,
                            padding=8,
                            content=self.worlds_list,
                        ),
                    ],
                ),
            ),
        )

        right = ft.Card(
            expand=1,
            content=ft.Container(
                padding=16,
                content=ft.Column(
                    spacing=8,
                    controls=[
                        ft.Text("Действия с миром", size=16, weight=ft.FontWeight.BOLD),
                        ft.FilledButton(
                            "Сделать основным",
                            icon=ft.Icons.STAR,
                            on_click=self._activate_selected_world,
                        ),
                        ft.OutlinedButton("Создать бэкап", icon=ft.Icons.BACKUP, on_click=self._backup_selected_world),
                        ft.OutlinedButton("Импорт из ZIP", icon=ft.Icons.FILE_UPLOAD, on_click=self._import_world_zip),
                        ft.OutlinedButton("Экспорт в ZIP", icon=ft.Icons.FILE_DOWNLOAD, on_click=self._export_world_zip),
                        ft.OutlinedButton(
                            "Удалить мир",
                            icon=ft.Icons.DELETE_OUTLINE,
                            on_click=self._delete_selected_world,
                        ),
                        ft.Divider(),
                        ft.Text("Информация", size=14, weight=ft.FontWeight.W_600),
                        self.world_info_text,
                    ],
                ),
            ),
        )

        return ft.Row(expand=True, spacing=12, controls=[left, right])

    # ==================== 3. MODS & PLUGINS (PRISM-STYLE) ====================

    def _build_addons_view(self):
        self.installed_addons_list = ft.ListView(expand=True, spacing=4)
        self._addon_updates: dict[tuple[str, str], object] = {}
        self.addons_update_ring = ft.ProgressRing(width=16, height=16, stroke_width=2, visible=False)
        self.addons_update_status = ft.Text("", size=12, color=ft.Colors.GREY_400)
        self.update_all_addons_btn = ft.FilledTonalButton(
            "Обновить все",
            icon=ft.Icons.SYSTEM_UPDATE_ALT,
            visible=False,
            on_click=self._update_all_addons,
        )

        self.mod_browser = ModBrowserView(
            page=self.page,
            backend=self.backend,
            mod_service=self.mod_service,
            get_version_core=lambda: (self._version(), self._core()),
            on_installed=self.refresh_installed_addons,
            notify=self.notify,
        )

        installed_tab_content = ft.Container(
            padding=ft.padding.only(top=12),
            expand=True,
            content=ft.Column(
                expand=True,
                spacing=10,
                controls=[
                    ft.Row(
                        wrap=True,
                        spacing=8,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.FilledButton(
                                "Загрузить JAR с диска",
                                icon=ft.Icons.UPLOAD_FILE,
                                on_click=self._pick_addon_jars,
                            ),
                            ft.FilledTonalButton(
                                "Проверить обновления",
                                icon=ft.Icons.UPDATE,
                                on_click=self._check_addon_updates,
                            ),
                            self.update_all_addons_btn,
                            ft.OutlinedButton(
                                "Обновить список",
                                icon=ft.Icons.REFRESH,
                                on_click=lambda _e: self.refresh_installed_addons(),
                            ),
                            self.addons_update_ring,
                            self.addons_update_status,
                        ],
                    ),
                    ft.Container(
                        expand=True,
                        border=ft.border.all(1, ft.Colors.with_opacity(0.15, ft.Colors.WHITE)),
                        border_radius=8,
                        padding=8,
                        content=self.installed_addons_list,
                    ),
                ],
            ),
        )

        self.addons_sub_holder = ft.Container(expand=True, content=self.mod_browser.root)

        def _on_addons_sub_change(e):
            sel = list(e.control.selected)
            mode = sel[0] if sel else "search"
            if mode == "search":
                self.addons_sub_holder.content = self.mod_browser.root
            else:
                self.refresh_installed_addons()
                self.addons_sub_holder.content = installed_tab_content
            self.page.update()

        sub_switcher = ft.SegmentedButton(
            selected={"search"},
            allow_multiple_selection=False,
            segments=[
                ft.Segment(value="search", label=ft.Text("Поиск (Modrinth / CurseForge)"), icon=ft.Icon(ft.Icons.TRAVEL_EXPLORE)),
                ft.Segment(value="installed", label=ft.Text("Установленные"), icon=ft.Icon(ft.Icons.INVENTORY_2)),
            ],
            on_change=_on_addons_sub_change,
        )

        return ft.Column(
            expand=True,
            spacing=12,
            controls=[
                ft.Row([sub_switcher]),
                self.addons_sub_holder,
            ],
        )

    # ==================== 4. CONSOLE ====================

    def _build_console_view(self):
        self.console_buffer: list[str] = []
        self.console_field = ft.TextField(
            value="",
            multiline=True,
            read_only=True,
            border=ft.InputBorder.NONE,
            filled=False,
            bgcolor=ft.Colors.TRANSPARENT,
            color=ft.Colors.GREY_200,
            cursor_color=ft.Colors.GREEN_400,
            text_style=ft.TextStyle(font_family="Consolas", size=12, color=ft.Colors.GREY_200),
            expand=True,
        )
        self.cmd_input = ft.TextField(
            label="Команда серверу",
            hint_text="Например: say Привет! или op PlayerName",
            expand=True,
            on_submit=self._send_console_cmd,
        )

        return ft.Column(
            expand=True,
            spacing=10,
            controls=[
                ft.Row(
                    spacing=8,
                    controls=[
                        ft.Text("Консоль сервера", size=16, weight=ft.FontWeight.BOLD),
                        ft.Container(expand=True),
                        ft.FilledTonalButton(
                            "Скопировать логи последнего запуска",
                            icon=ft.Icons.CONTENT_COPY,
                            on_click=self._copy_last_run_logs,
                        ),
                        ft.OutlinedButton(
                            "Скопировать всё",
                            icon=ft.Icons.COPY_ALL,
                            on_click=self._copy_all_console,
                        ),
                        ft.OutlinedButton(
                            "Очистить",
                            icon=ft.Icons.CLEAR_ALL,
                            on_click=self._clear_console,
                        ),
                    ],
                ),
                ft.Container(
                    expand=True,
                    bgcolor="#141414",
                    border=ft.border.all(1, ft.Colors.with_opacity(0.15, ft.Colors.WHITE)),
                    border_radius=8,
                    padding=10,
                    content=self.console_field,
                ),
                ft.Row(
                    [
                        self.cmd_input,
                        ft.FilledButton("Отправить", icon=ft.Icons.SEND, height=48, on_click=self._send_console_cmd),
                    ]
                ),
            ],
        )

    # ==================== 5. PROPERTIES ====================

    def _build_properties_view(self):
        self.props_editor = ft.TextField(
            multiline=True,
            min_lines=22,
            max_lines=30,
            expand=True,
            text_style=ft.TextStyle(font_family="Consolas", size=13),
        )

        return ft.Column(
            expand=True,
            spacing=10,
            controls=[
                ft.Row(
                    [
                        ft.Text("Редактор server.properties", size=16, weight=ft.FontWeight.BOLD),
                        ft.Container(expand=True),
                        ft.OutlinedButton("Перезагрузить", icon=ft.Icons.REFRESH, on_click=lambda _e: self.load_server_properties_editor()),
                        ft.FilledButton("Сохранить", icon=ft.Icons.SAVE, on_click=self._save_server_properties_editor),
                    ]
                ),
                ft.Container(expand=True, content=self.props_editor),
            ],
        )

    # ==================== 6. GAME RULES ====================

    def _build_gamerules_view(self):
        saved = self.backend.config.get("game_rules", {})

        self.gr_bool_groups = {
            "Мир и окружение": [
                ("doDaylightCycle", "Смена дня и ночи", True),
                ("doWeatherCycle", "Смена погоды", True),
                ("doFireTick", "Распространение огня", True),
                ("mobGriefing", "Разрушение блоков мобами", True),
                ("doTileDrops", "Выпадение блоков при разрушении", True),
                ("doEntityDrops", "Выпадение дропа с сущностей", True),
                ("waterSourceConversion", "Бесконечные источники воды", True),
                ("lavaSourceConversion", "Бесконечные источники лавы", False),
                ("tntExplosionDropDecay", "Потеря блоков от взрыва TNT", True),
                ("blockExplosionDropDecay", "Потеря блоков от взрывов", True),
                ("mobExplosionDropDecay", "Потеря блоков от взрыва мобов", True),
                ("projectilesCanBreakBlocks", "Снаряды могут ломать блоки", True),
                ("globalSoundEvents", "Глобальные звуковые события", True),
            ],
            "Игрок и выживание": [
                ("keepInventory", "Сохранять инвентарь после смерти", False),
                ("naturalRegeneration", "Естественная регенерация здоровья", True),
                ("doImmediateRespawn", "Мгновенное возрождение", False),
                ("drowningDamage", "Урон от утопления", True),
                ("fallDamage", "Урон от падения", True),
                ("fireDamage", "Урон от огня и лавы", True),
                ("freezeDamage", "Урон от замерзания", True),
                ("doLimitedCrafting", "Ограниченный крафт (по рецептам)", False),
                ("disableElytraMovementCheck", "Откл. проверку скорости элитр", False),
                ("enderPearlsVanishOnDeath", "Жемчуг Края исчезает при смерти", True),
                ("spectatorsGenerateChunks", "Наблюдатели генерируют чанки", True),
            ],
            "Мобы и спавн": [
                ("doMobSpawning", "Естественный спавн мобов", True),
                ("doMobLoot", "Выпадение лута с мобов", True),
                ("doInsomnia", "Спавн фантомов (бессонница)", True),
                ("doPatrolSpawning", "Спавн патрулей разбойников", True),
                ("doTraderSpawning", "Спавн странствующих торговцев", True),
                ("doWardenSpawning", "Спавн Вардена", True),
                ("disableRaids", "Отключить рейды", False),
                ("forgiveDeadPlayers", "Мобы прощают умерших игроков", True),
                ("universalAnger", "Универсальная злость нейтральных мобов", False),
            ],
            "Команды и чат": [
                ("commandBlockOutput", "Вывод командных блоков в чат", True),
                ("sendCommandFeedback", "Отклик команд в чат", True),
                ("logAdminCommands", "Логирование команд админов", True),
                ("showDeathMessages", "Показывать сообщения о смерти", True),
                ("announceAdvancements", "Показывать достижения в чате", True),
                ("reducedDebugInfo", "Урезанный экран отладки (F3)", False),
            ],
        }

        self.gr_num_defs = [
            ("randomTickSpeed", "Скорость случайных тиков", "3"),
            ("spawnRadius", "Радиус спавна", "10"),
            ("playersSleepingPercentage", "% спящих игроков для ночи", "100"),
            ("maxEntityCramming", "Макс. сущностей в блоке", "24"),
            ("spawnChunkRadius", "Радиус спавн-чанков", "2"),
            ("snowAccumulationHeight", "Макс. слоёв снега", "1"),
            ("maxCommandChainLength", "Макс. длина цепочки команд", "65536"),
            ("commandModificationBlockLimit", "Лимит блоков /fill и /clone", "32768"),
            ("playersNetherPortalDefaultDelay", "Задержка портала в Незер (тики)", "80"),
            ("playersNetherPortalCreativeDelay", "Задержка портала (Creative)", "0"),
        ]

        self.gr_bool_defaults = {}
        self.gr_switches = {}
        self.gr_bool_cards = []

        for group_name, items in self.gr_bool_groups.items():
            for k, lbl, dflt in items:
                self.gr_bool_defaults[k] = dflt
                self.gr_switches[k] = ft.Switch(
                    label=f"{lbl} ({k})",
                    value=bool(saved.get(k, dflt)),
                    data=(k.lower(), lbl.lower()),
                )

        self.gr_num_defaults = {k: dflt for k, _, dflt in self.gr_num_defs}
        self.gr_nums = {
            k: ft.TextField(
                label=f"{lbl} ({k})",
                value=str(saved.get(k, dflt)),
                width=270,
                data=(k.lower(), lbl.lower()),
            )
            for k, lbl, dflt in self.gr_num_defs
        }

        self.gr_search_tf = ft.TextField(
            label="Поиск правила...",
            hint_text="Введите название или ID (например: keepInventory, огонь, спавн)",
            prefix_icon=ft.Icons.SEARCH,
            expand=True,
            on_change=self._filter_gamerules,
        )

        self.gr_body = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=12)
        self._render_gamerules("")

        return ft.Column(
            expand=True,
            spacing=10,
            controls=[
                ft.Row(
                    spacing=8,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.Text("Игровые правила (Game Rules)", size=16, weight=ft.FontWeight.BOLD),
                        self.gr_search_tf,
                    ],
                ),
                self.gr_body,
                ft.Row(
                    wrap=True,
                    spacing=10,
                    controls=[
                        ft.FilledButton("Сохранить в конфиг", icon=ft.Icons.SAVE, on_click=self._save_gamerules),
                        ft.OutlinedButton("Сбросить по умолчанию", icon=ft.Icons.RESTART_ALT, on_click=self._reset_gamerules),
                        ft.FilledTonalButton("Применить к серверу", icon=ft.Icons.PLAYLIST_ADD_CHECK, on_click=self._apply_gamerules),
                    ],
                ),
            ],
        )

    def _render_gamerules(self, query: str):
        q = query.strip().lower()
        self.gr_body.controls.clear()

        for group_name, items in self.gr_bool_groups.items():
            matched = [
                self.gr_switches[k]
                for k, lbl, _ in items
                if not q or q in k.lower() or q in lbl.lower()
            ]
            if matched:
                self.gr_body.controls.append(
                    ft.Card(
                        content=ft.Container(
                            padding=12,
                            content=ft.Column(
                                spacing=8,
                                controls=[
                                    ft.Text(group_name, size=14, weight=ft.FontWeight.W_600, color=ft.Colors.BLUE_300),
                                    ft.Row(wrap=True, spacing=16, run_spacing=6, controls=matched),
                                ],
                            ),
                        )
                    )
                )

        matched_nums = [
            self.gr_nums[k]
            for k, lbl, _ in self.gr_num_defs
            if not q or q in k.lower() or q in lbl.lower()
        ]
        if matched_nums:
            self.gr_body.controls.append(
                ft.Card(
                    content=ft.Container(
                        padding=12,
                        content=ft.Column(
                            spacing=8,
                            controls=[
                                ft.Text("Числовые правила", size=14, weight=ft.FontWeight.W_600, color=ft.Colors.AMBER_300),
                                ft.Row(wrap=True, spacing=12, run_spacing=10, controls=matched_nums),
                            ],
                        ),
                    )
                )
            )

    def _filter_gamerules(self, e):
        self._render_gamerules(e.control.value or "")
        self.gr_body.update()

    # ==================== 7. NETWORK & INSTALL ====================

    def _build_network_install_view(self):
        cfg = self.backend.config
        self.net_ip_text = ft.Text(f"Текущий IP: {cfg['server_ip']}", weight=ft.FontWeight.BOLD, color=ft.Colors.AMBER_300)
        self.net_port_tf = ft.TextField(label="Порт сервера", value=str(cfg["server_port"]), width=160)
        self.install_progress = ft.ProgressBar(value=0, visible=False)
        self.install_log = ft.ListView(height=180, spacing=2, auto_scroll=True)

        return ft.Column(
            scroll=ft.ScrollMode.AUTO,
            spacing=12,
            controls=[
                ft.Card(
                    content=ft.Container(
                        padding=16,
                        content=ft.Column(
                            spacing=10,
                            controls=[
                                ft.Text("Сеть сервера", size=16, weight=ft.FontWeight.BOLD),
                                ft.Row(
                                    wrap=True,
                                    spacing=8,
                                    controls=[
                                        ft.OutlinedButton("Локальный IP", on_click=lambda _e: self._set_ip(self.backend.get_local_ip())),
                                        ft.OutlinedButton("Внешний IP", on_click=self._set_external_ip),
                                        ft.OutlinedButton("Все интерфейсы (0.0.0.0)", on_click=lambda _e: self._set_ip("0.0.0.0")),
                                        ft.OutlinedButton("localhost (127.0.0.1)", on_click=lambda _e: self._set_ip("127.0.0.1")),
                                    ],
                                ),
                                self.net_ip_text,
                                ft.Row(
                                    [
                                        self.net_port_tf,
                                        ft.OutlinedButton("Проверить порт", on_click=self._check_port),
                                        ft.FilledButton("Сохранить сеть", icon=ft.Icons.SAVE, on_click=self._save_network),
                                    ]
                                ),
                            ],
                        ),
                    )
                ),
                ft.Card(
                    content=ft.Container(
                        padding=16,
                        content=ft.Column(
                            spacing=10,
                            controls=[
                                ft.Text("Установка / Обновление ядра", size=16, weight=ft.FontWeight.BOLD),
                                ft.Row(
                                    [
                                        ft.FilledButton("Установить / Обновить сервер", icon=ft.Icons.DOWNLOAD, on_click=self._install_server),
                                        ft.OutlinedButton("Удалить сервер", icon=ft.Icons.DELETE, on_click=self._delete_server),
                                    ]
                                ),
                                self.install_progress,
                                ft.Container(
                                    height=180,
                                    bgcolor="#141414",
                                    border_radius=8,
                                    padding=8,
                                    content=self.install_log,
                                ),
                            ],
                        ),
                    )
                ),
                self._build_velocity_card(),
            ],
        )

    def _build_velocity_card(self):
        vcfg = self.velocity.load_settings()
        self._vel_servers_map = dict(vcfg.get("servers") or {})
        self._vel_try_list = list(vcfg.get("try_servers") or [])

        self.vel_status_badge = ft.Container(
            padding=ft.padding.symmetric(horizontal=10, vertical=4),
            border_radius=12,
            bgcolor=ft.Colors.GREEN_700 if self.velocity.is_running() else ft.Colors.RED_700,
            content=ft.Text(
                "Запущен" if self.velocity.is_running() else "Остановлен",
                size=12,
                weight=ft.FontWeight.BOLD,
                color=ft.Colors.WHITE,
            ),
        )
        self.vel_installed_text = ft.Text(
            "Установлен (velocity.jar)" if self.velocity.is_installed() else "Не установлен",
            size=12,
            color=ft.Colors.GREEN_300 if self.velocity.is_installed() else ft.Colors.AMBER_300,
        )
        self.vel_version_dd = ft.Dropdown(
            label="Версия Velocity",
            width=180,
            value=FALLBACK_VELOCITY_VERSIONS[0],
            options=[ft.dropdown.Option(v) for v in FALLBACK_VELOCITY_VERSIONS],
        )
        self.vel_toggle_btn = ft.FilledButton(
            "Стоп Velocity" if self.velocity.is_running() else "Запустить Velocity",
            icon=ft.Icons.STOP if self.velocity.is_running() else ft.Icons.PLAY_ARROW,
            style=ft.ButtonStyle(
                bgcolor=ft.Colors.RED_700 if self.velocity.is_running() else ft.Colors.GREEN_700,
                color=ft.Colors.WHITE,
            ),
            on_click=self._toggle_velocity,
        )
        self.vel_install_progress = ft.ProgressBar(value=0, visible=False)
        self.vel_install_status = ft.Text("", size=12, color=ft.Colors.GREY_400)

        self.vel_bind_tf = ft.TextField(label="Bind (IP:Порт)", value=vcfg["bind"], width=180)
        self.vel_fwd_dd = ft.Dropdown(
            label="Форвардинг игроков",
            width=220,
            value=vcfg["forwarding_mode"],
            options=[
                ft.dropdown.Option("modern", "modern (Paper 1.13+)"),
                ft.dropdown.Option("legacy", "legacy (BungeeCord)"),
                ft.dropdown.Option("bungeeguard", "bungeeguard"),
                ft.dropdown.Option("none", "none (выкл)"),
            ],
        )
        self.vel_online_sw = ft.Switch(label="Online-mode (Лицензия)", value=vcfg["online_mode"])
        self.vel_secret_tf = ft.TextField(
            label="Forwarding Secret (общий ключ сетки)",
            value=vcfg.get("secret", ""),
            width=250,
        )
        self.vel_motd_tf = ft.TextField(
            label="MOTD прокси",
            value=vcfg.get("motd", ""),
            expand=True,
        )

        self.vel_link_alias_tf = ft.TextField(label="Имя основного сервера", value="lobby", width=170)
        self.vel_srv_name_tf = ft.TextField(label="Имя сервера", hint_text="survival", width=140)
        self.vel_srv_addr_tf = ft.TextField(label="IP:Порт", hint_text="127.0.0.1:25566", width=180)
        self.vel_srv_try_cb = ft.Checkbox(label="Стартовый (try)", value=True)
        self.vel_servers_col = ft.Column(spacing=4)
        self._refresh_velocity_servers_ui()

        self.vel_console_text = ft.Text(
            "\n".join(self.velocity.logs) if self.velocity.logs else "Логи Velocity появятся здесь...",
            font_family="Consolas",
            size=12,
            selectable=True,
            color=ft.Colors.GREY_200,
        )
        self.vel_console_lv = ft.ListView(
            height=170,
            auto_scroll=True,
            controls=[self.vel_console_text],
        )
        self.vel_cmd_tf = ft.TextField(
            hint_text="Команда Velocity (например: glist, server, velocity plugins, end)...",
            expand=True,
            on_submit=self._send_velocity_cmd,
        )

        return ft.Card(
            content=ft.Container(
                padding=16,
                content=ft.Column(
                    spacing=12,
                    controls=[
                        ft.Row(
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            controls=[
                                ft.Row(
                                    spacing=10,
                                    controls=[
                                        ft.Icon(ft.Icons.HUB, color=ft.Colors.CYAN_300),
                                        ft.Text("Velocity Proxy (Сетка серверов и форвардинг)", size=16, weight=ft.FontWeight.BOLD),
                                        self.vel_installed_text,
                                    ],
                                ),
                                self.vel_status_badge,
                            ],
                        ),
                        ft.Row(
                            wrap=True,
                            spacing=10,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            controls=[
                                self.vel_version_dd,
                                ft.FilledButton("Установить / Обновить Velocity", icon=ft.Icons.DOWNLOAD, on_click=self._install_velocity),
                                self.vel_toggle_btn,
                                ft.OutlinedButton(
                                    "Папка Velocity",
                                    icon=ft.Icons.FOLDER_OPEN,
                                    on_click=lambda _e: self.backend.open_folder(self.velocity.velocity_dir),
                                ),
                            ],
                        ),
                        self.vel_install_progress,
                        self.vel_install_status,
                        ft.Divider(height=1),
                        ft.Text("Настройки прокси и форвардинга", size=14, weight=ft.FontWeight.W_600),
                        ft.Row(
                            wrap=True,
                            spacing=10,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            controls=[
                                self.vel_bind_tf,
                                self.vel_fwd_dd,
                                self.vel_secret_tf,
                                ft.IconButton(
                                    icon=ft.Icons.CONTENT_COPY,
                                    tooltip="Копировать secret",
                                    on_click=self._copy_velocity_secret,
                                ),
                                ft.IconButton(
                                    icon=ft.Icons.REFRESH,
                                    tooltip="Сгенерировать новый secret",
                                    on_click=self._regen_velocity_secret,
                                ),
                                self.vel_online_sw,
                            ],
                        ),
                        ft.Row(
                            spacing=10,
                            controls=[
                                self.vel_motd_tf,
                                ft.FilledButton("Сохранить настройки Velocity", icon=ft.Icons.SAVE, on_click=self._save_velocity_settings),
                            ],
                        ),
                        ft.Divider(height=1),
                        ft.Text("Сетка серверов ([servers] в velocity.toml)", size=14, weight=ft.FontWeight.W_600),
                        ft.Row(
                            wrap=True,
                            spacing=10,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            controls=[
                                self.vel_link_alias_tf,
                                ft.FilledButton(
                                    "Добавить и привязать текущий сервер",
                                    icon=ft.Icons.LINK,
                                    on_click=self._link_main_server_to_velocity,
                                ),
                            ],
                        ),
                        ft.Row(
                            wrap=True,
                            spacing=8,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            controls=[
                                self.vel_srv_name_tf,
                                self.vel_srv_addr_tf,
                                self.vel_srv_try_cb,
                                ft.OutlinedButton("Добавить в сетку", icon=ft.Icons.ADD, on_click=self._add_velocity_server),
                            ],
                        ),
                        self.vel_servers_col,
                        ft.Divider(height=1),
                        ft.Text("Консоль Velocity", size=14, weight=ft.FontWeight.W_600),
                        ft.Container(
                            height=180,
                            bgcolor="#141414",
                            border_radius=8,
                            padding=8,
                            content=self.vel_console_lv,
                        ),
                        ft.Row(
                            spacing=8,
                            controls=[
                                self.vel_cmd_tf,
                                ft.FilledButton("Отправить", icon=ft.Icons.SEND, on_click=self._send_velocity_cmd),
                            ],
                        ),
                    ],
                ),
            )
        )

    # ==================== 8. APPEARANCE ====================

    def _build_appearance_view(self):
        app = self.backend.appearance
        icon_path = app.get("server_icon", "")
        has_icon = bool(icon_path and os.path.exists(icon_path))

        self.icon_preview = ft.Image(src=icon_path if has_icon else None, width=64, height=64, visible=has_icon, border_radius=8)
        self.icon_placeholder = ft.Container(
            width=64,
            height=64,
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
            border_radius=8,
            alignment=ft.alignment.center,
            visible=not has_icon,
            content=ft.Icon(ft.Icons.IMAGE_NOT_SUPPORTED),
        )

        self.motd_tf = ft.TextField(label="MOTD (поддерживает &-коды цвета)", value=app.get("server_motd", ""), multiline=True, min_lines=2)
        self.rp_sw = ft.Switch(label="Включить ресурс-пак", value=bool(app.get("enable_resource_pack", False)))
        self.rp_url_tf = ft.TextField(label="URL ресурс-пака", value=app.get("resource_pack_url", ""))
        self.rp_hash_tf = ft.TextField(label="SHA-1 хеш", value=app.get("resource_pack_hash", ""))

        return ft.Column(
            scroll=ft.ScrollMode.AUTO,
            spacing=12,
            controls=[
                ft.Card(
                    content=ft.Container(
                        padding=16,
                        content=ft.Column(
                            spacing=10,
                            controls=[
                                ft.Text("Иконка сервера (64x64 PNG)", size=16, weight=ft.FontWeight.BOLD),
                                ft.Row(
                                    [
                                        self.icon_preview,
                                        self.icon_placeholder,
                                        ft.FilledTonalButton("Загрузить иконку", icon=ft.Icons.IMAGE, on_click=self._pick_icon),
                                        ft.OutlinedButton("Удалить", on_click=self._remove_icon),
                                    ],
                                    spacing=12,
                                ),
                            ],
                        ),
                    )
                ),
                ft.Card(
                    content=ft.Container(
                        padding=16,
                        content=ft.Column(
                            spacing=10,
                            controls=[
                                ft.Text("MOTD и Ресурс-пак", size=16, weight=ft.FontWeight.BOLD),
                                self.motd_tf,
                                self.rp_sw,
                                self.rp_url_tf,
                                self.rp_hash_tf,
                                ft.Row(
                                    wrap=True,
                                    spacing=8,
                                    controls=[
                                        ft.FilledButton("Сохранить", icon=ft.Icons.SAVE, on_click=self._save_appearance),
                                        ft.FilledTonalButton("Применить к серверу", on_click=self._apply_appearance),
                                        ft.OutlinedButton(
                                            "Синхронизировать с server.properties",
                                            icon=ft.Icons.SYNC,
                                            on_click=self._sync_appearance_from_server,
                                        ),
                                    ],
                                ),
                            ],
                        ),
                    )
                ),
            ],
        )

    # ==================== 9. ADVANCED ====================

    def _build_advanced_view(self):
        self.java_args_tf = ft.TextField(
            label="Аргументы запуска Java",
            value=self.backend.config.get("java_args", "-Xmx2G -Xms1G -XX:+UseG1GC -Dfile.encoding=UTF-8"),
            multiline=True,
            min_lines=3,
        )
        self.cf_settings_key_tf = ft.TextField(
            label="CurseForge API Key (x-api-key)",
            value=self.backend.config.get("curseforge_api_key", ""),
            password=True,
            can_reveal_password=True,
        )

        return ft.Column(
            scroll=ft.ScrollMode.AUTO,
            spacing=12,
            controls=[
                ft.Card(
                    content=ft.Container(
                        padding=16,
                        content=ft.Column(
                            spacing=10,
                            controls=[
                                ft.Text("Инструменты", size=16, weight=ft.FontWeight.BOLD),
                                ft.Row(
                                    wrap=True,
                                    spacing=8,
                                    controls=[
                                        ft.FilledTonalButton("Проверить Java", icon=ft.Icons.COFFEE, on_click=self._check_java),
                                        ft.OutlinedButton("Очистить кэш", icon=ft.Icons.CLEANING_SERVICES, on_click=self._clear_cache),
                                        ft.OutlinedButton("Статистика", icon=ft.Icons.ANALYTICS, on_click=self._show_stats),
                                    ],
                                ),
                            ],
                        ),
                    )
                ),
                ft.Card(
                    content=ft.Container(
                        padding=16,
                        content=ft.Column(
                            spacing=10,
                            controls=[
                                ft.Text("Java и API-ключи", size=16, weight=ft.FontWeight.BOLD),
                                self.java_args_tf,
                                self.cf_settings_key_tf,
                                ft.FilledButton("Сохранить", icon=ft.Icons.SAVE, on_click=self._save_advanced),
                            ],
                        ),
                    )
                ),
            ],
        )

    # ==================== 10. TELEGRAM WATCHDOG ====================

    def _build_telegram_view(self):
        cfg = self.backend.config
        self.tg_status_text = ft.Text(
            f"Статус: {self.tg_watchdog.status_text}",
            size=13,
            color=ft.Colors.AMBER_300,
        )
        self.tg_enabled_sw = ft.Switch(
            label="Включить Watchdog-бота",
            value=bool(cfg.get("tg_enabled", False)),
        )
        self.tg_token_tf = ft.TextField(
            label="Bot Token (от @BotFather)",
            value=str(cfg.get("tg_bot_token", "")),
            password=True,
            can_reveal_password=True,
        )
        self.tg_chat_tf = ft.TextField(
            label="ID группы / чата (например: -1001234567890)",
            value=str(cfg.get("tg_chat_id", "")),
        )
        self.tg_prem_sw = ft.Switch(
            label="Премиум-эмодзи (<tg-emoji>)",
            value=bool(cfg.get("tg_use_premium_emoji", True)),
        )
        self.tg_proxy_cb = ft.Checkbox(
            label="Использовать proxy",
            value=bool(cfg.get("tg_use_proxy", False)),
            on_change=self._on_tg_proxy_toggle,
        )
        self.tg_proxy_tf = ft.TextField(
            label="HTTP Proxy (например: http://127.0.0.1:8080 или http://user:pass@ip:port)",
            value=str(cfg.get("tg_http_proxy", "")),
            visible=bool(cfg.get("tg_use_proxy", False)),
        )

        return ft.Column(
            scroll=ft.ScrollMode.AUTO,
            spacing=12,
            controls=[
                ft.Card(
                    content=ft.Container(
                        padding=16,
                        content=ft.Column(
                            spacing=12,
                            controls=[
                                ft.Row(
                                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                    controls=[
                                        ft.Row(
                                            spacing=8,
                                            controls=[
                                                ft.Icon(ft.Icons.SEND, color=ft.Colors.LIGHT_BLUE_300),
                                                ft.Text("Telegram Watchdog Бот", size=16, weight=ft.FontWeight.BOLD),
                                            ],
                                        ),
                                        self.tg_status_text,
                                    ],
                                ),
                                self.tg_enabled_sw,
                                self.tg_token_tf,
                                self.tg_chat_tf,
                                self.tg_prem_sw,
                                self.tg_proxy_cb,
                                self.tg_proxy_tf,
                                ft.Row(
                                    spacing=10,
                                    controls=[
                                        ft.FilledButton(
                                            "Сохранить и применить",
                                            icon=ft.Icons.SAVE,
                                            on_click=self._save_telegram_settings,
                                        ),
                                        ft.OutlinedButton(
                                            "Отправить тест",
                                            icon=ft.Icons.MARK_CHAT_READ,
                                            on_click=self._test_telegram_msg,
                                        ),
                                    ],
                                ),
                                ft.Divider(height=1),
                                ft.Text("Команды бота в группе:", size=13, weight=ft.FontWeight.W_600),
                                ft.Text(
                                    "/status — текущее состояние сервера и онлайн\n"
                                    "/players — список игроков онлайн\n"
                                    "Автоматически: запуск, остановка, перезагрузка и краш сервера.",
                                    size=12,
                                    color=ft.Colors.GREY_400,
                                ),
                            ],
                        ),
                    )
                )
            ],
        )

    def _on_tg_proxy_toggle(self, _e):
        self.tg_proxy_tf.visible = bool(self.tg_proxy_cb.value)
        self.page.update()

    def _on_tg_status_change(self, text: str):
        if hasattr(self, "tg_status_text"):
            self.tg_status_text.value = f"Статус: {text}"
            try:
                self.page.update()
            except Exception:
                pass

    def _save_telegram_settings(self, _e):
        cfg = self.backend.config
        cfg["tg_enabled"] = bool(self.tg_enabled_sw.value)
        cfg["tg_bot_token"] = (self.tg_token_tf.value or "").strip()
        cfg["tg_chat_id"] = (self.tg_chat_tf.value or "").strip()
        cfg["tg_use_premium_emoji"] = bool(self.tg_prem_sw.value)
        cfg["tg_use_proxy"] = bool(self.tg_proxy_cb.value)
        cfg["tg_http_proxy"] = (self.tg_proxy_tf.value or "").strip()
        self.store.save_config()
        self.tg_watchdog.start()
        self.notify("Настройки Telegram-бота сохранены!")

    def _test_telegram_msg(self, _e):
        self._save_telegram_settings(None)
        ok, msg = self.tg_watchdog.send_message(self.tg_watchdog.format_status_message())
        self.notify("Тестовое сообщение отправлено!" if ok else f"Ошибка Telegram: {msg}", error=not ok)

    # ==================== SYNC & ACTIONS ====================

    def _sync_initial_state(self):
        self._update_versions_dropdown(prefer_saved=True)
        self.refresh_worlds()
        self.refresh_installed_addons()
        threading.Thread(target=self._load_velocity_versions_bg, daemon=True).start()
        self.tg_watchdog.start()

    def _load_velocity_versions_bg(self):
        versions = self.velocity.fetch_versions()
        if versions and hasattr(self, "vel_version_dd"):
            self.vel_version_dd.options = [ft.dropdown.Option(v) for v in versions]
            if self.vel_version_dd.value not in versions:
                self.vel_version_dd.value = versions[0]
            try:
                self.page.update()
            except Exception:
                pass

    def _jump_to_tab(self, idx: int):
        self.rail.selected_index = idx
        self.content_holder.content = self.views[idx]
        self.page.update()

    def _update_versions_dropdown(self, prefer_saved: bool = False):
        versions = self.store.get_versions_for_core(self._core())
        if versions:
            self.version_dd.options = [ft.dropdown.Option(v) for v in versions]
            saved_ver = self.backend.config.get("selected_version", "")
            if prefer_saved and saved_ver in versions:
                self.version_dd.value = saved_ver
            elif self.version_dd.value not in versions:
                self.version_dd.value = versions[0]
        else:
            self.version_dd.options = [ft.dropdown.Option("Нет доступных версий")]
            self.version_dd.value = "Нет доступных версий"

    def _on_core_changed(self, _e):
        self._update_versions_dropdown()
        self.backend.config["selected_core"] = self._core()
        self.backend.config["selected_version"] = self._version()
        self.store.save_config()
        self.refresh_worlds()
        self.refresh_installed_addons()
        self.page.update()

    def _on_version_changed(self, _e):
        self.backend.config["selected_version"] = self._version()
        self.store.save_config()
        self.refresh_worlds()
        self.refresh_installed_addons()
        self.page.update()

    def _set_status(self, text: str, color, power_state: str = "stopped"):
        self.status_badge.bgcolor = color
        self.status_badge.content.value = text
        if power_state == "running":
            self.start_stop_btn.text = "Стоп"
            self.start_stop_btn.icon = ft.Icons.STOP
            self.start_stop_btn.disabled = False
            self.start_stop_btn.style = ft.ButtonStyle(bgcolor=ft.Colors.RED_700, color=ft.Colors.WHITE)
        elif power_state == "stopping":
            self.start_stop_btn.text = "Остановка..."
            self.start_stop_btn.icon = ft.Icons.HOURGLASS_BOTTOM
            self.start_stop_btn.disabled = True
            self.start_stop_btn.style = ft.ButtonStyle(bgcolor=ft.Colors.AMBER_800, color=ft.Colors.WHITE)
        else:
            self.start_stop_btn.text = "Запуск"
            self.start_stop_btn.icon = ft.Icons.PLAY_ARROW
            self.start_stop_btn.disabled = False
            self.start_stop_btn.style = ft.ButtonStyle(bgcolor=ft.Colors.GREEN_700, color=ft.Colors.WHITE)
        self.page.update()

    def _toggle_server(self, _e):
        if self.backend.is_server_running():
            self._stop_server(_e)
        else:
            self._start_server(_e)

    def _append_console(self, line: str):
        self.console_buffer.append(line)
        if len(self.console_buffer) > 1000:
            self.console_buffer = self.console_buffer[-1000:]
        self.console_field.value = "\n".join(self.console_buffer)
        self.page.update()

    def _copy_all_console(self, _e):
        text = self.console_field.value or ""
        if not text.strip():
            self.notify("Консоль пуста!", error=True)
            return
        self.page.set_clipboard(text)
        self.notify("Все логи консоли скопированы в буфер обмена!")

    def _copy_last_run_logs(self, _e):
        text = self.backend.get_last_run_logs(self._version())
        if not text.strip():
            self.notify("Логи последнего запуска не найдены!", error=True)
            return
        self.page.set_clipboard(text)
        self.notify("Логи последнего запуска скопированы в буфер обмена!")

    def _clear_console(self, _e):
        self.console_buffer.clear()
        self.console_field.value = ""
        self.page.update()

    def _start_server(self, _e):
        def _on_exit(crashed: bool):
            if self.backend.server_state == "restarting":
                return
            self._set_status("Крашнулся" if crashed else "Остановлен", ft.Colors.RED_900, "stopped")
            self._render_players([])
            self.tg_watchdog.notify_state("crashed" if crashed else "stopped")

        def _on_ready():
            self.tg_watchdog.notify_state("started")

        def _on_players_changed():
            self._render_players(self.backend.get_online_players(self._version()))

        ok, msg = self.backend.start_server(
            self._version(),
            self._core(),
            on_line=self._append_console,
            on_exit=_on_exit,
            on_ready=_on_ready,
            on_players_changed=_on_players_changed,
        )
        if ok:
            self._set_status("Запущен", ft.Colors.GREEN_800, "running")
            self.notify(msg)
        else:
            self.notify(msg, error=True)

    def _stop_server(self, _e):
        if not self.backend.is_server_running():
            self.notify("Сервер не запущен!", error=True)
            return
        self._set_status("Останавливается...", ft.Colors.AMBER_800, "stopping")
        self.backend.stop_server(
            on_done=lambda: self._set_status("Остановлен", ft.Colors.RED_900, "stopped")
        )

    def _restart_server(self, _e):
        if self.backend.is_server_running():
            self.backend.server_state = "restarting"
            self.tg_watchdog.notify_state("restarting")
            self._set_status("Перезапуск...", ft.Colors.AMBER_800, "stopping")

            def _after_stop():
                time.sleep(1)
                self._start_server(None)

            self.backend.stop_server(on_done=_after_stop)
        else:
            self._start_server(None)

    def _send_console_cmd(self, _e):
        cmd = (self.cmd_input.value or "").strip()
        if not cmd:
            return
        if self.backend.send_command(cmd):
            self._append_console(f"> {cmd}")
            self.cmd_input.value = ""
            self.page.update()
        else:
            self.notify("Сервер не запущен!", error=True)

    def _save_basic_settings(self, _e):
        try:
            cfg = self.backend.config
            cfg["selected_core"] = self._core()
            cfg["selected_version"] = self._version()
            cfg["max_players"] = int(self.max_players_tf.value)
            cfg["server_port"] = int(self.port_tf.value)
            cfg["difficulty"] = self.diff_dd.value
            cfg["gamemode"] = self.gm_dd.value
            cfg["view_distance"] = int(self.view_dist_tf.value)
            cfg["online_mode"] = bool(self.online_mode_sw.value)
            self.store.save_config()

            for v_dir in os.listdir(self.backend.servers_dir):
                props = os.path.join(self.backend.servers_dir, v_dir, "server.properties")
                if os.path.exists(props):
                    self.backend.update_properties_file(
                        props,
                        {
                            "max-players": str(cfg["max_players"]),
                            "server-port": str(cfg["server_port"]),
                            "difficulty": str(cfg["difficulty"]),
                            "gamemode": str(cfg["gamemode"]),
                            "view-distance": str(cfg["view_distance"]),
                            "online-mode": "true" if cfg["online_mode"] else "false",
                        },
                    )
            if self.backend.is_server_running():
                self.backend.send_command(f"difficulty {cfg['difficulty']}")
                self.backend.send_command(f"defaultgamemode {cfg['gamemode']}")
            self.addr_badge.content.value = f"IP: {cfg['server_ip']}:{cfg['server_port']}"
            self.net_port_tf.value = str(cfg["server_port"])
            self.page.update()
            self.notify("Основные настройки сохранены!")
        except ValueError:
            self.notify("Проверьте корректность числовых полей!", error=True)

    def _render_players(self, players: list[tuple[str, bool]]):
        self._last_players = players
        self.players_list.controls.clear()
        if not players:
            self.players_list.controls.append(ft.Text("Нет игроков онлайн", color=ft.Colors.GREY_400))
        else:
            for name, is_op in players:
                label = f"⭐ {name} [OP]" if is_op else name
                self.players_list.controls.append(
                    ft.ListTile(
                        title=ft.Text(label),
                        selected=self.selected_player == name,
                        on_click=lambda _ev, n=name: self._select_player(n),
                    )
                )
        self.page.update()

    def _refresh_players(self, _e):
        if not self.backend.is_server_running():
            self.players_list.controls.clear()
            self.players_list.controls.append(ft.Text("Сервер не запущен", color=ft.Colors.GREY_400))
            self.page.update()
            return
        # Сразу показываем актуальный live-список (по событиям входа/выхода)
        self._render_players(self.backend.get_online_players(self._version()))
        # И дополнительно запрашиваем minecraft:list для сверки
        self.backend.send_command("minecraft:list")

        def _delayed():
            time.sleep(0.7)
            players = self.backend.parse_players_from_console(self._version())
            self._render_players(players)

        threading.Thread(target=_delayed, daemon=True).start()

    def _select_player(self, name: str):
        self.selected_player = name
        self._render_players(getattr(self, "_last_players", []))

    def _player_cmd(self, action: str):
        if not self.backend.is_server_running():
            self.notify("Сервер должен быть запущен!", error=True)
            return
        if not self.selected_player:
            self.notify("Выберите игрока из списка!", error=True)
            return
        self.backend.send_command(f"{action} {self.selected_player}")
        self.notify(f"Команда {action} отправлена для {self.selected_player}")

    def _open_dir(self, path: str):
        if not self.backend.open_folder(path):
            self.notify("Папка не найдена!", error=True)

    def _open_addons_folder(self, _e):
        d = self.backend.get_target_addon_dir(self._version(), self._core())
        self._open_dir(d or "")

    # ==================== WORLDS ACTIONS ====================

    def refresh_worlds(self):
        self.worlds_list.controls.clear()
        active_world = self.backend.config.get("level_name", "world")
        self.active_world_badge.content.value = f"Активный: {active_world}"
        worlds = self.backend.list_worlds(self._version())
        if not worlds:
            self.worlds_list.controls.append(ft.Text("Нет созданных миров", color=ft.Colors.GREY_400))
        else:
            for w in worlds:
                is_sel = self.selected_world == w
                is_active = (w == active_world)
                badge = (
                    ft.Container(
                        bgcolor=ft.Colors.GREEN_700,
                        padding=ft.padding.symmetric(horizontal=8, vertical=2),
                        border_radius=10,
                        content=ft.Text("АКТИВНЫЙ", size=10, weight=ft.FontWeight.BOLD),
                    )
                    if is_active
                    else None
                )
                self.worlds_list.controls.append(
                    ft.ListTile(
                        leading=ft.Icon(
                            ft.Icons.STAR if is_active else ft.Icons.PUBLIC,
                            color=ft.Colors.AMBER_400 if is_active else (ft.Colors.GREEN_300 if is_sel else None),
                        ),
                        title=ft.Text(w, weight=ft.FontWeight.BOLD if (is_active or is_sel) else None),
                        trailing=badge,
                        selected=is_sel,
                        on_click=lambda _e, name=w: self._select_world(name),
                    )
                )
        self.page.update()

    def _select_world(self, name: str):
        self.selected_world = name
        self.world_info_text.value = self.backend.get_world_summary(self._version(), name)
        self.refresh_worlds()

    def _open_world_creator(self, _e):
        ver = self._version()
        if not ver or ver == "Нет доступных версий":
            self.notify("Сначала выберите версию Minecraft!", error=True)
            return

        def _after_create(w_name: str, activate: bool):
            self.selected_world = w_name
            self.refresh_worlds()
            if activate:
                ok, msg = self.backend.set_as_main_world(ver, w_name)
                self._sync_config_fields()
                self.notify(msg, error=not ok)
            else:
                self.notify(f"Мир '{w_name}' создан!")

        open_create_world_dialog(self.page, self.backend, ver, _after_create)

    def _sync_config_fields(self):
        cfg = self.backend.config
        self.diff_dd.value = cfg["difficulty"]
        self.gm_dd.value = cfg["gamemode"]
        self.page.update()

    def _activate_selected_world(self, _e):
        if not self.selected_world:
            self.notify("Выберите мир из списка!", error=True)
            return
        ok, msg = self.backend.set_as_main_world(self._version(), self.selected_world)
        self._sync_config_fields()
        self.refresh_worlds()
        self.notify(msg, error=not ok)

    def _backup_selected_world(self, _e):
        if not self.selected_world:
            self.notify("Выберите мир из списка!", error=True)
            return
        try:
            self.backend.backup_world(self._version(), self.selected_world)
            self.notify(f"Бэкап мира '{self.selected_world}' создан!")
        except Exception as ex:
            self.notify(f"Ошибка бэкапа: {ex}", error=True)

    def _delete_selected_world(self, _e):
        if not self.selected_world:
            self.notify("Выберите мир из списка!", error=True)
            return
        ok, msg = self.backend.delete_world(self._version(), self.selected_world)
        if ok:
            self.selected_world = None
            self.world_info_text.value = "Выберите мир из списка слева"
            self.refresh_worlds()
        self.notify(msg, error=not ok)

    def _import_world_zip(self, _e):
        self.picker_action = "import_zip"
        self.file_picker.pick_files(dialog_title="Выберите ZIP архив мира", allowed_extensions=["zip"])

    def _export_world_zip(self, _e):
        if not self.selected_world:
            self.notify("Выберите мир из списка!", error=True)
            return
        self.picker_action = "export_zip"
        self.file_picker.save_file(dialog_title="Сохранить мир как ZIP", file_name=f"{self.selected_world}.zip")

    # ==================== ADDONS ACTIONS ====================

    def _addon_filepath(self, kind: str, fname: str) -> str:
        folder = "mods" if kind == "Мод" else "plugins"
        return os.path.join(self.backend.servers_dir, self._version(), folder, fname)

    def refresh_installed_addons(self):
        self.installed_addons_list.controls.clear()
        items = self.backend.list_plugins_and_mods(self._version())
        if not items:
            self.installed_addons_list.controls.append(
                ft.Text("Нет установленных плагинов или модов", color=ft.Colors.GREY_400)
            )
            self.update_all_addons_btn.visible = False
        else:
            has_updates = False
            for kind, fname in items:
                upd = self._addon_updates.get((kind, fname))
                trailing_controls = []
                if upd is not None:
                    has_updates = True
                    trailing_controls.append(
                        ft.FilledTonalButton(
                            f"Обновить → {upd.version_number}",
                            icon=ft.Icons.SYSTEM_UPDATE_ALT,
                            on_click=lambda _e, k=kind, f=fname, u=upd: self._install_addon_replacement(k, f, u),
                        )
                    )
                trailing_controls.extend([
                    ft.IconButton(
                        icon=ft.Icons.HISTORY,
                        tooltip="Сменить версию",
                        on_click=lambda _e, k=kind, f=fname: self._open_installed_version_picker(k, f),
                    ),
                    ft.IconButton(
                        icon=ft.Icons.DELETE_OUTLINE,
                        tooltip="Удалить",
                        on_click=lambda _e, k=kind, f=fname: self._delete_addon(k, f),
                    ),
                ])
                self.installed_addons_list.controls.append(
                    ft.ListTile(
                        leading=ft.Container(
                            content=ft.Text(kind, size=10, weight=ft.FontWeight.BOLD),
                            bgcolor=ft.Colors.BLUE_800 if kind == "Плагин" else ft.Colors.PURPLE_800,
                            padding=ft.padding.symmetric(horizontal=6, vertical=2),
                            border_radius=4,
                        ),
                        title=ft.Text(fname),
                        trailing=ft.Row(tight=True, spacing=4, controls=trailing_controls),
                    )
                )
            self.update_all_addons_btn.visible = has_updates
        self.page.update()

    def _check_addon_updates(self, _e):
        items = self.backend.list_plugins_and_mods(self._version())
        if not items:
            self.notify("Нет установленных плагинов/модов!", error=True)
            return

        self.addons_update_ring.visible = True
        self.addons_update_status.value = "Проверка обновлений на Modrinth..."
        self.page.update()

        ver = self._version()
        core_info = self.store.server_cores.get(self._core(), {})
        loader = core_info.get("loader")

        def _worker():
            try:
                hash_to_item: dict[str, tuple[str, str]] = {}
                for kind, fname in items:
                    path = self._addon_filepath(kind, fname)
                    if os.path.exists(path):
                        sha1 = self.mod_service.compute_sha1(path)
                        hash_to_item[sha1] = (kind, fname)

                raw_updates = self.mod_service.check_modrinth_updates(
                    list(hash_to_item.keys()),
                    mc_version=ver if ver and ver != "Нет доступных версий" else None,
                    loader=loader,
                )
                self._addon_updates.clear()
                for sha1, ver_obj in raw_updates.items():
                    key = hash_to_item.get(sha1)
                    if key and ver_obj.filename != key[1]:
                        self._addon_updates[key] = ver_obj

                cnt = len(self._addon_updates)
                self.addons_update_status.value = (
                    f"Найдено обновлений: {cnt}" if cnt else "Все распознанные файлы актуальны"
                )
            except Exception as ex:
                self.addons_update_status.value = f"Ошибка проверки: {ex}"
            finally:
                self.addons_update_ring.visible = False
                self.refresh_installed_addons()

        threading.Thread(target=_worker, daemon=True).start()

    def _install_addon_replacement(self, kind: str, old_fname: str, ver_obj):
        if self.backend.is_server_running():
            self.notify("Сначала остановите сервер, иначе Windows заблокирует удаление старого JAR!", error=True)
            return
        if not ver_obj.download_url:
            self.notify("Прямая ссылка на скачивание недоступна!", error=True)
            return
        old_path = self._addon_filepath(kind, old_fname)
        dest_dir = os.path.dirname(old_path)

        self.addons_update_ring.visible = True
        self.addons_update_status.value = f"Обновление {old_fname} → {ver_obj.filename}..."
        self.page.update()

        def _worker():
            try:
                new_path = self.mod_service.download_file(ver_obj.download_url, dest_dir, ver_obj.filename)
                if os.path.exists(old_path) and os.path.abspath(old_path) != os.path.abspath(new_path):
                    os.remove(old_path)
                self._addon_updates.pop((kind, old_fname), None)
                self.addons_update_status.value = f"✓ Обновлено: {ver_obj.filename}"
                self.notify(f"Обновлено: {ver_obj.filename}")
            except Exception as ex:
                self.addons_update_status.value = f"Ошибка обновления: {ex}"
                self.notify(f"Ошибка обновления: {ex}", error=True)
            finally:
                self.addons_update_ring.visible = False
                self.refresh_installed_addons()

        threading.Thread(target=_worker, daemon=True).start()

    def _update_all_addons(self, _e):
        if self.backend.is_server_running():
            self.notify("Сначала остановите сервер, иначе Windows заблокирует удаление старых JAR!", error=True)
            return
        if not self._addon_updates:
            return
        from concurrent.futures import ThreadPoolExecutor, as_completed

        pending = list(self._addon_updates.items())
        total = len(pending)
        self.update_all_addons_btn.disabled = True
        self.addons_update_ring.visible = True
        self.addons_update_status.value = f"Обновление 0/{total}..."
        self.page.update()

        def _download_one(item):
            (kind, old_fname), ver_obj = item
            if not ver_obj.download_url:
                return (kind, old_fname), False
            old_path = self._addon_filepath(kind, old_fname)
            dest_dir = os.path.dirname(old_path)
            new_path = self.mod_service.download_file(ver_obj.download_url, dest_dir, ver_obj.filename)
            if os.path.exists(old_path) and os.path.abspath(old_path) != os.path.abspath(new_path):
                os.remove(old_path)
            return (kind, old_fname), True

        def _worker():
            ok_cnt = 0
            err_cnt = 0
            last_err = ""
            done_cnt = 0
            try:
                with ThreadPoolExecutor(max_workers=3) as pool:
                    futures = {pool.submit(_download_one, it): it for it in pending}
                    for fut in as_completed(futures):
                        done_cnt += 1
                        key = futures[fut][0]
                        try:
                            _, success = fut.result()
                            if success:
                                ok_cnt += 1
                                self._addon_updates.pop(key, None)
                        except Exception as ex:
                            err_cnt += 1
                            last_err = str(ex)
                        self.addons_update_status.value = f"Обновление {done_cnt}/{total} (успешно: {ok_cnt}, ошибок: {err_cnt})..."
                        self.refresh_installed_addons()
            finally:
                self.addons_update_ring.visible = False
                self.update_all_addons_btn.disabled = False
                if err_cnt:
                    self.addons_update_status.value = f"Обновлено: {ok_cnt}/{total}, ошибок: {err_cnt} ({last_err[:60]})"
                else:
                    self.addons_update_status.value = f"✓ Обновлено файлов: {ok_cnt} из {total}"
                self.refresh_installed_addons()
                self.notify(f"Обновлено: {ok_cnt} из {total}" + (f" (ошибок: {err_cnt})" if err_cnt else ""), error=bool(err_cnt and ok_cnt == 0))

        threading.Thread(target=_worker, daemon=True).start()

    def _open_installed_version_picker(self, kind: str, fname: str):
        if self.backend.is_server_running():
            self.notify("Сначала остановите сервер для смены версии плагина!", error=True)
            return
        jar_path = self._addon_filepath(kind, fname)
        p_type = "mod" if kind == "Мод" else "plugin"
        mc_ver = self._version()
        core_info = self.store.server_cores.get(self._core(), {})
        loader = core_info.get("loader")

        versions_col = ft.Column(
            scroll=ft.ScrollMode.AUTO,
            spacing=6,
            controls=[ft.Row([ft.ProgressRing(width=20, height=20), ft.Text("Поиск проекта и версий на Modrinth...")])],
        )
        progress_bar = ft.ProgressBar(value=0, visible=False)
        status_lbl = ft.Text(f"Текущий файл: {fname}", size=12, color=ft.Colors.GREY_400)

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(f"Смена версии: {fname}", weight=ft.FontWeight.BOLD),
            content=ft.Container(
                width=580,
                height=420,
                content=ft.Column(
                    spacing=8,
                    controls=[
                        status_lbl,
                        progress_bar,
                        ft.Divider(height=1),
                        ft.Container(expand=True, content=versions_col),
                    ],
                ),
            ),
            actions=[ft.TextButton("Закрыть", on_click=lambda _e: self.page.close(dialog))],
        )
        self.page.open(dialog)

        def _switch_to(ver_obj):
            if not ver_obj.download_url:
                status_lbl.value = "Прямая ссылка недоступна!"
                self.page.update()
                return
            progress_bar.visible = True
            progress_bar.value = 0
            status_lbl.value = f"Скачивание {ver_obj.filename}..."
            self.page.update()

            def _dl():
                try:
                    dest_dir = os.path.dirname(jar_path)
                    new_path = self.mod_service.download_file(
                        ver_obj.download_url,
                        dest_dir,
                        ver_obj.filename,
                        lambda p: (setattr(progress_bar, "value", p), self.page.update()),
                    )
                    if os.path.exists(jar_path) and os.path.abspath(jar_path) != os.path.abspath(new_path):
                        os.remove(jar_path)
                    self._addon_updates.pop((kind, fname), None)
                    self.page.close(dialog)
                    self.refresh_installed_addons()
                    self.notify(f"Версия изменена на {ver_obj.filename}")
                except Exception as ex:
                    status_lbl.value = f"Ошибка: {ex}"
                    progress_bar.visible = False
                    self.page.update()

            threading.Thread(target=_dl, daemon=True).start()

        def _fetch():
            try:
                proj_id, cur_ver_id, title = self.mod_service.resolve_modrinth_project_for_jar(jar_path, p_type)
                if not proj_id:
                    versions_col.controls.clear()
                    versions_col.controls.append(
                        ft.Text("Проект не найден на Modrinth.", color=ft.Colors.ORANGE_300)
                    )
                    self.page.update()
                    return

                status_lbl.value = f"Проект: {title} • Текущий файл: {fname}"
                vers = self.mod_service.get_modrinth_versions(
                    proj_id,
                    mc_ver if mc_ver and mc_ver != "Нет доступных версий" else None,
                    loader,
                )
                versions_col.controls.clear()
                if not vers:
                    versions_col.controls.append(ft.Text("Версии не найдены.", color=ft.Colors.GREY_400))
                else:
                    for v in vers[:30]:
                        is_cur = (cur_ver_id and v.version_id == cur_ver_id) or (v.filename == fname)
                        versions_col.controls.append(
                            ft.Container(
                                padding=8,
                                border_radius=6,
                                bgcolor=ft.Colors.with_opacity(0.12 if is_cur else 0.06, ft.Colors.GREEN if is_cur else ft.Colors.WHITE),
                                content=ft.Row(
                                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                    controls=[
                                        ft.Column(
                                            expand=True,
                                            spacing=2,
                                            controls=[
                                                ft.Row(
                                                    spacing=6,
                                                    controls=[
                                                        ft.Text(v.name, weight=ft.FontWeight.W_600, size=13),
                                                        *(
                                                            [ft.Container(
                                                                content=ft.Text("Текущая", size=10, weight=ft.FontWeight.BOLD),
                                                                bgcolor=ft.Colors.GREEN_700,
                                                                padding=ft.padding.symmetric(horizontal=5, vertical=1),
                                                                border_radius=4,
                                                            )]
                                                            if is_cur
                                                            else []
                                                        ),
                                                    ],
                                                ),
                                                ft.Text(
                                                    f"{v.filename} • MC: {', '.join(v.game_versions[:4]) or 'Любая'}",
                                                    size=11,
                                                    color=ft.Colors.GREY_400,
                                                ),
                                            ],
                                        ),
                                        ft.FilledTonalButton(
                                            "Установить",
                                            disabled=is_cur,
                                            on_click=lambda _e, vo=v: _switch_to(vo),
                                        ),
                                    ],
                                ),
                            )
                        )
            except Exception as ex:
                versions_col.controls.clear()
                versions_col.controls.append(ft.Text(f"Ошибка: {ex}", color=ft.Colors.RED_300))
            self.page.update()

        threading.Thread(target=_fetch, daemon=True).start()

    def _delete_addon(self, kind: str, fname: str):
        if self.backend.delete_plugin_or_mod(self._version(), kind, fname):
            self.refresh_installed_addons()
            self.notify(f"Удалено: {fname}")

    def _pick_addon_jars(self, _e):
        self.picker_action = "upload_addon"
        self.file_picker.pick_files(
            dialog_title="Выберите JAR файлы",
            allowed_extensions=["jar"],
            allow_multiple=True,
        )

    def _handle_upload_addons(self, paths: list[str]):
        target_dir = self.backend.get_target_addon_dir(self._version(), self._core())
        if not target_dir:
            self.notify("Выбранное ядро не поддерживает плагины/моды!", error=True)
            return
        os.makedirs(target_dir, exist_ok=True)
        count = 0
        for p in paths:
            try:
                shutil.copy2(p, os.path.join(target_dir, os.path.basename(p)))
                count += 1
            except Exception:
                pass
        self.refresh_installed_addons()
        self.notify(f"Загружено файлов: {count}")

    # ==================== PROPERTIES & GAMERULES ====================

    def load_server_properties_editor(self):
        props = os.path.join(self.backend.servers_dir, self._version(), "server.properties")
        if os.path.exists(props):
            with open(props, 'r', encoding='utf-8') as f:
                self.props_editor.value = f.read()
        else:
            self.props_editor.value = "# Файл server.properties не найден\n# Сначала установите сервер"
        self.page.update()

    def _save_server_properties_editor(self, _e):
        props = os.path.join(self.backend.servers_dir, self._version(), "server.properties")
        os.makedirs(os.path.dirname(props), exist_ok=True)
        with open(props, 'w', encoding='utf-8') as f:
            f.write((self.props_editor.value or "").strip() + "\n")
        self.notify("server.properties сохранён!")

    def _save_gamerules(self, _e):
        gr = {}
        for k, sw in self.gr_switches.items():
            gr[k] = bool(sw.value)
        for k, tf in self.gr_nums.items():
            try:
                gr[k] = int(tf.value)
            except ValueError:
                pass
        self.backend.config["game_rules"] = gr
        self.store.save_config()
        self.notify("Правила игры сохранены в конфиг!")

    def _reset_gamerules(self, _e):
        for k, sw in self.gr_switches.items():
            sw.value = self.gr_bool_defaults.get(k, True)
        for k, tf in self.gr_nums.items():
            tf.value = self.gr_num_defaults.get(k, "0")
        self.page.update()
        self.notify("Правила игры сброшены к значениям по умолчанию!")

    def _apply_gamerules(self, _e):
        if not self.backend.is_server_running():
            self.notify("Сервер должен быть запущен!", error=True)
            return
        self._save_gamerules(None)
        for k, sw in self.gr_switches.items():
            self.backend.send_command(f"gamerule {k} {'true' if sw.value else 'false'}")
        for k, tf in self.gr_nums.items():
            if (tf.value or "").strip():
                self.backend.send_command(f"gamerule {k} {tf.value.strip()}")
        self.notify("Все правила игры применены к работающему серверу!")

    # ==================== NETWORK & INSTALL ====================

    def _set_ip(self, ip: str):
        self.backend.config["server_ip"] = ip
        self.net_ip_text.value = f"Текущий IP: {ip}"
        self.addr_badge.content.value = f"IP: {ip}:{self.backend.config['server_port']}"
        self.page.update()

    def _set_external_ip(self, _e):
        ip = self.backend.get_external_ip()
        if ip:
            self._set_ip(ip)
            self.notify(f"Внешний IP: {ip}")
        else:
            self.notify("Не удалось определить внешний IP", error=True)

    def _check_port(self, _e):
        try:
            port = int(self.net_port_tf.value)
            if self.backend.is_port_in_use(port):
                free = self.backend.find_free_port()
                self.notify(f"Порт {port} занят! Свободный порт: {free}", error=True)
            else:
                self.notify(f"Порт {port} свободен!")
        except ValueError:
            self.notify("Порт должен быть числом!", error=True)

    def _save_network(self, _e):
        try:
            port = int(self.net_port_tf.value)
            self.backend.config["server_port"] = port
            self.store.save_config()
            self.port_tf.value = str(port)
            self.addr_badge.content.value = f"IP: {self.backend.config['server_ip']}:{port}"
            for v_dir in os.listdir(self.backend.servers_dir):
                s_dir = os.path.join(self.backend.servers_dir, v_dir)
                if os.path.isdir(s_dir):
                    self.backend.update_server_ip_in_properties(s_dir)
                    self.backend.update_properties_file(
                        os.path.join(s_dir, "server.properties"), {"server-port": str(port)}
                    )
            self.page.update()
            self.notify("Сетевые настройки сохранены!")
        except ValueError:
            self.notify("Порт должен быть числом!", error=True)

    def _install_server(self, _e):
        self.install_log.controls.clear()
        self.install_progress.visible = True
        self.install_progress.value = 0
        self.page.update()

        def _on_log(msg: str):
            self.install_log.controls.append(ft.Text(msg, font_family="Consolas", size=12))
            self.page.update()

        def _on_prog(val: float):
            self.install_progress.value = val
            self.page.update()

        def _on_finish(ok: bool, msg: str):
            self.install_progress.visible = False
            self.page.update()
            self.notify(msg, error=not ok)

        self.backend.install_server(self._version(), self._core(), _on_log, _on_prog, _on_finish)

    def _delete_server(self, _e):
        s_dir = os.path.join(self.backend.servers_dir, self._version())
        if not os.path.exists(s_dir):
            self.notify("Сервер для этой версии не установлен.", error=True)
            return
        shutil.rmtree(s_dir)
        self.notify(f"Сервер {self._version()} удалён!")

    # ==================== VELOCITY PROXY ====================

    def _collect_velocity_settings(self) -> dict:
        return {
            "bind": (self.vel_bind_tf.value or "0.0.0.0:25577").strip(),
            "forwarding_mode": self.vel_fwd_dd.value or "modern",
            "online_mode": bool(self.vel_online_sw.value),
            "secret": (self.vel_secret_tf.value or "").strip(),
            "motd": (self.vel_motd_tf.value or "<#09add3>Velocity Proxy Server").strip(),
            "servers": dict(self._vel_servers_map),
            "try_servers": list(self._vel_try_list),
        }

    def _refresh_velocity_servers_ui(self):
        self.vel_servers_col.controls.clear()
        if not self._vel_servers_map:
            self.vel_servers_col.controls.append(
                ft.Text("Нет добавленных серверов в сетке.", size=12, color=ft.Colors.GREY_500)
            )
            return
        for name, addr in self._vel_servers_map.items():
            is_try = name in self._vel_try_list
            self.vel_servers_col.controls.append(
                ft.Container(
                    padding=ft.padding.symmetric(horizontal=10, vertical=6),
                    border_radius=8,
                    bgcolor="#1E2420",
                    content=ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            ft.Row(
                                spacing=8,
                                controls=[
                                    ft.Icon(ft.Icons.DNS, size=16, color=ft.Colors.CYAN_300),
                                    ft.Text(name, weight=ft.FontWeight.BOLD, size=13),
                                    ft.Text(f"-> {addr}", font_family="Consolas", size=13, color=ft.Colors.GREY_300),
                                    ft.Container(
                                        visible=is_try,
                                        padding=ft.padding.symmetric(horizontal=6, vertical=2),
                                        border_radius=6,
                                        bgcolor=ft.Colors.GREEN_900,
                                        content=ft.Text("try", size=11, color=ft.Colors.GREEN_200),
                                    ),
                                ],
                            ),
                            ft.IconButton(
                                icon=ft.Icons.DELETE_OUTLINE,
                                icon_color=ft.Colors.RED_300,
                                tooltip="Удалить из сетки",
                                on_click=lambda _e, srv=name: self._remove_velocity_server(srv),
                            ),
                        ],
                    ),
                )
            )

    def _copy_velocity_secret(self, _e):
        secret = (self.vel_secret_tf.value or "").strip()
        if secret:
            self.page.set_clipboard(secret)
            self.notify("Forwarding Secret скопирован!")

    def _regen_velocity_secret(self, _e):
        self.vel_secret_tf.value = self.velocity._random_secret()
        self.page.update()

    def _save_velocity_settings(self, _e):
        settings = self._collect_velocity_settings()
        self.velocity.save_settings(settings)
        self.vel_secret_tf.value = self.velocity.get_secret()
        self.page.update()
        self.notify("Настройки Velocity (velocity.toml и forwarding.secret) сохранены!")

    def _add_velocity_server(self, _e):
        name = (self.vel_srv_name_tf.value or "").strip()
        addr = (self.vel_srv_addr_tf.value or "").strip().strip("'\"")
        if not name or not addr:
            self.notify("Укажите имя сервера и адрес IP:Порт!", error=True)
            return
        self._vel_servers_map[name] = addr
        if self.vel_srv_try_cb.value and name not in self._vel_try_list:
            self._vel_try_list.append(name)
        elif not self.vel_srv_try_cb.value and name in self._vel_try_list:
            self._vel_try_list.remove(name)
        self.vel_srv_name_tf.value = ""
        self.vel_srv_addr_tf.value = ""
        self.velocity.save_settings(self._collect_velocity_settings())
        self._refresh_velocity_servers_ui()
        self.page.update()
        self.notify(f"Сервер '{name}' добавлен в сетку Velocity!")

    def _remove_velocity_server(self, name: str):
        self._vel_servers_map.pop(name, None)
        if name in self._vel_try_list:
            self._vel_try_list.remove(name)
        self.velocity.save_settings(self._collect_velocity_settings())
        self._refresh_velocity_servers_ui()
        self.page.update()
        self.notify(f"Сервер '{name}' удалён из сетки Velocity.")

    def _link_main_server_to_velocity(self, _e):
        ver = self._version()
        if not ver:
            self.notify("Сначала выберите версию основного сервера!", error=True)
            return
        alias = (self.vel_link_alias_tf.value or "lobby").strip()
        settings = self._collect_velocity_settings()
        ok, msg = self.velocity.link_main_server(ver, alias, settings)
        if ok:
            loaded = self.velocity.load_settings()
            self._vel_servers_map = dict(loaded.get("servers") or {})
            self._vel_try_list = list(loaded.get("try_servers") or [])
            self.vel_secret_tf.value = loaded.get("secret", "")
            self._refresh_velocity_servers_ui()
            if hasattr(self, "prop_controls") and "online-mode" in self.prop_controls:
                self.prop_controls["online-mode"].value = False
            self.page.update()
        self.notify(msg, error=not ok)

    def _install_velocity(self, _e):
        ver = self.vel_version_dd.value or FALLBACK_VELOCITY_VERSIONS[0]
        self.vel_install_progress.visible = True
        self.vel_install_progress.value = 0
        self.vel_install_status.value = f"Установка Velocity {ver}..."
        self.page.update()

        def _on_log(msg: str):
            self.vel_install_status.value = msg
            self.page.update()

        def _on_prog(val: float):
            self.vel_install_progress.value = val
            self.page.update()

        def _on_finish(ok: bool, msg: str):
            self.vel_install_progress.visible = False
            self.vel_install_status.value = msg
            if ok:
                self.vel_installed_text.value = "Установлен (velocity.jar)"
                self.vel_installed_text.color = ft.Colors.GREEN_300
                loaded = self.velocity.load_settings()
                self.vel_secret_tf.value = loaded.get("secret", "")
                self._vel_servers_map = dict(loaded.get("servers") or {})
                self._vel_try_list = list(loaded.get("try_servers") or [])
                self._refresh_velocity_servers_ui()
            self.page.update()
            self.notify(msg, error=not ok)

        self.velocity.install_velocity(ver, _on_log, _on_prog, _on_finish)

    def _set_velocity_status(self, running: bool, stopping: bool = False):
        if stopping:
            self.vel_status_badge.bgcolor = ft.Colors.AMBER_800
            self.vel_status_badge.content.value = "Остановка..."
            self.vel_toggle_btn.text = "Остановка..."
            self.vel_toggle_btn.icon = ft.Icons.HOURGLASS_BOTTOM
            self.vel_toggle_btn.disabled = True
            self.vel_toggle_btn.style = ft.ButtonStyle(bgcolor=ft.Colors.AMBER_800, color=ft.Colors.WHITE)
        elif running:
            self.vel_status_badge.bgcolor = ft.Colors.GREEN_700
            self.vel_status_badge.content.value = "Запущен"
            self.vel_toggle_btn.text = "Стоп Velocity"
            self.vel_toggle_btn.icon = ft.Icons.STOP
            self.vel_toggle_btn.disabled = False
            self.vel_toggle_btn.style = ft.ButtonStyle(bgcolor=ft.Colors.RED_700, color=ft.Colors.WHITE)
        else:
            self.vel_status_badge.bgcolor = ft.Colors.RED_700
            self.vel_status_badge.content.value = "Остановлен"
            self.vel_toggle_btn.text = "Запустить Velocity"
            self.vel_toggle_btn.icon = ft.Icons.PLAY_ARROW
            self.vel_toggle_btn.disabled = False
            self.vel_toggle_btn.style = ft.ButtonStyle(bgcolor=ft.Colors.GREEN_700, color=ft.Colors.WHITE)
        self.page.update()

    def _toggle_velocity(self, _e):
        if self.velocity.is_running():
            self._set_velocity_status(False, stopping=True)
            self.velocity.stop_velocity(lambda: self._set_velocity_status(False))
            self.notify("Остановка Velocity...")
            return

        self.velocity.save_settings(self._collect_velocity_settings())
        self.vel_console_text.value = ""
        self._set_velocity_status(True)

        def _on_log(line: str):
            self.vel_console_text.value = "\n".join(self.velocity.logs[-300:])
            try:
                self.page.update()
            except Exception:
                pass

        def _on_exit(code: int):
            self._set_velocity_status(False)
            self.notify(f"Velocity остановлен (код {code}).")

        ok, msg = self.velocity.start_velocity(_on_log, _on_exit)
        if not ok:
            self._set_velocity_status(False)
            self.notify(msg, error=True)
        else:
            self.notify(msg)

    def _send_velocity_cmd(self, _e):
        cmd = (self.vel_cmd_tf.value or "").strip()
        if not cmd:
            return
        if self.velocity.send_command(cmd):
            self.vel_cmd_tf.value = ""
            self.page.update()
        else:
            self.notify("Velocity не запущен!", error=True)

    # ==================== APPEARANCE & ADVANCED ====================

    def _pick_icon(self, _e):
        self.picker_action = "pick_icon"
        self.file_picker.pick_files(dialog_title="Выберите PNG иконку", allowed_extensions=["png"])

    def _remove_icon(self, _e):
        self.backend.appearance["server_icon"] = ""
        self.store.save_appearance()
        self.icon_preview.visible = False
        self.icon_placeholder.visible = True
        self.page.update()
        self.notify("Иконка удалена!")

    def _save_appearance(self, _e):
        app = self.backend.appearance
        app["server_motd"] = self.motd_tf.value or ""
        app["enable_resource_pack"] = bool(self.rp_sw.value)
        app["resource_pack_url"] = self.rp_url_tf.value or ""
        app["resource_pack_hash"] = self.rp_hash_tf.value or ""
        self.store.save_appearance()
        self.notify("Настройки внешнего вида сохранены!")

    def _apply_appearance(self, _e):
        self._save_appearance(None)
        ok, msg = self.backend.apply_appearance_to_server(self._version())
        self.notify(msg, error=not ok)

    def _sync_appearance_from_server(self, _e):
        ok, msg = self.backend.sync_appearance_from_server(self._version())
        if ok:
            app = self.backend.appearance
            self.motd_tf.value = app.get("server_motd", "")
            self.rp_sw.value = bool(app.get("enable_resource_pack", False))
            self.rp_url_tf.value = app.get("resource_pack_url", "")
            self.rp_hash_tf.value = app.get("resource_pack_hash", "")
            icon_path = app.get("server_icon", "")
            has_icon = bool(icon_path and os.path.exists(icon_path))
            self.icon_preview.src = icon_path if has_icon else None
            self.icon_preview.visible = has_icon
            self.icon_placeholder.visible = not has_icon
            self.page.update()
        self.notify(msg, error=not ok)

    def _check_java(self, _e):
        ok, msg = self.backend.check_java()
        self.notify(msg, error=not ok)

    def _clear_cache(self, _e):
        if os.path.exists(self.backend.temp_dir):
            shutil.rmtree(self.backend.temp_dir)
            os.makedirs(self.backend.temp_dir, exist_ok=True)
        self.notify("Кэш очищен!")

    def _show_stats(self, _e):
        s_cnt = sum(1 for d in os.listdir(self.backend.servers_dir) if os.path.isdir(os.path.join(self.backend.servers_dir, d)))
        w_cnt = sum(len(self.backend.list_worlds(v)) for v in os.listdir(self.backend.worlds_dir) if os.path.isdir(os.path.join(self.backend.worlds_dir, v)))
        self.notify(f"Версий: {len(self.store.versions)} | Ядер: {len(self.store.server_cores)} | Серверов: {s_cnt} | Миров: {w_cnt}")

    def _save_advanced(self, _e):
        self.backend.config["java_args"] = (self.java_args_tf.value or "").strip()
        self.backend.config["curseforge_api_key"] = (self.cf_settings_key_tf.value or "").strip()
        self.store.save_config()
        self.mod_browser.cf_key_field.value = self.backend.config["curseforge_api_key"]
        self.notify("Расширенные настройки сохранены!")

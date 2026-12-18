"""Prism-style Modrinth & CurseForge Mod/Plugin Browser in Flet."""

import os
import threading
import webbrowser
import flet as ft


def _fmt_downloads(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def _fmt_size(size_bytes: int) -> str:
    if size_bytes >= 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.2f} MB"
    if size_bytes >= 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes} B"


class ModBrowserView:
    """Encapsulates the Prism-like Modrinth / CurseForge browser UI."""

    def __init__(self, page: ft.Page, backend, mod_service, get_version_core, on_installed, notify):
        self.page = page
        self.backend = backend
        self.mod_service = mod_service
        self.get_version_core = get_version_core
        self.on_installed = on_installed
        self.notify = notify

        self.source = "modrinth"
        self.offset = 0
        self.page_size = 20
        self.total_hits = 0

        self.source_tabs = ft.SegmentedButton(
            selected={"modrinth"},
            allow_multiple_selection=False,
            segments=[
                ft.Segment(value="modrinth", label=ft.Text("Modrinth"), icon=ft.Icon(ft.Icons.ECO)),
                ft.Segment(value="curseforge", label=ft.Text("CurseForge"), icon=ft.Icon(ft.Icons.LOCAL_FIRE_DEPARTMENT)),
            ],
            on_change=self._on_source_change,
        )

        self.type_dropdown = ft.Dropdown(
            label="Тип",
            value="plugin",
            width=130,
            options=[
                ft.dropdown.Option("plugin", "Плагины"),
                ft.dropdown.Option("mod", "Моды"),
            ],
            on_change=lambda _e: self.search(reset_offset=True),
        )

        self.loader_dropdown = ft.Dropdown(
            label="Загрузчик",
            value="",
            width=145,
            options=[
                ft.dropdown.Option("", "Любой"),
                ft.dropdown.Option("paper", "Paper"),
                ft.dropdown.Option("purpur", "Purpur"),
                ft.dropdown.Option("spigot", "Spigot"),
                ft.dropdown.Option("bukkit", "Bukkit"),
                ft.dropdown.Option("forge", "Forge"),
                ft.dropdown.Option("fabric", "Fabric"),
                ft.dropdown.Option("neoforge", "NeoForge"),
            ],
            on_change=lambda _e: self.search(reset_offset=True),
        )

        self.mc_version_field = ft.TextField(
            label="Версия MC",
            hint_text="Напр. 1.21.1",
            width=120,
            on_submit=lambda _e: self.search(reset_offset=True),
        )

        self.sort_dropdown = ft.Dropdown(
            label="Сортировка",
            value="relevance",
            width=165,
            options=[
                ft.dropdown.Option("relevance", "Релевантность"),
                ft.dropdown.Option("downloads", "Загрузки"),
                ft.dropdown.Option("newest", "Новые"),
                ft.dropdown.Option("updated", "Обновлённые"),
            ],
            on_change=lambda _e: self.search(reset_offset=True),
        )

        self.search_field = ft.TextField(
            label="Поиск модов и плагинов...",
            hint_text="Введите название (например: EssentialsX, WorldEdit, Sodium, JEI)",
            expand=True,
            prefix_icon=ft.Icons.SEARCH,
            on_submit=lambda _e: self.search(reset_offset=True),
        )

        self.cf_key_field = ft.TextField(
            label="CurseForge API Key (x-api-key)",
            value=self.backend.config.get("curseforge_api_key", ""),
            password=True,
            can_reveal_password=True,
            expand=True,
        )
        self.cf_banner = ft.Container(
            visible=False,
            bgcolor=ft.Colors.with_opacity(0.12, ft.Colors.ORANGE_400),
            border=ft.border.all(1, ft.Colors.ORANGE_700),
            border_radius=8,
            padding=10,
            content=ft.Column(
                spacing=6,
                controls=[
                    ft.Row(
                        [
                            ft.Icon(ft.Icons.KEY, color=ft.Colors.ORANGE_300, size=18),
                            ft.Text(
                                "CurseForge API v1 требует бесплатный API-ключ (console.curseforge.com). Modrinth работает без ключа.",
                                size=12,
                                expand=True,
                            ),
                            ft.TextButton(
                                "Открыть консоль CF",
                                on_click=lambda _e: webbrowser.open("https://console.curseforge.com/"),
                            ),
                        ]
                    ),
                    ft.Row(
                        [
                            self.cf_key_field,
                            ft.FilledButton("Сохранить ключ", on_click=self._save_cf_key),
                        ]
                    ),
                ],
            ),
        )

        self.status_text = ft.Text("Введите запрос или нажмите «Найти»", size=12, color=ft.Colors.GREY_400)
        self.loading_ring = ft.ProgressRing(width=18, height=18, stroke_width=2, visible=False)
        self.results_list = ft.ListView(expand=True, spacing=8, padding=ft.padding.only(right=6))

        self.prev_btn = ft.OutlinedButton("← Назад", disabled=True, on_click=self._prev_page)
        self.next_btn = ft.OutlinedButton("Вперёд →", disabled=True, on_click=self._next_page)
        self.page_label = ft.Text("", size=12, color=ft.Colors.GREY_400)

        self.root = ft.Column(
            expand=True,
            spacing=10,
            controls=[
                ft.Row(
                    wrap=True,
                    spacing=10,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        self.source_tabs,
                        self.type_dropdown,
                        self.loader_dropdown,
                        self.mc_version_field,
                        self.sort_dropdown,
                    ],
                ),
                ft.Row(
                    spacing=8,
                    controls=[
                        self.search_field,
                        ft.FilledButton(
                            "Найти",
                            icon=ft.Icons.SEARCH,
                            height=48,
                            on_click=lambda _e: self.search(reset_offset=True),
                        ),
                    ],
                ),
                self.cf_banner,
                ft.Row(
                    [
                        self.loading_ring,
                        self.status_text,
                        ft.Container(expand=True),
                        self.prev_btn,
                        self.page_label,
                        self.next_btn,
                    ],
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                self.results_list,
            ],
        )

    def sync_with_server_selection(self):
        """Sync default version/loader filters with currently selected server core."""
        version, core_name = self.get_version_core()
        if version and version != "Нет доступных версий" and not self.mc_version_field.value:
            self.mc_version_field.value = version
        core_info = self.backend.store.server_cores.get(core_name, {})
        if core_info.get("supports_mods"):
            self.type_dropdown.value = "mod"
        elif core_info.get("supports_plugins"):
            self.type_dropdown.value = "plugin"
        if core_info.get("loader"):
            self.loader_dropdown.value = core_info["loader"]

    def _save_cf_key(self, _e):
        self.backend.config["curseforge_api_key"] = (self.cf_key_field.value or "").strip()
        self.backend.store.save_config()
        self.notify("CurseForge API-ключ сохранён!")
        self.search(reset_offset=True)

    def _on_source_change(self, e):
        selected = list(e.control.selected)
        self.source = selected[0] if selected else "modrinth"
        self.cf_banner.visible = self.source == "curseforge"
        self.cf_banner.update()
        self.search(reset_offset=True)

    def _prev_page(self, _e):
        if self.offset >= self.page_size:
            self.offset -= self.page_size
            self.search(reset_offset=False)

    def _next_page(self, _e):
        if self.offset + self.page_size < self.total_hits:
            self.offset += self.page_size
            self.search(reset_offset=False)

    def search(self, reset_offset: bool = True):
        if reset_offset:
            self.offset = 0

        query = (self.search_field.value or "").strip()
        p_type = self.type_dropdown.value or "plugin"
        loader = (self.loader_dropdown.value or "").strip() or None
        mc_ver = (self.mc_version_field.value or "").strip() or None
        sort = self.sort_dropdown.value or "relevance"

        self.loading_ring.visible = True
        self.status_text.value = f"Поиск в {self.source.capitalize()}..."
        self.page.update()

        def _worker():
            try:
                if self.source == "modrinth":
                    results, total = self.mod_service.search_modrinth(
                        query=query,
                        project_type=p_type,
                        mc_version=mc_ver,
                        loader=loader,
                        sort=sort,
                        limit=self.page_size,
                        offset=self.offset,
                    )
                else:
                    cf_sort_map = {"relevance": 1, "downloads": 6, "newest": 11, "updated": 3}
                    api_key = self.backend.config.get("curseforge_api_key", "")
                    results, total = self.mod_service.search_curseforge(
                        api_key=api_key,
                        query=query,
                        project_type=p_type,
                        mc_version=mc_ver,
                        loader=loader,
                        sort_field=cf_sort_map.get(sort, 2),
                        page_size=self.page_size,
                        index=self.offset,
                    )
                self._render_results(results, total, None)
            except Exception as ex:
                self._render_results([], 0, str(ex))

        threading.Thread(target=_worker, daemon=True).start()

    def _render_results(self, results, total: int, error: str | None):
        self.loading_ring.visible = False
        self.total_hits = total
        self.results_list.controls.clear()

        if error:
            self.status_text.value = f"Ошибка: {error}"
            self.prev_btn.disabled = True
            self.next_btn.disabled = True
            self.page_label.value = ""
            self.page.update()
            return

        self.status_text.value = f"Найдено: {total}"
        current_page = (self.offset // self.page_size) + 1
        total_pages = max(1, (total + self.page_size - 1) // self.page_size)
        self.page_label.value = f"Стр. {current_page} / {total_pages}"
        self.prev_btn.disabled = self.offset == 0
        self.next_btn.disabled = self.offset + self.page_size >= total

        if not results:
            self.results_list.controls.append(
                ft.Container(
                    padding=20,
                    alignment=ft.alignment.center,
                    content=ft.Text("Ничего не найдено. Попробуйте изменить запрос или фильтры.", color=ft.Colors.GREY_400),
                )
            )
        else:
            for item in results:
                self.results_list.controls.append(self._build_result_card(item))

        self.page.update()

    def _build_result_card(self, item):
        badge_color = ft.Colors.GREEN_700 if item.source == "modrinth" else ft.Colors.ORANGE_800
        badge_label = "Modrinth" if item.source == "modrinth" else "CurseForge"

        icon_widget = (
            ft.Image(src=item.icon_url, width=48, height=48, fit=ft.ImageFit.COVER, border_radius=8)
            if item.icon_url
            else ft.Container(
                width=48,
                height=48,
                border_radius=8,
                bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
                alignment=ft.alignment.center,
                content=ft.Icon(ft.Icons.EXTENSION, size=24),
            )
        )

        chips = [
            ft.Container(
                content=ft.Text(cat, size=10, color=ft.Colors.GREY_300),
                bgcolor=ft.Colors.with_opacity(0.15, ft.Colors.WHITE),
                padding=ft.padding.symmetric(horizontal=6, vertical=2),
                border_radius=4,
            )
            for cat in item.categories[:4]
        ]

        return ft.Card(
            elevation=1,
            content=ft.Container(
                padding=12,
                content=ft.Row(
                    spacing=12,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        icon_widget,
                        ft.Column(
                            expand=True,
                            spacing=4,
                            controls=[
                                ft.Row(
                                    spacing=8,
                                    controls=[
                                        ft.Text(item.title, weight=ft.FontWeight.BOLD, size=15),
                                        ft.Container(
                                            content=ft.Text(badge_label, size=10, weight=ft.FontWeight.BOLD),
                                            bgcolor=badge_color,
                                            padding=ft.padding.symmetric(horizontal=6, vertical=2),
                                            border_radius=4,
                                        ),
                                        ft.Text(f"by {item.author}", size=12, color=ft.Colors.GREY_400),
                                    ],
                                ),
                                ft.Text(
                                    item.description or "Без описания",
                                    size=12,
                                    color=ft.Colors.GREY_300,
                                    max_lines=2,
                                    overflow=ft.TextOverflow.ELLIPSIS,
                                ),
                                ft.Row(
                                    spacing=6,
                                    wrap=True,
                                    controls=[
                                        ft.Row(
                                            spacing=3,
                                            controls=[
                                                ft.Icon(ft.Icons.DOWNLOAD, size=14, color=ft.Colors.GREY_400),
                                                ft.Text(_fmt_downloads(item.downloads), size=11, color=ft.Colors.GREY_400),
                                            ],
                                        ),
                                        *chips,
                                    ],
                                ),
                            ],
                        ),
                        ft.Row(
                            spacing=4,
                            controls=[
                                ft.IconButton(
                                    icon=ft.Icons.OPEN_IN_NEW,
                                    tooltip="Открыть страницу",
                                    on_click=lambda _e, url=item.page_url: url and webbrowser.open(url),
                                ),
                                ft.FilledButton(
                                    "Установить",
                                    icon=ft.Icons.DOWNLOAD,
                                    on_click=lambda _e, proj=item: self._open_version_picker(proj),
                                ),
                            ],
                        ),
                    ],
                ),
            ),
        )

    def _open_version_picker(self, project):
        version, core_name = self.get_version_core()
        if not version or version == "Нет доступных версий":
            self.notify("Сначала выберите версию Minecraft на главной вкладке!", error=True)
            return

        target_dir = self.backend.get_target_addon_dir(version, core_name, project.project_type)
        if not target_dir:
            self.notify("Выбранное ядро не поддерживает плагины или моды!", error=True)
            return

        mc_ver = (self.mc_version_field.value or "").strip() or None
        loader = (self.loader_dropdown.value or "").strip() or None

        versions_col = ft.Column(
            scroll=ft.ScrollMode.AUTO,
            spacing=6,
            controls=[ft.Row([ft.ProgressRing(width=20, height=20), ft.Text("Загрузка списка версий...")])],
        )
        progress_bar = ft.ProgressBar(value=0, visible=False)
        dl_status = ft.Text("", size=12)

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(f"Установка: {project.title}", weight=ft.FontWeight.BOLD),
            content=ft.Container(
                width=580,
                height=420,
                content=ft.Column(
                    spacing=8,
                    controls=[
                        ft.Text(f"Папка назначения: {target_dir}", size=11, color=ft.Colors.GREY_400),
                        progress_bar,
                        dl_status,
                        ft.Divider(height=1),
                        ft.Container(expand=True, content=versions_col),
                    ],
                ),
            ),
            actions=[ft.TextButton("Закрыть", on_click=lambda _e: self.page.close(dialog))],
        )
        self.page.open(dialog)

        def _download_version(ver_obj):
            if not ver_obj.download_url:
                dl_status.value = "Прямая ссылка недоступна (автор запретил скачивание через API)."
                dl_status.color = ft.Colors.ORANGE_300
                self.page.update()
                if project.page_url:
                    webbrowser.open(project.page_url)
                return

            progress_bar.visible = True
            progress_bar.value = 0
            dl_status.value = f"Скачивание {ver_obj.filename}..."
            dl_status.color = ft.Colors.BLUE_200
            self.page.update()

            def _dl_worker():
                try:
                    def _on_prog(p):
                        progress_bar.value = p
                        self.page.update()

                    self.mod_service.download_file(ver_obj.download_url, target_dir, ver_obj.filename, _on_prog)
                    dl_status.value = f"✓ Установлено: {ver_obj.filename}"
                    dl_status.color = ft.Colors.GREEN_300
                    self.page.update()
                    self.on_installed()
                    self.notify(f"Установлено: {ver_obj.filename}")
                except Exception as ex:
                    dl_status.value = f"Ошибка скачивания: {ex}"
                    dl_status.color = ft.Colors.RED_300
                    self.page.update()

            threading.Thread(target=_dl_worker, daemon=True).start()

        def _fetch_versions():
            try:
                if project.source == "modrinth":
                    vers = self.mod_service.get_modrinth_versions(project.project_id, mc_ver, loader)
                else:
                    api_key = self.backend.config.get("curseforge_api_key", "")
                    vers = self.mod_service.get_curseforge_files(api_key, project.project_id, mc_ver, loader)

                versions_col.controls.clear()
                if not vers:
                    versions_col.controls.append(ft.Text("Подходящие файлы не найдены.", color=ft.Colors.GREY_400))
                else:
                    for v in vers[:25]:
                        rel_color = {
                            "release": ft.Colors.GREEN_700,
                            "beta": ft.Colors.AMBER_800,
                            "alpha": ft.Colors.RED_800,
                        }.get(v.release_type, ft.Colors.GREY_700)

                        gv_text = ", ".join(v.game_versions[:4])
                        versions_col.controls.append(
                            ft.Container(
                                padding=8,
                                border_radius=6,
                                bgcolor=ft.Colors.with_opacity(0.06, ft.Colors.WHITE),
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
                                                        ft.Container(
                                                            content=ft.Text(v.release_type, size=10),
                                                            bgcolor=rel_color,
                                                            padding=ft.padding.symmetric(horizontal=5, vertical=1),
                                                            border_radius=4,
                                                        ),
                                                    ],
                                                ),
                                                ft.Text(
                                                    f"{v.filename} • {_fmt_size(v.file_size)} • MC: {gv_text or 'Любая'}",
                                                    size=11,
                                                    color=ft.Colors.GREY_400,
                                                ),
                                            ],
                                        ),
                                        ft.FilledTonalButton(
                                            "Скачать",
                                            icon=ft.Icons.DOWNLOAD,
                                            on_click=lambda _e, vo=v: _download_version(vo),
                                        ),
                                    ],
                                ),
                            )
                        )
            except Exception as ex:
                versions_col.controls.clear()
                versions_col.controls.append(ft.Text(f"Ошибка загрузки версий: {ex}", color=ft.Colors.RED_300))
            self.page.update()

        threading.Thread(target=_fetch_versions, daemon=True).start()

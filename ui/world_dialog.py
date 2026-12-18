"""Extended World Creation Dialog in Flet with Void World and Minecraft-style Layer Builder."""

from datetime import datetime
import json
import random
import flet as ft


WORLD_GEN_TYPES = [
    ("default", "Обычный (Default)"),
    ("flat", "Плоский / Конструктор слоёв (Superflat)"),
    ("void", "Пустой мир (Void / Skyblock)"),
    ("large_biomes", "Большие биомы (Large Biomes)"),
    ("amplified", "Расширенный / Горы (Amplified)"),
    ("single_biome_surface", "Один биом (Single Biome)"),
]

DIFFICULTIES = [
    ("peaceful", "Мирная (Peaceful)"),
    ("easy", "Лёгкая (Easy)"),
    ("normal", "Нормальная (Normal)"),
    ("hard", "Сложная (Hard)"),
]

GAMEMODES = [
    ("survival", "Выживание (Survival)"),
    ("creative", "Творческий (Creative)"),
    ("adventure", "Приключение (Adventure)"),
    ("spectator", "Наблюдатель (Spectator)"),
]

FLAT_PRESETS = {
    "Классика (земля + трава)": "minecraft:bedrock,2*minecraft:dirt,minecraft:grass_block;minecraft:plains",
    "Туннель шахтёра (камень)": "minecraft:bedrock,230*minecraft:stone,5*minecraft:dirt,minecraft:grass_block;minecraft:plains",
    "Водный мир": "minecraft:bedrock,5*minecraft:stone,5*minecraft:dirt,5*minecraft:sand,90*minecraft:water;minecraft:ocean",
    "Снежное королевство": "minecraft:bedrock,59*minecraft:stone,3*minecraft:dirt,minecraft:grass_block,minecraft:snow;minecraft:snowy_plains",
    "Красный камень (Redstone Ready)": "minecraft:bedrock,3*minecraft:stone,52*minecraft:sandstone;minecraft:desert",
    "Пустота (Void)": "minecraft:air;minecraft:the_void",
}

COMMON_BLOCKS = [
    "minecraft:bedrock",
    "minecraft:dirt",
    "minecraft:grass_block",
    "minecraft:stone",
    "minecraft:deepslate",
    "minecraft:cobblestone",
    "minecraft:sand",
    "minecraft:sandstone",
    "minecraft:gravel",
    "minecraft:oak_planks",
    "minecraft:glass",
    "minecraft:obsidian",
    "minecraft:water",
    "minecraft:lava",
    "minecraft:snow_block",
    "minecraft:ice",
    "minecraft:tnt",
    "minecraft:air",
]

FLAT_BIOMES = [
    "minecraft:plains",
    "minecraft:desert",
    "minecraft:forest",
    "minecraft:taiga",
    "minecraft:snowy_plains",
    "minecraft:ocean",
    "minecraft:mushroom_fields",
    "minecraft:the_void",
    "minecraft:nether_wastes",
    "minecraft:the_end",
]

SINGLE_BIOMES = [
    "minecraft:plains",
    "minecraft:desert",
    "minecraft:forest",
    "minecraft:taiga",
    "minecraft:jungle",
    "minecraft:badlands",
    "minecraft:snowy_plains",
    "minecraft:mushroom_fields",
    "minecraft:cherry_grove",
    "minecraft:savanna",
]


def _parse_flat_preset(preset: str) -> tuple[list[dict], str]:
    """Parses JSON or legacy 'h*block,block2;biome' into (layers_list, biome)."""
    text = (preset or "").strip()
    if text.startswith("{"):
        try:
            data = json.loads(text)
            layers = [
                {"block": str(l.get("block", "minecraft:stone")), "height": max(1, int(l.get("height", 1)))}
                for l in data.get("layers", [])
            ]
            biome = str(data.get("biome", "minecraft:plains"))
            if layers:
                return layers, biome
        except Exception:
            pass

    parts = text.split(";", 1)
    layers_raw = parts[0].strip() if parts else ""
    biome = parts[1].strip() if len(parts) > 1 and parts[1].strip() else "minecraft:plains"

    layers = []
    for token in layers_raw.split(","):
        token = token.strip()
        if not token:
            continue
        if "*" in token:
            h_str, blk = token.split("*", 1)
            try:
                h = max(1, int(h_str.strip()))
            except ValueError:
                h = 1
            layers.append({"block": blk.strip(), "height": h})
        else:
            layers.append({"block": token, "height": 1})

    if not layers:
        layers = [{"block": "minecraft:bedrock", "height": 1}]
    return layers, biome


def _build_flat_preset(layers: list[dict], biome: str) -> str:
    """Formats layers_list + biome into valid Minecraft JSON generator-settings."""
    clean_layers = [
        {
            "block": (layer.get("block", "minecraft:stone").strip() or "minecraft:stone"),
            "height": max(1, int(layer.get("height", 1))),
        }
        for layer in layers
    ]
    return json.dumps({"layers": clean_layers, "biome": biome}, separators=(",", ":"))


def open_create_world_dialog(page: ft.Page, backend, version: str, on_created):
    """Opens the extended world creation dialog with Void world & Layer Builder."""
    cfg = backend.config

    name_field = ft.TextField(label="Имя мира", hint_text="Например: skyblock_2026", expand=True)
    seed_field = ft.TextField(label="Сид (Seed, опционально)", expand=True)

    def set_random_seed(_e):
        seed_field.value = str(random.randint(-9999999999, 9999999999))
        seed_field.update()

    gen_dropdown = ft.Dropdown(
        label="Тип генерации (level-type)",
        value=cfg.get("level_type", "default"),
        options=[ft.dropdown.Option(k, v) for k, v in WORLD_GEN_TYPES],
        expand=True,
    )

    # ==================== LAYER BUILDER (SUPERFLAT) ====================
    layers_state, initial_biome = _parse_flat_preset(FLAT_PRESETS["Классика (земля + трава)"])

    flat_preset_dropdown = ft.Dropdown(
        label="Готовый пресет",
        value="Классика (земля + трава)",
        options=[ft.dropdown.Option(k) for k in FLAT_PRESETS.keys()],
        expand=True,
    )
    flat_biome_dropdown = ft.Dropdown(
        label="Биом плоского мира",
        value=initial_biome,
        options=[ft.dropdown.Option(b) for b in FLAT_BIOMES],
        width=220,
    )
    flat_settings_field = ft.TextField(
        label="Итоговая строка пресета (generator-settings)",
        value=_build_flat_preset(layers_state, initial_biome),
        expand=True,
    )

    layers_column = ft.Column(spacing=4)

    def sync_preset_from_layers():
        flat_settings_field.value = _build_flat_preset(layers_state, flat_biome_dropdown.value or "minecraft:plains")
        try:
            flat_settings_field.update()
        except Exception:
            pass

    def render_layers():
        layers_column.controls.clear()
        total_h = sum(l["height"] for l in layers_state)
        for idx, layer in enumerate(layers_state):
            def _move_up(_e, i=idx):
                if i > 0:
                    layers_state[i - 1], layers_state[i] = layers_state[i], layers_state[i - 1]
                    render_layers()
                    sync_preset_from_layers()

            def _move_down(_e, i=idx):
                if i < len(layers_state) - 1:
                    layers_state[i + 1], layers_state[i] = layers_state[i], layers_state[i + 1]
                    render_layers()
                    sync_preset_from_layers()

            def _inc_h(_e, i=idx, delta=1):
                layers_state[i]["height"] = max(1, layers_state[i]["height"] + delta)
                render_layers()
                sync_preset_from_layers()

            def _remove(_e, i=idx):
                if len(layers_state) > 1:
                    layers_state.pop(i)
                    render_layers()
                    sync_preset_from_layers()

            layers_column.controls.append(
                ft.Container(
                    padding=ft.padding.symmetric(horizontal=8, vertical=4),
                    border_radius=6,
                    bgcolor=ft.Colors.with_opacity(0.07, ft.Colors.WHITE),
                    content=ft.Row(
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=4,
                        controls=[
                            ft.Text(f"#{idx + 1}", size=11, color=ft.Colors.GREY_400, width=26),
                            ft.Text(layer["block"], size=13, weight=ft.FontWeight.W_600, expand=True),
                            ft.IconButton(ft.Icons.REMOVE, icon_size=16, tooltip="Уменьшить высоту", on_click=lambda e, i=idx: _inc_h(e, i, -1)),
                            ft.Text(f"{layer['height']} сл.", size=12, width=48, text_align=ft.TextAlign.CENTER),
                            ft.IconButton(ft.Icons.ADD, icon_size=16, tooltip="Увеличить высоту", on_click=lambda e, i=idx: _inc_h(e, i, 1)),
                            ft.IconButton(ft.Icons.ARROW_UPWARD, icon_size=16, tooltip="Выше", disabled=idx == 0, on_click=_move_up),
                            ft.IconButton(ft.Icons.ARROW_DOWNWARD, icon_size=16, tooltip="Ниже", disabled=idx == len(layers_state) - 1, on_click=_move_down),
                            ft.IconButton(ft.Icons.DELETE_OUTLINE, icon_size=16, tooltip="Удалить слой", disabled=len(layers_state) <= 1, on_click=_remove),
                        ],
                    ),
                )
            )
        layers_column.controls.append(
            ft.Text(f"Суммарная высота: {total_h} блоков (снизу вверх)", size=11, color=ft.Colors.GREY_400)
        )
        try:
            layers_column.update()
        except Exception:
            pass

    render_layers()

    add_block_dd = ft.Dropdown(
        label="Блок",
        value="minecraft:stone",
        options=[ft.dropdown.Option(b) for b in COMMON_BLOCKS],
        expand=True,
    )
    custom_block_tf = ft.TextField(
        label="Или свой ID блока",
        hint_text="minecraft:...",
        width=170,
    )
    add_height_tf = ft.TextField(label="Высота", value="1", width=80)

    def _add_layer(_e):
        blk = (custom_block_tf.value or "").strip() or (add_block_dd.value or "minecraft:stone")
        if ":" not in blk:
            blk = f"minecraft:{blk}"
        try:
            h = max(1, int(add_height_tf.value or 1))
        except ValueError:
            h = 1
        layers_state.append({"block": blk, "height": h})
        custom_block_tf.value = ""
        render_layers()
        sync_preset_from_layers()
        try:
            custom_block_tf.update()
        except Exception:
            pass

    def on_flat_preset_change(_e):
        val = FLAT_PRESETS.get(flat_preset_dropdown.value)
        if val:
            parsed_layers, parsed_biome = _parse_flat_preset(val)
            layers_state.clear()
            layers_state.extend(parsed_layers)
            flat_biome_dropdown.value = parsed_biome
            render_layers()
            sync_preset_from_layers()
            flat_biome_dropdown.update()

    flat_preset_dropdown.on_change = on_flat_preset_change
    flat_biome_dropdown.on_change = lambda _e: sync_preset_from_layers()

    flat_container = ft.Container(
        visible=gen_dropdown.value == "flat",
        padding=10,
        border=ft.border.all(1, ft.Colors.with_opacity(0.15, ft.Colors.WHITE)),
        border_radius=8,
        content=ft.Column(
            spacing=8,
            controls=[
                ft.Text("Конструктор слоёв плоского мира", weight=ft.FontWeight.W_600, color=ft.Colors.GREEN_300),
                ft.Row([flat_preset_dropdown, flat_biome_dropdown], spacing=8),
                layers_column,
                ft.Row(
                    spacing=6,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        add_block_dd,
                        custom_block_tf,
                        add_height_tf,
                        ft.FilledTonalButton("Добавить", icon=ft.Icons.ADD, on_click=_add_layer),
                    ],
                ),
                flat_settings_field,
            ],
        ),
    )

    # ==================== VOID WORLD ====================
    void_biome_dropdown = ft.Dropdown(
        label="Биом пустого мира",
        value="minecraft:the_void",
        options=[ft.dropdown.Option(b) for b in FLAT_BIOMES],
        expand=True,
    )
    void_container = ft.Container(
        visible=gen_dropdown.value == "void",
        padding=10,
        border=ft.border.all(1, ft.Colors.with_opacity(0.15, ft.Colors.WHITE)),
        border_radius=8,
        content=ft.Column(
            spacing=6,
            controls=[
                ft.Text("Настройки пустого мира (Void)", weight=ft.FontWeight.W_600, color=ft.Colors.PURPLE_300),
                ft.Text(
                    "Будет создан полностью пустой мир без блоков (level-type=flat, слой minecraft:air). Отлично подходит для Skyblock и хабов.",
                    size=12,
                    color=ft.Colors.GREY_300,
                ),
                void_biome_dropdown,
            ],
        ),
    )

    # ==================== SINGLE BIOME ====================
    biome_dropdown = ft.Dropdown(
        label="Биом (Single Biome)",
        value="minecraft:plains",
        options=[ft.dropdown.Option(b) for b in SINGLE_BIOMES],
        expand=True,
    )
    biome_container = ft.Container(
        content=biome_dropdown,
        visible=gen_dropdown.value == "single_biome_surface",
        padding=ft.padding.only(top=4),
    )

    def on_gen_change(_e):
        flat_container.visible = gen_dropdown.value == "flat"
        void_container.visible = gen_dropdown.value == "void"
        biome_container.visible = gen_dropdown.value == "single_biome_surface"
        flat_container.update()
        void_container.update()
        biome_container.update()

    gen_dropdown.on_change = on_gen_change

    # ==================== GAMEPLAY & RULES ====================
    difficulty_dropdown = ft.Dropdown(
        label="Сложность",
        value=cfg.get("difficulty", "easy"),
        options=[ft.dropdown.Option(k, v) for k, v in DIFFICULTIES],
        expand=True,
    )
    gamemode_dropdown = ft.Dropdown(
        label="Режим игры",
        value=cfg.get("gamemode", "survival"),
        options=[ft.dropdown.Option(k, v) for k, v in GAMEMODES],
        expand=True,
    )

    hardcore_sw = ft.Switch(label="Хардкор (1 жизнь, сложность Hard)", value=bool(cfg.get("hardcore", False)))

    def on_hardcore_change(_e):
        if hardcore_sw.value:
            difficulty_dropdown.value = "hard"
            difficulty_dropdown.disabled = True
        else:
            difficulty_dropdown.disabled = False
        difficulty_dropdown.update()

    hardcore_sw.on_change = on_hardcore_change
    if hardcore_sw.value:
        difficulty_dropdown.value = "hard"
        difficulty_dropdown.disabled = True

    pvp_sw = ft.Switch(label="Разрешить PvP", value=bool(cfg.get("pvp", True)))
    force_gm_sw = ft.Switch(label="Принудительный режим игры", value=False)
    allow_flight_sw = ft.Switch(label="Разрешить полёт (allow-flight)", value=bool(cfg.get("allow_flight", True)))

    structures_sw = ft.Switch(label="Генерировать структуры", value=bool(cfg.get("generate_structures", True)))
    nether_sw = ft.Switch(label="Разрешить Незер (DIM-1)", value=True)
    monsters_sw = ft.Switch(label="Спавн монстров", value=bool(cfg.get("spawn_monsters", True)))
    animals_sw = ft.Switch(label="Спавн животных", value=bool(cfg.get("spawn_animals", True)))
    npcs_sw = ft.Switch(label="Спавн жителей (NPC)", value=bool(cfg.get("spawn_npcs", True)))
    cmd_blocks_sw = ft.Switch(label="Командные блоки", value=True)

    spawn_prot_field = ft.TextField(label="Защита спавна (блоки)", value="16", expand=True)
    max_size_field = ft.TextField(label="Макс. размер мира", value="29999984", expand=True)

    set_main_cb = ft.Checkbox(
        label="Сразу установить как основной мир (применит настройки к server.properties)",
        value=False,
    )
    error_text = ft.Text("", color=ft.Colors.RED_400, size=12)

    def handle_create(_e):
        w_name = (name_field.value or "").strip()
        if not w_name:
            error_text.value = "Введите имя мира!"
            error_text.update()
            return

        try:
            spawn_prot = max(0, int(spawn_prot_field.value or 16))
            max_size = max(1, int(max_size_field.value or 29999984))
        except ValueError:
            error_text.value = "Защита спавна и макс. размер мира должны быть целыми числами!"
            error_text.update()
            return

        selected_gen = gen_dropdown.value or "default"
        gen_type = selected_gen
        gen_settings = ""

        if selected_gen == "flat":
            gen_settings = (flat_settings_field.value or "").strip()
            if not gen_settings:
                error_text.value = "Укажите пресет для плоского мира!"
                error_text.update()
                return
        elif selected_gen == "void":
            gen_type = "flat"
            v_biome = void_biome_dropdown.value or "minecraft:the_void"
            gen_settings = json.dumps(
                {"layers": [{"block": "minecraft:air", "height": 1}], "biome": v_biome},
                separators=(",", ":"),
            )
        elif selected_gen == "single_biome_surface":
            gen_settings = json.dumps(
                {"biome": biome_dropdown.value or "minecraft:plains"},
                separators=(",", ":"),
            )

        is_hc = bool(hardcore_sw.value)
        diff = "hard" if is_hc else (difficulty_dropdown.value or "easy")

        settings = {
            "name": w_name,
            "version": version,
            "level_type": gen_type,
            "is_void": selected_gen == "void",
            "seed": (seed_field.value or "").strip(),
            "generator_settings": gen_settings,
            "difficulty": diff,
            "gamemode": gamemode_dropdown.value or "survival",
            "hardcore": is_hc,
            "pvp": bool(pvp_sw.value),
            "force_gamemode": bool(force_gm_sw.value),
            "allow_flight": bool(allow_flight_sw.value),
            "generate_structures": bool(structures_sw.value),
            "allow_nether": bool(nether_sw.value),
            "spawn_monsters": bool(monsters_sw.value),
            "spawn_animals": bool(animals_sw.value),
            "spawn_npcs": bool(npcs_sw.value),
            "enable_command_block": bool(cmd_blocks_sw.value),
            "spawn_protection": spawn_prot,
            "max_world_size": max_size,
            "created_at": datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        }

        try:
            backend.create_world(version, settings, overwrite=True)
            page.close(dialog)
            on_created(w_name, bool(set_main_cb.value))
        except Exception as ex:
            error_text.value = f"Ошибка создания мира: {ex}"
            error_text.update()

    dialog = ft.AlertDialog(
        modal=True,
        title=ft.Text("Создание нового мира", weight=ft.FontWeight.BOLD),
        content=ft.Container(
            width=700,
            height=580,
            content=ft.Column(
                scroll=ft.ScrollMode.AUTO,
                spacing=10,
                controls=[
                    ft.Text("Основные параметры", weight=ft.FontWeight.W_600, color=ft.Colors.BLUE_300),
                    name_field,
                    ft.Row(
                        [
                            seed_field,
                            ft.OutlinedButton("Случайный", icon=ft.Icons.CASINO, on_click=set_random_seed),
                        ]
                    ),
                    gen_dropdown,
                    flat_container,
                    void_container,
                    biome_container,
                    ft.Divider(),
                    ft.Text("Сложность и игровой процесс", weight=ft.FontWeight.W_600, color=ft.Colors.BLUE_300),
                    ft.Row([difficulty_dropdown, gamemode_dropdown], spacing=10),
                    ft.Row([hardcore_sw, pvp_sw], wrap=True, spacing=20),
                    ft.Row([force_gm_sw, allow_flight_sw], wrap=True, spacing=20),
                    ft.Divider(),
                    ft.Text("Генерация, мобы и границы", weight=ft.FontWeight.W_600, color=ft.Colors.BLUE_300),
                    ft.Row([structures_sw, nether_sw], wrap=True, spacing=20),
                    ft.Row([monsters_sw, animals_sw], wrap=True, spacing=20),
                    ft.Row([npcs_sw, cmd_blocks_sw], wrap=True, spacing=20),
                    ft.Row([spawn_prot_field, max_size_field], spacing=10),
                    ft.Divider(),
                    set_main_cb,
                    error_text,
                ],
            ),
        ),
        actions=[
            ft.TextButton("Отмена", on_click=lambda _e: page.close(dialog)),
            ft.FilledButton("Создать мир", icon=ft.Icons.PUBLIC, on_click=handle_create),
        ],
    )
    page.open(dialog)

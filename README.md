# Minecraft Server Manager

Современный десктопный менеджер серверов Minecraft на **Python + Flet**.

## Возможности

- **Управление ядрами и версиями** (`PaperMC`, `Purpur`, `Arclight`, `Spigot`, `CraftBukkit`, `Vanilla`) через `versions.ini`.
- **Velocity Proxy**: установка Velocity (через PaperMC Fill v3 API), настройка `velocity.toml` и `forwarding.secret`, управление сеткой серверов `[servers]` и привязка основного сервера в 1 клик.
- **Миры**: создание обычных, плоских, пустых миров и конструктор слоёв плоского мира, импорт/экспорт `.zip`, бэкапы, переключение активного мира.
- **Моды и плагины**: поиск и установка с **Modrinth** и **CurseForge**, проверка обновлений и выбор версий для установленных `.jar`.
- **Консоль и настройки**: live-консоль с копированием, редактирование `server.properties`, `Game Rules`, сетевых настроек и внешнего вида (MOTD + иконка).

## Запуск из исходников

Требуется **Python 3.11+** и установленная **Java** (для запуска серверов Minecraft).

```bash
pip install -r requirements.txt
python main.py
```

## Готовый `.exe`

Готовый исполняемый файл `MinecraftServerManager.exe` для Windows доступен в разделе **Releases**.
Поместите его в отдельную папку и запустите — рядом автоматически создадутся `servers/`, `worlds/`, `backups/` и файлы конфигурации (убедитесь, что `versions.ini` лежит рядом с `.exe`).

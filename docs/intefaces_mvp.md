# Интерфейсы оператора · Foxglove, Lichtblick и XREAL

[Карта MVP](MVP.md) · [Телеметрия](telemetry_mvp.md) · [Управление](controls_mvp.md) · [Камера](camera_mvp.md)

## Подключение и раскладки · P010

Для оборудования откройте `ws://127.0.0.1:8768` с раскладкой **Maritime**. Для симуляции используйте **WAM-V** на `8766`. В клиенте выберите подключение Foxglove WebSocket, затем импортируйте JSON для своего порта. Порт `8080` открывает [Lichtblick Web](http://127.0.0.1:8080) в браузере.

| Задача | Порт WebSocket | Foxglove Desktop | Lichtblick |
|---|---|---|---|
| Модель, двигатели, среда | `8766` | [WAM-V](../foxglove/WAM-V.json) | [WAM-V](../lichtblick/WAM-V.json) |
| Проверка модулей P008 | `18766` | [WAM-V](../foxglove/WAM-V.json) → «P008 — модули» | [WAM-V](../lichtblick/WAM-V.json) → «P008 — модули» |
| ROS 2 и MAVROS | `8765` | [MAVLink](../foxglove/MAVLink.json) → «ROS 2 · 8765» | [ROS2](../lichtblick/ROS2.json) |
| Прямой MAVLink | `8767` | [MAVLink](../foxglove/MAVLink.json) | [MAVLink](../lichtblick/MAVLink.json) |
| Оборудование и камера | `8768` | [Maritime](../foxglove/Maritime.json) | [Maritime](../lichtblick/Maritime.json) |
| Наблюдение в очках | `8768` | [Maritime-XREAL](../foxglove/Maritime-XREAL.json) | Отдельная раскладка не поставляется |

```mermaid
flowchart TD
    G["Симуляция · 8766 или 18766"] --> W["WAM-V"]
    S["Стенд · 8768"] --> M["Maritime"]
    S --> X["Maritime-XREAL"]
    W --> F["Foxglove Desktop"]
    W --> L["Lichtblick"]
    M --> F
    M --> L
    X --> F
    E["Расширение maritime.actuators"] --> M
```

Раскладка задаёт расположение панелей и их привязки. Кнопки руля, сервопривода и камеры реализованы в [общем расширении](../extensions/actuators/index.js). Для установки соберите его командой `python3 extensions/actuators/package.py` из корня проекта и импортируйте `extensions/actuators/maritime-actuators.foxe` в клиент.

В [сценарии локального запуска](../tools/viewer/launch.py) параметр `MARITIME_CLIENT` выбирает `foxglove`, `lichtblick`, `lichtblick-web` или `none`. Автоматическое открытие клиента предусмотрено на macOS.

Если данные отсутствуют, откройте вкладку «Проверка связи · 8768» в Maritime. Наличие свежих сообщений `/mavlink/HEARTBEAT` подтверждает канал MAVLink. Для команд ROS 2 отдельно проверьте `/mavros/state` и список сервисов. На `8767` сервисы MAVROS недоступны.

## Экран в очках · P012

[Maritime-XREAL](../foxglove/Maritime-XREAL.json) оставляет 80% ширины под изображение. Справа переключаются три вкладки, под ними остаётся время кадра из `header.stamp`. Смена вкладки сохраняет видео на экране.

```mermaid
flowchart TD
    V["Изображение камеры"] --> I["Видео слева"]
    V --> T["Время кадра"]
    M["Скорость, курс и заряд"] --> A["Движение"]
    N["Карта и координаты"] --> B["Навигация"]
    P["Углы, зум и достоверность"] --> C["Осмотр"]
    A --> R["Выбранная вкладка справа"]
    B --> R
    C --> R
    I --> D["Экран XREAL"]
    T --> D
    R --> D
```

| Вкладка | Данные |
|---|---|
| Движение | `/mavlink/VFR_HUD`, `/mavlink/SYS_STATUS` |
| Навигация | `/mavros/global_position/global`, `/mavlink/GLOBAL_POSITION_INT` |
| Осмотр | `/bekt/camera/state`, включая `position_valid` |

Экран предназначен для наблюдения. [Слежение за головой](tracking_mvp.md) включается отдельно. Азимут камеры относится к её собственной системе отсчёта. Угол относительно носа катера требует калибровки крепления.

**Статус.** В проекте есть отдельные наборы раскладок и профиль Docker для Lichtblick. Для [P010](tasks/P010.md) остаётся проверить одинаковую работу клиентов с живыми данными и MCAP. Для [P012](tasks/P012.md) открыты проверка читаемости в очках и измерение задержки.

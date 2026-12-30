# Телеметрия стенда · ROS 2 и MAVLink

[Карта MVP](MVP.md) · [Раскладки](intefaces_mvp.md) · [Приводы](controls_mvp.md) · [Камера](camera_mvp.md)

У стенда два независимых источника. Прямой мост читает сообщения MAVLink Router. Мост ROS 2 получает данные удалённого MAVROS и локальных узлов камеры и приводов. Общий адрес `ws://127.0.0.1:8768` позволяет одновременно видеть оба источника.

## Прямой MAVLink

```mermaid
flowchart TD
    AP["Автопилот"] --> R["MAVLink Router"]
    R -->|Поток TCP| T["Соединение с портом 5760"]
    R -->|Пакеты UDP| U["Приём на 14553"]
    T --> M["Декодирование MAVLink"]
    U --> M
    M --> W["WebSocket · 8767"]
    W --> F["Клиент MAVLink"]
    W --> H["Maritime · 8768"]
```

В [конфигурации](../.env.example) выбирается один транспорт. В режиме TCP мост подключается к `MAVLINK_TCP_HOST` на порту `MAVLINK_TCP_PORT`. В режиме UDP роутер отправляет данные на адрес WSL2 и `MAVLINK_UDP_PORT`, источник задаётся через `MAVLINK_SOURCE_IP`.

В журнале стенда зафиксированы подключение по TCP к `192.168.1.10:5760` и обнаружение `HEARTBEAT`, `ATTITUDE`, `VFR_HUD`, `GLOBAL_POSITION_INT`, `SYS_STATUS` и `SERVO_OUTPUT_RAW`. Это подтверждает получение данных за время того сеанса. Для нового подключения проверяйте обновление значений.

## ROS 2 и MAVROS

```mermaid
flowchart TD
    A["Автопилот"] --> M["Удалённый MAVROS"]
    M -->|Cyclone DDS| R["ROS 2 в WSL2"]
    C["Изображение и состояние PTZ"] --> R
    R --> B["foxglove_bridge · 8765"]
    B --> F["Клиент ROS 2"]
    B --> H["Maritime · 8768"]
    R --> D["Диагностика ros2 CLI"]
```

Контейнер `ros2` подключается к существующему графу ROS 2. Проверьте сетевой интерфейс `ROS_DDS_INTERFACE`, адреса `ROS_STATIC_PEERS` и домен ROS 2. В переданном журнале из WSL2 обнаружен сервис `/mavros/cmd/command` типа `mavros_msgs/srv/CommandLong`. Наличие сервиса в ROS 2 проверяется отдельно от его доступности через WebSocket.

| Что проверить | Прямой MAVLink · 8767 | ROS 2 · 8765 |
|---|---|---|
| Связь | `/mavlink/HEARTBEAT` | `/mavros/state`, поле `connected` |
| Ориентация | `/mavlink/ATTITUDE` | `/mavros/imu/data` |
| Координаты | `/mavlink/GLOBAL_POSITION_INT` | `/mavros/global_position/global` |
| Электропитание | `/mavlink/SYS_STATUS` | `/mavros/battery` |
| Выходы | `/mavlink/SERVO_OUTPUT_RAW` | `/mavros/rc/out` |

Значения в одной строке описывают один объект наблюдения. При сравнении учитывайте единицы, системы координат и время сообщений. [Снимок топиков ROS 2](topics-list) отражает конкретную конфигурацию стенда.

## Объединённое подключение

```mermaid
flowchart TD
    F["Клиент · 8768"] <-->|Подписки и вызовы| H["maritime_bridge"]
    H <-->|Топики и сервисы ROS 2| R["8765 · CDR"]
    H <-->|Каналы MAVLink| M["8767 · JSON"]
    R <--> A["MAVROS и приводы"]
    R <--> C["Камера"]
    M <--> D["MAVLink Router"]
```

[Маршрутизатор](../tools/maritime_bridge/router.py) отдаёт пространство `/mavlink/` прямому мосту. Остальные топики поступают из ROS 2. На `8768` доступны только объявленные источниками сервисы из [списка разрешённых](../tools/maritime_bridge/__init__.py). При обрыве одного подключения мост снимает его каналы и сервисы, показывает предупреждение и сохраняет маршруты второго источника.

Если видна телеметрия MAVLink, но не видны кнопки MAVROS, проверьте `8765`, возможность `services` и список разрешённых сервисов в [Compose](../compose.yaml). Для диагностики достаточно чтения топиков и списка сервисов. [Команды проверки](../README.md#команды).

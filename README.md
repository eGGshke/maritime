# Maritime

Стенд моделирования катера **WAM-V** (Wave Adaptive Modular Vessel) в Gazebo. Python-мост связывает физическую модель с Foxglove Desktop для управления, наблюдения и записи опытов. [План проекта](docs/now/README.md) · [Варианты архитектуры](docs/README.md) · [БЭКТ — бортовая электронная комплектация](docs/now/BEKT.md)

**Стек** — macOS / Apple Silicon / Metal или Windows / WSL2 / Ubuntu 26.04 amd64 / OpenGL, Gazebo Harmonic (Sim 8) на macOS и Gazebo Jetty (Sim 10) на WSL2, C++17, CMake, Python (системный для Gazebo bindings), Foxglove SDK, TypeScript для метрик. Gazebo Transport 13 (macOS) / 15 (WSL2) передаёт Protobuf, Foxglove WebSocket — JSON. Проверки — Python unittest, C++ и [интеграционные сценарии](tests/).

## Быстрый старт

- **Windows / WSL2** — [инструкция развёртывания](docs/now/WSL2.md). В Ubuntu выполнить `./install-wsl.sh`, затем команды сборки и запуска ниже. Foxglove Desktop подключается из Windows.
- **Docker Compose** — [инструкция](docs/now/DOCKER.md). `docker compose up -d --build` поднимает Gazebo Jetty с мостом и ROS2 Lyrical с Foxglove Bridge; отдельный MAVLink-мост включается профилем `mavlink`.
- `./build.command` — сборка плагинов. `./start.command` — сервер, мост и окно Gazebo (на macOS также открывает Foxglove). `./start.command --headless` — без окна Gazebo. Нужны `.venv` и [зависимости](requirements.txt).
- `./gui.command` — открыть окно Gazebo. `./stop.command` — остановить стенд. Логи — `run/*.log`.
- **Локальная сеть** — при обычном запуске журналы доступны по TCP 5760, телеметрия только на чтение по Foxglove WebSocket 5761. Адреса и порты настраиваются; [подключение и WSL2](docs/now/NETWORK.md).
- **Foxglove** — `ws://127.0.0.1:8766`, [единая раскладка WAM-V](foxglove/WAM-V.json) для управления судном и окружением. Для терминала Gazebo выполнить `source env.sh` из корня проекта.
- **MCAP** — формат записи сообщений. Файлы — `run/recordings/*.mcap`. Каталог задаёт `WAMV_RECORD_DIR`, запись отключает `WAMV_RECORD_DISABLE=1`.

## Модель и параметры

**SDF** (Simulation Description Format) описывает мир и модель. `link` — физическое звено, `joint` — сочленение, `plugin` — модуль поведения. **ENU** — оси X на восток, Y на север, Z вверх.

| Параметр | Значение в конфигурации |
|---|---|
| [Мир](sim/worlds/sydney_regatta.sdf) | `sydney_regatta`, шаг 4 мс, целевой темп 1×. Старт WAM-V (−532, 162, 0) м, рыскание 1 рад |
| [Катер](sim/models/wam-v/model.sdf) | `wamv`, два поплавка расчётной длиной 4,9 м. Корпус 180 кг, сумма масс звеньев 211 кг |
| Движители | 2 независимых винта Ø 0,2 м, задание тяги 0 или `left_thrust_n` / `right_thrust_n` (начально по 60 Н) в SDF. Поворот колонок около ±90° |
| АКБ (аккумулятор) | 40 А·ч, начальный заряд 32 А·ч (80 %), напряжение в SDF 48,72 В, бортовая нагрузка 24 Вт |
| Контроль связи | Heartbeat (сигнал активности) каждые 50 мс, тайм-аут 300 мс. Порог свежести статистики мира 1 с, скорости винта 0,5 с |

Тяга при `start` настраивается отдельно для каждого двигателя в блоке `maritime::WamvDrive` файла `sim/models/wam-v/model.sdf`: конечные положительные числа в ньютонах. `stop` по-прежнему задаёт 0 Н. Для изменения этих настроек достаточно перезапустить стенд. При текущих коэффициентах винта и пределе 100 рад/с ориентир составляет 70,75 Н на двигатель; большее значение требует согласования параметров движителя и нагрузки батареи. Коэффициент воздействия ветра `force_approximation_scaling_factor` в `sim/worlds/sydney_regatta.sdf` — 0,05; его значение предварительное, не калибровано по реальному судну.

## Foxglove

**Сервис** — запрос с ответом. Примеры JSON для панели Service Call.

| Сервис | Запрос | Назначение |
|---|---|---|
| `/sim/control` | `{"action":"ping"}` | Проверка моста, ответ `pong`. Пока реализован только `ping` |
| `/wamv/engine/control` | `{"engine":"left","action":"start"}` | Сторона `left` или `right`, действие `start` или `stop` |
| `/sim/environment/control` | `{"target":"wind","action":"set","values":{"east_mps":3,"north_mps":0}}` | Изменить один фактор. Для возврата к исходному значению — `reset` без `values` |

| Фактор среды | Поля `values` и [пределы моста](bridge/config/environment.toml) |
|---|---|
| `wind` / `current` | `east_mps`, `north_mps` — компоненты вектора. Модуль ветра до 40 м/с, течения до 5 м/с |
| `waves` | `height_m` 0–5 м, `period_s` 2–20 с, `direction_deg` от 0° включительно до 360° исключительно |
| `light` | `diffuse_scale` 0–1 — доля исходного рассеянного света |

**Топик** — поток сообщений. В путях ниже `{side}` заменяется на `left` или `right`. `sim_s` — время симуляции в секундах, `age_ms` — возраст данных на компьютере, `fresh` — признак актуальности.

| Топик | Данные |
|---|---|
| `/sim/state` | Время, итерации, пауза и свежесть статистики мира, 10 Гц |
| `/wamv/pose` · `/wamv/battery` | Положение и рыскание · заряд, ток, напряжение и мощность |
| `/wamv/engine/{side}/state` | Запрошенное и фактическое вращение, тяга (Н), угловая скорость (рад/с), 10 Гц |
| `/sim/environment/state` · `/sim/environment/events` | Исходные, заданные и наблюдаемые значения, 5 Гц · история операций по `operation_id` |
| `/sim/environment/wave_ack` | Подтверждения от физики левого и правого поплавков и визуализации |
| `/wamv/environment/metrics` | Дрейф, крен и дифферент за окно 10 с симуляции |
| `/sim/recording/state` · `/sim/recording/events` | Состояние записи · журнал событий MCAP |

`accepted` означает приём команды. Вращение проверять по `actual_running`, применение параметров среды — по статусу операции и `observed`.

## Gazebo Transport

В таблице `{world}` = `/world/sydney_regatta`. Варианты в фигурных скобках через запятую обозначают отдельные пути.

| Тип | Путь | Назначение |
|---|---|---|
| Топики | `{world}/stats` · `{world}/dynamic_pose/info` · `/model/wamv/battery/main/state` | Мир, позы, АКБ |
| Сервис · топик | `/model/wamv/engine/{side}/control` · `/model/wamv/engine/{side}/heartbeat` | Команда и сигнал активности |
| Топики | `/model/wamv/joint/{side}_engine_propeller_joint/cmd_thrust` · `/wamv/engine/joint_state` | Заданная тяга и измерения шарниров |
| Топик | `/wamv/{side}/thruster/joint/cmd_pos` | Угол колонки в радианах |
| Топики | `{world}/wind` · `/ocean_current` | Ветер и течение |
| Топики | `/gazebo/wavefield/{control,parameters,physics,visual}` | Команда, параметры поля волн, физика и визуализация |
| Сервисы | `{world}/light_config` · `{world}/scene/info` | Настройка света и чтение сцены |

## Примеры из терминала

Все команды выполнять из корня `maritime/`. В первом терминале запустить `./start.command`, если стенд ещё не работает. Для вставки строк с комментариями в интерактивном Zsh сначала выполнить `setopt interactivecomments`.

### Диагностика Gazebo

```bash
source env.sh                  # Подключиться к окружению стенда в каждом новом терминале
gz topic -l                    # Список топиков
gz service -l                  # Список сервисов
gz topic -i -t /ocean_current  # Тип сообщения, издатели и подписчики
gz service -i -s /model/wamv/engine/left/control  # Типы запроса и ответа

gz topic -e -t /world/sydney_regatta/stats -n 1  # Один снимок времени и паузы
gz topic -e -t /model/wamv/battery/main/state -n 1  # Заряд, ток и напряжение
gz topic -e -t /wamv/engine/joint_state -n 1  # Показания шарниров обоих винтов
gz topic -f -t /wamv/engine/joint_state -d 5  # Измерять частоту сообщений 5 с
gz topic -e -t /gazebo/wavefield/physics -d 5  # Отклики физики поплавков за 5 с
gz topic -e -t /gazebo/wavefield/visual -d 5   # Отклики визуализации за 5 с

# Запросить описание сцены, включая источники света
gz service -s /world/sydney_regatta/scene/info --reqtype gz.msgs.Empty \
  --reptype gz.msgs.Scene --timeout 2000 --req ''
```

### Отправка и приём сообщений

Прямые команды Gazebo обходят мост и его журнал команд. Для приёма открыть отдельный терминал и запустить нужную подписку **до отправки**. `Ctrl+C` завершает подписку.

```bash
source env.sh                              # Использовать тот же GZ_PARTITION
gz topic -e -t /ocean_current              # Принимать вектор течения
gz topic -e -t /world/sydney_regatta/wind  # Принимать ветер вместо течения
```

В терминале отправителя выполнять команды по одной. Подписка показывает отправленное значение. Влияние на катер видно в Foxglove по `/wamv/environment/metrics`.

```bash
# Задать течение 0,3 м/с на восток
gz topic -t /ocean_current -m gz.msgs.Vector3d -p 'x: 0.3 y: 0 z: 0'
# Обнулить течение
gz topic -t /ocean_current -m gz.msgs.Vector3d -p 'x: 0 y: 0 z: 0'

# Задать ветер 3 м/с на север
gz topic -t /world/sydney_regatta/wind -m gz.msgs.Wind \
  -p 'enable_wind: true linear_velocity { x: 0 y: 3 z: 0 }'
# Обнулить скорость ветра
gz topic -t /world/sydney_regatta/wind -m gz.msgs.Wind \
  -p 'enable_wind: true linear_velocity { x: 0 y: 0 z: 0 }'
```

### Сервис Gazebo — команда, ответ и проверка

Выполнять на остановленных винтах. Ответ `data: true` означает приём запроса. Фактическое состояние мира проверять по статистике.

```bash
# Поставить мир на паузу
gz service -s /world/sydney_regatta/control --reqtype gz.msgs.WorldControl \
  --reptype gz.msgs.Boolean --timeout 3000 --req 'pause: true'
gz topic -e -t /world/sydney_regatta/stats -n 2  # paused: true, время не растёт

# Продолжить симуляцию
gz service -s /world/sydney_regatta/control --reqtype gz.msgs.WorldControl \
  --reptype gz.msgs.Boolean --timeout 3000 --req 'pause: false'
gz topic -e -t /world/sydney_regatta/stats -n 2  # sim_time снова растёт
```

### Foxglove и MCAP

```bash
.venv/bin/python -m tests.foxglove_services_diagnostics  # Сервисы моста и их схемы
.venv/bin/python check.py  # Получить и проверить позу и данные АКБ
tail -n 20 run/bridge.log  # Последние 20 строк лога

# Отправить ping через WebSocket, получить pong и прочитать /sim/state
.venv/bin/python - <<'PYTHON'
from websockets.sync.client import connect
from tests.foxglove_bridge import FoxgloveTestClient, PROTOCOL

with connect("ws://127.0.0.1:8766", subprotocols=[PROTOCOL], proxy=None) as ws:
    client = FoxgloveTestClient(ws)
    call = client.send_call("/sim/control", {"action": "ping"})  # Отправить запрос
    print(client.wait_reply(call))  # Ожидается {'result': 'pong'}
    client.subscribe("/sim/state")  # Подписаться на состояние мира
    client.wait_until(lambda: "/sim/state" in client.samples, "первое сообщение")
    print(client.samples["/sim/state"])  # Проверить fresh, paused и sim_s
PYTHON

# После остановки стенда проверить записи и обновить run/recordings/episodes.json
.venv/bin/python -m bridge.recording.validation run/recordings/*.mcap
```

### Управление моделями
- SDF — физическая симуляция катера и окружающей среды.
- URDF — описание конструкции катера для ROS 2
- Xacro — параметрическая генерация моделей и повторное использование компонентов.

Проверка совместимости моделей и пробных модулей P008: [порядок запуска и результаты](tests/fixtures/p008/README.md).

[P008 в Docker и WSLg с записью каждого прогона и телеметрией Jetson](docs/now/P008-Jetson.md) — `P008_LAN_HOST=192.168.1.30 ./start-p008-wsl.sh`. Укажите адрес компьютера с симулятором.

### Управление Docker
```
# Запустить сервисы без Gazebo
docker compose --profile combined up -d --build maritime_bridge lichtblick

# Запустить все сервисы с аппаратным ускорением Gazebo
docker compose -f compose.yaml -f compose.wslg.yaml --profile mavlink up -d

# Состояние всех контейнеров
docker compose --profile mavlink ps -a

# Логи всех сервисов
docker compose --profile mavlink logs -f

# Проверка аппаратного ускорения
docker compose exec simulator glxinfo -B | grep -E 'Accelerated|renderer string'

# Проверка доступных топиков ROS 2
docker compose exec ros2 /ros_entrypoint.sh ros2 topic list

# Остановка всех сервисов
docker compose --profile mavlink down
```

### Управление
```
docker compose exec ros2 /ros_entrypoint.sh \
  timeout 20 ros2 service call \
  /mavros/cmd/command \
  mavros_msgs/srv/CommandLong \
  "{broadcast: false, command: 183, confirmation: 0, param1: 9.0, param2: 800.0}";
```

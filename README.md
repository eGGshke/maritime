# Maritime

Симулятор катера WAM-V в Gazebo и стенд с камерой HiWatch, ROS 2 и MAVLink. Их можно запускать независимо.

В Foxglove выберите **Foxglove WebSocket** и импортируйте JSON для нужного порта. Для [Lichtblick Web](http://127.0.0.1:8080) используйте [раскладки Lichtblick](lichtblick/).

| Режим | Адрес по умолчанию | Раскладка |
|---|---|---|
| ROS 2 + MAVLink + камера | `ws://127.0.0.1:8768` | [Maritime](foxglove/Maritime.json) |
| Gazebo · WAM-V | `ws://127.0.0.1:8766` | [WAM-V](foxglove/WAM-V.json) |
| ROS 2 / MAVROS | `ws://127.0.0.1:8765` | [MAVLink](foxglove/MAVLink.json) → ROS 2 |
| MAVLink | `ws://127.0.0.1:8767` | [MAVLink](foxglove/MAVLink.json) |
| Модульная модель P008 | `ws://127.0.0.1:18766` | [WAM-V](foxglove/WAM-V.json) |

[MVP](docs/MVP.md) · [План](docs/tasks/README.md) · [WSL2](docs/guides/WSL2.md) · [MAVLink](foxglove/README-MAVLink.md) · [Топики](docs/topics-list)

## Команды

Работайте из корня `maritime/`. Выберите один вариант запуска. Для команд с комментариями в Zsh выполните `setopt interactivecomments`.

### Docker Compose · Windows / WSL2 и Linux

В WSL2 запустите Docker Engine в Ubuntu, а Foxglove — в Windows.

```bash
test -f .env || (umask 077 && cp .env.example .env)  # Создать .env один раз
nano .env  # Настроить сеть и камеру
```

В `.env` укажите IP компьютера (`ROS_DDS_INTERFACE`), узла MAVROS (`ROS_STATIC_PEERS`) и роутера (`MAVLINK_TCP_HOST`). Для камеры заполните `CAM_IP`, `CAM_USER`, `CAM_PASSWORD`. Храните пароль только локально.

| Что запустить | Команда |
|---|---|
| Стенд без Gazebo и трекера | `docker compose --profile combined --profile lichtblick up -d --build maritime_bridge lichtblick` |
| Все 7 сервисов без окна Gazebo | `docker compose --profile '*' up -d --build` |
| Все 7 сервисов с окном и GPU в WSL2 (WSLg, `/dev/dxg`) | `docker compose -f compose.yaml -f compose.wslg.yaml --profile '*' up -d --build` |

Для кнопок камеры и приводов выполните `python3 extensions/actuators/package.py` и перетащите `extensions/actuators/maritime-actuators.foxe` в клиент. Кнопки приводов требуют `ROS_ACTUATOR_ENABLE=1` в `.env` после проверки каналов и PWM.

### macOS · [Gazebo Harmonic](https://gazebosim.org/docs/harmonic/install_osx/)

```bash
# Первая установка через Homebrew
brew tap osrf/simulation
brew trust osrf/simulation
brew install gz-harmonic qt@5 cmake eigen python@3.14
python3.14 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -r requirements.txt
./build.command && ./start.command  # Сборка и запуск
```

### Windows / WSL2 и Linux · Gazebo Jetty без Docker

Установка WSL2 из PowerShell — `wsl --install -d Ubuntu-26.04`. В Ubuntu 26.04 amd64 работайте из домашнего каталога Linux.

```bash
./install-wsl.sh  # Один раз, от обычного пользователя
./build.command && ./start.command  # Сборка и запуск
```

### Остальные команды и примеры

<details><summary>Docker · сервисы, логи, GPU и остановка</summary>

```bash
docker compose up -d --build  # ROS 2 и симулятор без окна
docker compose up -d --build simulator  # Только Gazebo
docker compose up -d --build ros2  # Только ROS 2
docker compose --profile mavlink up -d --build mavlink  # Мост MAVLink
docker compose --profile camera up -d --build ros2 camera  # Камера на 8765
docker compose --profile lichtblick up -d lichtblick  # Веб-клиент
docker compose --profile '*' ps -a  # Состояние
docker compose --profile '*' logs -f --tail=50  # Журналы, выход по Ctrl+C
docker compose exec simulator glxinfo -B | grep -E 'Accelerated|renderer string'  # GPU
docker compose --profile '*' down  # Остановить проект, сохранить тома
```

</details>

<details><summary>Локальный симулятор · запуск, диагностика и записи MCAP</summary>

```bash
./start.command --headless  # Без окна
./start.command --client=lichtblick  # Клиенты — foxglove, lichtblick, lichtblick-web, none
./start.command --test  # Пробный запуск со снимком экрана
WAMV_RECORD_DISABLE=1 ./start.command  # Без записи
./gui.command  # Открыть окно
tail -n 20 run/bridge.log  # Последние сообщения моста
.venv/bin/python -m tests.foxglove_services_diagnostics  # Сервисы Foxglove
.venv/bin/python check.py  # Поза и заряд АКБ
./stop.command  # Остановить симулятор
.venv/bin/python -m bridge.recording.validation run/recordings/*.mcap  # Обновить episodes.json
```

В Docker перед `down` выполните `docker compose stop simulator`, затем `docker compose cp simulator:/opt/maritime/run/recordings ./recordings`.

В доверенной сети смотрите журнал через `nc 192.168.1.30 5760`, телеметрию без управления — через `ws://192.168.1.30:5761`. Подставьте IP симулятора.

</details>

<details><summary>Foxglove · двигатели, среда и запрос из Python</summary>

В **Service Call** на `8766` укажите сервис и JSON. Двигатели `left` и `right` управляются независимо.

| Сервис | Пример запроса |
|---|---|
| `/sim/control` | `{"action":"ping"}` |
| `/wamv/engine/control` | `{"engine":"left","action":"start"}` |
| `/wamv/engine/control` | `{"engine":"left","action":"stop"}` |
| `/sim/environment/control` | `{"target":"wind","action":"set","values":{"east_mps":3,"north_mps":0}}` |
| `/sim/environment/control` | `{"target":"current","action":"set","values":{"east_mps":0.3,"north_mps":0}}` |
| `/sim/environment/control` | `{"target":"waves","action":"set","values":{"height_m":1,"period_s":5,"direction_deg":90}}` |
| `/sim/environment/control` | `{"target":"light","action":"set","values":{"diffuse_scale":0.5}}` |
| `/sim/environment/control` | `{"target":"wind","action":"reset"}` |

Вращение проверяйте по `actual_running` в `/wamv/engine/left/state` или `/wamv/engine/right/state`. Параметры среды — по `observed` в `/sim/environment/state`. [Пределы](bridge/config/environment.toml).

```bash
# Получить pong и первое сообщение о состоянии мира
.venv/bin/python - <<'PY'
from websockets.sync.client import connect
from tests.foxglove_bridge import FoxgloveTestClient, PROTOCOL

with connect("ws://127.0.0.1:8766", subprotocols=[PROTOCOL], proxy=None) as ws:
    client = FoxgloveTestClient(ws)
    print(client.wait_reply(client.send_call("/sim/control", {"action": "ping"})))
    client.subscribe("/sim/state")
    client.wait_until(lambda: "/sim/state" in client.samples, "состояние мира")
    print(client.samples["/sim/state"])
PY
```

</details>

<details><summary>Gazebo · топики, сервисы, ветер, течение и пауза</summary>

В Docker сначала выполните `docker compose exec simulator bash`. Команды `gz` обходят журнал команд моста.

```bash
source env.sh  # В каждом терминале Gazebo
gz topic -l  # Топики
gz service -l  # Сервисы
gz topic -i -t /ocean_current  # Тип и подписчики
gz service -i -s /model/wamv/engine/left/control  # Схема сервиса двигателя
gz topic -e -t /world/sydney_regatta/stats -n 1  # Время и пауза
gz topic -e -t /model/wamv/battery/main/state -n 1  # АКБ
gz topic -e -t /wamv/engine/joint_state -n 1  # Состояние винтов
gz topic -f -t /wamv/engine/joint_state -d 5  # Частота за 5 с
gz topic -e -t /gazebo/wavefield/physics -d 5  # Физика волн
gz topic -e -t /gazebo/wavefield/visual -d 5  # Визуализация волн
gz service -s /world/sydney_regatta/scene/info --reqtype gz.msgs.Empty \
  --reptype gz.msgs.Scene --timeout 2000 --req ''  # Описание сцены

# Приём. Выберите подписку до отправки, выход по Ctrl+C
gz topic -e -t /ocean_current
gz topic -e -t /world/sydney_regatta/wind

# Отправка в другом терминале после source env.sh
gz topic -t /ocean_current -m gz.msgs.Vector3d -p 'x: 0.3 y: 0 z: 0'  # На восток, 0,3 м/с
gz topic -t /ocean_current -m gz.msgs.Vector3d -p 'x: 0 y: 0 z: 0'  # Сброс течения
gz topic -t /world/sydney_regatta/wind -m gz.msgs.Wind \
  -p 'enable_wind: true linear_velocity { x: 0 y: 3 z: 0 }'  # На север, 3 м/с
gz topic -t /world/sydney_regatta/wind -m gz.msgs.Wind \
  -p 'enable_wind: true linear_velocity { x: 0 y: 0 z: 0 }'  # Без ветра

# Остановите винты. Для продолжения замените true на false
gz service -s /world/sydney_regatta/control --reqtype gz.msgs.WorldControl \
  --reptype gz.msgs.Boolean --timeout 3000 --req 'pause: true'
gz topic -e -t /world/sydney_regatta/stats -n 2  # Проверить paused и sim_time
```

</details>

<details><summary>MAVLink Router · подключение без Docker</summary>

В локальном окружении выберите TCP или UDP. Подставьте IP роутера. Порт WebSocket — `8767`.

```bash
.venv/bin/python -m pip install -r foxglove/requirements-mavlink.txt  # Один раз
.venv/bin/python -m tools.mavlink --tcp-host 192.168.1.10 --tcp-port 5760  # TCP
.venv/bin/python -m tools.mavlink --source-ip 192.168.1.10 --udp-port 14553  # UDP
```

</details>

<details><summary>ROS 2 · топики, камера, приводы и ARM/DISARM</summary>

```bash
docker compose exec ros2 /ros_entrypoint.sh bash  # Войти в контейнер
source /opt/maritime-ros/install/local_setup.bash  # Подключить интерфейсы Maritime
ros2 topic list -t  # Топики и типы
ros2 service list -t --no-daemon --spin-time 15  # Дождаться обнаружения MAVROS
ros2 topic echo --once /mavros/state  # Связь и состояние armed
ros2 topic echo --once /mavros/rc/out  # PWM по данным автопилота
ros2 topic echo --once /bekt/camera/state  # Положение камеры и доступность PTZ
ros2 topic hz /bekt/camera/image_raw/compressed  # Частота кадров, выход по Ctrl+C
```

**Реальное оборудование.** Выполняйте команды по одной на безопасном стенде. Сверьте выходы и допустимые PWM. MAVROS принимает прямые команды независимо от `ROS_ACTUATOR_ENABLE`.

| Действие в контейнере | Пример |
|---|---|
| Камера влево | `ros2 service call /bekt/camera/control maritime_camera_interfaces/srv/CameraControl "{action: left}"` |
| Остановка камеры | `ros2 service call /bekt/camera/control maritime_camera_interfaces/srv/CameraControl "{action: stop}"` |
| Выход 9, 1200 мкс | `timeout 20 ros2 service call /mavros/cmd/command mavros_msgs/srv/CommandLong "{broadcast: false, command: 183, confirmation: 0, param1: 9.0, param2: 1200.0}"` |
| ARM | `ros2 service call /mavros/cmd/arming mavros_msgs/srv/CommandBool "{value: true}"` |
| DISARM | `ros2 service call /mavros/cmd/arming mavros_msgs/srv/CommandBool "{value: false}"` |

Для камеры также доступны `right`, `up`, `down`, `zoom_in`, `zoom_out`. После ARM/DISARM проверьте `armed` в `/mavros/state`. Выход из контейнера — `exit`.

</details>

<details><summary>XREAL One Pro · OpenTrack и управление камерой</summary>

В OpenTrack направьте UDP на IP WSL2, порт `4242`. В `.env` укажите IP отправителя в `HEAD_TRACKING_SOURCE_IP`.

```bash
# Проверить UDP до запуска трекера. Порт 4242 должен быть свободен
docker compose --profile head_tracking run --rm --build --no-deps head_tracking probe --duration 30
docker compose --profile head_tracking up -d --build head_tracking  # Камера и трекер, режим MANUAL
docker compose --profile head_tracking exec head_tracking python3 -m tools.head_tracking status  # Режим и углы головы
```

Замените `status` на `enable` для слежения, `recenter` для новой нейтрали, `hold` для паузы или `manual` для ручного управления.

</details>

<details><summary>P008 · модульная модель и проверка</summary>

```bash
./start-p008.command  # Запуск с PnP
./start-p008.command --regenerate --pnp-off  # Пересобрать модель без PnP
P008_LAN_HOST=192.168.1.30 ./start-p008-wsl.sh  # WSLg, подставьте IP симулятора
bash tests/fixtures/p008/run.sh  # Проверка в Docker
bash tests/fixtures/p008/run.sh --native-simulator  # macOS, ROS 2 в Docker
```

[Модель и сценарии](tests/fixtures/p008/README.md) · [Jetson и архивы](docs/guides/P008-Jetson.md)

</details>

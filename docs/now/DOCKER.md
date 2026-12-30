# Maritime в Docker Compose

Целевое окружение: Docker Engine и плагин Compose v2 непосредственно в
Ubuntu 26.04 (WSL2 mirrored или Linux amd64). Обычный запуск macOS через
Homebrew и Gazebo Harmonic остаётся без изменений. Docker Desktop не
заменяет сетевой стек самой WSL: для связи DDS с удалённым ROS2 рекомендуется
именно Docker Engine внутри Ubuntu. На macOS не подтверждён DDS-доступ к LAN
из Docker Desktop; образ симулятора amd64 потребует эмуляции на Apple Silicon.

## Состав стенда

| Сервис Compose | Образ и зависимости | Подключение по умолчанию |
|---|---|---|
| `simulator` | Ubuntu 26.04, Gazebo Jetty, CMake, C++ SDK, Python bindings, виртуальное окружение и плагины Maritime | `ws://127.0.0.1:8766` управление, TCP 5760 журналы, WebSocket 5761 телеметрия только для чтения |
| `ros2` | Официальный `ros:lyrical-ros-base-resolute`, Cyclone DDS, MAVROS messages, Foxglove Bridge | `ws://127.0.0.1:8765` |
| `mavlink` | Ubuntu 26.04, Python, pymavlink, Foxglove SDK | `ws://127.0.0.1:8767`, профиль `mavlink` |

ROS2-контейнер подключается к уже работающему на `192.168.1.10` MAVROS.
Не запускает второй MAVROS, MAVLink Router или автопилот. Прямой MAVLink-мост
не требуется для работы ROS2. Gazebo и его Python-мост работают в одном
контейнере, поэтому сохраняют прежний Gazebo Transport на loopback.
Это три самостоятельных процесса/контейнера, а не новый ROS-адаптер Gazebo.

Foxglove Desktop или существующий веб-клиент остаются интерфейсом пользователя.
`foxglove_bridge` — WebSocket-сервер, а не веб-сайт Foxglove Studio.
Собственный образ Studio не включён: закрытый/недоступный registry не является
зависимостью этого стенда.

## Запуск

Установить Docker Engine и Compose v2 по инструкции Docker для Ubuntu.
Из корня репозитория один раз скопировать настройки:

```bash
cp .env.example .env
docker compose up -d --build
```

`.env` — локальные настройки, не попадает в Git. Измените IP удалённого ROS2,
domain ID и порты при необходимости. При смене конфигурации выполните
`docker compose up -d` повторно; после изменения исходников — `--build`.
На хосте не нужно устанавливать ROS2, Gazebo, Python-пакеты и C++ SDK отдельно.
Первичная сборка загружает системные пакеты и компилирует плагины; для неё
нужен доступ к официальным репозиториям Ubuntu, OSRF, ROS и PyPI.
Параллелизм сборки задаётся `MARITIME_BUILD_JOBS`.

Запуск только одного сервиса:

```bash
docker compose up -d --build ros2
docker compose up -d --build simulator
docker compose --profile mavlink up -d --build mavlink
```

Последняя команда включает пассивный приём TCP MAVLink. Для UDP установите
`MAVLINK_TRANSPORT=udp`, `MAVLINK_UDP_PORT` и `MAVLINK_SOURCE_IP` в `.env`,
затем повторите запуск профиля. Можно также заменить параметры разовым
вызовом (не одновременно со штатным контейнером):

```bash
docker compose --profile mavlink stop mavlink
docker compose --profile mavlink run --rm mavlink \
  --udp-port 14553 --source-ip 192.168.1.10
```

Если нужен прямой сервис кнопок A/B, проверьте назначение выхода и PWM по
паспорту привода. В `.env` задайте `MAVLINK_SYSTEM_ID`, `MAVLINK_SERVO_CHANNEL`,
`MAVLINK_PWM_A`, `MAVLINK_PWM_B`, `MAVLINK_PWM_MIN`, `MAVLINK_PWM_MAX`
и только затем `MAVLINK_SERVO_ENABLE=1`. Эквивалентные параметры CLI —
`--servo`, `--system-id`, `--servo-pwm-range`. См.
[контракт MAVLink](../../foxglove/README-MAVLink.md).
Ни Compose, ни загрузка образов сами не отправляют команды исполнительным
механизмам.

## ROS2 и Foxglove

Подключитесь к `ws://127.0.0.1:8765` и импортируйте [MAVLink.json](../../foxglove/MAVLink.json)
в Foxglove или [ROS2.json](../../lichtblick/ROS2.json) в Lichtblick.
На вкладке **ROS 2 · 8765** доступны кнопки **ARM** и **DISARM**, два
редактируемых запроса управления приводами и ответы MAVROS.
Перед отправкой [проверьте выход и PWM](../../foxglove/README-MAVLink.md#команды-через-ros-2).
Для остальных вкладок раскладки Foxglove нужен прямой мост на порту `8767`.

В ROS2-контейнере принудительно
выбран `rmw_cyclonedds_cpp`, так же как на компьютере с MAVROS Humble.
Типы `mavros_msgs/srv/CommandLong` и `mavros_msgs/srv/CommandBool` установлены локально. Для соединения с
удалённым ROS2 используются `ROS_DOMAIN_ID`, `ROS_AUTOMATIC_DISCOVERY_RANGE`
и `ROS_STATIC_PEERS` из `.env` (несколько peer-адресов через `;`).

Cyclone DDS должен использовать интерфейс локальной сети, через который
доступен MAVROS. При нескольких адаптерах WSL2 автоматический выбор может
объявить адрес другой сети и не обнаружить удалённые ноды. Compose задаёт
`CYCLONEDDS_URI` для всего контейнера `ros2`, включая клиенты `docker compose exec`.
По умолчанию выбран локальный IP `192.168.1.30`, а не имя `eth1` — имя
интерфейса может измениться после перезапуска WSL2. В `.env` доступны варианты:

| `ROS_DDS_INTERFACE_TYPE` | `ROS_DDS_INTERFACE` | Назначение |
|---|---|---|
| `address` (по умолчанию) | `192.168.1.30` | Выбор по локальному IP WSL2, полученному из `ip route get 192.168.1.10` |
| `name` | `eth1` | Привязка к конкретному интерфейсу по имени |
| `autodetermine` | `true` | Автоматический выбор Cyclone DDS, если нет конфликтующих адаптеров |

IP интерфейса должен принадлежать локальному компьютеру, а не удалённому
MAVROS (`ROS_STATIC_PEERS`). Если `.env` создан до появления этих параметров,
Compose использует указанный выше адрес по умолчанию. После изменения `.env`
достаточно пересоздать контейнер ROS2 без сборки образа и остановки Gazebo:

```bash
docker compose up -d --force-recreate --no-deps ros2
docker compose exec ros2 printenv CYCLONEDDS_URI
```

Справка: [выбор сетевого интерфейса Cyclone DDS](https://cyclonedds.io/docs/cyclonedds/latest/config/network_interfaces.html).

Диагностика из контейнера:

```bash
docker compose exec ros2 /ros_entrypoint.sh ros2 topic list -t --no-daemon --spin-time 15
docker compose exec ros2 /ros_entrypoint.sh ros2 service list -t --no-daemon --spin-time 20
docker compose exec ros2 /ros_entrypoint.sh ros2 interface show mavros_msgs/srv/CommandLong
docker compose exec ros2 /ros_entrypoint.sh ros2 interface show mavros_msgs/srv/CommandBool
docker compose exec ros2 bash
# В интерактивном bash при необходимости: source /opt/ros/lyrical/setup.bash
```

Сверьте вывод `ros2 service list -t` с двумя сервисами, разрешёнными в Foxglove Bridge.
Команда `interface show` проверяет только локальное описание типа.

| Сервис | Тип | Панели |
|---|---|---|
| `/mavros/cmd/command` | `mavros_msgs/srv/CommandLong` | Рулевой шток и сервопривод |
| `/mavros/cmd/arming` | `mavros_msgs/srv/CommandBool` | ARM и DISARM |

Сервис `/mavros/cmd/command` принимает **разные MAVLink-команды**.
Foxglove Bridge не проверяет PWM. Привязка по умолчанию — 127.0.0.1.
При необходимости предоставить телеметрию другим компьютерам, сначала
отключите вызов сервисов (`ROS_FOXGLOVE_CAPABILITIES=[connectionGraph]`),
затем измените `ROS_FOXGLOVE_HOST` на нужный адрес и ограничьте порт
брандмауэром. Не публикуйте управляющие сервисы в недоверенной сети.

## Единое подключение MAVLink и ROS2

Запуск без Gazebo (из корня проекта в WSL2):

```bash
docker compose --profile combined up -d --build maritime_bridge lichtblick
```

Сервис `maritime_bridge` автоматически запускает `ros2` и `mavlink` и слушает
`ws://127.0.0.1:8768` (порт `MARITIME_BRIDGE_PORT`). В Foxglove или в Lichtblick
(`http://localhost:8080`) импортируйте `Maritime.json` из папки соответствующего
клиента. Исходные адреса `8765` и `8767` и отдельные раскладки сохранены.
Мост принимает оба подпротокола WebSocket, переносит JSON и CDR без декодирования,
разделяет идентификаторы источников и передаёт каждый сервисный запрос только
его владельцу. При потере источника его объявления отзываются, а ожидающие
запросы завершаются ошибкой; команды не повторяются автоматически. Для каждого
клиента создаются отдельные соединения с источниками. Через общий адрес
поддерживаются подписки и вызовы разрешённых сервисов; граф соединений,
публикация клиентских топиков, параметры и assets остаются за пределами моста.
Управляющий адрес привязан к loopback, ограничения исходных мостов сохраняются.

```bash
docker compose logs -f maritime_bridge
docker compose --profile combined --profile lichtblick down
```

## Сеть и WSL2

Compose использует `network_mode: host` вместо проброса отдельных портов:
DDS должен объявлять доступные удалённому компьютеру адреса и принимать
динамические UDP-порты. Docker Engine должен работать в той же Ubuntu WSL2,
где настроен mirrored networking и ранее подтверждена связь с ROS2.
Разрешите в брандмауэре Hyper-V только необходимый UDP-диапазон DDS
для используемого domain ID и доверенного IP, а также нужные TCP-порты
для [журналов и телеметрии](NETWORK.md). Docker Compose сам не меняет правила
Windows. Порты всех сервисов разделены; не запускайте параллельно штатные
сценарии `start.command` и Compose на одинаковых портах.

Если Gazebo не получает сообщения на loopback, см. диагностику в
[WSL2.md](WSL2.md). Host networking в Docker Desktop требует отдельного
включения и не гарантирует обнаружение DDS из LAN; рекомендованный вариант
для Windows — нативный Docker Engine в Ubuntu WSL2.

## GUI Gazebo в WSLg (необязательно)

Обычный `compose.yaml` запускает симулятор без окна с программным OpenGL.
Для окна Gazebo и аппаратного ускорения добавьте `compose.wslg.yaml`.
В Ubuntu должны быть доступны WSLg, `DISPLAY`, `/mnt/wslg/.X11-unix`,
`/dev/dxg` и `/usr/lib/wsl`. Последний каталог подключается целиком только
для чтения, включая библиотеки и драйверы Windows.

```bash
# Запустить Gazebo с GPU и ROS 2 из корня проекта
docker compose -f compose.yaml -f compose.wslg.yaml up -d simulator ros2

# Проверить OpenGL внутри контейнера
docker compose exec simulator glxinfo -B | grep -E 'Accelerated|OpenGL renderer'

# После появления сцены проверить драйвер самого Gazebo
docker compose exec simulator sh -c 'grep -E "GL_VENDOR|GL_RENDERER" ~/.gz/rendering/ogre2.log'
```

В режиме GPU ожидаются `Accelerated: yes` и `GL_RENDERER = D3D12 (...)`
с названием видеокарты. Для WSLg по умолчанию действует
`MARITIME_SOFTWARE_RENDERING=0`. Compose выбирает файл из `docker/wslg/`,
который задаёт драйвер Mesa для всего контейнера, включая `docker compose exec`.

Если D3D12 недоступен, запустите окно с программным рендерером `llvmpipe`.
Команда перезапустит только симулятор. Предварительно завершите текущий опыт.

```bash
# Перейти на CPU
MARITIME_SOFTWARE_RENDERING=1 docker compose -f compose.yaml -f compose.wslg.yaml up -d --no-deps simulator

# Вернуться на GPU
MARITIME_SOFTWARE_RENDERING=0 docker compose -f compose.yaml -f compose.wslg.yaml up -d --no-deps simulator
```

Для постоянного выбора режима задайте переменную в `.env`. Пересборка образа
при смене режима не требуется. При каждом `up` для GUI указывайте оба файла
Compose, иначе симулятор вернётся к запуску без окна.

## Журналы, записи и остановка

```bash
docker compose ps
docker compose logs -f ros2
docker compose exec simulator tail -f run/server.log run/bridge.log
docker compose cp simulator:/opt/maritime/run ./docker-run-copy
docker compose down
```

Потоки симулятора запускаются и останавливаются вместе с `start.command`.
Именованный том `simulator-run` сохраняет журналы и MCAP после `down`;
`down -v` удалит его содержимое. После запуска нового сеанса журналы
перезаписываются, предыдущие MCAP сохраняются.

## Проверки после сборки

```bash
docker compose config
docker compose run --rm --no-deps simulator ctest --test-dir build --output-on-failure
docker compose run --rm --no-deps simulator .venv/bin/python -m unittest discover -s tests -t .
```

Сквозную проверку ROS2-сервисов и Gazebo следует выполнять в WSL2/LAN;
проверки структуры Compose и unit-тесты не подтверждают связь с реальным
автопилотом. Ссылки: [Docker host networking](https://docs.docker.com/engine/network/drivers/host/),
[ROS Docker Official Image](https://hub.docker.com/_/ros),
[Gazebo Jetty](https://gazebosim.org/docs/jetty/install_ubuntu/).

### Удержание рулевого штока и сервопривода

В раскладках `Maritime.json` (вкладка ROS 2), `foxglove/MAVLink.json` и
`lichtblick/ROS2.json` используются две панели расширения `maritime.actuators`.
Соберите пакет на WSL2 без npm:

```bash
python3 extensions/actuators/package.py
```

Перетащите `extensions/actuators/maritime-actuators.foxe` в окно Foxglove или
в открытую страницу Lichtblick; установите расширение перед импортом раскладки.
Перезапустите клиент, если панели не появились. В случае другой схемы имён
панелей в версии клиента удалите отсутствующую панель и добавьте `Rudder` или
`Servo` из расширения `maritime.actuators` через Add panel.

В `.env` проверьте параметры обоих каналов (`ROS_RUDDER_*`, `ROS_SERVO_*`),
общие пределы `ROS_ACTUATOR_PWM_MIN/MAX` и явно разрешите управление
`ROS_ACTUATOR_ENABLE=1` только на безопасном стенде. По умолчанию выходы
1 и 9, PWM 500 / 1500 / 2500 мкс, удержание 600 мс. Пересоберите сервисы:

```bash
docker compose --profile combined up -d --build maritime_bridge lichtblick
```

Нажатие «Влево» / «Вправо» выбирает один PWM; каждые 150 мс панель продлевает
удержание. Отпускание, потеря фокуса, закрытие/смена вкладки посылают запрос
центра. Если продление пропало, независимый ROS2-контроллер снимает удержание
по монотонному времени. Он посылает `MAV_CMD_DO_SET_SERVO` через MAVROS,
последовательно для обоих каналов; при задержанном ответе центр может ожидать
завершения предыдущей команды (тайм-аут 6 с). Неудачное центрирование повторяется,
движение не повторяется. Контроллер не отправляет ничего при загрузке панели.

Ответ сервиса — принятие запроса, фактический PWM сверяйте по `/mavros/rc/out`
и `/mavlink/SERVO_OUTPUT_RAW`. Потеря связи с MAVROS/автопилотом или аварийное
завершение WSL2 не позволяет гарантировать физический возврат: на реальном
оборудовании требуется независимая защита автопилота. Этот watchdog относится
только к новым панелям, не к произвольным вызовам CommandLong или прямым A/B.

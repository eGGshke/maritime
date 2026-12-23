# Gazebo Maritime · WAM-V и Foxglove

[План обучения](../PLAN.md) · [Кадр из Gazebo](shots/live.png) · [Мир](sim/worlds/sydney_regatta.sdf) · [Катер](sim/models/wam-v/model.sdf) · [Вода](sim/models/coast_waves/model.sdf)

Рабочая папка для всего учебного кода — `develop/maritime/`. Основной стенд запускает WAM-V в Sydney Regatta и передаёт положение катера и состояние батареи в Foxglove. Он собран на базе [примера для Gazebo Sim 8](https://gazebosim.org/api/sim/8/surface_vehicles.html) под macOS на Apple Silicon с Metal. ROS 2 и Docker для этого запуска не нужны. Соревновательные задачи VRX и управление через автопилот в комплект не входят.

## Текущая задача

В [рабочем плане](../PLAN.md) четыре приоритета. Сначала управление из Foxglove, затем датчики и параметры существующего WAM-V, изменение среды на ходу и две камеры. Создание 3D-моделей изучаем обзорно.

**[Занятие 5](../05-foxglove-control.md)** посвящено паузе, 125 шагам и возобновлению симуляции из Foxglove. [Мост](bridge.py) передаёт позу и батарею, а сервис `/sim/control` пока отвечает только на `ping`. [Проверку Service Call](../05-foxglove-control.md#515-проверка-ping-в-desktop) можно выполнить без Gazebo. Независимый пример управления миром уже работает через [Python и Gazebo Transport](#topic-и-service-на-python).

## Запуск

В Finder открой [start.command](start.command). Скрипт запустит сервер, GUI, Python-мост и Foxglove. Закрытие запущенного этим способом окна Gazebo остановит сервер и мост. Foxglove останется открыт.

- [gui.command](gui.command) открывает окно, если сервер уже работает, или запускает весь стенд.
- [stop.command](stop.command) завершает только сеанс Sydney Regatta. Первую сессию запускали по частям, для её полной остановки используй этот файл.
- [build.command](build.command) пересобирает плагины после изменения C++. При отсутствии библиотек запуск вызывает сборку автоматически.

**Результат P0 (23.12.2026):** устранена ошибка линковки `duplicate symbol '_GzPluginHook'`. `sim/CMakeLists.txt` содержит отдельные цели `WamvKeys` и `WamvDrive`; GUI-исходник больше не входит в другие библиотеки и тест. В чистой сборке `build/p0-clean.QH5Da0/` успешно собраны все семь библиотек и `WamvKeysTest`. `gz plugin --info` подтвердил отдельные регистрации GUI и серверного плагина. Рабочие библиотеки в корне `build/` не заменялись; перед следующим запуском достаточно выполнить `./build.command`. [Разбор P0](../../chat-bpla/current.md#p0--границы-целей-cmake).

**Текущий статус P1.1 (23.12.2026):** после самостоятельных исправлений Даниила `WamvDrive`, `WamvKeys` и `WamvKeysTest` успешно собраны в отдельном каталоге `build/p0-clean.QH5Da0`. Метаданные плагинов проверены. Из stdin проверены все 16 масок `Mix`, пять неверных входов и переходы автомата с тестовыми двойниками транспорта/часов, включая ошибку любого из двух Publish и повтор стоп-команды. Интеграционный тест дважды не дождался подключения к клавиатуре или движителям; при повторе с изолированной домашней директорией лог подтверждает загрузку WamvDrive и обоих движителей. Причина тайм-аута не установлена. Рабочие библиотеки и исходники ассистент не менял. [Повторное ревью](../../chat-bpla/current.md#p11--проверка-исправленного-варианта).

В Foxglove при необходимости выбери Foxglove WebSocket и адрес `ws://127.0.0.1:8766`. При паузе в Gazebo новые точки перестанут поступать, а после продолжения расчёта графики снова начнут обновляться. Чтобы вернуть катер в кадр, дважды щёлкни по `wamv` в дереве сцены.

## Управление катером с клавиатуры

Щёлкни по воде в окне Gazebo и убедись, что время симуляции идёт. Удерживай клавиши, следя за подсветкой на панели WASD. Буквы Л и П показывают заданную тягу левого и правого винтов в ньютонах. Работает и русская раскладка ЦФЫВ.

| Клавиши | Манёвр | Л, Н | П, Н |
|---|---|---:|---:|
| W | Вперёд | 40 | 40 |
| S | Назад | −40 | −40 |
| A | Разворот влево | −20 | 20 |
| D | Разворот вправо | 20 | −20 |
| W + A | Вперёд и влево | 20 | 60 |
| W + D | Вперёд и вправо | 60 | 20 |

Отпусти все клавиши или нажми пробел для сброса тяги. Катер сохранит ход по инерции. При переключении в другое окно управление с клавиатуры сбрасывается, поэтому открой графики рядом с Gazebo заранее.

В [разборе занятия 4](../../chat-bpla/lessons/04-world-control.md#от-клавиши-w-до-графика-скорости) можно проследить путь команды до Foxglove и сравнить ток и скорость во время разгона и после снятия тяги.

[WamvKeys](sim/src/WamvKeys.cc) передаёт состояние нажатых клавиш в `/model/wamv/keyboard` каждые 50 мс, при отпускании последней клавиши отправляет ноль. [WamvDrive](sim/src/WamvDrive.cc) [рассчитывает тягу](sim/src/WamvControl.hh) и публикует её в двух топиках `cmd_thrust`. На паузе или после 300 мс без сообщений он сбрасывает тягу, заданную с клавиатуры. При прямом управлении из терминала обнуляй команды обоим винтам самостоятельно.

Проверка панели и движения без изменения рабочей сцены из папки `develop/maritime/` выполняется так

```bash
source env.sh
./build.command
cmake --build build --target WamvKeysTest --parallel 4
./build/WamvKeysTest
.venv/bin/python -m tests.wasd_integration
```

## Графики WAM-V в Foxglove

В меню раскладок справа вверху выбери **WAM-V · Движение и питание**. Если раскладки нет в списке, выбери **Import from file…** и открой [JSON с восемью панелями](foxglove/WAM-V%20%C2%B7%20%D0%94%D0%B2%D0%B8%D0%B6%D0%B5%D0%BD%D0%B8%D0%B5%20%D0%B8%20%D0%BF%D0%B8%D1%82%D0%B0%D0%BD%D0%B8%D0%B5.json). Скрипт расчёта скоростей встроен. Прежняя раскладка с циклом ×60 сохранена в Foxglove под именем «WAM-V · Демо питания (архив)». Также доступны [шесть графиков движения](foxglove/WAM-V%20%C2%B7%20%D0%94%D0%B2%D0%B8%D0%B6%D0%B5%D0%BD%D0%B8%D0%B5.json) и [резервная копия Default](foxglove/Default-WAM-V-backup.json).

В первых трёх столбцах показано движение WAM-V.

| Ряд | Слева | В центре | Справа |
|---|---|---|---|
| Положение и ориентация | Траектория X–Y в метрах с масштабом 1:1 | Высота модели Z, м | Угол рыскания от оси X, ° |
| Скорости | Модуль скорости в плоскости XY, м/с | Скорость по Z, м/с, плюс вверх | Скорость рыскания, °/с |

У пяти временных графиков общая шкала времени записи Foxglove. [WamvMotion.ts](foxglove/WamvMotion.ts) вычисляет скорости по разностям двух соседних поз и времени Gazebo `sim_s`. Скрипт учитывает переход через ±180° и пропускает расчёт при повторе или сбросе времени, а также при интервале свыше 0,5 с. Результат доступен в Foxglove по пути `/foxglove_script/wamv_motion`. Если поменяешь скрипт в Foxglove, обнови экспорт JSON и копию TypeScript в проекте.

### Аккумулятор WAM-V

В правом столбце расположены графики `/wamv/battery.soc_pct` и `/wamv/battery.current_a`. Плюс означает зарядку, минус — разряд. В [модели катера](sim/models/wam-v/model.sdf) настроен [LinearBatteryPlugin Gazebo Sim 8](https://gazebosim.org/api/sim/8/battery.html). Сервер публикует `gz.msgs.BatteryState` в `/model/wamv/battery/main/state`. Мост также передаёт `voltage_v`, `charge_ah`, `capacity_ah`, `power_w`, `status` и `sim_s`. Знак мощности совпадает со знаком тока. Для определения направления потока энергии смотри на ток, поскольку при подключённой зарядке потребление может превышать мощность источника.

Параметры выбраны для обучения. При новом запуске в батарее 32 из 40 А·ч (80 %). Бортовая нагрузка 24 Вт даёт около −0,49 А на стоянке. На паузе без ручных шагов расход останавливается. Ускорения времени батареи нет.

[PropellerLoad.cc](sim/src/PropellerLoad.cc) читает фактическую угловую скорость каждого шарнира винта из `JointVelocity`. Для каждого двигателя принята приближённая зависимость мощности от оборотов `750 × min(|ω| / 100, 1)³` Вт при ω в рад/с. Нагрузки двух винтов складываются через компоненты `BatteryPowerLoad`. Реверс тоже расходует заряд. Параметры не калибровались по реальному катеру. В журнале GUI Gazebo 8.15 возможна строка о невозможности десериализовать `BatteryPowerLoadInfo`. Этот внутренний компонент используется сервером. В Foxglove поступает отдельное сообщение `BatteryState`.

### Как проверить движение и зарядку

После старта команды тяги равны нулю. Волны вызывают качку и небольшой дрейф. На графике X–Y проверяй диапазон осей в метрах. Для наблюдения движения в Gazebo можно дважды щёлкнуть по `wamv` и оставить в кадре часть берега.

В терминале выполни команды из папки проекта. Первый блок только читает данные.

```bash
cd /Users/user/dev/bpla/develop/maritime
source env.sh
gz topic -e -t /model/wamv/battery/main/state -n 2 --json-output
```

Следующий блок даёт каждому виртуальному винту 40 Н на пять секунд по часам и затем снимает тягу. Катер по инерции продолжит движение. При прерывании явно повтори последние две команды с нулевой тягой.

```bash
gz topic -t /model/wamv/joint/left_engine_propeller_joint/cmd_thrust -m gz.msgs.Double -p 'data: 40'
gz topic -t /model/wamv/joint/right_engine_propeller_joint/cmd_thrust -m gz.msgs.Double -p 'data: 40'
sleep 5
gz topic -t /model/wamv/joint/left_engine_propeller_joint/cmd_thrust -m gz.msgs.Double -p 'data: 0'
gz topic -t /model/wamv/joint/right_engine_propeller_joint/cmd_thrust -m gz.msgs.Double -p 'data: 0'
```

Виртуальную зарядку можно подключить и отключить вручную. Выполняй команды отдельно. При включении зарядки на стоянке ток около +9,51 А. В [LinearBatteryPlugin версии 8](https://github.com/gazebosim/gz-sim/blob/gz-sim8/src/systems/battery_plugin/LinearBatteryPlugin.cc#L628-L634) зарядный ток подаётся при уровне ниже 90 %.

```bash
gz topic -t /model/wamv/battery/main/recharge/start -m gz.msgs.Boolean -p 'data: true'
```

```bash
gz topic -t /model/wamv/battery/main/recharge/stop -m gz.msgs.Boolean -p 'data: true'
```

Для проверки без изменения текущей сцены после `source env.sh` выполни `.venv/bin/python -m tests.battery_integration`. [Тест](tests/battery_integration.py) поднимет отдельный сервер и мост на свободном порту, проверит тягу, реверс, паузу, зарядку и согласованность тока с изменением заряда. После теста оба процесса завершатся.

## Где менять код

Модули Python-моста размещаем в [bridge/](bridge/), разделяя их по задачам на небольшие модули. Для [практики 5.2](../05-foxglove-control.md#52-состояние-мира-и-simulationstate) подготовлена папка [bridge/simulation/](bridge/simulation/). Путь запуска `bridge.py` сохраняется.

Константы моста объявляем в файлах `__init__.py`. [bridge](bridge/__init__.py) содержит параметры запуска, входные топики Gazebo и общие значения, [simulation](bridge/simulation/__init__.py) — поля состояния и схему сервиса, [telemetry](bridge/telemetry/__init__.py) — поля и выходные топики телеметрии. При прямом запуске моста порт задаётся через `WAMV_PORT`, по умолчанию 8766. [Проверки](tests/test_bridge_constants.py) контролируют размещение строк и схему сервиса.

Для C/C++ используем проектный файл [`.clang-format`](.clang-format): Allman, отступ 4 пробела, без табуляции, 100 колонок, `Type *ptr` и `Type &ref`. Порядок `#include` сохраняется. В CLion выбран встроенный Clang-Format (Settings → Editor → Code Style → C/C++); формат применяется к исходникам в `maritime/`. Существующие исходники массово не переформатировались.

Если CLion показывает `This file does not belong to any project target` и не переходит к объявлениям Gazebo, проверь Settings → Build, Execution, Deployment → CMake → Debug → CMake options: нужен `-DCMAKE_PREFIX_PATH=/opt/homebrew/opt/qt@5`. В кэше Debug обнаружен `Qt5_DIR-NOTFOUND`; с указанным параметром отдельная Debug-конфигурация успешно сгенерировала `WamvDrive` и пути к заголовкам Gazebo. После изменения параметра перезагрузи CMake в IDE. Повторная проверка 23.12.2026: Debug-кэш теперь содержит правильные `CMAKE_PREFIX_PATH` и `Qt5_DIR`; навигацию в самой IDE повторно не проверяли.

| Файл или папка | Назначение |
|---|---|
| [sim/worlds](sim/worlds/) | Положение камеры, состав сцены и параметры волн |
| [sim/models](sim/models/) | Модель WAM-V, плавучесть, движители и шейдеры Metal |
| [sim/src](sim/src/) и [CMakeLists.txt](sim/CMakeLists.txt) | C++-плагины Gazebo и их сборка |
| [fuel](fuel/) | Локальные модели берега, причала и наземной станции |
| [bridge.py](bridge.py) и [check.py](check.py) | Передача позы и батареи в Foxglove, проверка двух сообщений каждого топика |
| [exercises/pose_subscriber.py](exercises/pose_subscriber.py) | Чтение позиции WAM-V из Gazebo и вывод в терминал |
| [env.sh](env.sh) | Раздел Gazebo Transport и пути к локальным ресурсам |
| [foxglove](foxglove/) | Раскладки WAM-V и скрипты TypeScript для движения катера и телеметрии балансировщика |
| [buoyancy](buoyancy/README.md) | Вводная сцена плавучести на порту 8765 |
| [tools/configure.py](tools/configure.py) | Восстановление эталонных SDF в build/reference из [архивов](../../chat-bpla/files/maritime/) для сравнения |

Gazebo читает SDF и шейдеры прямо из `sim/`. После их изменения перезапусти сцену. Для C++ сначала выполни `./build.command`. Рабочие плагины берутся из `build/`. Путь `install/share/gazebo_maritime` ведёт к тем же исходникам для совместимости с первым запуском.

## Данные

Мост выбирает `wamv` из `/world/sydney_regatta/dynamic_pose/info` и публикует `/wamv/pose` примерно 10 раз за секунду симуляции. Поля `x_m`, `y_m`, `z_m` — координаты модели в метрах относительно начала мира. `yaw_deg` — угол вокруг вертикали от оси X. `sim_s` — время симуляции в секундах. Высота модели и высота волны — разные величины. Мелкая рябь в Metal служит визуальным эффектом. Плавучесть и качку рассчитывают плагины.

## Подписчик WAM-V в терминале

При запущенном сервере Sydney Regatta открой отдельный терминал и выполни

```bash
cd /Users/user/dev/bpla/develop/maritime
source env.sh
.venv/bin/python exercises/pose_subscriber.py
```

Первая строка появится при получении позы `wamv`. Следующие строки разделяет минимум одна секунда симуляции. В квадратных скобках указано время Gazebo, координаты даны в метрах. Во время паузы без ручных шагов новых строк нет. Ctrl+C завершает только подписчик. Мост и Foxglove для этого упражнения необязательны.

[Разбор кода](../../chat-bpla/lessons/03-pose-subscriber.md) · [Пауза и ручные шаги из второго терминала](../../chat-bpla/lessons/04-world-control.md)

Из той же папки можно проверить обработчик без запуска сервера командой `.venv/bin/python -m unittest discover -s tests -v`.

## Topic и Service на Python

[Пример занятия 4](exercises/topic_service.py) запускает отдельный сервер без GUI в своём разделе Gazebo Transport. Он использует собранные библиотеки из `build/`. Рабочий сеанс и Foxglove можно оставить в прежнем состоянии.

```bash
cd /Users/user/dev/bpla/develop/maritime
source env.sh
.venv/bin/python exercises/topic_service.py
```

Пример публикует команду W, измеряет смещение, ставит мир на паузу и возобновляет расчёт. Команда `.venv/bin/python exercises/topic_service.py --practice` дополнительно проверяет 125 шагов за 0,500 с симуляции. В [разборе по строкам](../../chat-bpla/lessons/04-python-flow.md) показаны реальные сообщения статистики от ответа сервиса до возврата на паузу.

## Проверка

В [конфигурации Python tests в CLion](../05-foxglove-control.md#55-запуск-тестов-в-clion) выбери папку `maritime/tests` как цель и `maritime` как рабочую папку. Проверить поиск из корня проекта можно командой `.venv/bin/python -m unittest discover -s tests -t . -v`.

Все интеграционные тесты храним в [tests/](tests/). [Проверка сервиса Foxglove](tests/test_foxglove_service.py) запускает собственный `bridge.py` на свободном локальном порту в отдельном разделе Gazebo Transport. Клиент проверяет объявление `/sim/control`, ответы `ping → pong` и `pause → invalid`, затем закрывает соединение и завершает тестовый процесс. Запускать мир или Foxglove Desktop не требуется.

```bash
cd /Users/user/dev/bpla/develop/maritime
source env.sh
.venv/bin/python -m unittest -v tests.test_foxglove_service
```

Тест входит в `unittest discover -s tests`. Когда мост начнёт принимать `pause`, для отрицательной проверки выбери неподдерживаемую команду.

[Четыре модульные проверки SimulationState](tests/test_simulation_state.py) можно запустить без сервера через `.venv/bin/python -m unittest -v tests.test_simulation_state`. Проверяются начальное состояние, подтверждение паузы, граница свежести, восстановление связи и запись полей под блокировкой.

[Тесты состояния мира](tests/test_foxglove_state.py) запускают мост и передают ему тестовые сообщения Gazebo Transport. Три проверки охватывают ожидание данных, подтверждение паузы, обрыв и восстановление связи. До реализации `/sim/state` они ожидаемо завершаются ошибкой при поиске топика.

```bash
cd /Users/user/dev/bpla/develop/maritime
source env.sh
.venv/bin/python -m unittest -v tests.test_foxglove_state
```

Из корня проекта в терминале macOS при запущенном стенде без паузы выполни

```bash
cd /Users/user/dev/bpla/develop/maritime
source env.sh
gz sdf -k "$WORLD"
gz topic -l
gz topic -e -t /world/sydney_regatta/dynamic_pose/info -n 1 --json-output
.venv/bin/python check.py
```

Команда `./start.command --test` запускает отдельную сцену, проверяет поток на порту 18766, запрашивает кадр в `test/` и завершает тестовые процессы. Журналы основных запусков находятся в `run/`.

## Восстановление окружения на этом Mac

Используются Gazebo Sim 8.15.0 из Homebrew с Python-привязками, CMake, Qt 5, Python 3.14 и Foxglove Desktop. Обе сцены используют одну `.venv`. Если её понадобится создать заново, из этой папки выполни

```bash
python3.14 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -r requirements.txt
./build.command
./start.command
```

[Исходный архив Gazebo](https://raw.githubusercontent.com/gazebosim/gz-sim/gz-sim8/tutorials/files/surface_vehicles/gz_maritime_ws.zip) и ZIP-модели Fuel сохранены в архиве чата. В PublisherPlugin.cc добавлено преобразование имени типа Protobuf в std::string. Для локального запуска все нужные модели уже распакованы.

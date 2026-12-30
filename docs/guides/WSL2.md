# Развёртывание Maritime на Windows (WSL2) и macOS

Используется один репозиторий с одинаковыми SDF, параметрами двигателей,
физическими параметрами, мостом и раскладкой Foxglove. Различаются системные
зависимости, версии Gazebo, формат динамических библиотек и графический API.
Для WSL2 целевая версия Ubuntu только 26.04 (Resolute); отдельное окружение
Ubuntu предыдущих версий не требуется. Harmonic не предоставляет
официальных бинарных пакетов для Resolute, поэтому выбран Jetty LTS.
Текущая сборка Harmonic на macOS сохраняется.

| | macOS (существующее окружение) | Windows через WSL2 |
|---|---|---|
| ОС | macOS Apple Silicon | Ubuntu 26.04 LTS amd64 |
| Gazebo | Harmonic / Sim 8 | Jetty / Sim 10 |
| Gazebo Transport | 13 | 15 |
| Gazebo Msgs | 10 | 12 |
| SDFormat | 14 | 16 |
| Qt | Qt 5 | Qt 6 |
| Графический API OGRE2 | Metal | OpenGL (GLSL), WSLg |
| Библиотеки проекта | `build/lib*.dylib` | `build/lib*.so` |
| Python | Homebrew Python с Gazebo bindings | Системный Python 3.14 с apt bindings |
| Foxglove | Desktop на macOS | Desktop на Windows |

## 1. Подготовка Windows

Рекомендуется Windows 11 с актуальным драйвером GPU и WSLg (поддержка GUI
приложений Linux). В PowerShell выполнить:

```powershell
wsl --update
wsl --install -d Ubuntu-26.04
wsl -l -v
```

Если система попросит, перезагрузить Windows. Если Ubuntu работает в режиме
WSL1, переключить её: `wsl --set-version Ubuntu-26.04 2`.
Открыть Ubuntu и создать обычного пользователя Linux.

## 2. Установка и сборка

Получить репозиторий с текущими изменениями в файловой системе Linux,
например `~/dev/bpla/maritime`, а не в `/mnt/c`.
Не переносить между ОС каталоги `.venv/`, `build/`, `install/` и `run/`.
Они содержат платформенные зависимости, CMake cache и состояние процессов.

Из корня репозитория в Ubuntu:

```bash
./install-wsl.sh
./build.command
```

Установщик принимает только Ubuntu 26.04 amd64. Он подключает официальный
репозиторий OSRF (`resolute`), устанавливает Gazebo Jetty, Python bindings
`python3-gz-transport15` и `python3-gz-msgs12`, компилятор и инструменты.
Виртуальное окружение создаётся системным Python с `--system-site-packages`.
Модуль `bridge/gazebo/__init__.py` выбирает Python bindings соответствующей
коллекции; код моста использует оригинальные типы сообщений и Node.
Остальные пакеты устанавливаются из
`requirements.txt`. Повторный запуск использует совместимое окружение.
Если скопированное `.venv` несовместимо, установщик просит переименовать
его, не удаляя самостоятельно. Для сборки используется до четырёх
параллельных заданий; изменить можно через `MARITIME_BUILD_JOBS=2`.

Установщик не предназначен для macOS, WSL1, Windows ARM64 или других
дистрибутивов. Для macOS остаются прежние зависимости Homebrew;
`./build.command` использует Qt 5 Homebrew и Metal по умолчанию.
CMake выбирает полный согласованный набор версий для текущей ОС.
У Harmonic имена CMake-пакетов и целей содержат номер major
(`gz-sim8`, `gz-sim8::gz-sim8`). У Jetty они не содержат номера
(`gz-sim`, `gz-sim::gz-sim`); major передаётся отдельно в
`find_package(gz-sim 10 CONFIG REQUIRED)`. При этом apt-пакет
`libgz-sim10-dev` сохраняет номер версии. Выбор всех зависимостей
сосредоточен в `sim/cmake/GazeboPackages.cmake`.
Команды запуска явно выбирают Sim 8/10 через `--force-version`, чтобы
не загрузить плагины из несовместимой коллекции.

## 3. Запуск

```bash
./start.command
```

В WSL2 окно Gazebo открывается через WSLg. Установить Foxglove Desktop для
Windows, выбрать подключение Foxglove WebSocket:

```text
ws://127.0.0.1:8766
```

Импортировать файл `foxglove/WAM-V.json` (доступен из Windows через
`\\wsl.localhost\Ubuntu-26.04\home\<пользователь>\...`).
При стандартной конфигурации WSL2 Windows может подключаться к Linux
сервису по localhost. Управляющий WebSocket и Gazebo Transport остаются
привязаны к loopback. Журналы (TCP 5760) и телеметрия только на чтение
(WebSocket 5761) запускаются автоматически на всех интерфейсах.
Для доступа из локальной сети см. [сетевые каналы наблюдения](../recording_mvp.md#сетевое-наблюдение-и-архив-p008).

На macOS `./start.command` по-прежнему открывает Foxglove автоматически.
На WSL2 Foxglove подключается вручную с Windows.

Дополнительные команды одинаковы для обеих ОС:

```bash
./gui.command                # Открыть или восстановить окно Gazebo
./stop.command               # Остановить сервер, GUI и мост
./start.command --headless   # Запустить сервер и мост без окна
source env.sh                # Окружение для gz topic/service и интеграционных тестов
```

Режим без окна предназначен для сценариев физики и телеметрии.
Без работающего рендера визуальные подтверждения волн могут отсутствовать:
проверка физики не заменяет проверку визуализации.
Для полной приёмки P002 нужен обычный запуск с GUI.

## 4. Проверки

Из корня репозитория после сборки:

```bash
ctest --test-dir build --output-on-failure
.venv/bin/python -m unittest discover -s tests -t .
```

Затем при запущенном стенде выполнить:

```bash
.venv/bin/python check.py
.venv/bin/python -m tests.foxglove_services_diagnostics
source env.sh
gz topic --force-version "$MARITIME_GZ_TRANSPORT_VERSION" -e -t /gazebo/wavefield/visual -d 5
gz topic --force-version "$MARITIME_GZ_TRANSPORT_VERSION" -e -t /gazebo/wavefield/physics -d 5
```

Приёмка в WSL2:

- Открывается Gazebo с моделью и сценой; визуализация воды не статична.
- Foxglove получает `/sim/state` с `fresh: true`, позу и состояние АКБ.
- Запуск/остановка обоих винтов, изменение ветра, течения, волн и
  освещения проверяются через прежние панели управления.
- Для изменения волн одинаковая версия поля подтверждается физикой
  обоих поплавков и визуализацией.
- После остановки нет оставшихся процессов этого стенда.

Автоматические тесты платформы проверяют выбор API для обеих ОС,
наличие обеих пар шейдеров и независимость SDF от формата библиотек.
C++ тест загружает системы по SDF через Gazebo SystemLoader.
Тесты Python также проверяют выбор bindings и корректную обработку
отсутствия пакета Jetty. На WSL2 требуется фактическая компиляция C++
с Jetty, проверка загрузки плагинов, транспорта и отрисовки OpenGL.
Результаты работы физических систем на Sim 10 могут отличаться от Sim 8;
применимость параметров сопротивления и плавучести проверить на стенде.

### Результат локальной проверки исходной адаптации (28.12.2026)

- macOS: сборка успешна, CTest 4/4 (включая загрузку всех шести
  системных плагинов через платформонезависимые имена), Python unittest 87/87.
- Изолированный сценарий `tests.engine_integration.EngineIntegrationTest.test_both_sequences`:
  мир загрузился, системные плагины WAM-V и волн инициализированы;
  сценарий не прошёл из-за отсутствия свежей статистики за 20 с.
  Отдельный сценарий `tests.transport_loopback_diagnostics` также не получил
  сообщение между двумя процессами Gazebo без проекта. Сквозная проверка
  транспорта в данном окружении не подтверждена. Рабочий стенд не
  перезапускался, отрисовка Metal и OpenGL не проверялась.
- WSL2: установка, сборка и сквозные сценарии ещё должны быть выполнены
  на целевой машине. В текущем окружении Windows/WSL2 недоступен.

### Повторная проверка после перехода на Ubuntu 26.04 / Jetty

- macOS (Harmonic): сборка успешна, CTest 4/4, Python unittest 91/91.
  Проверен явный выбор Sim 8 и Transport 13 в командах запуска.
- Jetty: в тестах подтверждён выбор версий Sim 10, Transport 15 и
  пространств имён Python, но сами бинарные библиотеки Jetty на WSL2
  не запускались. Сквозной сценарий транспорта повторно не запускался.

### Исправление CMake-имён Jetty

- macOS (Harmonic): сборка успешна, CTest 6/6, Python unittest 91/91.
- Два новых CTest-сценария проверяют имена пакетов, major-версии и
  компоненты CMake для обеих платформ без установки второго SDK.
  Реальную сборку Jetty необходимо подтвердить в WSL2.

## 5. Диагностика

- CMake не находит `gz-sim10-config.cmake`: для Jetty это устаревшее
  имя. Обновить проект до версии с поддержкой новых CMake-имён и выполнить
  `./build.command`. При необходимости проверить наличие настоящего
  файла конфигурации командой
  `dpkg -L libgz-sim10-dev | grep '/gz-sim-config.cmake$'`.
  Если пакет установлен, повторная установка и ручной выбор
  `gz-sim10_DIR` не нужны.
- Ошибка компиляции `Node::Subscribe<gz::msgs::Empty>`:
  Transport 15 принимает выводимые аргументы шаблона вместо явно
  заданного типа сообщения. Типизированный `std::function` и вызов
  `node.Subscribe(topic, callback)` работают с API Transport 13 и 15.
  Обновить исходники и повторить `./build.command`.
- Нет окна или низкая частота кадров: в Ubuntu проверить `echo "$DISPLAY"`
  и `glxinfo -B`. Убедиться, что WSLg и драйвер GPU обновлены.
  Рендерер `llvmpipe` означает программный OpenGL.
- Foxglove не подключается: проверить `run/bridge.log`, `check.py`
  внутри Ubuntu и `Test-NetConnection 127.0.0.1 -Port 8766` в PowerShell.
  Если внутри WSL всё работает, а Windows не видит порт, проверить
  настройки localhost forwarding WSL, не изменяя адрес привязки моста.
- Если мост открывает порт, но `/sim/state.fresh` постоянно равен
  `false`, проверить обмен двух независимых процессов без симулятора:
  `.venv/bin/python -m tests.transport_loopback_diagnostics`.
  Неудача указывает на проблему обнаружения или связи Gazebo Transport.
  Проверить multicast на loopback в Ubuntu (`ip link show lo`) и правила
  брандмауэра; при необходимости в WSL можно включить multicast на
  loopback командой `sudo ip link set dev lo multicast on` (до перезапуска
  интерфейса). Затем повторить диагностику.
- Не загружаются плагины: посмотреть `run/server.log`, убедиться, что
  сборка выполнена в текущей ОС. При переносе заново создать каталог
  сборки. Для Linux зависимости можно посмотреть через
  `ldd build/libWaveVisual.so`.
- Логи: `run/server.log`, `run/gui.log`, `run/bridge.log`.
  Записи MCAP и параметры среды остаются на прежних путях.

Официальные инструкции: [Gazebo Jetty](https://gazebosim.org/docs/jetty/install_ubuntu/),
[состав коллекции Jetty](https://gazebosim.org/docs/jetty/install/),
[Jetty Python bindings](https://gazebosim.org/api/transport/15/python.html),
[Gazebo Harmonic для macOS](https://gazebosim.org/docs/harmonic/install/),
[установка Ubuntu 26.04 в WSL2](https://ubuntu.com/wsl/docs/stable/howto/install-ubuntu-wsl2/),
[WSLg](https://learn.microsoft.com/windows/wsl/tutorials/gui-apps),
[сеть WSL](https://learn.microsoft.com/windows/wsl/networking).

Исторические примеры в `buoyancy/` и генератор архивных эталонов
`tools/configure.py` не участвуют в развёртывании основного стенда.

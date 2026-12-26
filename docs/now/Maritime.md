# 1. Общая архитектура Maritime · текущий стенд и планы

![Текущий стенд в общей архитектуре пункта управления, связи, симуляции, данных и бортовой системы](Maritime.png)

[Общая схема в полном размере](Maritime.png) · [Детальная схема стенда](Maritime-stand.png) · [Обе схемы в Word](Maritime.docx)

**Бирюзовые блоки и сплошные стрелки** показывают реализацию в версии `ec44582`. Foxglove Desktop подключается к Python-мосту по WebSocket. Мост обменивается данными с Gazebo напрямую через Gazebo Transport и записывает сеанс в MCAP. Проверку записей запускают отдельно.

**Синие блоки и пунктирные стрелки** показывают предлагаемые расширения. Они не входят в запуск текущего стенда.

| Область | Место в общей архитектуре |
|---|---|
| Управление стендом | Foxglove Desktop подключается к `bridge.py` по адресу `ws://127.0.0.1:8766`. Все действующие сервисы работают в локальной симуляции. |
| Обмен по MAVLink | [ADR-1](ADR-1.md) предлагает подключить к Python-мосту стендовый MAVLink Router и адаптер Gazebo. Для каждого запуска выбирается один маршрут бортовых команд. Программный автопилот (SITL) можно подключить для отдельных испытаний. |
| ROS 2 | На стенде рассматривается `ros_gz_bridge` для обмена с узлами симуляции. На борту требования к ПО предусматривают ROS 2 на Jetson. Для каждого потока отдельно проверяются типы сообщений и частота. |
| БЭК и связь | Для безэкипажного катера (БЭК) показан возможный наземный клиент MAVLink. Радио и спутник связывают его с бортовой сетью. Бортовой и стендовый маршрутизаторы разделены. Конфигурация Jetson и распределение управления приводами требуют [сверки с ТЗ](BEKT.md). |
| Данные и ИИ | Мост ведёт журнал MCAP. [ADR-2](ADR-2.md) описывает обучение по отобранным эпизодам, проверку агента в изолированной среде и сравнение маршрутов. Перенос на борт требует отдельного допуска. |
| Jenkins | В проекте есть [скрипт сборки](../../build.command) и [тесты](../../tests/). Автоматизацию через Jenkins предстоит настроить. Для испытаний с физическим контроллером (HIL) потребуется отдельный стенд. |

<details>
<summary>Связи основных компонентов в Mermaid</summary>

```mermaid
flowchart TD
    subgraph Control["Пункт управления"]
        F["Foxglove Desktop"]
        NCS["Наземный клиент MAVLink"]
    end
    subgraph Stand["Стенд моделирования"]
        B["Python-мост"] <-->|"DIRECT"| T["Gazebo Transport"]
        T <--> G["Gazebo Sim · WAM-V"]
        B -.-> R["Стендовый MAVLink Router"]
        R -.-> A["Адаптер Gazebo"]
        A -.-> T
        R -.-> S["Автопилот SITL"]
        Z["ROS 2 на стенде"] -.->|"ros_gz_bridge"| G
    end
    F <-->|"WebSocket"| B
    subgraph Data["Данные и ИИ"]
        M["MCAP"] --> V["Проверка записей"]
        V -.-> L["Обучение в Python"]
        L -.-> P["Версия модели"]
    end
    B --> M
    P -.-> Z
    NCS -.-> N["Радио или спутник · MikroTik"]
    subgraph Boat["БЭК"]
        K["Бортовой MAVLink Router"] -.-> C["Pixhawk CUBE"]
        K -.-> J["ROS 2 на Jetson"]
        C -.-> D["Приводы"]
        E["Датчики, камеры, АКБ и модули"] -.-> J
    end
    N -.-> K
    P -.->|"После допуска"| J
    classDef current fill:#09494a,stroke:#59e3cb,color:#dbfff6
    classDef proposed fill:#062e50,stroke:#95bce1,color:#d5ebff
    class F,B,T,G,M,V current
    class NCS,R,A,S,Z,L,P,N,K,C,J,D,E proposed
```

</details>

# 2. Текущая реализация стенда

![Обмен между Foxglove Desktop, Python-мостом, Gazebo Sim и журналом MCAP](Maritime-stand.png)

[Открыть схему в полном размере](Maritime-stand.png) · [Версия для Word](Maritime.docx)

**Текущая реализация · ec44582.** [start.command](../../start.command) запускает сервер Gazebo, [Python-мост](../../bridge.py) и окно симулятора. После [проверки подключения](../../check.py) открывается Foxglove Desktop. Панели оператора описаны в [WAM-V.json](../../foxglove/WAM-V.json).

| Поток | Как проходит | Где проверить результат |
|---|---|---|
| Двигатели | Сервис Foxglove `/wamv/engine/control` передаёт `left` или `right` и `start` или `stop`. Мост вызывает сервис выбранной стороны в [WamvDrive](../../sim/src/WamvDrive.cc). | Ответ `accepted` подтверждает приём. Поле `actual_running` в `/wamv/engine/{side}/state` отражает вращение по [измерениям шарнира](../../bridge/telemetry/engine.py). |
| Среда | Через `/sim/environment/control` оператор меняет ветер, течение, волны или свет в [мире Sydney Regatta](../../sim/worlds/sydney_regatta.sdf). | В `/sim/environment/events` найти операцию по `operation_id`, в `/sim/environment/state` сверить наблюдаемое значение `observed`. |
| Волны | [WavefieldControl](../../sim/src/WavefieldControl.cc) публикует параметры общего поля. Их используют два экземпляра [Surface](../../sim/src/Surface.cc) и [WaveVisual](../../sim/src/WaveVisual.cc). | В `/sim/environment/wave_ack` проверить отклики обоих поплавков и визуализации. [Мост](../../bridge/environment/waves.py) сверяет версию поля, операцию, значения и свежесть откликов. |
| Телеметрия | Мост получает статистику мира, позу [WAM-V](../../sim/models/wam-v/model.sdf) и состояние АКБ. По движению модели он [вычисляет метрики](../../bridge/metrics/environment.py). | В Foxglove доступны `/sim/state`, `/wamv/pose`, `/wamv/battery` и `/wamv/environment/metrics`. |
| Запись | При включённой [записи](../../bridge/recording/session.py) мост сохраняет события сеанса в `run/recordings/*.mcap`. | После остановки стенда отдельно запустить [проверку записей](../../bridge/recording/validation.py). По умолчанию отчёт `episodes.json` появится рядом с первым файлом MCAP. |

<details>
<summary>Редактируемая схема Mermaid</summary>

```mermaid
flowchart TD
    subgraph Operator["Пункт управления"]
        F["Foxglove Desktop · WAM-V.json"]
        B["Python-мост · bridge.py"]
        F <-->|"WebSocket · JSON · 127.0.0.1:8766"| B
    end
    subgraph Log["Запись и проверка"]
        M["Запись MCAP"]
        V["Проверка эпизодов · episodes.json"]
        M -->|"Отдельный запуск"| V
    end
    B -->|"События сеанса"| M
    B <-->|"Команды и телеметрия"| T["Gazebo Transport 13 · Protobuf"]
    subgraph Sim["Gazebo Sim 8 · Sydney Regatta"]
        D["WamvDrive"]
        P["Thruster × 2"]
        W["WavefieldControl"]
        S["Surface × 2"]
        G["Gazebo GUI · камера и освещение"]
        R["WaveVisual"]
        E["Ветер и течение"]
        H["Модель WAM-V · корпус, шарниры и АКБ"]
        D -->|"Раздельная тяга"| P
        P -->|"Силы тяги"| H
        W -->|"Общее поле"| S
        W -->|"Общее поле"| R
        R -->|"Отрисовка воды"| G
        S -->|"Плавучесть"| H
        E --> H
    end
    T <-->|"Сервис и heartbeat"| D
    T <-->|"Параметры волн"| W
    T <-->|"Сцена и управление"| G
    T --> E
    H -->|"Поза, вращение и заряд"| T
```

</details>

[План работ и документы](README.md)

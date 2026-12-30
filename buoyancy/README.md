# Вводная сцена плавучести

[Основной стенд WAM-V](../README.md) · [План](../docs/tasks/README.md)

Первый запуск выполнен по компонентам. Для завершения именно этого сеанса открой stop-first.command. Для повторного запуска открой start.command. При таком запуске закрытие окна Gazebo завершает сервер и мост. Foxglove остаётся открыт.

Установлены Gazebo Sim 8.15.0 и Foxglove 3.7.0. Для восстановления окружения из этой папки при наличии Homebrew Gazebo с Python bindings выполни команды

```bash
python3.14 -m venv --system-site-packages ../.venv
../.venv/bin/python -m pip install -r ../requirements.txt
./start.command
```

Сервер рассчитывает плавучесть в мире graded_buoyancy.sdf. GUI рисует сцену через Metal. bridge.py выбирает положение модели lighter_than_water из /world/buoyancy/dynamic_pose/info и передаёт примерно 10 измерений за секунду симуляции в Foxglove SDK. Время sim_s отсчитывается внутри симуляции. z_m — вертикальная координата начала системы модели в метрах относительно мира. Граница воды находится на z = 0.

В Foxglove источник Foxglove WebSocket, адрес ws://127.0.0.1:8765. В Plot добавь /gazebo/float.z_m. На паузе новые точки перестают поступать. Для проверки потока при работающей симуляции выполни `../.venv/bin/python check.py`.

Для самостоятельного просмотра топиков в терминале

```bash
export GZ_PARTITION=bpla_intro GZ_IP=127.0.0.1
gz topic -l
gz topic -e -t /world/buoyancy/dynamic_pose/info -n 1 --json-output
```

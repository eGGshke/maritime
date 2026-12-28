// In-process Qt events for an isolated, offscreen instance of the panel.
#include <gz/gui/Application.hh>
#include <gz/gui/MainWindow.hh>
#include <gz/gui/Plugin.hh>
#include <gz/msgs/int32.pb.h>
#include <gz/transport/Node.hh>
#include <QKeyEvent>
#include <QQuickWindow>
#include <QTimer>
#include <atomic>
#include <functional>
#include <iostream>

namespace
{
constexpr char kKeyboardTopic[] = "/model/wamv/keyboard";

void Wait(int ms)
{
  QEventLoop loop;
  QTimer::singleShot(ms, &loop, &QEventLoop::quit);
  loop.exec();
}
}

int main(int argc, char **argv)
{
  qputenv("QT_QPA_PLATFORM", "offscreen");
  qputenv("QT_QUICK_BACKEND", "software");
  qputenv("GZ_PARTITION", QUuid::createUuid().toByteArray(QUuid::Id128));
  gz::gui::Application app(argc, argv);
  auto *win = app.findChild<gz::gui::MainWindow *>()->QuickWindow();
  QString name;
  QObject::connect(&app, &gz::gui::Application::PluginAdded,
                   [&name](const QString &id) { name = id; });
  if (!app.LoadPlugin("WamvKeys"))
    return 1;
  const auto plugin = app.PluginByName(name.toStdString());
  if (!plugin || !plugin->PluginItem())
    return 2;
  const auto panel = plugin->PluginItem();
  std::atomic<int> mask{-1}, count{0};
  gz::transport::Node node;
  const std::function<void(const gz::msgs::Int32 &)> callback = [&](const gz::msgs::Int32 &msg) { mask = msg.data(); ++count; };
  if (!node.Subscribe(kKeyboardTopic, callback))
    return 5;
  Wait(150);

  auto key = [&](int code, bool down = true, bool repeat = false,
                 Qt::KeyboardModifiers mods = Qt::NoModifier)
  {
    QKeyEvent e(down ? QEvent::KeyPress : QEvent::KeyRelease, code, mods, "", repeat);
    app.sendEvent(win, &e);
  };
  auto check = [&](int bits, int left, int right)
  {
    Wait(40);
    if (mask != bits || panel->property("held").toInt() != bits ||
        panel->property("leftN").toInt() != left || panel->property("rightN").toInt() != right)
    {
      std::cerr << "Expected " << bits << " got " << mask << ", displayed "
                << panel->property("held").toInt() << std::endl;
      std::exit(3);
    }
  };
  key(Qt::Key_W);
  Wait(400);
  check(1, 40, 40);
  if (count < 5)
    return 4;
  key(Qt::Key_A);
  check(3, 20, 60);
  key(Qt::Key_W, false, true);
  check(3, 20, 60);
  key(Qt::Key_W, false);
  check(2, -20, 20);
  key(Qt::Key_A, false);
  check(0, 0, 0);
  key(Qt::Key_S);
  check(4, -40, -40);
  key(Qt::Key_D);
  check(12, -20, -60);
  key(Qt::Key_Space);
  key(Qt::Key_W);
  key(Qt::Key_Space, false);
  check(0, 0, 0);
  key(Qt::Key_W, true, false, Qt::ControlModifier);
  check(0, 0, 0);
  key(u'Ц');
  key(u'В');
  check(9, 60, 20);
  QEvent deactivate(QEvent::WindowDeactivate);
  app.sendEvent(win, &deactivate);
  check(0, 0, 0);
  std::cout << "WASD panel, heartbeat, combinations, release, repeat, Space, "
               "shortcut, Cyrillic and focus loss OK\n";
}

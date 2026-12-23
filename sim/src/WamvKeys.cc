#include "WamvControl.hh"

#include <gz/gui/Application.hh>
#include <gz/gui/MainWindow.hh>
#include <gz/gui/Plugin.hh>
#include <gz/msgs/int32.pb.h>
#include <gz/plugin/Register.hh>
#include <gz/transport/Node.hh>
#include <QKeyEvent>
#include <QQuickWindow>
#include <QTimer>

namespace maritime
{
class WamvKeys final : public gz::gui::Plugin
{
public:
    void LoadConfig(const tinyxml2::XMLElement *) override
    {
        this->pub    = this->node.Advertise<gz::msgs::Int32>("/model/wamv/keyboard");
        auto *window = gz::gui::App()->findChild<gz::gui::MainWindow *>()->QuickWindow();
        window->installEventFilter(this);
        connect(window, &QQuickWindow::activeFocusItemChanged, this,
                [this, window]
                {
                    if (Editing(window))
                        this->Clear();
                });
        connect(&this->heartbeat, &QTimer::timeout, this, [this] { this->Publish(); });
        this->heartbeat.setInterval(50);
    }

private:
    static bool Editing(QQuickWindow *window)
    {
        auto *item = window->activeFocusItem();
        return item && item->flags().testFlag(QQuickItem::ItemAcceptsInputMethod);
    }

private:
    bool eventFilter(QObject *obj, QEvent *event) override
    {
        if (event->type() == QEvent::WindowDeactivate || event->type() == QEvent::Hide ||
            event->type() == QEvent::Close || event->type() == QEvent::FocusOut)
            this->Clear();
        if (event->type() != QEvent::KeyPress && event->type() != QEvent::KeyRelease)
            return false;

        const auto *key = static_cast<QKeyEvent *>(event);
        const bool down = event->type() == QEvent::KeyPress;
        if (Editing(static_cast<QQuickWindow *>(obj)) ||
            (down &&
             (key->modifiers() & (Qt::ControlModifier | Qt::MetaModifier | Qt::AltModifier))))
            return false;

        int bit;
        switch (key->key())
        {
        case Qt::Key_W:
        case u'Ц':
            bit = Forward;
            break;
        case Qt::Key_A:
        case u'Ф':
            bit = Left;
            break;
        case Qt::Key_S:
        case u'Ы':
            bit = Back;
            break;
        case Qt::Key_D:
        case u'В':
            bit = Right;
            break;
        case Qt::Key_Space:
            if (!key->isAutoRepeat())
            {
                this->space = down;
                if (down)
                    this->SetKeys(0);
            }
            return true;
        default:
            return false;
        }
        if (!key->isAutoRepeat() && !this->space)
        {
            const int next = down ? (this->keys | bit) : (this->keys & ~bit);
            if (this->keys != next)
                this->SetKeys(next);
        }
        return true;
    }

private:
    void Clear()
    {
        this->space = false;
        if (this->keys)
            this->SetKeys(0);
    }

private:
    void SetKeys(int next)
    {
        this->keys = next;
        if (next)
            this->heartbeat.start();
        else
            this->heartbeat.stop();
        this->Publish();
        const auto thrust = Mix(next);
        auto *panel       = this->PluginItem();
        panel->setProperty("held", next);
        panel->setProperty("leftN", thrust.left);
        panel->setProperty("rightN", thrust.right);
    }

private:
    void Publish()
    {
        gz::msgs::Int32 msg;
        msg.set_data(this->keys);
        this->pub.Publish(msg);
    }

private:
    int keys{0};

private:
    bool space{false};

private:
    QTimer heartbeat;

private:
    gz::transport::Node node;

private:
    gz::transport::Node::Publisher pub;
};
} // namespace maritime

GZ_ADD_PLUGIN(maritime::WamvKeys, gz::gui::Plugin)

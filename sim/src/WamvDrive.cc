#include "WamvControl.hh"

#include <chrono>
#include <gz/msgs/double.pb.h>
#include <gz/msgs/int32.pb.h>
#include <gz/plugin/Register.hh>
#include <gz/sim/System.hh>
#include <gz/transport/Node.hh>
#include <gz/common/Console.hh>
#include <mutex>

namespace maritime
{
using namespace std::chrono_literals;
using Clock = std::chrono::steady_clock;

class WamvDrive final : public gz::sim::System, public gz::sim::ISystemPreUpdate
{
public:
    WamvDrive()
    {
        this->left  = this->node.Advertise<gz::msgs::Double>(kLeftThrustTopic);
        this->right = this->node.Advertise<gz::msgs::Double>(kRightThrustTopic);

        if (!this->left.Valid() || !this->right.Valid())
        {
            gzerr << "WamvDrive: cannot advertise thrust topics\n";
            return;
        }

        this->ready = this->node.Subscribe(kKeyboardTopic, &WamvDrive::OnKeys, this);

        if (!this->ready)
        {
            gzerr << "WamvDrive: cannot subscribe to keyboard topic\n";
        }
    }

    void PreUpdate(const gz::sim::UpdateInfo &info, gz::sim::EntityComponentManager &) override
    {
        if (!this->ready)
            return;

        if (this->state == DriveState::StopPending)
        {
            this->TryStop();
            return;
        }

        Thrust command{};

        {
            std::lock_guard<std::mutex> lock(this->mutex);

            if (!this->pending && this->state != DriveState::Active)
                return;

            const bool expired = Clock::now() - this->received >= kCommandTimeout;

            if (!this->pending && !expired && !info.paused)
                return;

            command       = Mix(info.paused || expired ? 0 : this->keys);
            this->pending = false;
        }

        const auto result = this->PublishThrust(command);

        if (!result.BothOk())
        {
            this->state           = DriveState::StopPending;
            this->nextStopAttempt = Clock::now();

            gzerr << "WamvDrive: thrust publish failed (left=" << result.leftOk
                  << ", right=" << result.rightOk << ")\n";

            return;
        }

        this->state =
            command.left != 0 || command.right != 0 ? DriveState::Active : DriveState::Idle;
    }

private:
    [[nodiscard]] PublishResult PublishThrust(const Thrust &command)
    {
        gz::msgs::Double msg;

        msg.set_data(command.left);
        const bool leftOk = this->left.Publish(msg);

        msg.set_data(command.right);
        const bool rightOk = this->right.Publish(msg);

        return {leftOk, rightOk};
    }

    void TryStop()
    {
        if (Clock::now() < this->nextStopAttempt)
            return;

        const auto result = this->PublishThrust(Thrust{});

        if (!result.BothOk())
        {
            this->nextStopAttempt = Clock::now() + kStopRetryInterval;
            return;
        }

        {
            std::lock_guard<std::mutex> lock(this->mutex);

            this->keys    = 0;
            this->pending = false;
        }

        this->state = DriveState::Idle;

        gzmsg << "WamvDrive: zero-thrust publication recovered\n";
    }

    void OnKeys(const gz::msgs::Int32 &msg)
    {
        std::lock_guard<std::mutex> lock(this->mutex);
        this->keys     = msg.data();
        this->received = Clock::now();
        this->pending  = true;
    }

    static constexpr char kLeftThrustTopic[] =
        "/model/wamv/joint/left_engine_propeller_joint/cmd_thrust";
    static constexpr char kRightThrustTopic[] =
        "/model/wamv/joint/right_engine_propeller_joint/cmd_thrust";
    static constexpr char kKeyboardTopic[] = "/model/wamv/keyboard";

    static constexpr auto kCommandTimeout    = 300ms;
    static constexpr auto kStopRetryInterval = 50ms;

    std::mutex mutex;
    Clock::time_point received{};
    Clock::time_point nextStopAttempt{};

    int keys{0};

    bool pending{false};
    bool ready{false};

    gz::transport::Node::Publisher left, right;
    gz::transport::Node node;

    DriveState state{DriveState::Idle};
};
} // namespace maritime

GZ_ADD_PLUGIN(maritime::WamvDrive, gz::sim::System, gz::sim::ISystemPreUpdate);

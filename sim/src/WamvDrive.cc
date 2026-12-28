#include "Motor.hh"
#include "WamvDriveConfig.hh"
#include "WamvDriveConstants.hh"

#include <array>
#include <cstddef>
#include <functional>
#include <mutex>
#include <optional>
#include <string>

#include <gz/common/Console.hh>
#include <gz/msgs/boolean.pb.h>
#include <gz/msgs/double.pb.h>
#include <gz/msgs/empty.pb.h>
#include <gz/msgs/stringmsg.pb.h>
#include <gz/plugin/Register.hh>
#include <gz/sim/System.hh>
#include <gz/transport/Node.hh>

namespace maritime
{
using namespace std::chrono_literals;
using Clock = std::chrono::steady_clock;

class WamvDrive final : public gz::sim::System, public gz::sim::ISystemConfigure, public gz::sim::ISystemPreUpdate
{
public:
    void Configure(const gz::sim::Entity &, const std::shared_ptr<const sdf::Element> &sdf,
                   gz::sim::EntityComponentManager &, gz::sim::EventManager &) override
    {
        const auto thrusts = drive::ReadThrusts(*sdf);
        if (!thrusts)
        {
            gzerr << drive::kConfigurationError << std::endl;
            return;
        }

        // Complete motor configuration before exposing the control services.
        for (std::size_t i = 0; i < motors.size(); ++i)
            motors[i] = Motor{(*thrusts)[i]};

        bool ok = true;

        for (std::size_t i = 0; i < drive::kEngineCount; ++i)
            ok = RegisterMotor(i) && ok;

        {
            std::lock_guard lock(mutex);
            ready = ok;
        }

        if (!ok)
            gzerr << drive::kRegistrationFailed << std::endl;
    }

    void PublishMotor(std::size_t i)
    {
        std::optional<double> command;

        {
            std::lock_guard<std::mutex> lock(mutex);
            command = motors[i].TakeCommand(Motor::Clock::now());
        }

        if (!command.has_value())
            return;

        gz::msgs::Double msg;
        msg.set_data(*command);

        const bool success = publishers[i].Publish(msg);

        {
            std::lock_guard<std::mutex> lock(mutex);

            motors[i].Published(*command, success, Motor::Clock::now());
        }

        if (!success)
            gzerr << drive::kPublicationFailed << i << std::endl;
    }

    void PreUpdate(const gz::sim::UpdateInfo &info, gz::sim::EntityComponentManager &) override
    {
        {
            std::lock_guard<std::mutex> lock(mutex);

            if (!ready)
                return;

            if (info.paused && !paused)
            {
                for (auto &motor : motors)
                    motor.Stop();
            }

            paused = info.paused;
        }

        for (std::size_t i = 0; i < motors.size(); ++i)
            PublishMotor(i);
    }

private:
    const char *Control(std::size_t i, bool start)
    {
        std::lock_guard<std::mutex> lock(mutex);

        if (!ready)
            return drive::kRejected;

        if (!start)
        {
            motors[i].Stop();
            return drive::kAccepted;
        }

        if (paused)
            return drive::kRejected;

        return motors[i].Start(Motor::Clock::now()) ? drive::kAccepted : drive::kBusy;
    }

    void Heartbeat(std::size_t i)
    {
        std::lock_guard<std::mutex> lock(mutex);

        if (ready && !paused)
            motors[i].Heartbeat(Motor::Clock::now());
    }

    bool RegisterMotor(std::size_t i)
    {
        const auto &topics = drive::kTopics[i];

        publishers[i] = node.Advertise<gz::msgs::Double>(topics.thrust);

        if (!publishers[i].Valid())
            return false;

        const bool serviceOk = node.Advertise<gz::msgs::Boolean, gz::msgs::StringMsg>(
            topics.control,
            [this, i](const gz::msgs::Boolean &request, gz::msgs::StringMsg &reply)
            {
                reply.set_data(Control(i, request.data()));
                return true;
            });

        // Transport 13 and 15 both deduce the message type from a typed callback.
        const std::function<void(const gz::msgs::Empty &)> heartbeat = [this, i](const gz::msgs::Empty &) { Heartbeat(i); };
        const bool heartbeatOk = node.Subscribe(topics.heartbeat, heartbeat);

        return serviceOk && heartbeatOk;
    }

    std::mutex mutex;

    std::array<Motor, drive::kEngineCount> motors{Motor{0.0}, Motor{0.0}};

    std::array<gz::transport::Node::Publisher, drive::kEngineCount> publishers;

    bool paused{true};
    bool ready{false};

    gz::transport::Node node;
};
} // namespace maritime

GZ_ADD_PLUGIN(maritime::WamvDrive, gz::sim::System, gz::sim::ISystemConfigure, gz::sim::ISystemPreUpdate);

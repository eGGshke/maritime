#include <chrono>
#include <cmath>
#include <limits>
#include <mutex>
#include <optional>
#include <string>
#include <utility>

#include <gz/common/Console.hh>
#include <gz/msgs/any.pb.h>
#include <gz/plugin/Register.hh>
#include <gz/sim/System.hh>
#include <gz/sim/EntityComponentManager.hh>
#include <gz/transport/Node.hh>

#include "Wavefield.hh"
#include "WavefieldConstants.hh"
#include "WavefieldState.hh"
#include "WavefieldProtocol.hh"

namespace maritime
{
    class WavefieldControl final
        : public gz::sim::System,
          public gz::sim::ISystemConfigure,
          public gz::sim::ISystemConfigurePriority,
          public gz::sim::ISystemPreUpdate
    {
    public:
        using Clock = std::chrono::steady_clock;

        gz::sim::System::PriorityType ConfigurePriority() override
        {
            return wave::kOwnerPriority;
        }

        void Configure(const gz::sim::Entity& _entity,
                       const std::shared_ptr<const sdf::Element>& _sdf,
                       gz::sim::EntityComponentManager& _ecm,
                       gz::sim::EventManager&) override
        {
            Wavefield field;
            const double missing = std::numeric_limits<double>::quiet_NaN();

            const double gain = _sdf->Get<double>(wave::kGain, missing).first;
            const double period = _sdf->Get<double>(wave::kPeriod, missing).first;
            const double direction = _sdf->Get<double>(wave::kDirection, missing).first;
            const double steepness = _sdf->Get<double>(wave::kSteepness, missing).first;

            if (!std::isfinite(gain) || gain < 0.0 ||
                steepness != 0.0 ||
                !field.SetPmsParameters(0.0, period, direction))
            {
                gzerr << wave::kConfigurationError << std::endl;
                return;
            }

            field.SetGain(gain);

            if (!std::isfinite(field.HeightBound()))
            {
                gzerr << wave::kConfigurationError << std::endl;
                return;
            }

            world = _entity;
            baseline = field.Parameters();
            wave::PutDouble(baseline, wave::kHeightM, field.HeightBound());

            publisher = node.Advertise<gz::msgs::Param>(wave::kParametersTopic);

            if (!publisher.Valid())
            {
                gzerr << wave::kAdvertiseError << std::endl;
                return;
            }

            if (!node.Subscribe(wave::kControlTopic, &WavefieldControl::OnCommand, this))
            {
                gzerr << wave::kSubscribeError << std::endl;
            }

            if (!CommitSnapshot(field, wave::kInitialVersion, std::string{}, _ecm))
            {
                gzerr << wave::kSnapshotStoreError << std::endl;
                return;
            }

            ready = true;
        }

        void PreUpdate(const gz::sim::UpdateInfo& _info,
                       gz::sim::EntityComponentManager& _ecm) override
        {
            if (!ready)
                return;

            const auto command = TakeCommand();
            const bool replyReady = command && HandleCommand(*command, _info.paused, _ecm);
            const auto now = Clock::now();

            if (!replyReady && now < nextPublish)
                return;

            PublishSnapshot();
            nextPublish = now + wave::kPublishInterval;
        }

    private:
        struct PendingCommand
        {
            gz::msgs::Param message;
            Clock::time_point received;
        };

        void OnCommand(const gz::msgs::Param& _msg)
        {
            std::lock_guard lock(commandMutex);

            if (!pending)
            {
                pending = PendingCommand{_msg, Clock::now()};
            }
        }

        std::optional<PendingCommand> TakeCommand()
        {
            std::optional<PendingCommand> command;

            {
                std::lock_guard lock(commandMutex);
                command.swap(pending);
            }

            return command;
        }

        bool HandleCommand(const PendingCommand& _command, bool _paused,
                           gz::sim::EntityComponentManager& _ecm)
        {
            const auto& message = _command.message;
            const auto operationId = wave::ReadString(message, wave::kOperationId);

            if (!operationId || operationId->empty() ||
                *operationId == replyOperationId || *operationId == appliedOperationId)
            {
                return false;
            }

            replyOperationId = *operationId;
            replyStatus = wave::kRejected;

            if (_paused || Clock::now() - _command.received >= wave::kCommandMaxAge ||
                version == std::numeric_limits<std::int32_t>::max() || message.children_size() != 0)
            {
                return true;
            }

            const auto action = wave::ReadString(message, wave::kAction);

            if (!action)
                return true;

            Wavefield candidate;
            candidate.Load(snapshot);
            bool applied = false;

            if (*action == wave::kReset && message.params().size() == wave::kResetFieldCount)
            {
                candidate.Load(baseline);
                applied = true;
            }
            else if (*action == wave::kSet && message.params().size() == wave::kSetFieldCount)
            {
                const auto height = wave::ReadDouble(message, wave::kHeightM);
                const auto period = wave::ReadDouble(message, wave::kPeriod);
                const auto direction = wave::ReadDouble(message, wave::kDirection);

                if (height && period && direction)
                {
                    applied = candidate.SetPmsParameters(*height, *period, *direction);
                }
            }

            if (!applied)
                return true;

            if (CommitSnapshot(candidate, version + 1, *operationId, _ecm))
                replyStatus = wave::kApplied;
            else
                gzerr << wave::kSnapshotStoreError << std::endl;

            return true;
        }

        bool CommitSnapshot(const Wavefield &_field, std::int32_t _version,
                            const std::string &_operationId, gz::sim::EntityComponentManager &_ecm)
        {
            auto next = wave::MakeSnapshot(_field, _version, _operationId);
            // Do not publish a new visual version until physics has the same world snapshot.
            if (!wave::StoreWorldSnapshot(_ecm, world, next))
                return false;

            snapshot = std::move(next);
            version = _version;
            appliedOperationId = _operationId;
            return true;
        }

        void PublishSnapshot()
        {
            auto message = snapshot;
            const auto& base = baseline.params();

            wave::PutDouble(message, wave::kBaselineHeight, base.at(wave::kHeightM).double_value());
            wave::PutDouble(message, wave::kBaselinePeriod, base.at(wave::kPeriod).double_value());
            wave::PutDouble(message, wave::kBaselineDirection, base.at(wave::kDirection).double_value());

            wave::PutString(message, wave::kReplyOperationId, replyOperationId);
            wave::PutString(message, wave::kReplyStatus, replyStatus);

            if (!publisher.Publish(message))
            {
                gzerr << wave::kPublishError << std::endl;
            }
        }

    private:
        std::mutex commandMutex;
        std::optional<PendingCommand> pending;

        std::string appliedOperationId;
        std::string replyOperationId;
        std::string replyStatus;

        gz::msgs::Param baseline;
        gz::msgs::Param snapshot;

        gz::sim::Entity world{gz::sim::kNullEntity};
        std::int32_t version{wave::kInitialVersion};

        Clock::time_point nextPublish{};
        bool ready = false;

        gz::transport::Node node;
        gz::transport::Node::Publisher publisher;
    };
}

GZ_ADD_PLUGIN(
    maritime::WavefieldControl,
    gz::sim::System,
    gz::sim::ISystemConfigure,
    gz::sim::ISystemConfigurePriority,
    gz::sim::ISystemPreUpdate)

GZ_ADD_PLUGIN_ALIAS(maritime::WavefieldControl, "maritime::WavefieldControl")

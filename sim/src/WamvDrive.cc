#include "WamvControl.hh"

#include <chrono>
#include <gz/msgs/double.pb.h>
#include <gz/msgs/int32.pb.h>
#include <gz/plugin/Register.hh>
#include <gz/sim/System.hh>
#include <gz/transport/Node.hh>
#include <mutex>

namespace maritime {
using namespace std::chrono_literals;
using Clock = std::chrono::steady_clock;

class WamvDrive final : public gz::sim::System,
                        public gz::sim::ISystemPreUpdate {
public:
  WamvDrive() {
    this->left = this->node.Advertise<gz::msgs::Double>(
        "/model/wamv/joint/left_engine_propeller_joint/cmd_thrust");
    this->right = this->node.Advertise<gz::msgs::Double>(
        "/model/wamv/joint/right_engine_propeller_joint/cmd_thrust");
    this->node.Subscribe("/model/wamv/keyboard", &WamvDrive::OnKeys, this);
  }

private:
  void OnKeys(const gz::msgs::Int32 &msg) {
    std::lock_guard<std::mutex> lock(this->mutex);
    this->keys = msg.data();
    this->received = Clock::now();
    this->pending = true;
  }

public:
  void PreUpdate(const gz::sim::UpdateInfo &info,
                 gz::sim::EntityComponentManager &) override {
    Thrust command;
    {
      std::lock_guard<std::mutex> lock(this->mutex);
      // Thruster retains its last setpoint. Revoke a lost keyboard command,
      // but leave direct cmd_thrust publishers alone when WASD is idle.
      const bool expired = Clock::now() - this->received >= 300ms;
      if (!this->pending && !(this->driving && (expired || info.paused)))
        return;
      command = Mix(info.paused || expired ? 0 : this->keys);
      this->pending = false;
      this->driving = command.left != 0 || command.right != 0;
    }

    gz::msgs::Double msg;
    msg.set_data(command.left);
    this->left.Publish(msg);
    msg.set_data(command.right);
    this->right.Publish(msg);
  }

private:
  std::mutex mutex;

private:
  Clock::time_point received{};

private:
  int keys{0};

private:
  bool pending{false};

private:
  bool driving{false};

private:
  gz::transport::Node::Publisher left, right;

private:
  gz::transport::Node node;
};
} // namespace maritime

GZ_ADD_PLUGIN(maritime::WamvDrive, gz::sim::System, gz::sim::ISystemPreUpdate);

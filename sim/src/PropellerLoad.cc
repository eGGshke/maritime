#include <algorithm>
#include <array>
#include <cmath>
#include <memory>
#include <string>

#include <gz/common/Console.hh>
#include <gz/plugin/Register.hh>
#include <gz/sim/Joint.hh>
#include <gz/sim/Model.hh>
#include <gz/sim/System.hh>
#include <gz/sim/components/BatteryPowerLoad.hh>
#include <gz/sim/components/BatterySoC.hh>
#include <gz/sim/components/JointVelocity.hh>
#include <gz/sim/components/Name.hh>
#include <sdf/Element.hh>

namespace maritime
{
using namespace gz::sim;

// Each propeller joint is a separate consumer of the model's linear battery.
class PropellerLoad final : public System,
                            public ISystemConfigure,
                            public ISystemPreUpdate
{
  public: void Configure(const Entity &_model,
      const std::shared_ptr<const sdf::Element> &_sdf,
      EntityComponentManager &_ecm, EventManager &) override
  {
    const Model model(_model);
    this->ratedSpeed = _sdf->Get<double>("rated_speed_rad_s");
    this->ratedPower = _sdf->Get<double>("rated_power_w");
    const auto name = _sdf->Get<std::string>("battery_name");
    const auto batteries = _ecm.ChildrenByComponents(_model, components::Name(name));
    if (batteries.size() != 1 ||
        !_ecm.Component<components::BatterySoC>(batteries.front()))
    {
      gzerr << "PropellerLoad: configure battery [" << name
            << "] on this model before PropellerLoad.\n";
      return;
    }

    this->joints = {model.JointByName(_ecm, _sdf->Get<std::string>("left_joint")),
                    model.JointByName(_ecm, _sdf->Get<std::string>("right_joint"))};
    if (this->joints[0] == kNullEntity || this->joints[1] == kNullEntity ||
        this->joints[0] == this->joints[1] ||
        !std::isfinite(this->ratedSpeed) || this->ratedSpeed <= 0 ||
        !std::isfinite(this->ratedPower) || this->ratedPower <= 0)
    {
      gzerr << "PropellerLoad: expected two distinct propeller joints and "
            << "positive rated speed and power.\n";
      return;
    }

    for (const auto joint : this->joints)
    {
      Joint(joint).EnableVelocityCheck(_ecm);
      _ecm.CreateComponent(joint, components::BatteryPowerLoad(
          components::BatteryPowerLoadInfo{batteries.front(), 0.0}));
    }
    this->ready = true;
  }

  public: void PreUpdate(const UpdateInfo &_info, EntityComponentManager &_ecm) override
  {
    if (!this->ready || _info.paused)
      return;
    for (const auto joint : this->joints)
    {
      auto *load = _ecm.Component<components::BatteryPowerLoad>(joint);
      const auto *vel = _ecm.Component<components::JointVelocity>(joint);
      if (!load || !vel || vel->Data().empty())
        continue;
      // Use the previous physics step, including astern rotation.
      const double speed = std::abs(vel->Data().front());
      const double ratio = std::min(speed / this->ratedSpeed, 1.0);
      load->Data().batteryPowerLoad = std::isfinite(speed) ?
          this->ratedPower * ratio * ratio * ratio : 0.0;
    }
  }

  private: std::array<Entity, 2> joints{};
  private: double ratedSpeed{0};
  private: double ratedPower{0};
  private: bool ready{false};
};
}

GZ_ADD_PLUGIN(maritime::PropellerLoad, gz::sim::System,
    gz::sim::ISystemConfigure, gz::sim::ISystemPreUpdate)

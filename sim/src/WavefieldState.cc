#include <gz/sim/components/Component.hh>
#include <gz/sim/components/Factory.hh>
#include <gz/sim/components/Serialization.hh>

#include "WavefieldState.hh"
#include "WavefieldConstants.hh"
#include "WavefieldProtocol.hh"

namespace maritime::wave
{
    using WavefieldState = gz::sim::components::Component<
        gz::msgs::Param, class WavefieldStateTag, gz::sim::serializers::MsgSerializer>;

    GZ_SIM_REGISTER_COMPONENT(kComponentName, WavefieldState);

    bool StoreWorldSnapshot(gz::sim::EntityComponentManager &_ecm, gz::sim::Entity _world,
                            const gz::msgs::Param &_snapshot)
    {
        if (!_ecm.HasEntity(_world) || !ValidSnapshot(_snapshot))
            return false;

        if (_ecm.Component<WavefieldState>(_world))
        {
            _ecm.SetComponentData<WavefieldState>(_world, _snapshot);
            return true;
        }

        return _ecm.CreateComponent(_world, WavefieldState(_snapshot)) != nullptr;
    }

    const gz::msgs::Param *ReadWorldSnapshot(const gz::sim::EntityComponentManager &_ecm,
                                             gz::sim::Entity _world)
    {
        const auto *component = _ecm.Component<WavefieldState>(_world);
        return component ? &component->Data() : nullptr;
    }
}

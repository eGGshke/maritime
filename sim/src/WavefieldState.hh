#pragma once

#include <gz/msgs/param.pb.h>
#include <gz/sim/EntityComponentManager.hh>

namespace maritime::wave
{
    // Keep component registration and all typed ECM access in libWaves.
    bool StoreWorldSnapshot(gz::sim::EntityComponentManager &_ecm, gz::sim::Entity _world,
                            const gz::msgs::Param &_snapshot);

    // The returned view is valid until the next mutation of this component.
    const gz::msgs::Param *ReadWorldSnapshot(const gz::sim::EntityComponentManager &_ecm,
                                             gz::sim::Entity _world);
}

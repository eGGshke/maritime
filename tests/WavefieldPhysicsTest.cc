#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <iostream>

#include <gz/math/Inertial.hh>
#include <gz/plugin/Loader.hh>
#include <gz/sim/EntityComponentManager.hh>
#include <gz/sim/EventManager.hh>
#include <gz/sim/System.hh>
#include <gz/sim/components/ExternalWorldWrenchCmd.hh>
#include <gz/sim/components/Gravity.hh>
#include <gz/sim/components/Inertial.hh>
#include <gz/sim/components/Link.hh>
#include <gz/sim/components/Model.hh>
#include <gz/sim/components/Name.hh>
#include <gz/sim/components/ParentEntity.hh>
#include <gz/sim/components/Pose.hh>
#include <gz/sim/components/World.hh>
#include <sdf/Root.hh>
#include <sdf/Model.hh>
#include <sdf/World.hh>

#include "Wavefield.hh"
#include "WavefieldProtocol.hh"
#include "WavefieldState.hh"

namespace
{
    namespace sim = gz::sim;
    namespace wave = maritime::wave;
    namespace components = gz::sim::components;

    constexpr char kOwnerPlugin[] = "maritime::WavefieldControl";
    constexpr char kSurfacePlugin[] = "maritime::Surface";
    constexpr char kModelName[] = "wamv";
    constexpr char kLinkName[] = "base_link";
    constexpr char kChangedOperation[] = "changed";
    constexpr char kCalmOperation[] = "calm";
    constexpr char kForceMismatch[] = "Surface force mismatch at ";
    constexpr char kForceSeparator[] = " / ";
    constexpr char kSideSeparator[] = ", ";
    constexpr char kTimeSeparator[] = ": ";
    constexpr double kGravity = 9.8;
    constexpr double kDensity = 997.7735;
    constexpr double kHullLength = 4.9;
    constexpr double kRadius = 0.213;
    constexpr double kLinkDepth = 0.08;
    constexpr double kHullY = 1.03;
    constexpr double kHeight = 0.1;
    constexpr double kPeriod = 5.0;
    constexpr double kDirection = 1.5707963267948966;
    constexpr double kForceTolerance = 0.01;
    constexpr std::array<double, 2> kPointX{0.6, -1.4};
    constexpr std::array<double, 3> kTimes{4.0, 5.0, 6.0};

    // Independent evaluation of the Metal vertex shader's vertical displacement.
    double visualHeight(const maritime::Wavefield &_reference, float _x, float _y, float _time)
    {
        float height = 0.0f;
        const float envelope = 1.0f - std::exp(-_time / std::max(_reference.Tau(), 0.001f));
        for (std::size_t i = 0; i < _reference.Number(); ++i)
        {
            const auto &dir = _reference.Direction_V()[i];
            const float dot = static_cast<float>(dir.X()) * _x + static_cast<float>(dir.Y()) * _y;
            const float phase = dot * static_cast<float>(_reference.Wavenumber_V()[i]) -
                                static_cast<float>(_reference.AngularFrequency_V()[i]) * _time;
            height += static_cast<float>(_reference.Amplitude_V()[i]) * envelope * std::cos(phase);
        }
        return height;
    }

    double expectedForce(const maritime::Wavefield &_reference, double _side, double _time)
    {
        double force = 0.0;
        for (const double x : kPointX)
        {
            const double height = visualHeight(_reference, x, _side * kHullY, _time);
            const double depth = std::clamp(kLinkDepth + height, 0.0, kRadius);
            const double area = kRadius * kRadius * std::acos((kRadius - depth) / kRadius) -
                                (kRadius - depth) * std::sqrt(2 * kRadius * depth - depth * depth);
            force += area * kHullLength * kGravity * kDensity / kPointX.size();
        }
        return force;
    }

    double surfaceForce(sim::ISystemPreUpdate &_surface, sim::EntityComponentManager &_ecm,
                        sim::Entity _link, double _time)
    {
        _ecm.SetComponentData<components::ExternalWorldWrenchCmd>(_link, gz::msgs::Wrench{});
        sim::UpdateInfo info{};
        info.paused = false;
        info.simTime = std::chrono::duration_cast<std::chrono::steady_clock::duration>(
            std::chrono::duration<double>(_time));
        _surface.PreUpdate(info, _ecm);
        const auto *wrench = _ecm.Component<components::ExternalWorldWrenchCmd>(_link);
        return wrench ? wrench->Data().force().z() : 0.0;
    }
}

int main(int argc, char **argv)
{
    if (argc != 4)
        return 1;

    sdf::Root root;
    if (!root.Load(argv[3]).empty())
        return 2;
    const auto *worldSdf = root.WorldByIndex(0);
    if (!worldSdf || worldSdf->Plugins().size() != 1)
        return 3;
    const auto *modelSdf = worldSdf->ModelByIndex(0);
    if (!modelSdf || modelSdf->Plugins().size() != 2)
        return 4;

    gz::plugin::Loader loader;
    if (loader.LoadLib(argv[1]).empty() || loader.LoadLib(argv[2]).empty())
        return 5;

    auto owner = loader.Instantiate(kOwnerPlugin);
    auto left = loader.Instantiate(kSurfacePlugin);
    auto right = loader.Instantiate(kSurfacePlugin);
    if (!owner || !left || !right)
        return 6;
    auto *ownerConfigure = owner->QueryInterface<sim::ISystemConfigure>();
    auto *leftConfigure = left->QueryInterface<sim::ISystemConfigure>();
    auto *rightConfigure = right->QueryInterface<sim::ISystemConfigure>();
    auto *leftUpdate = left->QueryInterface<sim::ISystemPreUpdate>();
    auto *rightUpdate = right->QueryInterface<sim::ISystemPreUpdate>();
    if (!ownerConfigure || !leftConfigure || !rightConfigure || !leftUpdate || !rightUpdate)
        return 7;

    sim::EntityComponentManager ecm;
    sim::EventManager events;
    const auto world = ecm.CreateEntity();
    ecm.CreateComponent(world, components::World{});
    ecm.CreateComponent(world, components::Gravity(gz::math::Vector3d{0.0, 0.0, -kGravity}));
    const auto model = ecm.CreateEntity();
    ecm.CreateComponent(model, components::Model{});
    ecm.CreateComponent(model, components::Name(kModelName));
    ecm.CreateComponent(model, components::ParentEntity(world));
    ecm.SetParentEntity(model, world);

    const auto link = ecm.CreateEntity();
    ecm.CreateComponent(link, components::Link{});
    ecm.CreateComponent(link, components::Name(kLinkName));
    ecm.CreateComponent(link, components::ParentEntity(model));
    ecm.SetParentEntity(link, model);
    const gz::math::Pose3d pose{0, 0, -kLinkDepth, 0, 0, 0};
    ecm.CreateComponent(link, components::Pose(pose));
    ecm.CreateComponent(link, components::WorldPose(pose));
    ecm.CreateComponent(link, components::Inertial(gz::math::Inertiald{}));

    ownerConfigure->Configure(world, worldSdf->Plugins()[0].Element(), ecm, events);
    const auto *baseline = wave::ReadWorldSnapshot(ecm, world);
    if (!baseline || !wave::ValidSnapshot(*baseline) ||
        wave::ReadInt(*baseline, wave::kVersion) != wave::kInitialVersion)
        return 8;

    leftConfigure->Configure(model, modelSdf->Plugins()[0].Element(), ecm, events);
    rightConfigure->Configure(model, modelSdf->Plugins()[1].Element(), ecm, events);

    // Reconstruct from the exact published snapshot, as the visual consumer does.
    maritime::Wavefield reference;
    reference.Load(*baseline);
    if (!reference.SetPmsParameters(kHeight, kPeriod, kDirection))
        return 9;
    auto changed = wave::MakeSnapshot(reference, wave::kInitialVersion + 1, kChangedOperation);
    if (!wave::StoreWorldSnapshot(ecm, world, changed))
        return 10;

    maritime::Wavefield visualReference;
    visualReference.Load(changed);
    bool differentForces = false;
    for (double time : kTimes)
    {
        const double leftForce = surfaceForce(*leftUpdate, ecm, link, time);
        const double rightForce = surfaceForce(*rightUpdate, ecm, link, time);
        const double expectedLeft = expectedForce(visualReference, 1.0, time);
        const double expectedRight = expectedForce(visualReference, -1.0, time);
        if (std::abs(leftForce - expectedLeft) > kForceTolerance ||
            std::abs(rightForce - expectedRight) > kForceTolerance)
        {
            std::cerr << kForceMismatch << time << kTimeSeparator
                      << leftForce << kForceSeparator << expectedLeft << kSideSeparator
                      << rightForce << kForceSeparator << expectedRight << std::endl;
            return 11;
        }
        differentForces |= std::abs(leftForce - rightForce) > kForceTolerance;
    }
    if (!differentForces)
        return 12;

    // A malformed update must never replace a previously verified snapshot.
    gz::msgs::Param invalid;
    if (wave::StoreWorldSnapshot(ecm, world, invalid) ||
        wave::ReadInt(*wave::ReadWorldSnapshot(ecm, world), wave::kVersion) != wave::kInitialVersion + 1)
        return 13;

    if (!reference.SetPmsParameters(0.0, kPeriod, kDirection) ||
        !wave::StoreWorldSnapshot(ecm, world,
            wave::MakeSnapshot(reference, wave::kInitialVersion + 2, kCalmOperation)))
        return 14;
    const double calm = expectedForce(reference, 1.0, kTimes.back());
    if (std::abs(surfaceForce(*leftUpdate, ecm, link, kTimes.back()) - calm) > kForceTolerance ||
        std::abs(surfaceForce(*rightUpdate, ecm, link, kTimes.back()) - calm) > kForceTolerance)
        return 15;

    return 0;
}

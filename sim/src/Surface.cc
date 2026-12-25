/*
 * Copyright (C) 2022 Open Source Robotics Foundation
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 *
 */
#include <gz/msgs/param.pb.h>
#include <chrono>
#include <memory>
#include <cstdint>
#include <string>
#include <vector>
#include <gz/common/Profiler.hh>
#include <gz/math/Vector3.hh>
#include <gz/plugin/Register.hh>
#include <sdf/sdf.hh>

#include "gz/sim/Link.hh"
#include "gz/sim/Model.hh"
#include "gz/sim/Util.hh"
#include "gz/sim/World.hh"
#include "gz/transport/Node.hh"

#include "Surface.hh"
#include "Wavefield.hh"
#include "WavefieldState.hh"
#include "WavefieldProtocol.hh"

using namespace gz;
using namespace maritime;

/// \brief Private Surface data class.
class Surface::Implementation
{
  /// \brief Parse the points via SDF.
  /// \param[in] _sdf Pointer to the SDF.
  public: void ParsePoints(const std::shared_ptr<const sdf::Element> &_sdf);


  /// \brief The link entity.
  public: sim::Link link{sim::kNullEntity};

  /// \brief Vessel length [m].
  public: double hullLength = 4.9;

  /// \brief Demi-hull radius [m].
  public: double hullRadius = 0.213;

  /// \brief Fluid height [m].
  public: double fluidLevel = 0;

  /// \brief Fluid density [kg/m^3].
  public: double fluidDensity = 997.7735;

  /// \brief The world's gravity [m/s^2].
  public: math::Vector3d gravity;

  /// \brief The points where the plugin applies forces. These points are
  /// relative to the link paramter's origin. Note that we don't check that the
  /// points are contained within the hull. You should pass reasonable points.
  public: std::vector<math::Vector3d> points;

  /// \brief The wavefield.
  public: Wavefield wavefield;

  public: sim::Entity world{sim::kNullEntity};
  public: std::string consumer;
  public: std::string operationId;
  public: std::int32_t version{0};
  public: bool ready{false};
  public: bool snapshotMissing{false};
  public: std::chrono::steady_clock::time_point nextAck{};
  public: transport::Node node;
  public: transport::Node::Publisher ack;
};

//////////////////////////////////////////////////
void Surface::Implementation::ParsePoints(
  const std::shared_ptr<const sdf::Element> &_sdf)
{
  if (!_sdf->HasElement("points"))
    return;

  auto ptr = const_cast<sdf::Element *>(_sdf.get());
  auto sdfPoints = ptr->GetElement("points");

  // We need at least one point.
  if (!sdfPoints->HasElement("point"))
    gzerr << "Unable to find <points><point> element in SDF." << std::endl;

  auto pointElem = sdfPoints->GetElement("point");

  // Parse a new point.
  while (pointElem)
  {
    math::Vector3d point;
    pointElem->GetValue()->Get<math::Vector3d>(point);
    this->points.push_back(point);

    // Parse the next point.
    pointElem = pointElem->GetNextElement("point");
  }
}

//////////////////////////////////////////////////
Surface::Surface()
  : System(), dataPtr(utils::MakeUniqueImpl<Implementation>())
{
}

//////////////////////////////////////////////////
void Surface::Configure(const sim::Entity &_entity,
    const std::shared_ptr<const sdf::Element> &_sdf,
    sim::EntityComponentManager &_ecm,
    sim::EventManager &/*_eventMgr*/)
{
  // Parse required elements.
  if (!_sdf->HasElement("link_name"))
  {
    gzerr << "No <link_name> specified" << std::endl;
    return;
  }

  sim::Model model(_entity);
  std::string linkName = _sdf->Get<std::string>("link_name");
  this->dataPtr->link = sim::Link(model.LinkByName(_ecm, linkName));
  if (!this->dataPtr->link.Valid(_ecm))
  {
    gzerr << "Could not find link named [" << linkName
           << "] in model" << std::endl;
    return;
  }

  // Optional parameters.
  // Although some of these parameters are required in this plugin, a potential
  // derived plugin might not need them. Make sure that the default values are
  // reasonable.
  if (_sdf->HasElement("hull_length"))
  {
    this->dataPtr->hullLength = _sdf->Get<double>("hull_length");
  }

  if (_sdf->HasElement("hull_radius"))
  {
    this->dataPtr->hullRadius = _sdf->Get<double>("hull_radius");
  }

  if (_sdf->HasElement("fluid_level"))
  {
    this->dataPtr->fluidLevel = _sdf->Get<double>("fluid_level");
  }

  if (_sdf->HasElement("fluid_density"))
  {
    this->dataPtr->fluidDensity = _sdf->Get<double>("fluid_density");
  }

  // Parse the optional <points> element.
  this->dataPtr->ParsePoints(_sdf);

  // Get the gravity from the world.
  auto worldEntity = sim::worldEntity(_ecm);
  auto world = sim::World(worldEntity);
  auto gravityOpt = world.Gravity(_ecm);
  if (!gravityOpt)
  {
    gzerr << "Unable to get the gravity from the world" << std::endl;
    return;
  }
  this->dataPtr->gravity = *gravityOpt;

  // Both hulls read the same world component in PreUpdate.
  this->dataPtr->world = worldEntity;
  this->dataPtr->consumer = _sdf->Get<std::string>(wave::kSurfaceId, std::string{}).first;
  if (this->dataPtr->consumer != wave::kLeft && this->dataPtr->consumer != wave::kRight)
  {
    gzerr << wave::kSurfaceIdError << std::endl;
    return;
  }
  this->dataPtr->wavefield.Load(_sdf);
  this->dataPtr->wavefield.SetGain(0.0);
  this->dataPtr->ack = this->dataPtr->node.Advertise<msgs::Param>(wave::kPhysicsTopic);
  if (!this->dataPtr->ack.Valid())
    gzerr << wave::kAckError << std::endl;
  this->dataPtr->ready = true;

  gzdbg << "Surface plugin successfully configured with the following "
         << "parameters:" << std::endl;
  gzdbg << "  <link_name>: " << linkName << std::endl;
  gzdbg << "  <vehicle_length>: " << this->dataPtr->hullLength << std::endl;
  gzdbg << "  <hull_radius>: " << this->dataPtr->hullRadius << std::endl;
  gzdbg << "  <fluid_level>: " << this->dataPtr->fluidLevel << std::endl;
  gzdbg << "  <fluid_density>: " << this->dataPtr->fluidDensity << std::endl;
  gzdbg << "  <points>:" << std::endl;
  for (const auto &p : this->dataPtr->points)
    gzdbg << "    [" << p << "]" << std::endl;


}

//////////////////////////////////////////////////
void Surface::PreUpdate(const sim::UpdateInfo &_info,
    sim::EntityComponentManager &_ecm)
{
  GZ_PROFILE("Surface::PreUpdate");

  if (_info.paused || !this->dataPtr->ready)
    return;

  const auto *snapshot = wave::ReadWorldSnapshot(_ecm, this->dataPtr->world);
  bool newVersion = false;
  bool currentSnapshot = false;
  if (snapshot)
  {
    const auto version = wave::ReadInt(*snapshot, wave::kVersion);
    const auto operationId = wave::ReadString(*snapshot, wave::kOperationId);
    if (version && *version != this->dataPtr->version && wave::ValidSnapshot(*snapshot))
    {
      this->dataPtr->wavefield.Load(*snapshot);
      this->dataPtr->version = *version;
      this->dataPtr->operationId = *operationId;
      newVersion = true;
    }
    currentSnapshot = version && *version > 0 && *version == this->dataPtr->version &&
                      operationId && *operationId == this->dataPtr->operationId;
  }
  if (!currentSnapshot && !this->dataPtr->snapshotMissing)
    gzerr << wave::kSnapshotUnavailable << this->dataPtr->consumer << std::endl;
  this->dataPtr->snapshotMissing = !currentSnapshot;

  // Vehicle frame transform.
  const auto kPose = this->dataPtr->link.WorldPose(_ecm);
  if (!kPose)
  {
    gzerr << "Unable to get world pose from link ["
           << this->dataPtr->link.Entity() << "]" << std::endl;
    return;
  }
  const math::Vector3d kEuler = (*kPose).Rot().Euler();
  math::Quaternion vq(kEuler.X(), kEuler.Y(), kEuler.Z());

  const double simTime = std::chrono::duration<double>(_info.simTime).count();

  for (auto const &bpnt : this->dataPtr->points)
  {
    // Transform from vessel to fluid/world frame.
    const math::Vector3d kBpntW = vq * bpnt;

    // Vertical location of boat grid point in world frame.
    const float kDdz = (*kPose).Pos().Z() + kBpntW.Z();

    // World location of grid point.
    math::Vector3d point;
    point.X() = (*kPose).Pos().X() + kBpntW.X();
    point.Y() = (*kPose).Pos().Y() + kBpntW.Y();

    // Compute the depth at the grid point.
    double depth = this->dataPtr->wavefield.ComputeDepthSimply(point, simTime);

    // Vertical wave displacement.
    double dz = depth + point.Z();

    // Total z location of boat grid point relative to fluid surface.
    double deltaZ = (this->dataPtr->fluidLevel + dz) - kDdz;
    // Enforce only upward buoy force
    deltaZ = std::max(deltaZ, 0.0);
    deltaZ = std::min(deltaZ, this->dataPtr->hullRadius);

    const float kBuoyForce =
      this->CircleSegment(this->dataPtr->hullRadius, deltaZ) *
        this->dataPtr->hullLength / this->dataPtr->points.size() *
          -this->dataPtr->gravity.Z() * this->dataPtr->fluidDensity;

    // Apply force at the point.
    // Position is in the link frame and force is in world frame.
    this->dataPtr->link.AddWorldForce(_ecm,
      math::Vector3d(0, 0, kBuoyForce),
      bpnt);

    // Debug output:
    // gzdbg << bpnt.X() << "," << bpnt.Y() << "," << bpnt.Z() << std::endl;
    // gzdbg << "depth: " << depth << std::endl;
    // gzdbg << "dz: " << dz << std::endl;
    // gzdbg << "kDdz: " << kDdz << std::endl;
    // gzdbg << "deltaZ: " << deltaZ << std::endl;
    // gzdbg << "hull radius: " << this->dataPtr->hullRadius << std::endl;
    // gzdbg << "vehicle length: " << this->dataPtr->hullLength << std::endl;
    // gzdbg << "gravity z: " << -this->dataPtr->gravity.Z() << std::endl;
    // gzdbg << "fluid density: " << this->dataPtr->fluidDensity << std::endl;
    // gzdbg << "Force: " << kBuoyForce << std::endl << std::endl;
  }
  const auto now = std::chrono::steady_clock::now();
  if (currentSnapshot && this->dataPtr->ack.Valid() &&
      (newVersion || now >= this->dataPtr->nextAck))
  {
    const auto msg = wave::Acknowledgement(this->dataPtr->wavefield, this->dataPtr->version,
                                           this->dataPtr->operationId, this->dataPtr->consumer, simTime);
    if (!this->dataPtr->ack.Publish(msg))
      gzerr << wave::kAckError << std::endl;
    this->dataPtr->nextAck = now + wave::kPublishInterval;
  }
}

//////////////////////////////////////////////////
math::Vector3d Surface::Gravity() const
{
  return this->dataPtr->gravity;
}

//////////////////////////////////////////////////
double Surface::HullLength() const
{
  return this->dataPtr->hullLength;
}

//////////////////////////////////////////////////
double Surface::HullRadius() const
{
  return this->dataPtr->hullRadius;
}

//////////////////////////////////////////////////
double Surface::FluidDensity() const
{
  return this->dataPtr->fluidDensity;
}

//////////////////////////////////////////////////
double Surface::CircleSegment(double _r, double _h) const
{
  return _r * _r * acos((_r -_h) / _r ) -
    (_r - _h) * sqrt(2 * _r * _h - _h * _h);
}

GZ_ADD_PLUGIN(Surface,
              sim::System,
              Surface::ISystemConfigure,
              Surface::ISystemPreUpdate)

GZ_ADD_PLUGIN_ALIAS(maritime::Surface,
                    "maritime::Surface")

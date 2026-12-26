#pragma once

#include <array>
#include <cstddef>

namespace maritime::drive
{

inline constexpr std::size_t kEngineCount = 2;
inline constexpr std::array<const char *, kEngineCount> kThrustFields{"left_thrust_n", "right_thrust_n"};

struct EngineTopics
{
    const char *thrust;
    const char *control;
    const char *heartbeat;
};

inline constexpr std::array<EngineTopics, kEngineCount> kTopics{
    {{"/model/wamv/joint/left_engine_propeller_joint/cmd_thrust", "/model/wamv/engine/left/control",
      "/model/wamv/engine/left/heartbeat"},
     {"/model/wamv/joint/right_engine_propeller_joint/cmd_thrust",
      "/model/wamv/engine/right/control", "/model/wamv/engine/right/heartbeat"}}};

inline constexpr char kAccepted[] = "accepted";
inline constexpr char kRejected[] = "rejected";
inline constexpr char kBusy[]     = "busy";

inline constexpr char kRegistrationFailed[] = "WamvDrive: registration failed";
inline constexpr char kConfigurationError[] = "WamvDrive: left_thrust_n and right_thrust_n must be finite and positive";

inline constexpr char kPublicationFailed[] = "WamvDrive: thrust publication failed, engine=";
} // namespace maritime::drive

#pragma once

#include <cstdint>

namespace maritime
{

enum Key : std::int32_t
{
    Forward = 1 << 0,
    Left    = 1 << 1,
    Back    = 1 << 2,
    Right   = 1 << 3
};

enum class DriveState
{
    Idle,
    Active,
    StopPending
};

inline constexpr auto kAllKeys     = Forward | Left | Back | Right;
inline constexpr int kSurgeThrustN = 40;
inline constexpr int kYawThrustN   = 20;

struct Thrust
{
    int left{0};
    int right{0};
};

struct PublishResult
{
    bool leftOk;
    bool rightOk;

    [[nodiscard]] bool BothOk() const noexcept
    {
        return leftOk && rightOk;
    }
};

[[nodiscard]] constexpr Thrust Mix(std::int32_t keys) noexcept
{
    if (keys < 0 || (keys & ~kAllKeys) != 0)
        return {};

    const int surge = kSurgeThrustN * (((keys & Forward) != 0) - ((keys & Back) != 0));

    const int yaw = kYawThrustN * (((keys & Left) != 0) - ((keys & Right) != 0));

    return {surge - yaw, surge + yaw};
}

} // namespace maritime

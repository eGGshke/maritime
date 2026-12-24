#pragma once

#include <chrono>
#include <optional>

namespace maritime
{

class Motor
{
public:
    using Clock     = std::chrono::steady_clock;
    using TimePoint = Clock::time_point;

    explicit Motor(int thrustN);

    bool Start(TimePoint now);
    void Stop();
    void Heartbeat(TimePoint now);

    std::optional<int> TakeCommand(TimePoint now);
    void Published(int thrust, bool success, TimePoint now);

private:
    enum class State
    {
        Idle,
        Active,
        StopPending
    };

    void Expire(TimePoint now);

    static constexpr auto kTimeout = std::chrono::milliseconds(300);

    static constexpr auto kRetryInterval = std::chrono::milliseconds(50);

    const int thrustN;
    State state{State::StopPending};

    TimePoint received{};
    TimePoint retryAt{};

    bool dirty{true};
};

} // namespace maritime

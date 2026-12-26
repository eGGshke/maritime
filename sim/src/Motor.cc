#include "Motor.hh"

namespace maritime
{

Motor::Motor(double thrustN) : thrustN(thrustN)
{
}

bool Motor::Start(TimePoint now)
{
    Expire(now);

    if (state == State::StopPending)
        return false;

    if (state == State::Idle)
    {
        state    = State::Active;
        received = now;
        dirty    = true;
    }

    return true;
}

void Motor::Stop()
{
    state    = State::StopPending;
    received = {};
    dirty    = true;
}

void Motor::Expire(TimePoint now)
{
    if (state == State::Active && now - received >= kTimeout)
    {
        Stop();
    }
}

void Motor::Heartbeat(TimePoint now)
{
    Expire(now);

    if (state == State::Active)
    {
        received = now;
        dirty    = true;
    }
}

std::optional<double> Motor::TakeCommand(TimePoint now)
{
    Expire(now);

    if (!dirty || now < retryAt)
        return std::nullopt;

    dirty = false;

    return state == State::Active ? thrustN : 0.0;
}

void Motor::Published(double thrust, bool success, TimePoint now)
{
    if (!success)
    {
        Stop();
        retryAt = now + kRetryInterval;
    }
    else if (thrust == 0 && state == State::StopPending)
    {
        state   = State::Idle;
        retryAt = {};
    }
}

} // namespace maritime

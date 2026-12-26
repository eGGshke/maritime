#include <chrono>
#include <string>

#include <sdf/Model.hh>
#include <sdf/Root.hh>

#include "Motor.hh"
#include "WamvDriveConfig.hh"

namespace
{
using namespace std::chrono_literals;
constexpr char kPrefix[] = R"(<sdf version="1.6"><model name="wamv"><link name="base_link"/>
<plugin name="maritime::WamvDrive" filename="libWamvDrive.dylib">)";
constexpr char kSuffix[] = "</plugin></model></sdf>";
constexpr char kValid[] = "<left_thrust_n>58.5</left_thrust_n><right_thrust_n>61.25</right_thrust_n>";
constexpr const char *kInvalid[] = {
    "<left_thrust_n>58.5</left_thrust_n>",
    "<left_thrust_n>0</left_thrust_n><right_thrust_n>61.25</right_thrust_n>",
    "<left_thrust_n>58.5</left_thrust_n><right_thrust_n>-5</right_thrust_n>",
    "<left_thrust_n>nan</left_thrust_n><right_thrust_n>61.25</right_thrust_n>",
    "<left_thrust_n>58.5</left_thrust_n><right_thrust_n>inf</right_thrust_n>",
    "<left_thrust_n>bad</left_thrust_n><right_thrust_n>61.25</right_thrust_n>",
};
constexpr double kLeft = 58.5;
constexpr double kRight = 61.25;

std::optional<maritime::drive::Thrusts> parseThrusts(const char *settings)
{
    sdf::Root root;
    if (!root.LoadSdfString(std::string{kPrefix} + settings + kSuffix).empty())
        return std::nullopt;
    const auto *model = root.Model();
    if (!model || model->Plugins().size() != 1)
        return std::nullopt;
    return maritime::drive::ReadThrusts(*model->Plugins()[0].Element());
}
} // namespace

int main()
{
    const auto config = parseThrusts(kValid);
    if (!config || (*config)[0] != kLeft || (*config)[1] != kRight)
        return 1;

    for (const auto *settings : kInvalid)
        if (parseThrusts(settings))
            return 2;

    // The two motors must preserve fractional thrust and shut down independently.
    maritime::Motor left{(*config)[0]}, right{(*config)[1]};
    const auto now = maritime::Motor::TimePoint{};
    for (auto *motor : {&left, &right})
    {
        if (motor->Start(now) || motor->TakeCommand(now) != 0.0)
            return 3;
        motor->Published(0.0, true, now);
        if (!motor->Start(now))
            return 4;
    }
    if (left.TakeCommand(now) != kLeft || right.TakeCommand(now) != kRight)
        return 5;
    left.Published(kLeft, true, now);
    right.Published(kRight, true, now);

    left.Heartbeat(now + 250ms);
    if (left.TakeCommand(now + 310ms) != kLeft || right.TakeCommand(now + 310ms) != 0.0)
        return 6;
    left.Stop();
    if (left.TakeCommand(now + 310ms) != 0.0)
        return 7;
    return 0;
}

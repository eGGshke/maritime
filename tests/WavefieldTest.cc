#include "Wavefield.hh"

#include <cmath>
#include <google/protobuf/util/message_differencer.h>

int main()
{
    maritime::Wavefield field;
    field.SetNumber(3);
    field.SetScale(1.5);
    field.SetSteepness(0.0);

    constexpr double tolerance = 1e-8;
    for (double period : {2.0, 5.0, 20.0})
    {
        if (!field.SetPmsParameters(5.0, period, 1.5707963267948966) ||
            std::abs(field.HeightBound() - 5.0) > tolerance)
            return 1;
    }
    const auto prior = field.Parameters();
    if (field.SetPmsParameters(5.0, 0.0, 0.0) ||
        !google::protobuf::util::MessageDifferencer::Equals(field.Parameters(), prior))
        return 2;
    if (!field.SetPmsParameters(0.0, 5.0, 0.0) || std::abs(field.HeightBound()) > tolerance)
        return 3;
    return 0;
}

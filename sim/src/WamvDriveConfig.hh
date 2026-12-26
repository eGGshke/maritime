#pragma once

#include <cmath>
#include <limits>
#include <optional>

#include <sdf/Element.hh>

#include "WamvDriveConstants.hh"

namespace maritime::drive
{
using Thrusts = std::array<double, kEngineCount>;

inline std::optional<Thrusts> ReadThrusts(const sdf::Element &sdf)
{
    Thrusts thrusts{};
    const double missing = std::numeric_limits<double>::quiet_NaN();

    for (std::size_t i = 0; i < thrusts.size(); ++i)
    {
        const auto [value, found] = sdf.Get<double>(kThrustFields[i], missing);
        if (!found || !std::isfinite(value) || value <= 0.0)
            return std::nullopt;
        thrusts[i] = value;
    }

    return thrusts;
}
} // namespace maritime::drive

#pragma once

namespace maritime
{
// Only these four flags travel from Gazebo GUI to the simulation server.
enum Key { Forward = 1, Left = 2, Back = 4, Right = 8 };

struct Thrust
{
  int left;
  int right;
};

inline Thrust Mix(int keys)
{
  if (keys < 0 || keys > 15)
    return {0, 0};
  const int surge = 40 * (bool(keys & Forward) - bool(keys & Back));
  const int yaw = 20 * (bool(keys & Left) - bool(keys & Right));
  // The left propeller is at +Y, so more thrust on the right turns left.
  return {surge - yaw, surge + yaw};
}
}

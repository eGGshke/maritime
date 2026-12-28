#pragma once

#include <cstddef>
#include <chrono>
#include <cstdint>

namespace maritime::wave
{
    inline constexpr char kPmsModel[] = "PMS";

    inline constexpr std::size_t kPmsComponentCount = 3;
    inline constexpr double kUnitGain = 1.0;
    inline constexpr double kHeightFactor = 2.0;
    inline constexpr double kFullTurnRad = 6.28318530717958647692;

    inline constexpr char kComponentName[] = "maritime.WavefieldState";
    inline constexpr char kParametersTopic[] = "/gazebo/wavefield/parameters";

    inline constexpr char kGain[] = "gain";
    inline constexpr char kPeriod[] = "period";
    inline constexpr char kDirection[] = "direction";
    inline constexpr char kSteepness[] = "steepness";
    inline constexpr char kHeightM[] = "height_m";
    inline constexpr char kVersion[] = "version";

    inline constexpr char kConfigurationError[] = "Invalid wavefield configuration";
    inline constexpr char kAdvertiseError[] = "Failed to advertise wavefield parameters";
    inline constexpr char kPublishError[] = "Failed to publish wavefield parameters";

    inline constexpr std::int32_t kInitialVersion = 1;
    inline constexpr int kOwnerPriority = -10;
    inline constexpr std::chrono::milliseconds kPublishInterval{250};

    inline constexpr char kControlTopic[] = "/gazebo/wavefield/control";

    inline constexpr char kAction[] = "action";
    inline constexpr char kOperationId[] = "operation_id";
    inline constexpr char kSet[] = "set";
    inline constexpr char kReset[] = "reset";

    inline constexpr char kReplyOperationId[] = "reply_operation_id";
    inline constexpr char kReplyStatus[] = "reply_status";
    inline constexpr char kApplied[] = "applied";
    inline constexpr char kRejected[] = "rejected";

    inline constexpr char kBaselineHeight[] = "baseline_height_m";
    inline constexpr char kBaselinePeriod[] = "baseline_period_s";
    inline constexpr char kBaselineDirection[] = "baseline_direction_rad";

    inline constexpr char kSubscribeError[] = "Failed to subscribe to wavefield control";

    inline constexpr std::size_t kSetFieldCount = 5;
    inline constexpr std::size_t kResetFieldCount = 2;

    inline constexpr std::chrono::seconds kCommandMaxAge{1};
    inline constexpr char kPhysicsTopic[] = "/gazebo/wavefield/physics";
    inline constexpr char kVisualTopic[] = "/gazebo/wavefield/visual";
    inline constexpr char kConsumer[] = "consumer";
    inline constexpr char kSurfaceId[] = "surface_id";
    inline constexpr char kLeft[] = "left";
    inline constexpr char kRight[] = "right";
    inline constexpr char kVisual[] = "visual";
    inline constexpr char kSimTime[] = "sim_s";
    inline constexpr char kPointHeight[] = "point_height_m";
    inline constexpr char kNumber[] = "number";
    inline constexpr char kModel[] = "model";
    inline constexpr char kScale[] = "scale";
    inline constexpr char kTau[] = "tau";
    inline constexpr char kAngle[] = "angle";
    inline constexpr char kAmplitude[] = "amplitude";
    inline constexpr char kPhase[] = "phase";
    inline constexpr char kAckError[] = "Wavefield acknowledgement transport failed";
    inline constexpr char kSurfaceIdError[] = "Invalid Surface identifier";
    inline constexpr char kSnapshotStoreError[] = "Unable to update the shared wavefield state";
    inline constexpr char kSnapshotUnavailable[] = "Shared wavefield snapshot unavailable for Surface: ";
    inline constexpr char kVertexShader[] = "vertex";
    inline constexpr char kFragmentShader[] = "fragment";
    inline constexpr char kMetalVertexShader[] = "metal_vertex";
    inline constexpr char kMetalFragmentShader[] = "metal_fragment";
    inline constexpr char kShaderPathError[] = "WaveVisual: missing or unresolved shader: ";
    inline constexpr char kShaderApiError[] = "WaveVisual: no shader for the active graphics API";

}

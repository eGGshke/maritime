#pragma once

#include <optional>
#include <array>
#include <cmath>
#include <cstdint>
#include <string>

#include <gz/msgs/any.pb.h>
#include <gz/msgs/param.pb.h>

#include "WavefieldConstants.hh"
#include "Wavefield.hh"

namespace maritime::wave
{
    inline std::optional<double> ReadDouble(const gz::msgs::Param &_msg,
                                            const char *_key)
    {
        const auto &params = _msg.params();
        const auto it = params.find(_key);

        if (it == params.end() ||
            it->second.type() != gz::msgs::Any::DOUBLE ||
            !it->second.has_double_value())
        {
            return std::nullopt;
        }

        return it->second.double_value();
    }

    inline std::optional<std::string> ReadString(const gz::msgs::Param &_msg,
                                                 const char *_key)
    {
        const auto &params = _msg.params();
        const auto it = params.find(_key);

        if (it == params.end() ||
            it->second.type() != gz::msgs::Any::STRING ||
            !it->second.has_string_value())
        {
            return std::nullopt;
        }

        return it->second.string_value();
    }

    inline void PutDouble(gz::msgs::Param &_msg, const char *_key, double _value)
    {
        auto &param = (*_msg.mutable_params())[_key];

        param.set_type(gz::msgs::Any::DOUBLE);
        param.set_double_value(_value);
    }

    inline void PutString(gz::msgs::Param &_msg, const char *_key,
                          const std::string &_value)
    {
        auto &param = (*_msg.mutable_params())[_key];

        param.set_type(gz::msgs::Any::STRING);
        param.set_string_value(_value);
    }

    inline std::optional<std::int32_t> ReadInt(const gz::msgs::Param &_msg, const char *_key)
    {
        const auto &params = _msg.params();
        const auto it = params.find(_key);
        if (it == params.end() || it->second.type() != gz::msgs::Any::INT32 ||
            !it->second.has_int_value())
            return std::nullopt;
        return it->second.int_value();
    }

    inline void PutInt(gz::msgs::Param &_msg, const char *_key, std::int32_t _value)
    {
        auto &param = (*_msg.mutable_params())[_key];
        param.set_type(gz::msgs::Any::INT32);
        param.set_int_value(_value);
    }

    // Only complete, supported PMS snapshots may reach the legacy Load method.
    inline bool ValidSnapshot(const gz::msgs::Param &_msg)
    {
        const auto version = ReadInt(_msg, kVersion);
        const auto count = ReadInt(_msg, kNumber);
        const auto model = ReadString(_msg, kModel);
        if (!version || *version < kInitialVersion || !count ||
            *count != static_cast<std::int32_t>(kPmsComponentCount) ||
            !model || *model != kPmsModel || !ReadString(_msg, kOperationId))
            return false;
        for (const auto key : {kHeightM, kGain, kPeriod, kDirection, kSteepness,
                               kScale, kTau, kAngle, kAmplitude, kPhase})
        {
            const auto value = ReadDouble(_msg, key);
            if (!value || !std::isfinite(*value))
                return false;
        }
        return *ReadDouble(_msg, kHeightM) >= 0.0 && *ReadDouble(_msg, kGain) >= 0.0 &&
               *ReadDouble(_msg, kPeriod) > 0.0 && *ReadDouble(_msg, kScale) > 1.0 &&
               *ReadDouble(_msg, kTau) > 0.0 && *ReadDouble(_msg, kSteepness) == 0.0 &&
               *ReadDouble(_msg, kDirection) >= 0.0 &&
               *ReadDouble(_msg, kDirection) < kFullTurnRad;
    }

    inline gz::msgs::Param MakeSnapshot(const Wavefield &_field, std::int32_t _version,
                                        const std::string &_operationId)
    {
        auto msg = _field.Parameters();
        PutInt(msg, kVersion, _version);
        PutString(msg, kOperationId, _operationId);
        PutDouble(msg, kHeightM, _field.HeightBound());
        return msg;
    }

    inline gz::msgs::Param Acknowledgement(Wavefield &_field, std::int32_t _version,
                                          const std::string &_operationId,
                                          const std::string &_consumer, double _simTime)
    {
        auto msg = MakeSnapshot(_field, _version, _operationId);
        PutString(msg, kConsumer, _consumer);
        PutDouble(msg, kSimTime, _simTime);
        PutDouble(msg, kPointHeight, _field.ComputeDepthSimply(gz::math::Vector3d::Zero, _simTime));
        return msg;
    }
}

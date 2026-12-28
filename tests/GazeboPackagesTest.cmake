cmake_minimum_required(VERSION 3.10.2)

# Intercept package resolution to verify the complete contract without both SDKs.
set(CMAKE_SYSTEM_NAME "${TEST_PLATFORM}")
if(TEST_PLATFORM STREQUAL "Darwin")
    set(APPLE TRUE)
    set(expected
        "gz-sim8|8|CONFIG|REQUIRED"
        "gz-gui8|8|CONFIG|REQUIRED"
        "gz-common5|5|CONFIG|REQUIRED|COMPONENTS|graphics"
        "gz-math7|7|CONFIG|REQUIRED"
        "gz-msgs10|10|CONFIG|REQUIRED"
        "gz-transport13|13|CONFIG|REQUIRED"
        "gz-plugin2|2|CONFIG|REQUIRED|COMPONENTS|loader|register"
        "gz-rendering8|8|CONFIG|REQUIRED"
        "gz-sensors8|8|CONFIG|REQUIRED"
        "gz-utils2|2|CONFIG|REQUIRED"
        "sdformat14|14|CONFIG|REQUIRED"
    )
elseif(TEST_PLATFORM STREQUAL "Linux")
    set(APPLE FALSE)
    set(expected
        "gz-sim|10|CONFIG|REQUIRED"
        "gz-gui|10|CONFIG|REQUIRED"
        "gz-common|7|CONFIG|REQUIRED|COMPONENTS|graphics"
        "gz-math|9|CONFIG|REQUIRED"
        "gz-msgs|12|CONFIG|REQUIRED"
        "gz-transport|15|CONFIG|REQUIRED"
        "gz-plugin|4|CONFIG|REQUIRED|COMPONENTS|loader|register"
        "gz-rendering|10|CONFIG|REQUIRED"
        "gz-sensors|10|CONFIG|REQUIRED"
        "gz-utils|4|CONFIG|REQUIRED"
        "sdformat|16|CONFIG|REQUIRED"
    )
else()
    message(FATAL_ERROR "Unsupported test platform: ${TEST_PLATFORM}")
endif()

macro(find_package)
    string(REPLACE ";" "|" package_request "${ARGV}")
    list(APPEND actual "${package_request}")
endmacro()

include("${CMAKE_CURRENT_LIST_DIR}/../sim/cmake/GazeboPackages.cmake")
if(NOT "${actual}" STREQUAL "${expected}")
    message(FATAL_ERROR "${TEST_PLATFORM}: expected ${expected}\nActual: ${actual}")
endif()

cmake_minimum_required(VERSION 3.10.2 FATAL_ERROR)

project(gazebo_maritime)

# Keep dependent project libraries discoverable after installation on both platforms.
if(APPLE)
    set(CMAKE_INSTALL_RPATH "@loader_path")
elseif(UNIX)
    set(CMAKE_INSTALL_RPATH "$ORIGIN")
endif()

find_package(gz-sim8 REQUIRED)
find_package(gz-gui8 REQUIRED)
set(GZ_SIM_VER ${gz-sim8_VERSION_MAJOR})
find_package(gz-common5 REQUIRED COMPONENTS graphics)
set(GZ_COMMON_VER ${gz-common5_VERSION_MAJOR})
find_package(gz-math7 REQUIRED)
set(GZ_MATH_VER ${gz-math7_VERSION_MAJOR})
find_package(gz-msgs10 REQUIRED)
set(GZ_MSGS_VER ${gz-msgs10_VERSION_MAJOR})
find_package(gz-transport13 REQUIRED)
set(GZ_TRANSPORT_VER ${gz-transport13_VERSION_MAJOR})
find_package(gz-plugin2 REQUIRED COMPONENTS loader register)
set(GZ_PLUGIN_VER ${gz-plugin2_VERSION_MAJOR})
find_package(gz-rendering8 REQUIRED)
set(GZ_RENDERING_VER ${gz-rendering8_VERSION_MAJOR})
find_package(gz-sensors8 REQUIRED)
set(GZ_SENSORS_VER ${gz-sensors8_VERSION_MAJOR})
find_package(gz-utils2 REQUIRED)
set(GZ_UTILS_VER ${gz-utils2_VERSION_MAJOR})
find_package(sdformat14 REQUIRED)
find_package(Eigen3 REQUIRED)

# Waves
add_library(Waves SHARED
        src/Wavefield.cc
        src/WavefieldState.cc
)
target_compile_features(Waves PUBLIC cxx_std_17)
target_link_libraries(Waves PUBLIC
        Eigen3::Eigen
        gz-common${GZ_COMMON_VER}::gz-common${GZ_COMMON_VER}
        gz-math${GZ_MATH_VER}::gz-math${GZ_MATH_VER}
        gz-msgs${GZ_MSGS_VER}::gz-msgs${GZ_MSGS_VER}
        gz-sim${GZ_SIM_VER}::core
)
install(
        TARGETS Waves
        DESTINATION lib)

# Keyboard command adapter on the simulation server
add_library(WamvDrive SHARED
        src/WamvDrive.cc
        src/Motor.cc
)
target_compile_features(WamvDrive PRIVATE cxx_std_17)
target_link_libraries(WamvDrive PRIVATE
        gz-sim${GZ_SIM_VER}::core
        gz-plugin${GZ_PLUGIN_VER}::register
        gz-msgs${GZ_MSGS_VER}::gz-msgs${GZ_MSGS_VER}
        gz-transport${GZ_TRANSPORT_VER}::gz-transport${GZ_TRANSPORT_VER}
)
install(TARGETS WamvDrive DESTINATION lib)

# Other plugins
list(APPEND MARITIME_GZ_PLUGINS
        PropellerLoad
        PublisherPlugin
        Surface
        WaveVisual
        WavefieldControl
)

foreach (PLUGIN ${MARITIME_GZ_PLUGINS})
    add_library(${PLUGIN} SHARED src/${PLUGIN}.cc)
    target_link_libraries(${PLUGIN} PUBLIC
            Eigen3::Eigen
            gz-plugin${GZ_PLUGIN_VER}::gz-plugin${GZ_PLUGIN_VER}
            gz-rendering${GZ_RENDERING_VER}::gz-rendering${GZ_RENDERING_VER}
            gz-sensors${GZ_SENSORS_VER}::gz-sensors${GZ_SENSORS_VER}
            gz-sim${GZ_SIM_VER}::core
            gz-transport${GZ_TRANSPORT_VER}::gz-transport${GZ_TRANSPORT_VER}
            gz-utils${GZ_UTILS_VER}::gz-utils${GZ_UTILS_VER}
            Waves
    )
endforeach ()

install(
        TARGETS ${MARITIME_GZ_PLUGINS}
        DESTINATION lib)

#============================================================================
# Resources
install(DIRECTORY
        models
        worlds
        DESTINATION share/${PROJECT_NAME})

include(CTest)
if(BUILD_TESTING)
    add_executable(DriveConfigTest ../tests/DriveConfigTest.cc src/Motor.cc)
    target_include_directories(DriveConfigTest PRIVATE src)
    target_compile_features(DriveConfigTest PRIVATE cxx_std_17)
    target_link_libraries(DriveConfigTest PRIVATE sdformat14::sdformat14)
    add_test(NAME DriveConfigTest COMMAND DriveConfigTest)

    add_executable(WavefieldTest ../tests/WavefieldTest.cc)
    target_include_directories(WavefieldTest PRIVATE src)
    target_link_libraries(WavefieldTest PRIVATE Waves)
    add_test(NAME WavefieldTest COMMAND WavefieldTest)

    # Verify platform-neutral plugin names resolve to actual native libraries.
    add_executable(PortablePluginsTest ../tests/PortablePluginsTest.cc)
    target_compile_features(PortablePluginsTest PRIVATE cxx_std_17)
    target_link_libraries(PortablePluginsTest PRIVATE gz-sim${GZ_SIM_VER}::core)
    add_dependencies(PortablePluginsTest WamvDrive ${MARITIME_GZ_PLUGINS})
    add_test(NAME PortablePluginsTest COMMAND PortablePluginsTest $<TARGET_FILE_DIR:WamvDrive>)
    set_tests_properties(PortablePluginsTest PROPERTIES
            ENVIRONMENT "GZ_PARTITION=maritime_ctest_plugins;GZ_IP=127.0.0.1")

    # Load the actual systems through Gazebo's plugin loader, not linked-in copies.
    add_executable(WavefieldPhysicsTest ../tests/WavefieldPhysicsTest.cc)
    target_include_directories(WavefieldPhysicsTest PRIVATE src)
    target_link_libraries(WavefieldPhysicsTest PRIVATE Waves gz-plugin${GZ_PLUGIN_VER}::loader)
    add_dependencies(WavefieldPhysicsTest WavefieldControl Surface)
    add_test(NAME WavefieldPhysicsTest COMMAND WavefieldPhysicsTest
            $<TARGET_FILE_DIR:WavefieldControl>
            ${CMAKE_CURRENT_SOURCE_DIR}/../tests/fixtures/wavefield_physics.sdf)
    set_tests_properties(WavefieldPhysicsTest PROPERTIES
            ENVIRONMENT "GZ_PARTITION=maritime_ctest_wavefield;GZ_IP=127.0.0.1")
endif()

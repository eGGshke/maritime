cmake_minimum_required(VERSION 3.10.2 FATAL_ERROR)

project(gazebo_maritime)

# Keep dependent project libraries discoverable after installation on both platforms.
if(APPLE)
    set(CMAKE_INSTALL_RPATH "@loader_path")
elseif(UNIX)
    set(CMAKE_INSTALL_RPATH "$ORIGIN")
endif()

include(cmake/GazeboPackages.cmake)
find_package(Eigen3 REQUIRED)

# Waves
add_library(Waves SHARED
        src/Wavefield.cc
        src/WavefieldState.cc
)
target_compile_features(Waves PUBLIC cxx_std_17)
target_link_libraries(Waves PUBLIC
        Eigen3::Eigen
        ${GZ_COMMON_PACKAGE}::${GZ_COMMON_PACKAGE}
        ${GZ_MATH_PACKAGE}::${GZ_MATH_PACKAGE}
        ${GZ_MSGS_PACKAGE}::${GZ_MSGS_PACKAGE}
        ${GZ_SIM_PACKAGE}::${GZ_SIM_PACKAGE}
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
        ${GZ_SIM_PACKAGE}::${GZ_SIM_PACKAGE}
        ${GZ_PLUGIN_PACKAGE}::register
        ${GZ_MSGS_PACKAGE}::${GZ_MSGS_PACKAGE}
        ${GZ_TRANSPORT_PACKAGE}::${GZ_TRANSPORT_PACKAGE}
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
            ${GZ_PLUGIN_PACKAGE}::${GZ_PLUGIN_PACKAGE}
            ${GZ_RENDERING_PACKAGE}::${GZ_RENDERING_PACKAGE}
            ${GZ_SENSORS_PACKAGE}::${GZ_SENSORS_PACKAGE}
            ${GZ_SIM_PACKAGE}::${GZ_SIM_PACKAGE}
            ${GZ_TRANSPORT_PACKAGE}::${GZ_TRANSPORT_PACKAGE}
            ${GZ_UTILS_PACKAGE}::${GZ_UTILS_PACKAGE}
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
    # Exercise package selection for both releases independently of installed SDKs.
    foreach(platform Darwin Linux)
        add_test(NAME GazeboPackages${platform}Test COMMAND ${CMAKE_COMMAND}
                -DTEST_PLATFORM=${platform} -P ${CMAKE_CURRENT_SOURCE_DIR}/../tests/GazeboPackagesTest.cmake)
    endforeach()

    add_executable(DriveConfigTest ../tests/DriveConfigTest.cc src/Motor.cc)
    target_include_directories(DriveConfigTest PRIVATE src)
    target_compile_features(DriveConfigTest PRIVATE cxx_std_17)
    target_link_libraries(DriveConfigTest PRIVATE ${SDF_PACKAGE}::${SDF_PACKAGE})
    add_test(NAME DriveConfigTest COMMAND DriveConfigTest)

    add_executable(WavefieldTest ../tests/WavefieldTest.cc)
    target_include_directories(WavefieldTest PRIVATE src)
    target_link_libraries(WavefieldTest PRIVATE Waves)
    add_test(NAME WavefieldTest COMMAND WavefieldTest)

    # Verify platform-neutral plugin names resolve to actual native libraries.
    add_executable(PortablePluginsTest ../tests/PortablePluginsTest.cc)
    target_compile_features(PortablePluginsTest PRIVATE cxx_std_17)
    target_link_libraries(PortablePluginsTest PRIVATE ${GZ_SIM_PACKAGE}::${GZ_SIM_PACKAGE})
    add_dependencies(PortablePluginsTest WamvDrive ${MARITIME_GZ_PLUGINS})
    add_test(NAME PortablePluginsTest COMMAND PortablePluginsTest $<TARGET_FILE_DIR:WamvDrive>)
    set_tests_properties(PortablePluginsTest PROPERTIES
            ENVIRONMENT "GZ_PARTITION=maritime_ctest_plugins;GZ_IP=127.0.0.1")

    # Load the actual systems through Gazebo's plugin loader, not linked-in copies.
    add_executable(WavefieldPhysicsTest ../tests/WavefieldPhysicsTest.cc)
    target_include_directories(WavefieldPhysicsTest PRIVATE src)
    target_link_libraries(WavefieldPhysicsTest PRIVATE Waves ${GZ_PLUGIN_PACKAGE}::loader)
    add_dependencies(WavefieldPhysicsTest WavefieldControl Surface)
    add_test(NAME WavefieldPhysicsTest COMMAND WavefieldPhysicsTest
            $<TARGET_FILE_DIR:WavefieldControl>
            ${CMAKE_CURRENT_SOURCE_DIR}/../tests/fixtures/wavefield_physics.sdf)
    set_tests_properties(WavefieldPhysicsTest PROPERTIES
            ENVIRONMENT "GZ_PARTITION=maritime_ctest_wavefield;GZ_IP=127.0.0.1")
endif()

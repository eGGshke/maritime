#include <array>
#include <iostream>

#include <gz/sim/SystemLoader.hh>
#include <sdf/Plugin.hh>

namespace
{
    struct Plugin
    {
        const char *filename;
        const char *name;
    };

    constexpr std::array<Plugin, 6> kPlugins{{
        {"WamvDrive", "maritime::WamvDrive"},
        {"PropellerLoad", "maritime::PropellerLoad"},
        {"Surface", "maritime::Surface"},
        {"WaveVisual", "maritime::WaveVisual"},
        {"WavefieldControl", "maritime::WavefieldControl"},
        {"PublisherPlugin", "maritime::PublisherPlugin"},
    }};
    constexpr char kLoadError[] = "Gazebo could not load ";
}

int main(int argc, char **argv)
{
    if (argc != 2)
        return 1;
    gz::sim::SystemLoader loader;
    loader.AddSystemPluginPath(argv[1]);
    for (const auto &entry : kPlugins)
    {
        sdf::Plugin plugin;
        plugin.SetFilename(entry.filename);
        plugin.SetName(entry.name);
        if (!loader.LoadPlugin(plugin))
        {
            std::cerr << kLoadError << entry.filename << std::endl;
            return 2;
        }
    }
    return 0;
}

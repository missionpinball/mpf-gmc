# MPF-GMC: Godot Media Controller for the Mission Pinball Framework

![Godot BCP Logo](https://github.com/missionpinball/godot-bcp-server/blob/main/icon.png?raw=true)

The Godot MC (GMC) is a media controller for rendering screen and audio content in pinball games created using the [Mission Pinball Framework](https://www.missionpinball.org) (MPF).

It is built on top of the [Godot BCP Server](https://github.com/missionpinball/godot-bcp-server) and replaces the old Kivy-based [MPF-MC Media Controller](https://github.com/missionpinball/mpf-mc).

With the Godot MC, pinball creators using MPF can choose Godot as their display engine and drive all screen slides, videos, animations, and sounds via a Godot project.

> [!WARNING]
> Godot MC is in active development. While all core functionality is available and games can be run, some things may require you to identify something that's not working right and letting us know. Almost all improvements are driven by user feedback! We hope you'll give it a try, and please have patience.

## Features
* Build pinball game content in the Godot editor will all Godot features and compatibility
* Direct socket connection between MPF and Godot for high-speed synchronization
* Fully extensible base classes allow customization and overrides
* Direct access to player variables, machine variables, and settings
* Built-in nodes for slides, widgets, variables, conditionals, event handlers, and more!
* Built-in signals for core events, extensible to add any signals you need
* Easily subscribe to MPF events and send events to MPF
* Support for keyboard input bindings to aid in development
* Exportable binaries to run your project on any hardware platform (no installation required!)

## Installation & Documentation

Full installation guides and documentation are available at https://missionpinball.org/gmc/

### Command-Line Interface (CLI) Usage

Install with pip:

```bash
pip install mpf-gmc
```

Run `mpf-gmc` from your project's root directory:

* `mpf-gmc`: Runs health checks, version diagnostics, and symlink verification.
* `mpf-gmc init [PATH]`: Connects the GMC library to your MPF game folder (symlinks by default; pass `-c` to copy or `-f` to overwrite).
* `mpf-gmc config`: Reads or saves local machine overrides, such as `--godot PATH` (`-g`) to specify your local Godot binary.
* `mpf-gmc run`: Launches the Godot MPF-GMC runtime (pass `-e` / `--editor` to open the project in the Godot Editor).

## Contributing

User contributions are welcome!

https://github.com/missionpinball/mpf-gmc

For questions and support, please open an issue in the above GitHub repository or visit the MPF forums at https://groups.google.com/g/mpf-users

## License
[MIT](https://choosealicense.com/licenses/mit/)

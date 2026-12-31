# TIQuest-Connector-Client

This is the client used for the remote Archipelago Connection functionality for the TIQuest port. You can find usage
information in the [TIQuest README](https://github.com/duckboycool/TIQuest#remote-archipelago-connection). The client's
release is in the [releases page](https://github.com/duckboycool/TIQuest-Connector-Client/releases/latest).

The client's `.apworld` vendors the [pyserial](https://pypi.org/project/pyserial/) library. You may see its license in
the `/lib/serial` folder.

The `.apworld` also ships with a separate component to connect to a terminal over a serial connection to show output and
take input over it. (Defaults to the Text Client, other components and args for them may be specified on the command
line.) This can be used with [Terminal CE](https://github.com/commandz0/terminal-ce) to also run on a TI-84 Plus CE.
It may work with other terminals as well, but has not been tested.

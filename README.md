# LHEP Wiener Controls
For use in the LHEP Gross Labor, the Wiener power supply crate may be controlled by SNMP commands.
This Python module provides a frontend for set and get SNMP commands, visualizing their results,
and light modification for settings.

## Installation
```bash
pip install .
```

## Supported Fields
Only the `Voltage` (V), `Current` (A), and `Status` (on or off) fields are supported for the
frontend SNMP commands.  There are many more available fields, such as the voltage sense by the
crate, but these fields are all that are currently needed.

The `Voltage` and `Current` fields support floating point values. The `Voltage` field is limited
to the interval `[0, 24.0]` and the `Current` field is limited to `[0, 16.0]`.

The `Status` field has more statuses than just `on` or `off`, but these are left as unsupported.

## CLI Usage
To check the current status of the crate,
```bash
wienerctl status <ip address>
```
The IP address may also be read from the shell environment variable `WIENER_IP`.

Modifying the settings on the crate can be done in a combination of two ways:
```bash
wienerctl set --from-csv <csv path> <ip address>
wienerctl set --channel <channel number> --voltage 1.0 <ip address>
wienerctl set --from-csv <csv path> --channel <channel number> --voltage 1.0 <ip address>
```
In the last case, using both a CSV file and CLI options, the CLI options will override values for a
channel that is present in the CSV file.

One can toggle the power status for various channels at once with the `toggle` command.
```bash
wienerctl toggle <ip address> --channel 1 --show-table
wienerctl toggle <ip address> -n1 -n2 -n3 --show-table
```

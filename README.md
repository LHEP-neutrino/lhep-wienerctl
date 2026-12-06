# LHEP Wiener Controls
For use in the LHEP Gross Labor, the Wiener power supply crate may be controlled by SNMP commands.
This Python module provides a frontend for set and get SNMP commands, visualizing their results,
and light modification for settings.

## Installation
```bash
pip install .
```

## Supported Fields
Only the `Voltage` (V), `Current` (A), and `Status` (on or off) fields are supported for the frontend SNMP
commands.  There are many more available fields, such as the voltage sense by the crate, but these
fields are all that are currently needed.

The `Voltage` and `Current` fields support floating point values. The `Voltage` field is limited
to the interval `[0, 24.0]` and the `Current` field is limited to `[0, 16.0]`.

The `Status` field has more statuses than just `on` or `off`, but these are left as unsupported.

## CLI Usage
To check the current status of the crate,
```bash
wienerctl status
```

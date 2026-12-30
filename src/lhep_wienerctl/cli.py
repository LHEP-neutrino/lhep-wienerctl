from pathlib import Path

import click
import numpy as np
from rich import print
from rich.table import Table
from rich.traceback import install

from lhep_wienerctl.wiener import WienerCrate


install(show_locals=True, suppress=[click])


def print_status_table(ip: str) -> None:
    """
    Print the Wiener crate's status table.
    """
    table = Table(title="Wiener HV Settings")
    table.add_column("Channel", justify="right", style="yellow")
    table.add_column("Voltage (V)", justify="right", style="red")
    table.add_column("Current (A)", justify="right", style="cyan")
    table.add_column("Powered?", justify="right")

    crate = WienerCrate(ip)
    get_sequence: list[str, int] = []
    for channel in range(12):
        get_sequence.append(("Voltage", channel))
        get_sequence.append(("Current", channel))
        get_sequence.append(("Status", channel))
    crate_values: list[tuple[str, float, int]] = crate.get_by_sequence(get_sequence)

    # Maps channel to (<voltage>, <current>, <power>)
    entries: dict[int, list[str]] = {channel: ["", "", ""] for channel in range(12)}
    for entry_name, entry_value, channel in crate_values:
        if entry_name == "Voltage":
            entries[channel][0] = f"{entry_value:.2f}"
            continue
        if entry_name == "Current":
            entries[channel][1] = f"{entry_value:.2f}"
            continue
        if entry_name == "Status":
            match entry_value:
                case 1.0:
                    entries[channel][2] = "[green]On[/green]"
                    continue
                case 0.0:
                    entries[channel][2] = "[red]Off[/red]"
                    continue
                case 0.5:
                    entries[channel][2] = "[orange1]Ramp :arrow_up:[/orange1]"
                    continue
                case -0.5:
                    entries[channel][2] = "[orange1]Ramp :arrow_down:[/orange1]"
                    continue

    for channel, values in entries.items():
        table.add_row(str(channel), *values)

    print(table)


@click.group()
def cli():
    pass


@cli.command()
@click.argument("ip", type=str, nargs=1, envvar="WIENER_IP")
@click.option(
    "--channel",
    "-n",
    "channels",
    nargs=1,
    type=int,
    required=True,
    help="Channel number to toggle.",
    multiple=True,
)
@click.option("--show-table", '-t', is_flag=True, help="Show the result table.")
def toggle(ip: str, channels: tuple[int, ...], show_table: bool) -> None:
    """
    Toggle the power for the given channel number(s).
    """
    crate = WienerCrate(ip)
    channel_statuses: list[float] = crate.get_statuses(channels)
    toggle_statuses: list[int] = []
    for channel_status in channel_statuses:
        toggle_statuses.append(int(channel_status + 1) % 2)
    _ = crate.set_statuses(toggle_statuses, channels)

    if show_table:
        print_status_table(ip)



@cli.command()
@click.argument("ip", type=str, envvar="WIENER_IP")
@click.option(
    "--from-csv",
    type=click.Path(readable=True, path_type=Path),
    help="CSV file to get settings from.",
)
@click.option("--voltage", '-v', type=float, help="Voltage to set.")
@click.option("--current", '-c', type=float, help="Current to set.")
@click.option("--status", '-s', type=int, help="Power status to set.")
@click.option("--channel", '-n', type=int, help="Channel to apply to.")
@click.option("--show-table", '-t', is_flag=True, help="Show the result table.")
def set(ip: str, from_csv: Path, voltage: float, current: float, status: int, channel: int, show_table: bool):
    """
    Set a channel on the crate to the specified values. Supports CSV for multiple channels.

    If reading from CSV and there are CLI options used, the CLI options will override the values
    read from the CSV.
    """
    if from_csv is None and channel is None:
        raise RuntimeError("At least `--from-csv` or `--channel` with a field must be supplied.")

    settings: list[tuple[str, float, int]] = []
    if channel is not None:
        if voltage is not None:
            settings.append(("Voltage", voltage, channel))
        if current is not None:
            settings.append(("Current", current, channel))
        if status is not None:
            settings.append(("Status", status, channel))

    if from_csv is not None:
        dtype: dict[str, str] = {"names": ("channel", "voltage", "current", "status"),
                                 "formats": ('u1', 'f4', 'f4', '?')}
        csv_settings = np.loadtxt(from_csv, dtype=dtype, delimiter=",", skiprows=1)
        for row in csv_settings:
            if row['channel'] == channel:
                continue
            settings.append(("Voltage", float(row['voltage']), int(row['channel'])))
            settings.append(("Current", float(row['current']), int(row['channel'])))
            settings.append(("Status", int(row['status']), int(row['channel'])))

    crate = WienerCrate(ip)
    crate.set_by_sequence(settings)
    if show_table:
        print_status_table(ip)


@cli.command()
@click.argument("ip", type=str, envvar="WIENER_IP")
def status(ip: str):
    """
    Show the Wiener status as a table.
    """
    print_status_table(ip)


if __name__ == "__main__":
    cli()

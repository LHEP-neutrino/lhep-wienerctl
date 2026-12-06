from pathlib import Path

import click
from rich import print
from rich.table import Table
from rich.traceback import install

from lhep_wienerctl.wiener import WienerCrate


install(show_locals=True, suppress=[click])


@click.group()
def cli():
    pass


@cli.command()
@click.argument("ip", type=str)
def status(ip: str):
    """
    Show the Wiener status as a table.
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
        if entry_name == "Status":
            if entry_value == 1:
                entries[channel][2] = "[green]On[/green]"
                continue
            if entry_value == 0:
                entries[channel][2] = "[red]Off[/red]"
                continue
        if entry_name == "Voltage":
            entries[channel][0] = f"{entry_value:.2f}"
            continue
        if entry_name == "Current":
            entries[channel][1] = f"{entry_value:.2f}"
            continue

    for channel, values in entries.items():
        table.add_row(str(channel), *values)

    print(table)


if __name__ == "__main__":
    cli()

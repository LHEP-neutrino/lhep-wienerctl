import asyncio
import struct
from collections import namedtuple

from pysnmp.hlapi.asyncio import *
from pysnmp.smi import builder
from rich import print
from rich.traceback import install

install(show_locals=True)

WienerReading = namedtuple("WienerReading", ["name", "value", "channel"])


class WienerCrate:
    """
    The control scheme for the Wiener HV crate.

    The class and pysnmp make use of a compiled MIB in both txt and
    pysnmp form. In most cases, setting and getting the various fields
    are the only required methods, so these are the only implementations.
    """

    mib: str = "WIENER-CRATE-MIB"
    channels: tuple[int] = tuple(range(12))
    # Header values. Reference the WIENER-CRATE-MIB
    _mib_float_fmt: tuple[int, ...] = ("!HBf", 0x9F78, 0x04)  # (struct format, MIB tag, MIB length)

    def __init__(self, ip: str) -> None:
        self.ip = ip

    def _decode_status(self, binding) -> float:
        """
        Decode the MIB status binding to a float.

        Parameters
        ----------
        binding : ObjectType
            The object binding with MIB definitions. The given object is expected to be a status
            binding.

        Returns
        -------
        float
            Decoded string status using the following table:
                |  0.0 | "outputOff" |
                |  1.0 | "outputOn" |
                |  0.5 | "outputOn, outputRampUp" |
                | -0.5 | "outputOn, outputRampDown" |

        Raises
        ------
            NotImplementedError : Status string is not one present in the decode table above.
        """
        # The outputStatus MIB has a special enum.
        status: str = binding[1].prettyPrint().split(", ")
        match status:
            case ("outputOn", "outputRampUp"):
                return 0.5
            case ("outputOn", "outputRampDown"):
                return -0.5
            case ("outputOn",):
                return 1.0
            case ("outputOff",):
                return 0.0
        raise NotImplementedError(f"Unsupported status measured {status}.")

    def _decode_float(self, binding) -> float:
        """Decode the MIB binding to a float."""
        # First 3 bytes are set to the tag (H) and length (B).
        return struct.unpack_from("!f", bytes(binding[1]), offset=3)[0]

    def _encode_float(self, value) -> float:
        """Encode the float to an acceptable byte value."""
        return struct.pack(*self._mib_float_fmt, value)


    def _make_snmp_engine(self):
        """
        Make a new SNMP engine for usage.

        Adds the custom `lhep_wienerctl.mibs` for this class's usage.
        """
        snmp_engine = SnmpEngine()
        engine_builder = snmp_engine.get_mib_builder()
        engine_builder.add_mib_sources(builder.ZipMibSource("lhep_wienerctl.mibs"))
        return snmp_engine

    async def _get_readings(self, objs):
        """
        Get the Wiener readings via SNMP.

        Parameters
        ----------
        objs : list[ObjectType]
            The objects with MIB definitions to be retrieved from the crate

        Returns
        -------
        list[ObjectType]
            The variable bindings from SNMP MIB for the resulting reads.

        See Also
        _decode_float : Used to decode some of the MIB `Float` values.
        """
        snmp_engine = self._make_snmp_engine()
        if isinstance(objs, ObjectType):
            objs = [objs]
        err_indication, err_status, err_index, var_bindings = await get_cmd(
            snmp_engine,
            CommunityData("public", mpModel=1),  # mpModel specifies SNMP version 2c.
            await UdpTransportTarget.create((self.ip, "161")),
            ContextData(),
            *objs,
        )
        if err_indication:
            print(err_indication)
        elif err_status:
            print(
                f"{err_status.prettyPrint()} at "
                f"{err_index and var_bindings[int(err_index) - 1][0] or '?'}"
            )
        snmp_engine.transportDispatcher.closeDispatcher()
        return var_bindings

    async def _set_readings(self, objs):
        """
        Set the Wiener readings via SNMP.

        Parameters
        ----------
        objs : list[ObjectType]
            The objects with MIB definitions to be set on the crate

        Returns
        -------
        list[ObjectType]
            The variable bindings from SNMP MIB for the resulting reads.

        See Also
        _encode_float : Used to decode some of the MIB `Float` values.
        """
        snmp_engine = self._make_snmp_engine()
        if isinstance(objs, ObjectType):
            objs = [objs]
        err_indication, err_status, err_index, var_bindings = await set_cmd(
            snmp_engine,
            CommunityData("guru", mpModel=1),  # mpModel specifies SNMP version 2c.
            await UdpTransportTarget.create((self.ip, "161")),
            ContextData(),
            *objs,
        )
        if err_indication:
            print(err_indication)
        elif err_status:
            print(
                f"{err_status.prettyPrint()} at "
                f"{err_index and var_bindings[int(err_index) - 1][0] or '?'}"
            )
        snmp_engine.transportDispatcher.closeDispatcher()
        return var_bindings

    def _get_measurements(self, measure_name: str, channels: list[int]):
        """Get crate readings for an entry and channels."""
        measure_name = measure_name.capitalize()
        if measure_name not in ("Current", "Voltage", "Status"):
            raise RuntimeError(
                f"Measurement name {measure_name} is unsupported."
                "Supported measure are 'Current', 'Voltage', 'Status'."
            )
        objs = []
        for channel in channels:
            if channel < 0 or channel > 11:
                raise RuntimeError(
                    f"Unsupported channel number {channel}." "Supported channels are [0..11]."
                )
            objs.append(
                ObjectType(ObjectIdentity(self.mib, f"output{measure_name}", f"u{channel}"))
            )
        return asyncio.run(self._get_readings(objs))

    def _make_get_sequence(self, sequence: list[tuple[str, int]]) -> list[ObjectType]:
        """
        Transcode a get sequence into ObjectTypes.

        Parameters
        ----------
        sequence : list[tuple[str, int]]
            The (<name>, <channel>)s to transform into ObjectTypes.

        Returns
        -------
        list[ObjectType]
            A ready-to-read list for SNMP get commands.

        See Also
        --------
        _get_by_sequence : Uses a sequence of ObjectTypes to run SNMP get commands.
        """
        objs: list[ObjectType] = []
        for name, channel in sequence:
            name = name.capitalize()
            if name not in ("Current", "Voltage", "Status"):
                raise RuntimeError(
                    f"Measurement name {name} is unsupported."
                    "Supported measure are 'Current', 'Voltage', 'Status'."
                )
            if channel < 0 or channel > 11:
                raise RuntimeError(
                    f"Unsupported channel number {channel}." "Supported channels are [0..11]."
                )
            objs.append(ObjectType(ObjectIdentity(self.mib, f"output{name}", f"u{channel}")))
        return objs

    def _make_set_sequence(self, sequence: list[tuple[str, float, int]]) -> list[ObjectType]:
        """
        Transcode a set sequence into ObjectTypes.

        Parameters
        ----------
        sequence : list[tuple[str, float, int]]
            The (<name>, <value>, <channel>)s to transform into ObjectTypes.

        Returns
        -------
        list[ObjectType]
            A ready-to-read list for SNMP set commands.

        See Also
        --------
        _set_by_sequence : Uses a sequence of ObjectTypes to run SNMP get commands.
        """
        objs: list[ObjectType] = []
        for name, value, channel in sequence:
            if channel < 0 or channel > 11:
                raise RuntimeError(
                    f"Unsupported channel number {channel}." "Supported channels are [0..11]."
                )
            name = name.capitalize()
            if name not in ("Current", "Voltage", "Status"):
                raise RuntimeError(
                    f"Measurement name {name} is unsupported."
                    "Supported measure are 'Current', 'Voltage', 'Status'."
                )
            max_value: bytes
            if isinstance(value, float):
                byte_value = self._encode_float(value)
                if name == "Voltage":
                    max_value = self._encode_float(value + 0.5)
                elif name == "Current":
                    max_value = self._encode_float(value + 0.2)
            elif isinstance(value, int) or (isinstance(value, float) and name == "Status"):
                byte_value = int(value)
            else:
                raise NotImplementedError(
                    f"Unexpected set value type {type(value)}."
                    "Supported set value types are int and float."
                )
            objs.append(
                ObjectType(ObjectIdentity(self.mib, f"output{name}", f"u{channel}"), byte_value)
            )
            if name == "Status":
                objs.append(
                    ObjectType(
                        ObjectIdentity(self.mib, f"outputSwitch", f"u{channel}"), byte_value
                    )
                )
                continue
            if name == "Voltage":
                objs.append(
                    ObjectType(
                        ObjectIdentity(
                            self.mib, f"outputSupervisionMaxTerminalVoltage", f"u{channel}"
                        ),
                        max_value,
                    )
                )
                continue
            if name == "Current":
                objs.append(
                    ObjectType(
                        ObjectIdentity(self.mib, f"outputSupervisionMaxCurrent", f"u{channel}"),
                        max_value,
                    )
                )
                continue
        return objs

    def _set_measurements(self, measure_name: str, channels: list[int], values):
        """
        Set values to Wiener crate via SNMP set command.

        Parameters
        ----------
        measure_name : str
            The specific field to measure on. Only 'Current', 'Voltage', and 'Status' are supported.
        channels : list[int]
            The channel identifiers as integers. Must be on the interval [0..11].
        values : list[float | int]
            The values to set for this field and channel. Current and Voltage make use of float
            values while Status uses integers.

        Returns
        -------
        list[ObjectType]
            The resulting measure as set takes effect. **The values take time to ramp up.** A
            misread from this list is okay and expected.

        See Also
        --------
        _encode_float : Used to transform Python floats into the MIB Float.
        _set_readings : Applies the values to the crate.
        """
        measure_name = measure_name.capitalize()
        if measure_name not in ("Current", "Voltage", "Status"):
            raise RuntimeError(
                f"Measurement name {measure_name} is unsupported."
                "Supported measure are 'Current', 'Voltage', 'Status'."
            )
        objs = []
        for channel, value in zip(channels, values):
            max_value: bytes
            if isinstance(value, float):
                byte_value = self._encode_float(value)
                if measure_name == "Voltage":
                    max_value = self._encode_float(value + 0.5)
                elif measure_name == "Current":
                    max_value = self._encode_float(value + 0.2)
            elif isinstance(value, int):
                byte_value = value
            else:
                raise NotImplementedError(
                    f"Unexpected set value type {type(value)}."
                    "Supported set value types are int and float."
                )
            if channel < 0 or channel > 11:
                raise RuntimeError(
                    f"Unsupported channel number {channel}." "Supported channels are [0..11]."
                )
            if measure_name == "Status":
                objs.append(
                    ObjectType(
                        ObjectIdentity(self.mib, f"outputSwitch", f"u{channel}"), byte_value
                    )
                )
                continue
            if measure_name == "Voltage":
                objs.append(
                    ObjectType(
                        ObjectIdentity(
                            self.mib, f"outputSupervisionMaxTerminalVoltage", f"u{channel}"
                        ),
                        max_value,
                    )
                )
                continue
            if measure_name == "Current":
                objs.append(
                    ObjectType(
                        ObjectIdentity(self.mib, f"outputSupervisionMaxCurrent", f"u{channel}"),
                        max_value,
                    )
                )
                continue
        return asyncio.run(self._set_readings(objs))

    def _set_by_sequence(self, sequence: list[ObjectType]):
        """Set by a list of ObjectTypes."""
        return asyncio.run(self._set_readings(sequence))

    def _get_by_sequence(self, sequence: list[ObjectType]):
        """Get by a list of ObjectTypes."""
        return asyncio.run(self._get_readings(sequence))

    def get_currents(self, channels: list[int] = channels) -> list[float]:
        """Get Current measurements over the given channels."""
        current_bindings = self._get_measurements("Current", channels)

        currents: list[float] = []
        for binding in current_bindings:
            currents.append(self._decode_float(binding))
        return currents

    def get_voltages(self, channels: list[int] = channels) -> list[float]:
        """Get Voltage measurements over the given channels."""
        voltage_bindings = self._get_measurements("Voltage", channels)

        voltages: list[float] = []
        for binding in voltage_bindings:
            voltages.append(self._decode_float(binding))
        return voltages

    def get_statuses(self, channels: list[int] = channels) -> list[float]:
        """Get Status measurements over the given channels."""
        status_bindings = self._get_measurements("Status", channels)

        statuses: list[float] = []
        for binding in status_bindings:
            statuses.append(self._decode_status(binding))
        return statuses

    def set_currents(self, values: list[float], channels: list[int] = channels) -> list[float]:
        """Set Current values over the given channels."""
        for idx, value in enumerate(values):
            if value < 0 or value > 16:
                raise RuntimeError(
                    f"Current set value {value} not supported." "Supported range is [0, 16]."
                )
            if isinstance(value, int):
                values[idx] = float(value)
        current_bindings = self._set_measurements("Current", channels, values)

        currents: list[float] = []
        for binding in current_bindings:
            currents.append(self._decode_float(binding))
        return currents

    def set_voltages(self, values: list[float], channels: list[int] = channels) -> list[float]:
        """Set Voltage values over the given channels."""
        for idx, value in enumerate(values):
            if value < 0 or value > 24:
                raise RuntimeError(
                    f"Voltage set value {value} not supported." "Supported range is [0, 24]."
                )
            if isinstance(value, int):
                values[idx] = float(value)
        voltage_bindings = self._set_measurements("Voltage", channels, values)

        voltages: list[float] = []
        for binding in voltage_bindings:
            voltages.append(self._decode_float(binding))
        return voltages

    def set_statuses(self, values: list[int], channels: list[int] = channels) -> list[float]:
        """Set Status values over the given channels."""
        for idx, value in enumerate(values):
            if value not in (0, 1):
                raise RuntimeError(
                    f"Status set value {value} not supported." "Supported values are 0 and 1]."
                )
            if isinstance(value, float):
                values[idx] = int(value)
        status_bindings = self._set_measurements("Status", channels, values)

        statuses: list[float] = []
        for binding in status_bindings:
            statuses.append(self._decode_status(binding))
        return statuses

    def get_voltage(self, channel: int) -> float:
        """Get the Voltage measurement for one channel."""
        return self.get_voltages([channel])[0]

    def get_current(self, channel: int) -> float:
        """Get the Current measurement for one channel."""
        return self.get_currents([channel])[0]

    def get_status(self, channel: int) -> float:
        """Get the Status measurement for one channel."""
        return self.get_statuses([channel])[0]

    def set_voltage(self, value: float, channel: int) -> float:
        """Set the Voltage value for one channel."""
        return self.set_voltages([value], [channel])[0]

    def set_current(self, value: float, channel: int) -> float:
        """Set the Current value for one channel."""
        return self.set_currents([value], [channel])[0]

    def set_status(self, value: int, channel: int) -> float:
        """Set the Status value for one channel."""
        return self.set_statuses([value], [channel])[0]

    def get_by_sequence(self, sequence: list[tuple[str, int]]) -> list[tuple[str, float, int]]:
        """
        Get measurement across multiple fields and channels by sequence.

        Parameters
        ----------
        sequence : list[tuple[str, int]]
            The (<name>, <channel>)s to run get SNMP commands on. Tranforms into ObjectTypes to
            be properly read.

        Returns
        -------
        list[tuple[str, float, int]]
            The (<name>, <read value>, <channel>)s that were gotten.

        See Also
        --------
        WienerReading : The namedtuple that is each entry in the output. Has fields name, value, and
        channel.
        _make_get_sequence : Tranforms the given sequence into an ObjectTypes list.
        _get_by_sequence : Uses the ObjectTypes list to get the crate values.
        """
        for name, channel in sequence:
            if not isinstance(name, str):
                raise RuntimeError(f"Get sequence has a non-string name {name}")
            if not isinstance(channel, int):
                raise RuntimeError(f"Get sequence has a non-integer channel {channel}")

        objs = self._make_get_sequence(sequence)
        bindings = self._get_by_sequence(objs)
        output = []
        for (name, channel), binding in zip(sequence, bindings):
            if name == "Current" or name == "Voltage":
                value = self._decode_float(binding)
            elif name == "Status":
                value = self._decode_status(binding)
            else:
                raise NotImplementedError(
                    f"Unsupported read name {name}."
                    "Supported reads are 'Current', 'Voltage', and 'Status'."
                )
            output.append(WienerReading(name, value, channel))
        return output

    def set_by_sequence(self, sequence: list[tuple[str, float, int]]):
        """
        Set measurement across multiple fields and channels by sequence.

        Parameters
        ----------
        sequence : list[tuple[str, float, int]]
            The (<name>, <value>, <channel>)s to run set SNMP commands on. Tranforms into
            ObjectTypes to be properly read.

        Returns
        -------
        list[tuple[str, float, int]]
            The (<name>, <read value>, <channel>)s that were gotten. **The values take time to ramp
            up.** A misread from this list is okay and expected.

        See Also
        --------
        WienerReading : The namedtuple that is each entry in the output. Has fields name, value, and
        channel.
        _make_set_sequence : Tranforms the given sequence into an ObjectTypes list.
        _set_by_sequence : Uses the ObjectTypes list to get the crate values.
        """
        for name, value, channel in sequence:
            if not isinstance(name, str):
                raise RuntimeError(f"Get sequence has a non-string name {name}")
            if not isinstance(channel, int):
                raise RuntimeError(f"Get sequence has a non-integer channel {channel}")
            if not isinstance(value, int) and not isinstance(value, float):
                raise RuntimeError(f"Get sequence has a non-number value {value}")
        objs = self._make_set_sequence(sequence)
        bindings = self._set_by_sequence(objs)
        output = []
        for (name, value, channel), binding in zip(sequence, bindings):
            if name == "Current" or name == "Voltage":
                value = self._decode_float(binding)
            elif name == "Status":
                value = self._decode_status(binding)
            else:
                raise NotImplementedError(
                    f"Unsupported read name {name}."
                    "Supported reads are 'Current', 'Voltage', and 'Status'."
                )
            output.append(WienerReading(name, value, channel))
        return output

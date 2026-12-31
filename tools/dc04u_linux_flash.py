#!/usr/bin/env python3
"""Native Linux DC04U firmware flasher using system libusb-1.0 via ctypes.

This tool uses only the Python 3 standard library plus the system
``libusb-1.0`` shared library loaded lazily with ``ctypes``. It validates the
``SPV@`` firmware image with ``dc04u_firmware.py`` before touching a device and
implements the statically recovered updater upload protocol documented in
``analysis/linux-flasher-protocol.md``.

The protocol (frame format, CRC, commands, chunking, and USB endpoints) was
recovered statically from the Windows updater; live device acknowledgement
payloads/timing and the normal-mode reset effect remain unverified on hardware.
Tests use ``FakeTransport`` and never open USB hardware.
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import hashlib
import json
import os
import re
import struct
import sys
import time
import zlib
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass
from typing import Any, Callable, Iterable

import dc04u_firmware as fw

# Recovered USB identities and endpoints (analysis/linux-flasher-protocol.md).
BOOTROM_VID = 0x0666
BOOTROM_PID = 0x0888
NORMAL_VID = 0x0661
NORMAL_PID = 0x0883
USB_INTERFACE = 0
ENDPOINT_IN = 0x81
ENDPOINT_OUT = 0x02

# Recovered protocol constants.
FRAME_MAGIC = 0x58585542  # bytes 42 55 58 58 ("BUXX")
FRAME_MAGIC_BYTES = struct.pack("<I", FRAME_MAGIC)
HEADER_SIZE = 14
HEADER_CRC_SIZE = 10
USB_PACKET_SIZE = 512
CHUNK_SIZE = 256
USB_WRITE_TIMEOUT_MS = 1000
USB_READ_TIMEOUT_MS = 10000

CMD_HANDSHAKE = 0x0110
RSP_HANDSHAKE = 0x0210
CMD_SET_FLASH_WRITE_AREA = 0x0120
RSP_SET_FLASH_WRITE_AREA = 0x0220
CMD_WRITE_FLASH_DATA = 0x0121
RSP_WRITE_FLASH_DATA = 0x0221
CMD_END_AND_REBOOT = 0x0124
RSP_END_AND_REBOOT = 0x0224

HANDSHAKE_TIMEOUT_MS = 500
WRITE_AREA_MIN_TIMEOUT_MS = 500
WRITE_AREA_MAX_TIMEOUT_MS = 30000
WRITE_DATA_TIMEOUT_MS = 1000
END_REBOOT_TIMEOUT_MS = 1000

# Recovered normal-mode reset branch (static; device effect unknown).
NORMAL_RESET_BM_REQUEST_TYPE = 0x40
NORMAL_RESET_B_REQUEST = 0x0F
NORMAL_RESET_VALUE = 0
NORMAL_RESET_INDEX = 0
LEGACY_HID_RESET_REPORT = bytes((0x4B, 0x01, 0xFF))

MIN_FIRMWARE_SIZE = 4096
DEFAULT_RESET_TIMEOUT_S = 5.0
DEFAULT_POLL_INTERVAL_S = 0.1
MAX_FRAME_SIZE = HEADER_SIZE + 0xFFFF + 4

HEX_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
DEVICE_SELECTOR_RE = re.compile(r"^\s*(\d+)\s*:\s*(\d+)\s*$")

PERMISSION_GUIDANCE = (
    "Check USB permissions: install udev/99-dc04u.rules (see "
    "analysis/linux-flasher.md), add your user to the plugdev group and log "
    "out/in, or run with sufficient privileges (for example sudo)."
)


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class FlasherError(Exception):
    """Base error with a user-facing message and no traceback requirement."""


class LibusbUnavailableError(FlasherError):
    """System libusb-1.0 shared library could not be found or loaded."""


class TransportError(FlasherError):
    """Low-level USB transport failure."""


class DeviceNotFoundError(TransportError):
    """No matching device (or expected bootrom after reset) is present."""


class DeviceSelectionError(TransportError):
    """Device selection is invalid or ambiguous."""


class DevicePermissionError(TransportError):
    """Opening/claiming the USB device was denied (permissions/kernel driver)."""


class DeviceDisconnectedError(TransportError):
    """Device disconnected or stalled during a transfer."""


class TransferTimeoutError(TransportError):
    """A single USB transfer timed out."""


class ProtocolError(FlasherError):
    """Malformed/rejected protocol frame or unexpected acknowledgement."""


class CommandTimeoutError(ProtocolError):
    """A command deadline expired without a complete response frame."""


class FirmwareValidationError(FlasherError):
    """Firmware image missing, malformed, truncated, or checksum-invalid."""


class ConfirmationError(FlasherError):
    """Destructive flash was not explicitly confirmed."""


class FlashFailure(FlasherError):
    """Flash aborted with stage and last-acknowledged progress details."""

    def __init__(
        self,
        message: str,
        *,
        stage: str,
        last_ack: dict[str, Any] | None,
        chunks_acked: int,
        bytes_acked: int,
        total_bytes: int | None,
        sections_completed: list[str],
        reboot_sent: bool,
    ) -> None:
        super().__init__(message)
        self.stage = stage
        self.last_ack = last_ack
        self.chunks_acked = chunks_acked
        self.bytes_acked = bytes_acked
        self.total_bytes = total_bytes
        self.sections_completed = list(sections_completed)
        self.reboot_sent = reboot_sent

    def progress_summary(self) -> str:
        if self.last_ack is None:
            return "Last acknowledged progress: none (no chunks acknowledged)."
        ack = self.last_ack
        total = self.total_bytes
        total_part = f"/{total}" if total is not None else ""
        return (
            "Last acknowledged progress: "
            f"{ack['section']} chunk {ack['chunk_index']}/{ack['chunk_count']} "
            f"(section bytes {ack['section_bytes_done']}/{ack['section_size']}, "
            f"total bytes {self.bytes_acked}{total_part}, "
            f"chunks acked {self.chunks_acked})"
        )


# ---------------------------------------------------------------------------
# Device model and transports
# ---------------------------------------------------------------------------


def device_mode(vid: int, pid: int) -> str | None:
    if vid == BOOTROM_VID and pid == BOOTROM_PID:
        return "bootrom"
    if vid == NORMAL_VID and pid == NORMAL_PID:
        return "normal"
    return None


@dataclass(frozen=True)
class DeviceInfo:
    bus: int
    address: int
    vid: int
    pid: int

    @property
    def mode(self) -> str:
        mode = device_mode(self.vid, self.pid)
        return mode or "unknown"

    @property
    def vid_pid(self) -> str:
        return f"{self.vid:04x}:{self.pid:04x}"

    def label(self) -> str:
        return (
            f"bus {self.bus:03d} address {self.address:03d} "
            f"{self.vid_pid} ({self.mode})"
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "bus": self.bus,
            "address": self.address,
            "vid": f"{self.vid:04x}",
            "pid": f"{self.pid:04x}",
            "vid_pid": self.vid_pid,
            "mode": self.mode,
            "label": self.label(),
        }


class Transport(ABC):
    """Abstract USB transport used by the flasher and fake-device tests."""

    @abstractmethod
    def list_devices(self) -> list[DeviceInfo]:
        """Return matching DC04U devices (bootrom and documented normal mode)."""

    @abstractmethod
    def open(self, device: DeviceInfo) -> None:
        """Open and claim the selected device's interface."""

    @abstractmethod
    def write(self, endpoint: int, data: bytes, timeout_ms: int) -> int:
        """Write one USB packet and return the transferred byte count."""

    @abstractmethod
    def read(self, endpoint: int, size: int, timeout_ms: int) -> bytes:
        """Read one USB report, raising TransferTimeoutError on USB timeout."""

    @abstractmethod
    def control_out(
        self,
        bm_request_type: int,
        request: int,
        value: int,
        index: int,
        data: bytes,
        timeout_ms: int,
    ) -> int:
        """Send a control OUT transfer and return the libusb result/length."""

    @abstractmethod
    def close(self) -> None:
        """Release/close the currently open device handle, if any."""

    @abstractmethod
    def shutdown(self) -> None:
        """Release transport resources and any loaded library context."""


class _LibusbDeviceDescriptor(ctypes.Structure):
    _fields_ = [
        ("bLength", ctypes.c_uint8),
        ("bDescriptorType", ctypes.c_uint8),
        ("bcdUSB", ctypes.c_uint16),
        ("bDeviceClass", ctypes.c_uint8),
        ("bDeviceSubClass", ctypes.c_uint8),
        ("bDeviceProtocol", ctypes.c_uint8),
        ("bMaxPacketSize0", ctypes.c_uint8),
        ("idVendor", ctypes.c_uint16),
        ("idProduct", ctypes.c_uint16),
        ("bcdDevice", ctypes.c_uint16),
        ("iManufacturer", ctypes.c_uint8),
        ("iProduct", ctypes.c_uint8),
        ("iSerialNumber", ctypes.c_uint8),
        ("bNumConfigurations", ctypes.c_uint8),
    ]


def find_libusb_library() -> str:
    """Locate the system libusb-1.0 shared library without loading it."""
    candidates: list[str] = []
    try:
        found = ctypes.util.find_library("usb-1.0")
    except Exception:
        found = None
    if found:
        candidates.append(found)
    candidates.extend(
        [
            "libusb-1.0.so.0",
            "libusb-1.0.so",
            "/usr/lib/x86_64-linux-gnu/libusb-1.0.so.0",
            "/usr/lib/aarch64-linux-gnu/libusb-1.0.so.0",
            "/usr/lib64/libusb-1.0.so.0",
            "/usr/lib/libusb-1.0.so.0",
            "/lib/x86_64-linux-gnu/libusb-1.0.so.0",
            "/lib/aarch64-linux-gnu/libusb-1.0.so.0",
        ]
    )
    for candidate in candidates:
        try:
            ctypes.CDLL(candidate)
        except OSError:
            continue
        return candidate
    raise LibusbUnavailableError(
        "The system libusb-1.0 shared library could not be found. Install the "
        "libusb runtime package (for example Debian/Ubuntu: 'sudo apt install "
        "libusb-1.0-0'; Fedora: 'sudo dnf install libusb1'; Arch: 'sudo pacman "
        "-S libusb') and retry. No pip package is required."
    )


class LibusbTransport(Transport):
    """Minimal libusb-1.0 ctypes binding loaded lazily when instantiated."""

    def __init__(self) -> None:
        library_name = find_libusb_library()
        try:
            self._lib = ctypes.CDLL(library_name)
        except OSError as exc:
            raise LibusbUnavailableError(
                f"Unable to load libusb-1.0 library {library_name!r}: {exc}"
            ) from exc
        try:
            self._configure_functions()
        except AttributeError as exc:
            raise LibusbUnavailableError(
                f"Loaded library {library_name!r} does not expose the "
                f"libusb-1.0 API: {exc}"
            ) from exc
        self._ctx = ctypes.c_void_p()
        self._handle: int | None = None
        self._device_list = None
        self._device_entries: list[tuple[DeviceInfo, int]] = []
        self._detached_interface = False
        self._claimed_interface = False
        self._closed = False
        self._cleanup_warnings: list[str] = []
        rc = self._lib.libusb_init(ctypes.byref(self._ctx))
        if rc != 0:
            raise TransportError(
                f"libusb_init failed: {self._error_text(rc)}"
            )
        self._init = True

    def _configure_functions(self) -> None:
        lib = self._lib
        lib.libusb_init.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
        lib.libusb_init.restype = ctypes.c_int
        lib.libusb_exit.argtypes = [ctypes.c_void_p]
        lib.libusb_exit.restype = None
        lib.libusb_get_device_list.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)),
        ]
        lib.libusb_get_device_list.restype = ctypes.c_ssize_t
        lib.libusb_free_device_list.argtypes = [
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.c_int,
        ]
        lib.libusb_free_device_list.restype = None
        lib.libusb_get_device_descriptor.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(_LibusbDeviceDescriptor),
        ]
        lib.libusb_get_device_descriptor.restype = ctypes.c_int
        lib.libusb_get_bus_number.argtypes = [ctypes.c_void_p]
        lib.libusb_get_bus_number.restype = ctypes.c_uint8
        lib.libusb_get_device_address.argtypes = [ctypes.c_void_p]
        lib.libusb_get_device_address.restype = ctypes.c_uint8
        lib.libusb_open.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        lib.libusb_open.restype = ctypes.c_int
        lib.libusb_close.argtypes = [ctypes.c_void_p]
        lib.libusb_close.restype = None
        lib.libusb_kernel_driver_active.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.libusb_kernel_driver_active.restype = ctypes.c_int
        lib.libusb_detach_kernel_driver.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.libusb_detach_kernel_driver.restype = ctypes.c_int
        lib.libusb_attach_kernel_driver.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.libusb_attach_kernel_driver.restype = ctypes.c_int
        lib.libusb_claim_interface.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.libusb_claim_interface.restype = ctypes.c_int
        lib.libusb_release_interface.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.libusb_release_interface.restype = ctypes.c_int
        lib.libusb_interrupt_transfer.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ubyte,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_int),
            ctypes.c_uint,
        ]
        lib.libusb_interrupt_transfer.restype = ctypes.c_int
        lib.libusb_control_transfer.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint8,
            ctypes.c_uint8,
            ctypes.c_uint16,
            ctypes.c_uint16,
            ctypes.c_void_p,
            ctypes.c_uint16,
            ctypes.c_uint,
        ]
        lib.libusb_control_transfer.restype = ctypes.c_int
        if hasattr(lib, "libusb_error_name"):
            lib.libusb_error_name.argtypes = [ctypes.c_int]
            lib.libusb_error_name.restype = ctypes.c_char_p

    def _error_text(self, code: int) -> str:
        name = None
        if hasattr(self._lib, "libusb_error_name"):
            try:
                raw = self._lib.libusb_error_name(code)
                if raw:
                    name = raw.decode("ascii", errors="replace")
            except Exception:
                name = None
        if name:
            return f"{name} ({code})"
        return f"libusb error {code}"

    def _raise_for_result(self, rc: int, action: str) -> None:
        if rc >= 0:
            return
        detail = f"{action} failed: {self._error_text(rc)}"
        if rc in (-3, -6):  # LIBUSB_ERROR_ACCESS, LIBUSB_ERROR_BUSY
            raise DevicePermissionError(
                f"USB permission/claim error: {detail}. {PERMISSION_GUIDANCE}"
            )
        if rc in (-4, -5):  # LIBUSB_ERROR_NO_DEVICE, NOT_FOUND
            raise DeviceDisconnectedError(detail)
        if rc == -7:  # LIBUSB_ERROR_TIMEOUT
            raise TransferTimeoutError(detail)
        if rc == -12:  # LIBUSB_ERROR_NOT_SUPPORTED
            raise TransportError(detail)
        raise TransportError(detail)

    def list_devices(self) -> list[DeviceInfo]:
        self._free_device_list()
        list_ptr = ctypes.POINTER(ctypes.c_void_p)()
        count = self._lib.libusb_get_device_list(
            self._ctx, ctypes.byref(list_ptr)
        )
        if count < 0:
            self._raise_for_result(int(count), "libusb_get_device_list")
        self._device_list = list_ptr
        devices: list[DeviceInfo] = []
        entries: list[tuple[DeviceInfo, int]] = []
        try:
            for index in range(int(count)):
                device_ptr = list_ptr[index]
                if not device_ptr:
                    continue
                descriptor = _LibusbDeviceDescriptor()
                rc = self._lib.libusb_get_device_descriptor(
                    device_ptr, ctypes.byref(descriptor)
                )
                if rc != 0:
                    continue
                vid = int(descriptor.idVendor)
                pid = int(descriptor.idProduct)
                if device_mode(vid, pid) is None:
                    continue
                info = DeviceInfo(
                    bus=int(self._lib.libusb_get_bus_number(device_ptr)),
                    address=int(self._lib.libusb_get_device_address(device_ptr)),
                    vid=vid,
                    pid=pid,
                )
                devices.append(info)
                entries.append((info, int(device_ptr)))
        except Exception:
            self._free_device_list()
            raise
        devices.sort(key=lambda item: (item.bus, item.address, item.vid, item.pid))
        entries.sort(key=lambda item: (item[0].bus, item[0].address, item[0].vid, item[0].pid))
        self._device_entries = entries
        return devices

    def _free_device_list(self) -> None:
        if self._device_list is not None:
            try:
                self._lib.libusb_free_device_list(self._device_list, 1)
            finally:
                self._device_list = None
                self._device_entries = []

    def _find_device_pointer(self, device: DeviceInfo) -> int:
        for info, pointer in self._device_entries:
            if info == device:
                return pointer
        raise DeviceNotFoundError(
            f"Device {device.label()} is no longer present; re-run --list."
        )

    def open(self, device: DeviceInfo) -> None:
        if self._handle is not None:
            self.close()
        device_ptr = self._find_device_pointer(device)
        handle = ctypes.c_void_p()
        rc = self._lib.libusb_open(device_ptr, ctypes.byref(handle))
        self._raise_for_result(rc, f"libusb_open({device.label()})")
        self._handle = handle.value
        try:
            active = self._lib.libusb_kernel_driver_active(
                self._handle, USB_INTERFACE
            )
            if active == 1:
                rc = self._lib.libusb_detach_kernel_driver(
                    self._handle, USB_INTERFACE
                )
                if rc != 0:
                    self._raise_for_result(
                        rc,
                        f"libusb_detach_kernel_driver({device.label()}, "
                        f"interface {USB_INTERFACE})",
                    )
                self._detached_interface = True
            elif active < 0 and active != -12:
                self._raise_for_result(
                    active,
                    f"libusb_kernel_driver_active({device.label()}, "
                    f"interface {USB_INTERFACE})",
                )
            rc = self._lib.libusb_claim_interface(self._handle, USB_INTERFACE)
            if rc != 0:
                if rc == -6:
                    raise DevicePermissionError(
                        f"Unable to claim interface {USB_INTERFACE} on "
                        f"{device.label()}: {self._error_text(rc)}. "
                        f"The interface may be bound to a kernel driver or in "
                        f"use by another process. {PERMISSION_GUIDANCE}"
                    )
                self._raise_for_result(
                    rc,
                    f"libusb_claim_interface({device.label()}, "
                    f"interface {USB_INTERFACE})",
                )
            self._claimed_interface = True
        except Exception:
            self.close()
            raise

    def _require_handle(self, action: str) -> int:
        if self._handle is None:
            raise TransportError(f"{action} called without an open device")
        return self._handle

    def write(self, endpoint: int, data: bytes, timeout_ms: int) -> int:
        handle = self._require_handle("write")
        if not data:
            return 0
        buffer = ctypes.create_string_buffer(data, len(data))
        transferred = ctypes.c_int(0)
        rc = self._lib.libusb_interrupt_transfer(
            handle,
            endpoint,
            ctypes.cast(buffer, ctypes.c_void_p),
            len(data),
            ctypes.byref(transferred),
            timeout_ms,
        )
        self._raise_for_result(rc, f"USB interrupt write endpoint 0x{endpoint:02X}")
        return int(transferred.value)

    def read(self, endpoint: int, size: int, timeout_ms: int) -> bytes:
        handle = self._require_handle("read")
        if size <= 0:
            return b""
        buffer = (ctypes.c_ubyte * size)()
        transferred = ctypes.c_int(0)
        rc = self._lib.libusb_interrupt_transfer(
            handle,
            endpoint,
            ctypes.cast(buffer, ctypes.c_void_p),
            size,
            ctypes.byref(transferred),
            timeout_ms,
        )
        self._raise_for_result(rc, f"USB interrupt read endpoint 0x{endpoint:02X}")
        actual = max(0, min(int(transferred.value), size))
        return bytes(buffer[:actual])

    def control_out(
        self,
        bm_request_type: int,
        request: int,
        value: int,
        index: int,
        data: bytes,
        timeout_ms: int,
    ) -> int:
        handle = self._require_handle("control_out")
        if data:
            buffer = ctypes.create_string_buffer(data, len(data))
            pointer = ctypes.cast(buffer, ctypes.c_void_p)
            length = len(data)
        else:
            buffer = None
            pointer = None
            length = 0
        rc = self._lib.libusb_control_transfer(
            handle,
            bm_request_type,
            request,
            value,
            index,
            pointer,
            length,
            timeout_ms,
        )
        self._raise_for_result(rc, "USB control transfer")
        return int(rc)

    def close(self) -> None:
        handle = self._handle
        if handle is not None:
            if self._claimed_interface:
                try:
                    rc = int(
                        self._lib.libusb_release_interface(handle, USB_INTERFACE)
                    )
                    if rc != 0:
                        self._record_cleanup_warning(
                            f"libusb_release_interface failed: "
                            f"{self._error_text(rc)}"
                        )
                except Exception as exc:
                    self._record_cleanup_warning(
                        f"libusb_release_interface error: {exc}"
                    )
                self._claimed_interface = False
            if self._detached_interface:
                try:
                    rc = int(
                        self._lib.libusb_attach_kernel_driver(
                            handle, USB_INTERFACE
                        )
                    )
                    if rc != 0:
                        self._record_cleanup_warning(
                            f"libusb_attach_kernel_driver failed: "
                            f"{self._error_text(rc)}; the device may remain "
                            "without its kernel driver until replug"
                        )
                except Exception as exc:
                    self._record_cleanup_warning(
                        f"libusb_attach_kernel_driver error: {exc}; the "
                        "device may remain without its kernel driver until "
                        "replug"
                    )
                self._detached_interface = False
            try:
                self._lib.libusb_close(handle)
            except Exception:
                pass
            self._handle = None

    def _record_cleanup_warning(self, message: str) -> None:
        warnings = getattr(self, "_cleanup_warnings", None)
        if warnings is None:
            warnings = []
            self._cleanup_warnings = warnings
        warnings.append(message)

    @property
    def cleanup_warnings(self) -> list[str]:
        return list(getattr(self, "_cleanup_warnings", []))

    def shutdown(self) -> None:
        if self._closed:
            return
        self.close()
        try:
            self._free_device_list()
        finally:
            if getattr(self, "_init", False):
                try:
                    self._lib.libusb_exit(self._ctx)
                except Exception:
                    pass
                self._init = False
            self._closed = True

    def __del__(self) -> None:
        try:
            self.shutdown()
        except Exception:
            pass


def _coerce_device(value: Any) -> DeviceInfo:
    if isinstance(value, DeviceInfo):
        return value
    if isinstance(value, dict):
        return DeviceInfo(
            int(value["bus"]),
            int(value["address"]),
            int(value["vid"]),
            int(value["pid"]),
        )
    bus, address, vid, pid = value
    return DeviceInfo(int(bus), int(address), int(vid), int(pid))


class FakeTransport(Transport):
    """Deterministic, scriptable transport for hardware-free tests.

    ``responder(device, request_packet, transport)`` may return bytes or a list
    of bytes reports to queue for subsequent reads. Tests can also queue raw
    reads/exceptions directly with ``queue_read`` or use the mutable error hooks
    for permission, timeout, disconnect, and malformed-response scenarios.
    """

    def __init__(
        self,
        devices: Iterable[Any] = (),
        *,
        responder: Callable[[DeviceInfo, bytes, "FakeTransport"], Any] | None = None,
        list_error: BaseException | None = None,
        open_error: BaseException | Callable[[DeviceInfo], BaseException | None] | None = None,
        control_error: BaseException | Callable[..., BaseException | None] | None = None,
        control_handler: Callable[..., Any] | None = None,
    ) -> None:
        self.devices = [_coerce_device(device) for device in devices]
        self.responder = responder
        self.list_error = list_error
        self.open_error = open_error
        self.control_error = control_error
        self.control_handler = control_handler
        self.write_error: BaseException | Callable[..., Any] | None = None
        self.read_error: BaseException | Callable[..., Any] | None = None
        self.calls: list[tuple[Any, ...]] = []
        self.writes: list[dict[str, Any]] = []
        self.reads: list[dict[str, Any]] = []
        self.controls: list[dict[str, Any]] = []
        self.opened: list[DeviceInfo] = []
        self.active_device: DeviceInfo | None = None
        self.closed_count = 0
        self.shutdown_count = 0
        self._read_queue: deque[Any] = deque()

    def queue_read(self, item: Any) -> None:
        self._read_queue.append(item)

    def queue_reads(self, *items: Any) -> None:
        for item in items:
            self._read_queue.append(item)

    def queue_write(self, data: bytes) -> None:
        self._read_queue.append(bytes(data))

    def list_devices(self) -> list[DeviceInfo]:
        self.calls.append(("list_devices",))
        if self.list_error is not None:
            raise self.list_error
        return list(self.devices)

    def open(self, device: DeviceInfo) -> None:
        self.calls.append(("open", device))
        if self.open_error is not None:
            if callable(self.open_error) and not isinstance(
                self.open_error, BaseException
            ):
                result = self.open_error(device)
                if isinstance(result, BaseException):
                    raise result
            else:
                raise self.open_error
        if device not in self.devices:
            raise DeviceNotFoundError(
                f"Fake device {device.label()} is not present"
            )
        self.active_device = device
        self.opened.append(device)
        self.calls.append(("opened", device))

    def _maybe_error(self, error: Any, *args: Any) -> None:
        if error is None:
            return
        if callable(error) and not isinstance(error, BaseException):
            result = error(*args)
        else:
            result = error
        if isinstance(result, BaseException):
            raise result

    def write(self, endpoint: int, data: bytes, timeout_ms: int) -> int:
        packet = bytes(data)
        self.calls.append(("write", endpoint, packet, timeout_ms))
        self.writes.append(
            {"endpoint": endpoint, "data": packet, "timeout_ms": timeout_ms}
        )
        self._maybe_error(
            self.write_error,
            self.active_device,
            endpoint,
            packet,
            timeout_ms,
        )
        if self.responder is not None:
            responses = self.responder(self.active_device, packet, self)
            if responses is not None:
                if isinstance(responses, (bytes, bytearray)):
                    responses = [responses]
                for response in responses:
                    self._read_queue.append(response)
        return len(packet)

    def read(self, endpoint: int, size: int, timeout_ms: int) -> bytes:
        self.calls.append(("read", endpoint, size, timeout_ms))
        self.reads.append({"endpoint": endpoint, "size": size, "timeout_ms": timeout_ms})
        self._maybe_error(self.read_error, self.active_device, endpoint, size, timeout_ms)
        if self._read_queue:
            item = self._read_queue.popleft()
            if callable(item) and not isinstance(item, BaseException):
                item = item(self.active_device, endpoint, size, timeout_ms)
            if isinstance(item, BaseException):
                raise item
            return bytes(item)
        raise TransferTimeoutError(
            "FakeTransport read timed out (no response queued)"
        )

    def control_out(
        self,
        bm_request_type: int,
        request: int,
        value: int,
        index: int,
        data: bytes,
        timeout_ms: int,
    ) -> int:
        record = {
            "bm_request_type": bm_request_type,
            "request": request,
            "value": value,
            "index": index,
            "data": bytes(data),
            "timeout_ms": timeout_ms,
        }
        self.calls.append(("control_out", record))
        self.controls.append(record)
        self._maybe_error(
            self.control_error, self.active_device, record
        )
        if self.control_handler is not None:
            result = self.control_handler(
                self.active_device,
                bm_request_type,
                request,
                value,
                index,
                bytes(data),
                timeout_ms,
            )
            if isinstance(result, int):
                return result
        return 0

    def close(self) -> None:
        self.calls.append(("close", self.active_device))
        self.closed_count += 1
        self.active_device = None

    def shutdown(self) -> None:
        self.calls.append(("shutdown",))
        self.shutdown_count += 1


# ---------------------------------------------------------------------------
# Protocol framing/CRC
# ---------------------------------------------------------------------------


def crc32(data: bytes | bytearray) -> int:
    """CRC-32/ISO-HDLC, matching zlib.crc32 and recovered crc_calcu."""
    return zlib.crc32(data) & 0xFFFFFFFF


def build_frame(cmd: int, *, seq: int = 0, flag: int = 0, body: bytes = b"") -> bytes:
    """Serialize a protocol message exactly as the recovered updater does."""
    if not 0 <= cmd <= 0xFFFF:
        raise ProtocolError(f"Command 0x{cmd:X} does not fit in 16 bits")
    if not 0 <= seq <= 0xFF:
        raise ProtocolError(f"Sequence {seq} does not fit in 8 bits")
    if not 0 <= flag <= 0xFF:
        raise ProtocolError(f"Flag {flag} does not fit in 8 bits")
    if len(body) > 0xFFFF:
        raise ProtocolError(
            f"Body length {len(body)} exceeds 16-bit frame length field"
        )
    header_prefix = struct.pack(
        "<IHBBH", FRAME_MAGIC, cmd, seq, flag, len(body)
    )
    header = header_prefix + struct.pack("<I", crc32(header_prefix))
    if body:
        return header + body + struct.pack("<I", crc32(body))
    return header


@dataclass(frozen=True)
class Frame:
    magic: int
    cmd: int
    seq: int
    flag: int
    length: int
    crc: int
    body: bytes
    body_crc: int | None
    raw: bytes


class FrameParser:
    """Incremental receive parser with CRC validation and resynchronization."""

    def __init__(self) -> None:
        self._buffer = bytearray()

    def feed(self, data: bytes) -> list[Frame]:
        self._buffer.extend(data)
        if len(self._buffer) > MAX_FRAME_SIZE * 2:
            del self._buffer[: len(self._buffer) - MAX_FRAME_SIZE * 2]
        frames: list[Frame] = []
        while True:
            frame = self._try_parse()
            if frame is None:
                break
            frames.append(frame)
        return frames

    def _try_parse(self) -> Frame | None:
        while True:
            index = self._buffer.find(FRAME_MAGIC_BYTES)
            if index < 0:
                if len(self._buffer) > 3:
                    del self._buffer[:-3]
                return None
            if index > 0:
                del self._buffer[:index]
            if len(self._buffer) < HEADER_SIZE:
                return None
            header = bytes(self._buffer[:HEADER_SIZE])
            magic, cmd, seq, flag, length, header_crc = struct.unpack(
                "<IHBBHI", header
            )
            if crc32(header[:HEADER_CRC_SIZE]) != header_crc:
                del self._buffer[0]
                continue
            total = HEADER_SIZE if length == 0 else HEADER_SIZE + length + 4
            if len(self._buffer) < total:
                return None
            raw = bytes(self._buffer[:total])
            body = b""
            body_crc: int | None = None
            if length:
                body = raw[HEADER_SIZE : HEADER_SIZE + length]
                body_crc = struct.unpack_from("<I", raw, HEADER_SIZE + length)[0]
                if crc32(body) != body_crc:
                    del self._buffer[0]
                    continue
            del self._buffer[:total]
            return Frame(
                magic=magic,
                cmd=cmd,
                seq=seq,
                flag=flag,
                length=length,
                crc=header_crc,
                body=body,
                body_crc=body_crc,
                raw=raw,
            )


def parse_frames(data: bytes) -> list[Frame]:
    """Convenience parser for a complete byte buffer."""
    return FrameParser().feed(data)


def packetize_message(frame_bytes: bytes) -> list[bytes]:
    """Split a serialized message into 512-byte zero-padded USB packets."""
    if not frame_bytes:
        raise ProtocolError("Cannot packetize an empty message")
    packets: list[bytes] = []
    for offset in range(0, len(frame_bytes), USB_PACKET_SIZE):
        chunk = frame_bytes[offset : offset + USB_PACKET_SIZE]
        if len(chunk) < USB_PACKET_SIZE:
            chunk += b"\x00" * (USB_PACKET_SIZE - len(chunk))
        packets.append(chunk)
    return packets


# ---------------------------------------------------------------------------
# Firmware validation and transfer planning
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PlannedSection:
    index: int
    name: str
    load_address: int
    file_offset: int
    size: int
    data: bytes


@dataclass(frozen=True)
class FirmwarePlan:
    path: str
    data: bytes
    size: int
    sha256: str
    report: dict[str, Any]
    sections: tuple[PlannedSection, ...]


@dataclass(frozen=True)
class SectionPlan:
    section: PlannedSection
    area_timeout_ms: int
    chunks: tuple[bytes, ...]
    last_chunk_size: int


@dataclass(frozen=True)
class TransferPlan:
    firmware: FirmwarePlan
    sections: tuple[SectionPlan, ...]
    total_chunks: int
    total_bytes: int


def load_firmware(
    path: str | os.PathLike[str],
    *,
    expected_sha256: str | None = None,
) -> FirmwarePlan:
    """Read and fully validate a DC04U SPV@ image without modifying it."""
    source = os.fspath(path)
    if expected_sha256 is not None:
        if not isinstance(expected_sha256, str) or not HEX_SHA256_RE.fullmatch(
            expected_sha256.strip()
        ):
            raise FirmwareValidationError(
                "--expected-sha256 must be a 64-character hexadecimal SHA-256 digest"
            )
        expected = expected_sha256.strip().lower()
    else:
        expected = None

    try:
        with open(source, "rb") as handle:
            data = handle.read()
    except OSError as exc:
        raise FirmwareValidationError(
            f"Unable to read firmware file {source!r}: {exc}"
        ) from exc

    if len(data) < MIN_FIRMWARE_SIZE:
        raise FirmwareValidationError(
            f"Firmware image {source!r} is too small ({len(data)} bytes); "
            f"the updater requires at least {MIN_FIRMWARE_SIZE} bytes"
        )

    try:
        report = fw.parse_firmware(data, source_path=source)
    except fw.FirmwareError as exc:
        raise FirmwareValidationError(
            f"Firmware image {source!r} is malformed: {exc}"
        ) from exc

    if not report.get("ok") or not report.get("valid") or report.get("errors"):
        details = "; ".join(report.get("errors") or [])
        if not details:
            details = "image failed SPV@ parser/checksum validation"
        raise FirmwareValidationError(
            f"Firmware image {source!r} failed validation: {details}"
        )

    sha256 = report["input"]["sha256"]
    if expected is not None and sha256 != expected:
        raise FirmwareValidationError(
            f"Firmware SHA-256 {sha256} does not match expected {expected}"
        )

    planned_sections: list[PlannedSection] = []
    for section in report["sections"]:
        if section["size"] == 0:
            continue
        if not section["range_valid"]:
            raise FirmwareValidationError(
                f"Section {section['name']!r} is out of bounds: "
                f"{section.get('range_error')}"
            )
        if not section["checksum"]["match"]:
            raise FirmwareValidationError(
                f"Section {section['name']!r} checksum mismatch"
            )
        start = int(section["file_offset"])
        size = int(section["size"])
        end = start + size
        payload = data[start:end]
        if len(payload) != size:
            raise FirmwareValidationError(
                f"Section {section['name']!r} is truncated "
                f"(expected {size} bytes, got {len(payload)})"
            )
        address = int(section["load_address"])
        if not 0 <= address <= 0xFFFFFFFF:
            raise FirmwareValidationError(
                f"Section {section['name']!r} load address 0x{address:X} "
                "is not a 32-bit address"
            )
        if not 0 < size <= 0x7FFFFFFF:
            raise FirmwareValidationError(
                f"Section {section['name']!r} size {size} is not a positive i32"
            )
        if address + size > 0x100000000:
            raise FirmwareValidationError(
                f"Section {section['name']!r} load address 0x{address:X} plus "
                f"size {size} wraps past the 32-bit address space"
            )
        planned_sections.append(
            PlannedSection(
                index=int(section["index"]),
                name=str(section["name"]),
                load_address=address,
                file_offset=start,
                size=size,
                data=payload,
            )
        )

    if not planned_sections:
        raise FirmwareValidationError(
            f"Firmware image {source!r} has no non-empty sections to flash"
        )

    return FirmwarePlan(
        path=source,
        data=data,
        size=len(data),
        sha256=sha256,
        report=report,
        sections=tuple(planned_sections),
    )


def write_area_timeout_ms(size: int) -> int:
    """Recovered timeout: min(30000, (len/4096)*100 + 500) milliseconds."""
    return min(
        WRITE_AREA_MAX_TIMEOUT_MS,
        (size // 4096) * 100 + WRITE_AREA_MIN_TIMEOUT_MS,
    )


def build_plan(firmware: FirmwarePlan) -> TransferPlan:
    section_plans: list[SectionPlan] = []
    total_chunks = 0
    total_bytes = 0
    for section in firmware.sections:
        chunks = tuple(
            section.data[offset : offset + CHUNK_SIZE]
            for offset in range(0, section.size, CHUNK_SIZE)
        )
        if not chunks or chunks[-1] == b"":
            raise FirmwareValidationError(
                f"Section {section.name!r} produced no write chunks"
            )
        last_size = len(chunks[-1])
        section_plans.append(
            SectionPlan(
                section=section,
                area_timeout_ms=write_area_timeout_ms(section.size),
                chunks=chunks,
                last_chunk_size=last_size,
            )
        )
        total_chunks += len(chunks)
        total_bytes += section.size
    return TransferPlan(
        firmware=firmware,
        sections=tuple(section_plans),
        total_chunks=total_chunks,
        total_bytes=total_bytes,
    )


def describe_plan(plan: TransferPlan) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = [
        {
            "step": "handshake",
            "request_cmd": f"0x{CMD_HANDSHAKE:04x}",
            "expected_response_cmd": f"0x{RSP_HANDSHAKE:04x}",
            "seq": 0,
            "flag": 1,
            "body_length": 0,
            "timeout_ms": HANDSHAKE_TIMEOUT_MS,
        }
    ]
    for section_plan in plan.sections:
        section = section_plan.section
        steps.append(
            {
                "step": "set-flash-write-area",
                "section": section.name,
                "request_cmd": f"0x{CMD_SET_FLASH_WRITE_AREA:04x}",
                "expected_response_cmd": f"0x{RSP_SET_FLASH_WRITE_AREA:04x}",
                "seq": 0,
                "flag": 0,
                "body_length": 16,
                "address": f"0x{section.load_address:08x}",
                "size": section.size,
                "unit": CHUNK_SIZE,
                "timeout_ms": section_plan.area_timeout_ms,
            }
        )
        steps.append(
            {
                "step": "write-flash-data",
                "section": section.name,
                "request_cmd": f"0x{CMD_WRITE_FLASH_DATA:04x}",
                "expected_response_cmd": f"0x{RSP_WRITE_FLASH_DATA:04x}",
                "seq": 0,
                "flag": 0,
                "chunk_size": CHUNK_SIZE,
                "chunk_count": len(section_plan.chunks),
                "last_chunk_size": section_plan.last_chunk_size,
                "timeout_ms": WRITE_DATA_TIMEOUT_MS,
                "status_check": "response body length >= 1 and content[0] == 0",
            }
        )
    steps.append(
        {
            "step": "end-and-reboot",
            "request_cmd": f"0x{CMD_END_AND_REBOOT:04x}",
            "expected_response_cmd": f"0x{RSP_END_AND_REBOOT:04x}",
            "seq": 0,
            "flag": 0,
            "body_length": 0,
            "timeout_ms": END_REBOOT_TIMEOUT_MS,
        }
    )
    return steps


# ---------------------------------------------------------------------------
# Protocol execution
# ---------------------------------------------------------------------------


def _area_descriptor_body(address: int, size: int, unit: int = CHUNK_SIZE) -> bytes:
    if not 0 <= address <= 0xFFFFFFFF:
        raise ProtocolError(f"Area address 0x{address:X} is not a u32")
    if not 0 <= size <= 0x7FFFFFFF:
        raise ProtocolError(f"Area size {size} is not an i32")
    if not 0 <= unit <= 0x7FFFFFFF:
        raise ProtocolError(f"Area unit {unit} is not an i32")
    return struct.pack("<Iii", address, size, unit) + b"\x00\x00\x00\x00"


class ProtocolClient:
    """Recovered upload protocol client over an abstract Transport."""

    def __init__(
        self,
        transport: Transport,
        *,
        retries: int = 0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.transport = transport
        self.retries = max(0, int(retries))
        self.clock = clock
        self.last_request_frame: bytes | None = None
        self.last_response: Frame | None = None

    def _send_message(self, frame_bytes: bytes) -> None:
        self.last_request_frame = frame_bytes
        for packet in packetize_message(frame_bytes):
            actual = self.transport.write(
                ENDPOINT_OUT, packet, USB_WRITE_TIMEOUT_MS
            )
            if actual is not None and int(actual) != len(packet):
                raise ProtocolError(
                    f"Short USB write: transferred {actual} of {len(packet)} bytes"
                )

    def _read_response(
        self, expected_cmd: int, timeout_ms: int
    ) -> Frame:
        deadline = self.clock() + timeout_ms / 1000.0
        parser = FrameParser()
        retries_left = self.retries
        while True:
            remaining = deadline - self.clock()
            if remaining <= 0:
                raise CommandTimeoutError(
                    f"Timed out after {timeout_ms} ms waiting for response "
                    f"0x{expected_cmd:04x}"
                )
            attempts_left = retries_left + 1
            read_timeout_ms = max(
                1,
                min(
                    USB_READ_TIMEOUT_MS,
                    int((remaining * 1000) / attempts_left),
                ),
            )
            try:
                chunk = self.transport.read(
                    ENDPOINT_IN, USB_PACKET_SIZE, read_timeout_ms
                )
            except TransferTimeoutError as exc:
                if retries_left <= 0 or self.clock() >= deadline:
                    raise CommandTimeoutError(
                        f"Timed out after {timeout_ms} ms waiting for response "
                        f"0x{expected_cmd:04x}: {exc}"
                    ) from exc
                retries_left -= 1
                continue
            if not chunk:
                raise ProtocolError(
                    "Received empty USB report while waiting for response"
                )
            if len(chunk) > USB_PACKET_SIZE:
                raise ProtocolError(
                    f"Received oversized USB report ({len(chunk)} > "
                    f"{USB_PACKET_SIZE} bytes)"
                )
            frames = parser.feed(chunk)
            if frames:
                frame = frames[0]
                if frame.cmd != expected_cmd:
                    raise ProtocolError(
                        f"Unexpected response command 0x{frame.cmd:04x}; "
                        f"expected 0x{expected_cmd:04x}"
                    )
                return frame
            if self.clock() >= deadline:
                raise CommandTimeoutError(
                    f"Timed out after {timeout_ms} ms waiting for a complete "
                    f"response frame (expected 0x{expected_cmd:04x})"
                )

    def transmit(
        self,
        request_cmd: int,
        expected_cmd: int,
        *,
        flag: int = 0,
        body: bytes = b"",
        timeout_ms: int = 1000,
        validate_status: bool = False,
    ) -> Frame:
        request = build_frame(request_cmd, seq=0, flag=flag, body=body)
        self._send_message(request)
        frame = self._read_response(expected_cmd, timeout_ms)
        if validate_status:
            if not frame.body:
                raise ProtocolError(
                    f"Command 0x{request_cmd:04x} acknowledgement has an empty "
                    "body; expected a status byte"
                )
            if frame.body[0] != 0:
                raise ProtocolError(
                    f"Command 0x{request_cmd:04x} acknowledged with error status "
                    f"{frame.body[0]} (body={frame.body.hex()})"
                )
        self.last_response = frame
        return frame

    def handshake(self) -> Frame:
        return self.transmit(
            CMD_HANDSHAKE,
            RSP_HANDSHAKE,
            flag=1,
            body=b"",
            timeout_ms=HANDSHAKE_TIMEOUT_MS,
        )

    def set_flash_write_area(self, address: int, size: int) -> Frame:
        return self.transmit(
            CMD_SET_FLASH_WRITE_AREA,
            RSP_SET_FLASH_WRITE_AREA,
            body=_area_descriptor_body(address, size, CHUNK_SIZE),
            timeout_ms=write_area_timeout_ms(size),
        )

    def write_flash_data(self, chunk: bytes) -> Frame:
        return self.transmit(
            CMD_WRITE_FLASH_DATA,
            RSP_WRITE_FLASH_DATA,
            body=chunk,
            timeout_ms=WRITE_DATA_TIMEOUT_MS,
            validate_status=True,
        )

    def end_and_reboot(self) -> Frame:
        return self.transmit(
            CMD_END_AND_REBOOT,
            RSP_END_AND_REBOOT,
            timeout_ms=END_REBOOT_TIMEOUT_MS,
        )


def _emit(progress: Callable[[dict[str, Any]], None] | None, event: dict[str, Any]) -> None:
    if progress is not None:
        progress(event)


def flash_firmware(
    transport: Transport,
    plan: TransferPlan,
    *,
    retries: int = 0,
    clock: Callable[[], float] = time.monotonic,
    progress: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Execute handshake -> per-section area/chunks -> end/reboot on transport."""
    client = ProtocolClient(transport, retries=retries, clock=clock)
    total_bytes = plan.total_bytes
    chunks_acked = 0
    bytes_acked = 0
    last_ack: dict[str, Any] | None = None
    sections_completed: list[str] = []
    stage = "handshake"

    def fail(message: str, exc: BaseException, *, reboot_sent: bool = False) -> FlashFailure:
        return FlashFailure(
            f"{stage}: {message}",
            stage=stage,
            last_ack=last_ack,
            chunks_acked=chunks_acked,
            bytes_acked=bytes_acked,
            total_bytes=total_bytes,
            sections_completed=sections_completed,
            reboot_sent=reboot_sent,
        )

    try:
        client.handshake()
    except (TransportError, ProtocolError) as exc:
        raise fail(str(exc), exc) from exc
    _emit(progress, {"event": "handshake_ack"})

    for section_plan in plan.sections:
        section = section_plan.section
        stage = f"{section.name}:set-write-area"
        try:
            client.set_flash_write_area(section.load_address, section.size)
        except (TransportError, ProtocolError) as exc:
            raise fail(str(exc), exc) from exc
        _emit(
            progress,
            {
                "event": "section_start",
                "section": section.name,
                "size": section.size,
                "chunk_count": len(section_plan.chunks),
                "area_timeout_ms": section_plan.area_timeout_ms,
            },
        )
        section_bytes_done = 0
        chunk_total = len(section_plan.chunks)
        for chunk_index, chunk in enumerate(section_plan.chunks, start=1):
            stage = f"{section.name}:write-data[{chunk_index}/{chunk_total}]"
            try:
                client.write_flash_data(chunk)
            except (TransportError, ProtocolError) as exc:
                raise fail(str(exc), exc) from exc
            section_bytes_done += len(chunk)
            chunks_acked += 1
            bytes_acked += len(chunk)
            last_ack = {
                "section": section.name,
                "chunk_index": chunk_index,
                "chunk_count": chunk_total,
                "chunk_bytes": len(chunk),
                "section_bytes_done": section_bytes_done,
                "section_size": section.size,
                "total_bytes_done": bytes_acked,
                "total_bytes": total_bytes,
            }
            _emit(
                progress,
                {
                    "event": "chunk_ack",
                    **last_ack,
                },
            )
        sections_completed.append(section.name)
        _emit(
            progress,
            {
                "event": "section_complete",
                "section": section.name,
                "bytes": section_bytes_done,
                "chunks": chunk_total,
            },
        )

    stage = "end-and-reboot"
    try:
        client.end_and_reboot()
    except (TransportError, ProtocolError) as exc:
        raise fail(str(exc), exc, reboot_sent=True) from exc
    _emit(progress, {"event": "end_and_reboot_ack"})
    _emit(
        progress,
        {
            "event": "complete",
            "chunks_acked": chunks_acked,
            "bytes_acked": bytes_acked,
            "total_bytes": total_bytes,
        },
    )
    return {
        "ok": True,
        "chunks_acked": chunks_acked,
        "bytes_acked": bytes_acked,
        "sections_completed": list(sections_completed),
        "reboot_acknowledged": True,
        "last_ack": last_ack,
    }


# ---------------------------------------------------------------------------
# Device selection and normal-mode reset
# ---------------------------------------------------------------------------


def parse_device_selector(selector: str) -> tuple[int, int]:
    match = DEVICE_SELECTOR_RE.fullmatch(selector or "")
    if not match:
        raise DeviceSelectionError(
            f"Invalid --device selector {selector!r}; use BUS:ADDRESS "
            "(decimal, for example --device 1:3)"
        )
    bus, address = int(match.group(1)), int(match.group(2))
    if not 0 <= bus <= 255 or not 0 <= address <= 255:
        raise DeviceSelectionError(
            f"Invalid --device selector {selector!r}; bus/address must be 0..255"
        )
    return bus, address


def select_device(
    devices: list[DeviceInfo], selector: str | None = None
) -> DeviceInfo:
    if not devices:
        raise DeviceNotFoundError(
            "No matching DC04U device found (expected bootrom "
            "0666:0888 or documented normal mode 0661:0883). Check the USB "
            "connection, permissions, and udev rules; run --list after "
            "reconnecting."
        )
    if selector is not None:
        bus, address = parse_device_selector(selector)
        matches = [
            device
            for device in devices
            if device.bus == bus and device.address == address
        ]
        if not matches:
            available = "\n".join(f"  - {d.label()}" for d in devices)
            raise DeviceSelectionError(
                f"No matching DC04U device at bus {bus} address {address}. "
                f"Available devices:\n{available}"
            )
        if len(matches) > 1:
            raise DeviceSelectionError(
                f"Device selector {selector!r} matched {len(matches)} devices"
            )
        return matches[0]
    if len(devices) == 1:
        return devices[0]
    listed = "\n".join(f"  - {d.label()}" for d in devices)
    raise DeviceSelectionError(
        f"Multiple matching DC04U devices found; select one with "
        f"--device BUS:ADDRESS:\n{listed}"
    )


def attempt_normal_reset(
    transport: Transport,
    device: DeviceInfo,
    *,
    initial_devices: list[DeviceInfo],
    timeout_s: float = DEFAULT_RESET_TIMEOUT_S,
    poll_interval_s: float = DEFAULT_POLL_INTERVAL_S,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[DeviceInfo, dict[str, Any]]:
    """Attempt recovered normal-mode reset then poll for bootrom 0666:0888."""
    if device.mode != "normal":
        raise DeviceSelectionError(
            f"Normal-mode reset requested for non-normal device {device.label()}"
        )
    preexisting_bootrom_keys = {
        (item.bus, item.address)
        for item in initial_devices
        if item.vid == BOOTROM_VID and item.pid == BOOTROM_PID
    }
    reset_info: dict[str, Any] = {
        "normal_device": device.to_dict(),
        "control_request": {
            "bmRequestType": f"0x{NORMAL_RESET_BM_REQUEST_TYPE:02x}",
            "bRequest": f"0x{NORMAL_RESET_B_REQUEST:02x}",
            "wValue": NORMAL_RESET_VALUE,
            "wIndex": NORMAL_RESET_INDEX,
            "wLength": 0,
        },
        "control_transfer_ok": False,
        "warning": None,
        "legacy_hid_report_sent": False,
    }
    warnings_before_close = len(getattr(transport, "cleanup_warnings", []))
    opened = False
    try:
        transport.open(device)
        opened = True
        transport.control_out(
            NORMAL_RESET_BM_REQUEST_TYPE,
            NORMAL_RESET_B_REQUEST,
            NORMAL_RESET_VALUE,
            NORMAL_RESET_INDEX,
            b"",
            1000,
        )
        reset_info["control_transfer_ok"] = True
    except DevicePermissionError:
        raise
    except TransportError as exc:
        reset_info["warning"] = str(exc)
    finally:
        if opened:
            try:
                transport.close()
            except Exception as exc:
                previous = reset_info.get("warning")
                reset_info["warning"] = (
                    f"{previous}; close error: {exc}" if previous else f"close error: {exc}"
                )
            close_warnings = getattr(transport, "cleanup_warnings", [])
            for warning in close_warnings[warnings_before_close:]:
                previous = reset_info.get("warning")
                reset_info["warning"] = (
                    f"{previous}; {warning}" if previous else warning
                )

    poll_start = clock()
    deadline = poll_start + timeout_s
    last_poll_error: str | None = None
    while True:
        try:
            devices = transport.list_devices()
        except TransportError as exc:
            last_poll_error = str(exc)
            devices = []
        bootroms = [
            item
            for item in devices
            if item.vid == BOOTROM_VID and item.pid == BOOTROM_PID
        ]
        # Ignore bootrom devices that were already enumerated before the reset
        # request so a failed reset cannot select an unrelated pre-existing
        # bootrom device instead of the device the user selected/confirmed.
        new_bootroms = [
            item
            for item in bootroms
            if (item.bus, item.address) not in preexisting_bootrom_keys
        ]
        if len(new_bootroms) == 1:
            reset_info["bootrom_device"] = new_bootroms[0].to_dict()
            reset_info["poll_seconds"] = max(0.0, clock() - poll_start)
            return new_bootroms[0], reset_info
        if len(new_bootroms) > 1:
            listed = "\n".join(f"  - {item.label()}" for item in new_bootroms)
            raise DeviceSelectionError(
                "Multiple new bootrom devices (0666:0888) appeared after "
                f"reset; select one explicitly with --device BUS:ADDRESS:\n{listed}"
            )
        if clock() >= deadline:
            details = []
            if reset_info.get("warning"):
                details.append(f"reset warning: {reset_info['warning']}")
            if last_poll_error:
                details.append(f"last enumeration error: {last_poll_error}")
            detail_text = f" ({'; '.join(details)})" if details else ""
            raise DeviceNotFoundError(
                f"Normal-mode device {device.label()} did not enumerate as "
                f"bootrom 0666:0888 within {timeout_s:g}s after the recovered "
                f"reset request bmRequestType=0x40 bRequest=0x0F{detail_text}. "
                "Normal-mode reset behavior is inferred/unknown and not "
                "hardware-validated. Guidance: check cable/power, reconnect the "
                "device, run --list, or use the original Windows updater/"
                "documented recovery procedure if bootrom mode does not appear. "
                "No firmware write commands were sent."
            )
        sleep(poll_interval_s)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _positive_float(value: str) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid timeout {value!r}") from exc
    if not 0 < number <= 60:
        raise argparse.ArgumentTypeError("timeout must be > 0 and <= 60 seconds")
    return number


def _retry_count(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid retry count {value!r}") from exc
    if not 0 <= number <= 5:
        raise argparse.ArgumentTypeError("retries must be 0..5")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dc04u_linux_flash.py",
        description=(
            "Native Linux DC04U firmware flasher using system libusb-1.0 "
            "(Python 3 standard library + ctypes). Implements the statically "
            "recovered updater protocol; live hardware behavior is not "
            "validated by tests."
        ),
        epilog=(
            "Device selectors use BUS:ADDRESS from --list. Bootrom VID:PID is "
            "0666:0888; documented normal mode is 0661:0883 (reset effect "
            "inferred/unknown). See analysis/linux-flasher.md."
        ),
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List matching DC04U USB devices (bootrom and normal mode)",
    )
    parser.add_argument(
        "--device",
        metavar="BUS:ADDRESS",
        help="Explicit USB device selector (required when multiple match)",
    )
    parser.add_argument(
        "--firmware",
        metavar="PATH",
        help="Validated SPV@ firmware image to flash",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate firmware and print target/image/plan without writing",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Explicit non-interactive confirmation for flashing",
    )
    parser.add_argument(
        "--expected-sha256",
        metavar="HEX",
        help="Require the firmware image SHA-256 to match this 64-hex digest",
    )
    parser.add_argument(
        "--timeout",
        type=_positive_float,
        default=DEFAULT_RESET_TIMEOUT_S,
        metavar="SECONDS",
        help=(
            "Normal-mode reset/bootrom re-enumeration poll timeout in seconds "
            f"(default {DEFAULT_RESET_TIMEOUT_S:g}, max 60)"
        ),
    )
    parser.add_argument(
        "--retries",
        type=_retry_count,
        default=0,
        metavar="N",
        help=(
            "Bounded extra read attempts on USB timeout per command, 0..5 "
            "(default 0; rejections/malformed frames/disconnects still fail "
            "immediately)"
        ),
    )
    parser.add_argument(
        "--no-reset",
        action="store_true",
        help="Refuse normal-mode devices instead of attempting the reset branch",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output (errors included)",
    )
    return parser


def _firmware_to_dict(firmware: FirmwarePlan) -> dict[str, Any]:
    return {
        "path": firmware.path,
        "size": firmware.size,
        "sha256": firmware.sha256,
        "sections": [
            {
                "name": section.name,
                "index": section.index,
                "load_address": f"0x{section.load_address:08x}",
                "size": section.size,
                "file_offset": f"0x{section.file_offset:x}",
            }
            for section in firmware.sections
        ],
    }


def _print_summary(
    stream: Any,
    *,
    device: DeviceInfo,
    firmware: FirmwarePlan,
    plan: TransferPlan,
    dry_run: bool,
) -> None:
    print("DC04U Linux flasher", file=stream)
    print(f"Target device: {device.label()}", file=stream)
    print(f"Firmware: {firmware.path}", file=stream)
    print(
        f"  size: {firmware.size} bytes  SHA-256: {firmware.sha256}",
        file=stream,
    )
    for section_plan in plan.sections:
        section = section_plan.section
        print(
            f"  section {section.name}: load 0x{section.load_address:08x}, "
            f"size {section.size}, chunks {len(section_plan.chunks)} "
            f"(last {section_plan.last_chunk_size} bytes), "
            f"set-area timeout {section_plan.area_timeout_ms} ms",
            file=stream,
        )
    print(
        f"Plan: handshake 0x{CMD_HANDSHAKE:04x} -> "
        f"{len(plan.sections)} section(s), {plan.total_chunks} chunks, "
        f"{plan.total_bytes} bytes -> end/reboot 0x{CMD_END_AND_REBOOT:04x}",
        file=stream,
    )
    if device.mode == "normal":
        print(
            "Normal-mode device selected: will attempt recovered reset request "
            "bmRequestType=0x40 bRequest=0x0F (effect inferred/unknown), then "
            "poll for bootrom 0666:0888.",
            file=stream,
        )
    if dry_run:
        print("Dry run: no USB write commands sent.", file=stream)


def _confirm_flash(
    stream: Any,
    *,
    device: DeviceInfo,
    firmware: FirmwarePlan,
    plan: TransferPlan,
    input_fn: Callable[[], str] | None,
) -> None:
    _print_summary(
        stream,
        device=device,
        firmware=firmware,
        plan=plan,
        dry_run=False,
    )
    print(
        "This will overwrite device flash and cannot be undone. Keep the "
        "original V3.76 image available for recovery.",
        file=stream,
    )
    is_tty = bool(getattr(sys.stdin, "isatty", lambda: False)())
    if not is_tty:
        raise ConfirmationError(
            "Refusing to flash without confirmation: stdin is not a TTY. "
            "Pass --yes for explicit non-interactive confirmation. No USB "
            "write commands were sent."
        )
    print("Type 'yes' to confirm flashing: ", end="", file=stream, flush=True)
    try:
        if input_fn is not None:
            answer = input_fn()
        else:
            answer = sys.stdin.readline()
    except (EOFError, KeyboardInterrupt) as exc:
        raise ConfirmationError(
            "Flash aborted: confirmation was not given. No USB write "
            "commands were sent."
        ) from exc
    if not isinstance(answer, str):
        answer = str(answer)
    print("", file=stream)
    if answer.strip().lower() != "yes":
        raise ConfirmationError(
            "Flash aborted: confirmation was not given. No USB write "
            "commands were sent."
        )


def _print_progress_printer(stream: Any) -> Callable[[dict[str, Any]], None]:
    state: dict[str, Any] = {"next_percent": 10, "last_section": None}

    def progress(event: dict[str, Any]) -> None:
        kind = event.get("event")
        if kind == "handshake_ack":
            print("Handshake acknowledged.", file=stream)
        elif kind == "section_start":
            print(
                f"Writing {event['section']}: {event['size']} bytes in "
                f"{event['chunk_count']} chunks "
                f"(area timeout {event['area_timeout_ms']} ms)...",
                file=stream,
            )
            state["next_percent"] = 10
        elif kind == "chunk_ack":
            done = event["section_bytes_done"]
            total = event["section_size"]
            percent = int(done * 100 / total) if total else 100
            if percent >= state["next_percent"] or done == total:
                print(
                    f"  {event['section']} chunk "
                    f"{event['chunk_index']}/{event['chunk_count']} "
                    f"({percent}%, {done}/{total} bytes)",
                    file=stream,
                )
                state["next_percent"] = (percent // 10 + 1) * 10
        elif kind == "end_and_reboot_ack":
            print("End/reboot command acknowledged.", file=stream)
        elif kind == "complete":
            print(
                f"Flash complete: {event['chunks_acked']} chunks acknowledged, "
                f"{event['bytes_acked']}/{event['total_bytes']} bytes written.",
                file=stream,
            )

    return progress


def execute_flash(
    transport: Transport,
    device: DeviceInfo,
    firmware: FirmwarePlan,
    plan: TransferPlan,
    *,
    retries: int = 0,
    reset_timeout_s: float = DEFAULT_RESET_TIMEOUT_S,
    no_reset: bool = False,
    progress: Callable[[dict[str, Any]], None] | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    initial_device = device
    reset_info: dict[str, Any] | None = None
    if device.mode == "normal":
        if no_reset:
            raise DeviceSelectionError(
                f"Selected normal-mode device {device.label()} but --no-reset "
                "was given. Select the bootrom device (0666:0888) with "
                "--device BUS:ADDRESS or omit --no-reset to attempt the "
                "recovered reset branch (effect inferred/unknown)."
            )
        try:
            initial_devices = transport.list_devices()
        except TransportError as exc:
            raise TransportError(
                "Unable to enumerate USB devices before the normal-mode reset "
                f"attempt ({exc}); refusing to guess which bootrom device is "
                "safe to flash. Check permissions/udev and run --list."
            ) from exc
        device, reset_info = attempt_normal_reset(
            transport,
            device,
            initial_devices=initial_devices,
            timeout_s=reset_timeout_s,
            clock=clock,
            sleep=sleep,
        )
    elif device.mode != "bootrom":
        raise DeviceSelectionError(
            f"Unsupported device mode for {device.label()}"
        )

    warnings_before_close = len(getattr(transport, "cleanup_warnings", []))
    transport.open(device)
    try:
        result = flash_firmware(
            transport,
            plan,
            retries=retries,
            clock=clock,
            progress=progress,
        )
    finally:
        try:
            transport.close()
        except Exception:
            pass
    close_warnings = list(getattr(transport, "cleanup_warnings", []))
    if len(close_warnings) > warnings_before_close:
        result["warnings"] = close_warnings[warnings_before_close:]
    result["initial_device"] = initial_device.to_dict()
    result["flashed_device"] = device.to_dict()
    result["reset"] = reset_info
    result["firmware"] = _firmware_to_dict(firmware)
    result["plan_steps"] = describe_plan(plan)
    return result


def main(
    argv: list[str] | None = None,
    *,
    transport_factory: Callable[[], Transport] | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    input_fn: Callable[[], str] | None = None,
) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list and args.firmware:
        parser.error("--list cannot be combined with --firmware")
    if not args.list and not args.firmware:
        parser.error("either --list or --firmware PATH is required")
    if args.list and (args.dry_run or args.yes or args.expected_sha256 or args.device):
        parser.error(
            "--list cannot be combined with --device, --dry-run, --yes, "
            "or --expected-sha256"
        )

    json_mode = bool(args.json)
    error_stream = sys.stderr

    def emit_error(exc: BaseException, extra: dict[str, Any] | None = None) -> int:
        cleanup_warnings: list[str] = []
        if transport is not None:
            try:
                cleanup_warnings = list(
                    getattr(transport, "cleanup_warnings", [])
                )
            except Exception:
                cleanup_warnings = []
        if json_mode:
            payload: dict[str, Any] = {"ok": False, "error": str(exc)}
            if isinstance(exc, FlashFailure):
                payload.update(
                    {
                        "stage": exc.stage,
                        "last_ack": exc.last_ack,
                        "chunks_acked": exc.chunks_acked,
                        "bytes_acked": exc.bytes_acked,
                        "total_bytes": exc.total_bytes,
                        "sections_completed": exc.sections_completed,
                        "reboot_sent": exc.reboot_sent,
                    }
                )
            if cleanup_warnings:
                payload["warnings"] = cleanup_warnings
            if extra:
                payload.update(extra)
            print(json.dumps(payload, indent=2))
        else:
            print(f"Error: {exc}", file=error_stream)
            for warning in cleanup_warnings:
                print(f"Warning: {warning}", file=error_stream)
            if isinstance(exc, FlashFailure):
                print(exc.progress_summary(), file=error_stream)
        return 1

    transport: Transport | None = None
    try:
        if args.list:
            factory = transport_factory or LibusbTransport
            transport = factory()
            devices = transport.list_devices()
            if not devices:
                raise DeviceNotFoundError(
                    "No matching DC04U device found (expected bootrom "
                    "0666:0888 or documented normal mode 0661:0883). Check the "
                    "USB connection, permissions, and udev rules; run --list "
                    "after reconnecting."
                )
            if json_mode:
                print(
                    json.dumps(
                        {
                            "ok": True,
                            "devices": [device.to_dict() for device in devices],
                        },
                        indent=2,
                    )
                )
            else:
                print("Matching DC04U USB devices:")
                for index, device in enumerate(devices, start=1):
                    print(f"  {index}. {device.label()}")
            return 0

        # Validate firmware before constructing/initializing any USB transport.
        firmware = load_firmware(
            args.firmware, expected_sha256=args.expected_sha256
        )
        plan = build_plan(firmware)

        factory = transport_factory or LibusbTransport
        transport = factory()
        devices = transport.list_devices()
        selected = select_device(devices, args.device)

        if args.dry_run:
            if json_mode:
                print(
                    json.dumps(
                        {
                            "ok": True,
                            "dry_run": True,
                            "device": selected.to_dict(),
                            "firmware": _firmware_to_dict(firmware),
                            "normal_mode_reset_required": selected.mode == "normal",
                            "plan": describe_plan(plan),
                        },
                        indent=2,
                    )
                )
            else:
                _print_summary(
                    sys.stdout,
                    device=selected,
                    firmware=firmware,
                    plan=plan,
                    dry_run=True,
                )
                print("Plan steps:")
                for index, step in enumerate(describe_plan(plan), start=1):
                    print(f"  {index}. {json.dumps(step, sort_keys=True)}")
            return 0

        if not args.yes:
            _confirm_flash(
                sys.stderr if json_mode else sys.stdout,
                device=selected,
                firmware=firmware,
                plan=plan,
                input_fn=input_fn,
            )

        progress_stream = sys.stderr if json_mode else sys.stdout
        progress_printer = _print_progress_printer(progress_stream)
        result = execute_flash(
            transport,
            selected,
            firmware,
            plan,
            retries=args.retries,
            reset_timeout_s=args.timeout,
            no_reset=args.no_reset,
            progress=progress_printer,
            clock=clock,
            sleep=sleep,
        )
        result["ok"] = True
        result["dry_run"] = False
        if json_mode:
            print(json.dumps(result, indent=2))
        else:
            for warning in result.get("warnings", []):
                print(f"Warning: {warning}", file=sys.stderr)
            print("Flash succeeded; device reboot requested.")
        return 0
    except (FlasherError, fw.FirmwareError) as exc:
        return emit_error(exc)
    except KeyboardInterrupt:
        return emit_error(FlasherError("Interrupted; flash did not complete."))
    except Exception as exc:  # never leak a traceback for I/O/library errors
        return emit_error(FlasherError(f"Unexpected error: {exc}"))
    finally:
        if transport is not None:
            try:
                transport.shutdown()
            except Exception:
                pass


if __name__ == "__main__":
    sys.exit(main())

import contextlib
import ctypes
import hashlib
import io
import json
import os
import struct
import subprocess
import sys
import tempfile
import types
import unittest
from collections import deque
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
FIRMWARE = ROOT / "DC04U_3.76_firmware" / "DC04U_V3.76.bin"
TOOL = TOOLS / "dc04u_linux_flash.py"
EXPECTED_ORIGINAL_SHA256 = (
    "fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed"
)

sys.path.insert(0, str(TOOLS))
import dc04u_linux_flash as flash  # noqa: E402

BOOTROM = flash.DeviceInfo(1, 3, flash.BOOTROM_VID, flash.BOOTROM_PID)
NORMAL = flash.DeviceInfo(2, 4, flash.NORMAL_VID, flash.NORMAL_PID)


class FakeStdin(io.StringIO):
    def __init__(self, text="", *, is_tty=False):
        super().__init__(text)
        self._is_tty = is_tty

    def isatty(self):
        return self._is_tty


def run_cli(
    argv,
    *,
    transport=None,
    transport_factory=None,
    stdin_text="",
    is_tty=False,
    clock=None,
    sleep=None,
    input_fn=None,
):
    out = io.StringIO()
    err = io.StringIO()
    if transport_factory is None and transport is not None:
        factory = lambda: transport  # noqa: E731
    else:
        factory = transport_factory
    kwargs = {}
    if clock is not None:
        kwargs["clock"] = clock
    if sleep is not None:
        kwargs["sleep"] = sleep
    if input_fn is not None:
        kwargs["input_fn"] = input_fn
    with mock.patch.object(sys, "stdin", FakeStdin(stdin_text, is_tty=is_tty)):
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = flash.main(argv, transport_factory=factory, **kwargs)
    return code, out.getvalue(), err.getvalue()


def make_firmware(section_specs, *, size=4096):
    """Build a valid minimal SPV@ image for fake-device tests."""
    count = len(section_specs)
    table_end = 32 + 16 * count
    cursor = (table_end + 0xFF) & ~0xFF
    positions = []
    for _name, payload in section_specs:
        positions.append(cursor)
        cursor += len(payload)
    total = max(size, cursor + 64)
    data = bytearray(total)
    metadate_offset = total - 32
    metatime_offset = total - 16
    data[metadate_offset : metadate_offset + 5] = b"date\x00"
    data[metatime_offset : metatime_offset + 5] = b"time\x00"
    struct.pack_into(
        "<8I",
        data,
        0,
        0x0A40006F,
        0x40565053,
        0x48001000,
        0x4F414D41,
        total,
        0x48000000 | metadate_offset,
        0x48000000 | metatime_offset,
        count,
    )
    for index, ((name, payload), position) in enumerate(
        zip(section_specs, positions)
    ):
        raw_name = name.encode("ascii")[:4].ljust(4, b"\x00")
        checksum = sum(payload)
        load_address = 0x48000000 | position
        if payload:
            data[position : position + len(payload)] = payload
        struct.pack_into(
            "<4sIII",
            data,
            32 + index * 16,
            raw_name,
            load_address,
            len(payload),
            checksum,
        )
    return bytes(data)


def write_temp_firmware(directory, data, name="test.bin"):
    path = Path(directory) / name
    path.write_bytes(data)
    return path


def fake_clock_and_sleep():
    now = [0.0]

    def clock():
        return now[0]

    def sleep(seconds):
        now[0] += seconds

    return now, clock, sleep


def pad_report(frame_bytes):
    if len(frame_bytes) < 512:
        return frame_bytes + b"\x00" * (512 - len(frame_bytes))
    return frame_bytes


class BootromResponder:
    """Deterministic fake bootrom protocol responder for FakeTransport."""

    def __init__(
        self,
        *,
        status=0,
        statuses=None,
        fail_on_cmd=None,
        response_cmd_override=None,
        hook=None,
        body_overrides=None,
    ):
        self.status = status
        self.statuses = deque(statuses) if statuses is not None else None
        self.fail_on_cmd = fail_on_cmd
        self.response_cmd_override = dict(response_cmd_override or {})
        self.hook = hook
        self.body_overrides = dict(body_overrides or {})
        self.packets = []
        self.requests = []

    def __call__(self, device, packet, transport):
        self.packets.append(bytes(packet))
        frames = flash.parse_frames(packet)
        if not frames:
            return []
        request = frames[0]
        self.requests.append(request)
        if self.fail_on_cmd is not None and request.cmd == self.fail_on_cmd:
            return []
        response_cmd = self.response_cmd_override.get(
            request.cmd, request.cmd + 0x0100
        )
        body = b""
        if request.cmd in self.body_overrides:
            override = self.body_overrides[request.cmd]
            body = override(request) if callable(override) else override
        elif request.cmd == flash.CMD_WRITE_FLASH_DATA:
            status = self.statuses.popleft() if self.statuses else self.status
            if status is None:
                body = b""
            else:
                body = bytes((status,))
        response = flash.build_frame(response_cmd, seq=0, flag=0, body=body)
        if self.hook is not None:
            custom = self.hook(request, response)
            if custom is not None:
                return custom
        return pad_report(response)


class Dc04uLinuxFlashFrameTests(unittest.TestCase):
    def test_crc32_vectors_match_recovered_protocol_report(self):
        self.assertEqual(flash.crc32(b"123456789"), 0xCBF43926)
        self.assertEqual(
            flash.crc32(bytes.fromhex("42555858100100010000")), 0xE88DB56D
        )
        self.assertEqual(
            flash.crc32(bytes.fromhex("42555858200100001000")), 0xA7F7CAA6
        )
        area_body = struct.pack("<Iii", 0x48000000, 354486, 256) + b"\x00" * 4
        self.assertEqual(
            area_body,
            bytes.fromhex("00000048 b6680500 00010000 00000000"),
        )
        self.assertEqual(flash.crc32(area_body), 0x3AAF421A)
        self.assertEqual(flash.crc32(bytes(range(256))), 0x29058C73)

    def test_exact_handshake_frame_and_packet_zero_padding(self):
        frame = flash.build_frame(flash.CMD_HANDSHAKE, seq=0, flag=1, body=b"")
        self.assertEqual(
            frame, bytes.fromhex("42555858 1001 00 01 0000 6db58de8")
        )
        self.assertEqual(len(frame), 14)
        packets = flash.packetize_message(frame)
        self.assertEqual(len(packets), 1)
        self.assertEqual(len(packets[0]), 512)
        self.assertEqual(packets[0][:14], frame)
        self.assertEqual(packets[0][14:], b"\x00" * 498)

    def test_exact_set_write_area_and_write_flash_data_frames(self):
        area_frame = flash.build_frame(
            flash.CMD_SET_FLASH_WRITE_AREA,
            seq=0,
            flag=0,
            body=struct.pack("<Iii", 0x48000000, 354486, 256) + b"\x00" * 4,
        )
        self.assertEqual(
            area_frame,
            bytes.fromhex(
                "42555858 2001 00 00 1000 a6caf7a7 "
                "00000048 b6680500 00010000 00000000 1a42af3a"
            ),
        )
        write_frame = flash.build_frame(
            flash.CMD_WRITE_FLASH_DATA, seq=0, flag=0, body=bytes(range(256))
        )
        self.assertEqual(
            write_frame[:14],
            bytes.fromhex("42555858 2101 00 00 0001 c43b6e51"),
        )
        self.assertEqual(write_frame[14:270], bytes(range(256)))
        self.assertEqual(write_frame[270:274], bytes.fromhex("738c0529"))
        self.assertEqual(len(write_frame), 274)
        packet = flash.packetize_message(write_frame)[0]
        self.assertEqual(len(packet), 512)
        self.assertEqual(packet[274:], b"\x00" * 238)

    def test_parser_handles_bodyless_body_partial_junk_and_resync(self):
        parser = flash.FrameParser()
        bodyless = flash.build_frame(0x0210, seq=0, flag=0, body=b"")
        with_body = flash.build_frame(0x0221, seq=0, flag=1, body=b"\x00")
        corrupt_header = bytearray(bodyless)
        corrupt_header[13] ^= 0xFF
        corrupt_body = bytearray(with_body)
        corrupt_body[-1] ^= 0xFF
        data = (
            b"junk"
            + bytes(corrupt_header)
            + bodyless
            + bytes(corrupt_body)
            + with_body
            + b"\x00" * 32
        )
        frames = []
        for offset in range(0, len(data), 3):
            frames.extend(parser.feed(data[offset : offset + 3]))
        self.assertEqual([frame.cmd for frame in frames], [0x0210, 0x0221])
        self.assertEqual(frames[0].body, b"")
        self.assertEqual(frames[1].body, b"\x00")
        self.assertEqual(frames[1].flag, 1)

    def test_parser_partial_waiting_returns_nothing_until_complete(self):
        frame = flash.build_frame(0x0221, body=b"\x00")
        parser = flash.FrameParser()
        self.assertEqual(parser.feed(frame[:-1]), [])
        parsed = parser.feed(frame[-1:])
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0].cmd, 0x0221)
        self.assertEqual(parsed[0].body, b"\x00")

    def test_plan_counts_for_original_v376_image(self):
        original = FIRMWARE.read_bytes()
        self.assertEqual(
            hashlib.sha256(original).hexdigest(), EXPECTED_ORIGINAL_SHA256
        )
        firmware = flash.load_firmware(FIRMWARE)
        self.assertEqual(firmware.size, 621008)
        self.assertEqual(firmware.sha256, EXPECTED_ORIGINAL_SHA256)
        self.assertEqual([s.name for s in firmware.sections], ["CPU", "MOD"])
        plan = flash.build_plan(firmware)
        self.assertEqual(len(plan.sections), 2)
        cpu, mod = plan.sections
        self.assertEqual(cpu.section.load_address, 0x48000000)
        self.assertEqual(cpu.section.size, 354486)
        self.assertEqual(len(cpu.chunks), 1385)
        self.assertEqual(cpu.last_chunk_size, 182)
        self.assertEqual(len(cpu.chunks[-1]), 182)
        self.assertEqual(cpu.area_timeout_ms, 9100)
        self.assertEqual(mod.section.load_address, 0x48080000)
        self.assertEqual(mod.section.size, 96720)
        self.assertEqual(len(mod.chunks), 378)
        self.assertEqual(mod.last_chunk_size, 208)
        self.assertEqual(len(mod.chunks[-1]), 208)
        self.assertEqual(mod.area_timeout_ms, 2800)
        self.assertEqual(plan.total_chunks, 1763)
        self.assertEqual(plan.total_bytes, 451206)

    def test_firmware_section_address_plus_size_wrap_is_rejected(self):
        image = bytearray(
            make_firmware([("CPU", b"\x00" * 257)], size=0x1000200)
        )
        struct.pack_into("<I", image, 32 + 4, 0xFFFFFF00)
        struct.pack_into(
            "<I", image, 32 + 12, sum(image[0xFFFF00 : 0x1000001])
        )
        with tempfile.TemporaryDirectory() as tempdir:
            path = write_temp_firmware(tempdir, bytes(image))
            with self.assertRaises(flash.FirmwareValidationError) as ctx:
                flash.load_firmware(path)
        self.assertIn("wraps past the 32-bit address space", str(ctx.exception))

    def test_retries_split_command_deadline_when_transport_advances_clock(self):
        now = [0.0]

        def clock():
            return now[0]

        transport = flash.FakeTransport([BOOTROM], responder=BootromResponder())
        transport.open(BOOTROM)
        attempts = {"count": 0}
        read_timeouts = []

        def read_error(device, endpoint, size, timeout_ms):
            read_timeouts.append(timeout_ms)
            attempts["count"] += 1
            if attempts["count"] == 1:
                now[0] += timeout_ms / 1000.0
                return flash.TransferTimeoutError("simulated USB timeout")
            return None

        transport.read_error = read_error
        frame = flash.ProtocolClient(
            transport, retries=1, clock=clock
        ).transmit(flash.CMD_HANDSHAKE, 0x0210, flag=1, timeout_ms=500)
        self.assertEqual(frame.cmd, 0x0210)
        self.assertEqual(read_timeouts, [250, 250])


class Dc04uLinuxFlashProtocolTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)

    def test_exact_command_order_area_bodies_chunks_and_zero_padding(self):
        # CPU: 600 bytes -> 3 chunks (256, 256, 88); MOD: 100 bytes -> 1 chunk.
        cpu_payload = bytes((index * 7) & 0xFF for index in range(600))
        mod_payload = bytes((index * 11 + 3) & 0xFF for index in range(100))
        image = make_firmware([("CPU", cpu_payload), ("MOD", mod_payload)])
        firmware = flash.load_firmware(
            write_temp_firmware(self.tempdir.name, image)
        )
        plan = flash.build_plan(firmware)
        responder = BootromResponder()
        transport = flash.FakeTransport([BOOTROM], responder=responder)
        transport.open(BOOTROM)
        progress_events = []
        result = flash.flash_firmware(
            transport, plan, progress=progress_events.append
        )
        transport.close()
        self.assertTrue(result["ok"])
        self.assertEqual(result["chunks_acked"], 4)
        self.assertEqual(result["bytes_acked"], 700)
        self.assertTrue(result["reboot_acknowledged"])

        cmds = [request.cmd for request in responder.requests]
        self.assertEqual(
            cmds,
            [
                0x0110,
                0x0120,
                0x0121,
                0x0121,
                0x0121,
                0x0120,
                0x0121,
                0x0124,
            ],
        )
        self.assertEqual(responder.requests[0].flag, 1)
        self.assertEqual(responder.requests[0].seq, 0)
        self.assertEqual(responder.requests[0].body, b"")
        for request in responder.requests[1:]:
            self.assertEqual(request.flag, 0)
            self.assertEqual(request.seq, 0)
        area_requests = [
            request for request in responder.requests if request.cmd == 0x0120
        ]
        self.assertEqual(
            area_requests[0].body,
            struct.pack("<Iii", 0x48000100, 600, 256) + b"\x00" * 4,
        )
        self.assertEqual(
            area_requests[1].body,
            struct.pack("<Iii", 0x48000100 + 600, 100, 256) + b"\x00" * 4,
        )
        write_requests = [
            request for request in responder.requests if request.cmd == 0x0121
        ]
        self.assertEqual(
            [len(request.body) for request in write_requests],
            [256, 256, 88, 100],
        )
        self.assertEqual(
            b"".join(request.body for request in write_requests[:3]),
            cpu_payload,
        )
        self.assertEqual(write_requests[3].body, mod_payload)
        # Every USB write is exactly 512 bytes with zero padding after frame.
        self.assertEqual(len(transport.writes), 8)
        for write in transport.writes:
            self.assertEqual(len(write["data"]), 512)
            parsed = flash.parse_frames(write["data"])
            self.assertEqual(len(parsed), 1)
            expected = flash.build_frame(
                parsed[0].cmd,
                seq=parsed[0].seq,
                flag=parsed[0].flag,
                body=parsed[0].body,
            )
            self.assertEqual(write["data"][: len(expected)], expected)
            self.assertEqual(
                write["data"][len(expected) :],
                b"\x00" * (512 - len(expected)),
            )
        self.assertEqual(transport.reads[0]["size"], 512)
        self.assertEqual(transport.reads[0]["endpoint"], flash.ENDPOINT_IN)
        self.assertTrue(
            all(write["endpoint"] == flash.ENDPOINT_OUT for write in transport.writes)
        )
        self.assertTrue(
            all(write["timeout_ms"] == 1000 for write in transport.writes)
        )
        self.assertEqual(progress_events[-1]["event"], "complete")

    def test_original_firmware_full_fake_transfer_counts(self):
        firmware = flash.load_firmware(FIRMWARE)
        plan = flash.build_plan(firmware)
        responder = BootromResponder()
        transport = flash.FakeTransport([BOOTROM], responder=responder)
        transport.open(BOOTROM)
        result = flash.flash_firmware(transport, plan)
        transport.close()
        self.assertTrue(result["ok"])
        self.assertEqual(result["chunks_acked"], 1763)
        self.assertEqual(result["bytes_acked"], 451206)
        write_requests = [
            request for request in responder.requests if request.cmd == 0x0121
        ]
        self.assertEqual(len(write_requests), 1763)
        self.assertEqual(len(write_requests[1384].body), 182)
        self.assertEqual(len(write_requests[-1].body), 208)
        self.assertEqual(responder.requests[-1].cmd, 0x0124)
        self.assertEqual(len(transport.writes), 1767)

    def test_status_rejection_stops_immediately_without_reboot(self):
        image = make_firmware([("CPU", bytes(range(256)) * 2)])
        firmware = flash.load_firmware(
            write_temp_firmware(self.tempdir.name, image)
        )
        plan = flash.build_plan(firmware)
        responder = BootromResponder(statuses=[0, 7])
        transport = flash.FakeTransport([BOOTROM], responder=responder)
        transport.open(BOOTROM)
        with self.assertRaises(flash.FlashFailure) as ctx:
            flash.flash_firmware(transport, plan)
        exc = ctx.exception
        self.assertEqual(exc.stage, "CPU:write-data[2/2]")
        self.assertIn("status 7", str(exc))
        self.assertEqual(exc.chunks_acked, 1)
        self.assertEqual(exc.bytes_acked, 256)
        self.assertEqual(exc.last_ack["chunk_index"], 1)
        self.assertEqual(
            [request.cmd for request in responder.requests],
            [0x0110, 0x0120, 0x0121, 0x0121],
        )
        self.assertNotIn(0x0124, [r.cmd for r in responder.requests])

    def test_empty_status_body_is_rejected(self):
        image = make_firmware([("CPU", b"x" * 10)])
        firmware = flash.load_firmware(
            write_temp_firmware(self.tempdir.name, image)
        )
        plan = flash.build_plan(firmware)
        responder = BootromResponder(status=None)
        transport = flash.FakeTransport([BOOTROM], responder=responder)
        transport.open(BOOTROM)
        with self.assertRaises(flash.FlashFailure) as ctx:
            flash.flash_firmware(transport, plan)
        self.assertIn("empty body", str(ctx.exception))
        self.assertNotIn(0x0124, [r.cmd for r in responder.requests])

    def test_timeout_stops_with_bounded_attempts_and_last_ack(self):
        image = make_firmware([("CPU", b"a" * 600), ("MOD", b"b" * 10)])
        firmware = flash.load_firmware(
            write_temp_firmware(self.tempdir.name, image)
        )
        plan = flash.build_plan(firmware)
        calls = {"count": 0}

        def fail_second_chunk(request):
            if request.cmd == 0x0121:
                calls["count"] += 1
                if calls["count"] == 2:
                    return []
            return None

        responder = BootromResponder(
            hook=lambda req, rsp: fail_second_chunk(req)
        )
        transport = flash.FakeTransport([BOOTROM], responder=responder)
        transport.open(BOOTROM)
        with self.assertRaises(flash.FlashFailure) as ctx:
            flash.flash_firmware(transport, plan)
        exc = ctx.exception
        self.assertIn("Timed out", str(exc))
        self.assertEqual(exc.stage, "CPU:write-data[2/3]")
        self.assertEqual(exc.chunks_acked, 1)
        self.assertEqual(exc.bytes_acked, 256)
        self.assertEqual(exc.last_ack["chunk_index"], 1)
        self.assertNotIn(0x0124, [r.cmd for r in responder.requests])
        # No retries => one read attempt for the failed command.
        read_count = len(transport.reads)
        self.assertEqual(read_count, 4)  # handshake, area, chunk1, chunk2
        summary = exc.progress_summary()
        self.assertIn("CPU chunk 1/3", summary)

    def test_malformed_wrong_response_command_fails_without_reboot(self):
        image = make_firmware([("CPU", b"c" * 300)])
        firmware = flash.load_firmware(
            write_temp_firmware(self.tempdir.name, image)
        )
        plan = flash.build_plan(firmware)
        responder = BootromResponder(response_cmd_override={0x0120: 0x0221})
        transport = flash.FakeTransport([BOOTROM], responder=responder)
        transport.open(BOOTROM)
        with self.assertRaises(flash.FlashFailure) as ctx:
            flash.flash_firmware(transport, plan)
        self.assertIn("Unexpected response command 0x0221", str(ctx.exception))
        self.assertEqual(ctx.exception.stage, "CPU:set-write-area")
        self.assertNotIn(0x0124, [r.cmd for r in responder.requests])

    def test_disconnect_during_write_reports_progress(self):
        image = make_firmware([("CPU", b"d" * 600)])
        firmware = flash.load_firmware(
            write_temp_firmware(self.tempdir.name, image)
        )
        plan = flash.build_plan(firmware)
        responder = BootromResponder()
        transport = flash.FakeTransport([BOOTROM], responder=responder)
        transport.open(BOOTROM)
        # Simulate disconnect during the write of the second data chunk.
        chunks_written = {"count": 0}

        def responder_that_disconnects(device, packet, tr):
            frames = flash.parse_frames(packet)
            if frames and frames[0].cmd == 0x0121:
                chunks_written["count"] += 1
                if chunks_written["count"] == 2:
                    raise flash.DeviceDisconnectedError("device unplugged")
            return responder(device, packet, tr)

        transport.responder = responder_that_disconnects
        with self.assertRaises(flash.FlashFailure) as ctx:
            flash.flash_firmware(transport, plan)
        exc = ctx.exception
        self.assertIn("device unplugged", str(exc))
        self.assertEqual(exc.stage, "CPU:write-data[2/3]")
        self.assertEqual(exc.chunks_acked, 1)
        self.assertEqual(exc.last_ack["chunk_index"], 1)
        self.assertNotIn(0x0124, [r.cmd for r in responder.requests])

    def test_protocol_resyncs_corrupt_frame_and_handles_partial_reports(self):
        valid = pad_report(
            flash.build_frame(flash.RSP_HANDSHAKE, seq=0, flag=0, body=b"")
        )
        corrupt = bytearray(valid)
        corrupt[13] ^= 0xFF

        transport = flash.FakeTransport()
        # One 512-byte report: corrupt frame (14 bytes) + valid frame + zeros.
        report = bytes(corrupt[:14]) + valid[:14]
        report += b"\x00" * (512 - len(report))
        transport.queue_read(report)
        frame = flash.ProtocolClient(transport).handshake()
        self.assertEqual(frame.cmd, flash.RSP_HANDSHAKE)

        transport = flash.FakeTransport()
        transport.queue_reads(valid[:5], valid[5:])
        frame = flash.ProtocolClient(transport).handshake()
        self.assertEqual(frame.cmd, flash.RSP_HANDSHAKE)

    def test_protocol_timeout_and_bounded_read_retries(self):
        transport = flash.FakeTransport()
        client = flash.ProtocolClient(transport, retries=0)
        with self.assertRaises(flash.CommandTimeoutError):
            client.handshake()
        self.assertEqual(len(transport.writes), 1)
        self.assertEqual(len(transport.reads), 1)

        valid = pad_report(
            flash.build_frame(flash.RSP_HANDSHAKE, seq=0, flag=0, body=b"")
        )
        transport = flash.FakeTransport()
        transport.queue_reads(
            flash.TransferTimeoutError("temporary USB timeout"), valid
        )
        client = flash.ProtocolClient(transport, retries=1)
        frame = client.handshake()
        self.assertEqual(frame.cmd, flash.RSP_HANDSHAKE)
        self.assertEqual(len(transport.writes), 1)
        self.assertEqual(len(transport.reads), 2)

    def test_protocol_handles_unexpected_body_and_wrong_cmd_frames(self):
        transport = flash.FakeTransport()
        transport.queue_read(
            pad_report(flash.build_frame(0x0220, seq=0, flag=0, body=b""))
        )
        with self.assertRaises(flash.ProtocolError):
            flash.ProtocolClient(transport).handshake()

        transport = flash.FakeTransport()
        transport.queue_read(
            pad_report(flash.build_frame(0x0221, body=b"\x00"))
        )
        frame = flash.ProtocolClient(transport).write_flash_data(b"x" * 10)
        self.assertEqual(frame.cmd, 0x0221)

        for body in (b"", b"\x01"):
            transport = flash.FakeTransport()
            transport.queue_read(
                pad_report(flash.build_frame(0x0221, body=body))
            )
            with self.assertRaises(flash.ProtocolError):
                flash.ProtocolClient(transport).write_flash_data(b"x" * 10)


class LibusbTransportOfflineTests(unittest.TestCase):
    def _bare_transport(self, fake_lib):
        transport = object.__new__(flash.LibusbTransport)
        transport._lib = fake_lib
        transport._ctx = None
        transport._handle = None
        transport._device_list = None
        transport._device_entries = []
        transport._detached_interface = False
        transport._claimed_interface = False
        transport._closed = False
        transport._init = False
        return transport

    def test_libusb_error_mapping_includes_permission_guidance(self):
        class FakeLib:
            def libusb_error_name(self, code):
                return f"ERR_{code}".encode("ascii")

        transport = self._bare_transport(FakeLib())
        with self.assertRaises(flash.DevicePermissionError) as ctx:
            transport._raise_for_result(-3, "libusb_open")
        self.assertIn("udev/99-dc04u.rules", str(ctx.exception))
        self.assertIn("plugdev", str(ctx.exception))
        with self.assertRaises(flash.DevicePermissionError):
            transport._raise_for_result(-6, "libusb_claim_interface")
        with self.assertRaises(flash.TransferTimeoutError):
            transport._raise_for_result(-7, "libusb_interrupt_transfer")
        with self.assertRaises(flash.DeviceDisconnectedError):
            transport._raise_for_result(-4, "libusb_interrupt_transfer")

    def test_libusb_find_library_missing_has_clear_error(self):
        with mock.patch.object(
            flash.ctypes.util, "find_library", return_value=None
        ), mock.patch.object(
            flash.ctypes, "CDLL", side_effect=OSError("not found")
        ):
            with self.assertRaises(flash.LibusbUnavailableError) as ctx:
                flash.find_libusb_library()
        self.assertIn("libusb-1.0", str(ctx.exception))
        self.assertIn("No pip package is required", str(ctx.exception))

    def test_libusb_open_detaches_claims_and_close_cleans_up(self):
        calls = []

        class FakeLib:
            def libusb_open(self, device_ptr, handle_ref):
                calls.append(("open", device_ptr))
                handle_ref._obj.value = 0xBEEF
                return 0

            def libusb_kernel_driver_active(self, handle, interface):
                calls.append(("kernel_active", handle, interface))
                return 1

            def libusb_detach_kernel_driver(self, handle, interface):
                calls.append(("detach", handle, interface))
                return 0

            def libusb_claim_interface(self, handle, interface):
                calls.append(("claim", handle, interface))
                return 0

            def libusb_release_interface(self, handle, interface):
                calls.append(("release", handle, interface))
                return 0

            def libusb_attach_kernel_driver(self, handle, interface):
                calls.append(("attach", handle, interface))
                return 0

            def libusb_close(self, handle):
                calls.append(("close", handle))

            def libusb_exit(self, ctx):
                calls.append(("exit", ctx))

        transport = self._bare_transport(FakeLib())
        transport._device_entries = [(BOOTROM, 0x1234)]
        transport.open(BOOTROM)
        self.assertEqual(transport._handle, 0xBEEF)
        self.assertTrue(transport._detached_interface)
        self.assertTrue(transport._claimed_interface)
        self.assertEqual(
            calls,
            [
                ("open", 0x1234),
                ("kernel_active", 0xBEEF, 0),
                ("detach", 0xBEEF, 0),
                ("claim", 0xBEEF, 0),
            ],
        )
        transport.close()
        self.assertIsNone(transport._handle)
        self.assertFalse(transport._claimed_interface)
        self.assertFalse(transport._detached_interface)
        self.assertEqual(
            calls[4:],
            [
                ("release", 0xBEEF, 0),
                ("attach", 0xBEEF, 0),
                ("close", 0xBEEF),
            ],
        )
        # Close is idempotent.
        transport.close()
        self.assertEqual(len(calls), 7)
        # Shutdown exits libusb once.
        transport._init = True
        transport._ctx = 0x7777
        transport.shutdown()
        self.assertTrue(transport._closed)
        self.assertIn(("exit", 0x7777), calls)
        exit_count = sum(1 for call in calls if call[0] == "exit")
        transport.shutdown()
        self.assertEqual(
            sum(1 for call in calls if call[0] == "exit"), exit_count
        )

    def test_libusb_close_records_attach_failure_warning(self):
        class FakeLib:
            def libusb_release_interface(self, handle, interface):
                return 0

            def libusb_attach_kernel_driver(self, handle, interface):
                return -1

            def libusb_close(self, handle):
                pass

            def libusb_error_name(self, code):
                return b"LIBUSB_ERROR_IO"

        transport = self._bare_transport(FakeLib())
        transport._handle = 0xABCD
        transport._claimed_interface = True
        transport._detached_interface = True
        transport.close()
        warnings = transport.cleanup_warnings
        self.assertEqual(len(warnings), 1)
        self.assertIn("libusb_attach_kernel_driver failed", warnings[0])
        self.assertIn("replug", warnings[0])

    def test_libusb_transfer_binding_argument_order_and_buffers(self):
        calls = []

        class FakeLib:
            def libusb_interrupt_transfer(
                self, handle, endpoint, buffer, length, transferred_ref, timeout
            ):
                calls.append(("interrupt", handle, endpoint, length, timeout))
                if endpoint == flash.ENDPOINT_OUT:
                    transferred_ref._obj.value = length
                    return 0
                for index, value in enumerate(b"ABC"):
                    ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte))[index] = value
                transferred_ref._obj.value = 3
                return 0

            def libusb_control_transfer(
                self, handle, bm, request, value, index, buffer, length, timeout
            ):
                calls.append(
                    ("control", handle, bm, request, value, index, length, timeout)
                )
                return length

        transport = self._bare_transport(FakeLib())
        transport._handle = 0x1234
        self.assertEqual(
            transport.write(flash.ENDPOINT_OUT, b"x" * 16, 1000), 16
        )
        self.assertEqual(
            transport.read(flash.ENDPOINT_IN, 64, 500), b"ABC"
        )
        self.assertEqual(
            transport.control_out(0x40, 0x0F, 0, 0, b"", 1000), 0
        )
        self.assertEqual(
            calls,
            [
                ("interrupt", 0x1234, flash.ENDPOINT_OUT, 16, 1000),
                ("interrupt", 0x1234, flash.ENDPOINT_IN, 64, 500),
                ("control", 0x1234, 0x40, 0x0F, 0, 0, 0, 1000),
            ],
        )

    def test_libusb_configure_functions_declares_ctypes_abi(self):
        functions = {
            name: (lambda *args, _name=name: 0)
            for name in (
                "libusb_init",
                "libusb_exit",
                "libusb_get_device_list",
                "libusb_free_device_list",
                "libusb_get_device_descriptor",
                "libusb_get_bus_number",
                "libusb_get_device_address",
                "libusb_open",
                "libusb_close",
                "libusb_kernel_driver_active",
                "libusb_detach_kernel_driver",
                "libusb_attach_kernel_driver",
                "libusb_claim_interface",
                "libusb_release_interface",
                "libusb_interrupt_transfer",
                "libusb_control_transfer",
                "libusb_error_name",
            )
        }
        lib = types.SimpleNamespace(**functions)
        with mock.patch.object(
            flash, "find_libusb_library", return_value="fake-libusb"
        ), mock.patch.object(flash.ctypes, "CDLL", return_value=lib):
            transport = flash.LibusbTransport()
        transport.shutdown()
        self.assertEqual(
            lib.libusb_interrupt_transfer.argtypes,
            [
                ctypes.c_void_p,
                ctypes.c_ubyte,
                ctypes.c_void_p,
                ctypes.c_int,
                ctypes.POINTER(ctypes.c_int),
                ctypes.c_uint,
            ],
        )
        self.assertEqual(
            lib.libusb_control_transfer.argtypes,
            [
                ctypes.c_void_p,
                ctypes.c_uint8,
                ctypes.c_uint8,
                ctypes.c_uint16,
                ctypes.c_uint16,
                ctypes.c_void_p,
                ctypes.c_uint16,
                ctypes.c_uint,
            ],
        )
        self.assertEqual(lib.libusb_get_bus_number.restype, ctypes.c_uint8)
        self.assertEqual(
            lib.libusb_get_device_address.restype, ctypes.c_uint8
        )
        self.assertEqual(
            lib.libusb_get_device_list.restype, ctypes.c_ssize_t
        )
        self.assertEqual(
            lib.libusb_error_name.restype, ctypes.c_char_p
        )

    def test_libusb_list_devices_reads_descriptors_and_selects_matches(self):
        array = (ctypes.c_void_p * 2)(0x1111, 0x2222)
        freed = []

        class FakeLib:
            def libusb_get_device_list(self, ctx, list_ref):
                ctypes.cast(
                    list_ref, ctypes.POINTER(ctypes.c_void_p)
                )[0] = ctypes.cast(array, ctypes.c_void_p)
                return 2

            def libusb_get_device_descriptor(self, device_ptr, desc_ref):
                desc = desc_ref._obj
                if int(device_ptr) == 0x1111:
                    desc.idVendor = flash.BOOTROM_VID
                    desc.idProduct = flash.BOOTROM_PID
                else:
                    desc.idVendor = 0x1234
                    desc.idProduct = 0x5678
                return 0

            def libusb_get_bus_number(self, device_ptr):
                return 1

            def libusb_get_device_address(self, device_ptr):
                return 5 if int(device_ptr) == 0x1111 else 6

            def libusb_free_device_list(self, list_ptr, unref):
                freed.append((bool(list_ptr), unref))

        transport = self._bare_transport(FakeLib())
        transport._ctx = ctypes.c_void_p(0x9999)
        devices = transport.list_devices()
        expected = flash.DeviceInfo(
            1, 5, flash.BOOTROM_VID, flash.BOOTROM_PID
        )
        self.assertEqual(devices, [expected])
        self.assertEqual(transport._device_entries, [(expected, 0x1111)])
        transport.shutdown()
        self.assertEqual(freed, [(True, 1)])


class Dc04uLinuxFlashCliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = FIRMWARE.read_bytes()
        cls.sha_before = hashlib.sha256(cls.original).hexdigest()
        cls.synthetic_image = make_firmware(
            [
                ("CPU", bytes((i * 3) & 0xFF for i in range(300))),
                ("MOD", bytes((i * 5) & 0xFF for i in range(40))),
                ("PBK", b""),
                ("EXT", b""),
            ]
        )

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.fw_path = write_temp_firmware(
            self.tempdir.name, self.synthetic_image
        )

    def test_list_devices_and_json_list_no_open_or_write(self):
        transport = flash.FakeTransport([NORMAL, BOOTROM])
        code, out, err = run_cli(["--list"], transport=transport)
        self.assertEqual(code, 0)
        self.assertIn("bus 001 address 003 0666:0888 (bootrom)", out)
        self.assertIn("bus 002 address 004 0661:0883 (normal)", out)
        self.assertEqual(transport.opened, [])
        self.assertEqual(transport.writes, [])
        self.assertEqual(transport.shutdown_count, 1)
        self.assertEqual(err, "")

        transport = flash.FakeTransport([BOOTROM])
        code, out, _ = run_cli(["--list", "--json"], transport=transport)
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["devices"][0]["mode"], "bootrom")
        self.assertEqual(payload["devices"][0]["vid"], "0666")
        self.assertEqual(payload["devices"][0]["pid"], "0888")

    def test_no_device_errors_list_and_dry_run(self):
        transport = flash.FakeTransport([])
        code, out, err = run_cli(["--list"], transport=transport)
        self.assertEqual(code, 1)
        self.assertIn("No matching DC04U device found", err)
        self.assertNotIn("Traceback", err)

        transport = flash.FakeTransport([])
        code, out, err = run_cli(
            ["--firmware", str(self.fw_path), "--dry-run"],
            transport=transport,
        )
        self.assertEqual(code, 1)
        self.assertIn("No matching DC04U device found", err)
        self.assertEqual(transport.writes, [])
        self.assertEqual(transport.opened, [])

        transport = flash.FakeTransport([])
        code, out, _ = run_cli(
            ["--list", "--json"], transport=transport
        )
        self.assertEqual(code, 1)
        payload = json.loads(out)
        self.assertFalse(payload["ok"])
        self.assertIn("No matching DC04U device found", payload["error"])

    def test_multiple_devices_require_explicit_selection(self):
        transport = flash.FakeTransport([BOOTROM, NORMAL])
        code, out, err = run_cli(
            ["--firmware", str(self.fw_path), "--dry-run"],
            transport=transport,
        )
        self.assertEqual(code, 1)
        self.assertIn("Multiple matching DC04U devices found", err)
        self.assertIn("--device BUS:ADDRESS", err)
        self.assertIn("bus 001 address 003", err)
        self.assertIn("bus 002 address 004", err)
        self.assertEqual(transport.writes, [])
        self.assertEqual(transport.opened, [])

        transport = flash.FakeTransport([BOOTROM, NORMAL])
        code, out, err = run_cli(
            [
                "--firmware",
                str(self.fw_path),
                "--dry-run",
                "--device",
                "2:4",
            ],
            transport=transport,
        )
        self.assertEqual(code, 0)
        self.assertIn("bus 002 address 004 0661:0883 (normal)", out)
        self.assertIn("Normal-mode device selected", out)
        self.assertEqual(transport.writes, [])
        self.assertEqual(transport.opened, [])

        transport = flash.FakeTransport([BOOTROM, NORMAL])
        code, out, err = run_cli(
            [
                "--firmware",
                str(self.fw_path),
                "--dry-run",
                "--device",
                "9:9",
            ],
            transport=transport,
        )
        self.assertEqual(code, 1)
        self.assertIn("No matching DC04U device at bus 9 address 9", err)

        transport = flash.FakeTransport([BOOTROM])
        code, _, err = run_cli(
            [
                "--firmware",
                str(self.fw_path),
                "--dry-run",
                "--device",
                "bogus",
            ],
            transport=transport,
        )
        self.assertEqual(code, 1)
        self.assertIn("Invalid --device selector", err)

    def test_permission_error_has_udev_guidance_and_no_write(self):
        transport = flash.FakeTransport([BOOTROM])
        transport.open_error = flash.DevicePermissionError(
            "libusb_open failed: ACCESS (-3). " + flash.PERMISSION_GUIDANCE
        )
        code, out, err = run_cli(
            ["--firmware", str(self.fw_path), "--yes"],
            transport=transport,
        )
        self.assertEqual(code, 1)
        self.assertIn("permission", err.lower())
        self.assertIn("udev/99-dc04u.rules", err)
        self.assertIn("plugdev", err)
        self.assertIn("sudo", err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(transport.opened, [])
        self.assertEqual(transport.writes, [])
        self.assertEqual(transport.shutdown_count, 1)

    def test_invalid_firmware_refused_before_transport_creation(self):
        def forbidden_factory():
            raise AssertionError("transport must not be created for invalid firmware")

        cases = []
        cases.append(Path(self.tempdir.name) / "missing.bin")
        cases.append(write_temp_firmware(self.tempdir.name, b"short", "short.bin"))
        bad_magic = bytearray(self.original)
        bad_magic[4] ^= 0xFF
        cases.append(write_temp_firmware(self.tempdir.name, bytes(bad_magic), "magic.bin"))
        bad_checksum = bytearray(self.original)
        bad_checksum[0x200] ^= 0x01
        cases.append(
            write_temp_firmware(
                self.tempdir.name, bytes(bad_checksum), "checksum.bin"
            )
        )
        truncated = self.original[: len(self.original) // 2]
        cases.append(
            write_temp_firmware(self.tempdir.name, truncated, "truncated.bin")
        )
        for path in cases:
            code, out, err = run_cli(
                ["--firmware", str(path), "--dry-run"],
                transport_factory=forbidden_factory,
            )
            self.assertEqual(code, 1, msg=str(path))
            self.assertIn("Error:", err)
            self.assertNotIn("Traceback", err)

        # JSON error output and exit code.
        code, out, err = run_cli(
            ["--firmware", str(cases[2]), "--dry-run", "--json"],
            transport_factory=forbidden_factory,
        )
        self.assertEqual(code, 1)
        payload = json.loads(out)
        self.assertFalse(payload["ok"])
        self.assertIn("magic", payload["error"].lower())

    def test_expected_sha256_guard(self):
        def forbidden_factory():
            raise AssertionError("transport must not be created on digest mismatch")

        code, out, err = run_cli(
            [
                "--firmware",
                str(self.fw_path),
                "--dry-run",
                "--expected-sha256",
                "0" * 64,
            ],
            transport_factory=forbidden_factory,
        )
        self.assertEqual(code, 1)
        self.assertIn("does not match expected", err)

        good_sha = hashlib.sha256(self.synthetic_image).hexdigest()
        transport = flash.FakeTransport([BOOTROM])
        code, out, err = run_cli(
            [
                "--firmware",
                str(self.fw_path),
                "--dry-run",
                "--expected-sha256",
                good_sha,
            ],
            transport=transport,
        )
        self.assertEqual(code, 0)

        code, out, err = run_cli(
            [
                "--firmware",
                str(self.fw_path),
                "--dry-run",
                "--expected-sha256",
                "nothex",
            ],
            transport_factory=forbidden_factory,
        )
        self.assertEqual(code, 1)
        self.assertIn("64-character hexadecimal", err)

    def test_dry_run_prints_target_image_plan_and_never_writes(self):
        transport = flash.FakeTransport([BOOTROM])
        code, out, err = run_cli(
            ["--firmware", str(self.fw_path), "--dry-run"],
            transport=transport,
        )
        self.assertEqual(code, 0)
        self.assertIn("bus 001 address 003 0666:0888 (bootrom)", out)
        self.assertIn(hashlib.sha256(self.synthetic_image).hexdigest(), out)
        self.assertIn(f"size: {len(self.synthetic_image)} bytes", out)
        self.assertIn("section CPU", out)
        self.assertIn("handshake 0x0110", out)
        self.assertIn("0x0120", out)
        self.assertIn("0x0121", out)
        self.assertIn("0x0124", out)
        self.assertIn("Dry run: no USB write commands sent.", out)
        self.assertEqual(transport.opened, [])
        self.assertEqual(transport.writes, [])
        self.assertEqual(transport.controls, [])
        self.assertEqual(err, "")

        transport = flash.FakeTransport([BOOTROM])
        code, out, _ = run_cli(
            ["--firmware", str(self.fw_path), "--dry-run", "--json"],
            transport=transport,
        )
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["dry_run"])
        self.assertEqual(payload["device"]["mode"], "bootrom")
        self.assertEqual(
            [step["step"] for step in payload["plan"]],
            [
                "handshake",
                "set-flash-write-area",
                "write-flash-data",
                "set-flash-write-area",
                "write-flash-data",
                "end-and-reboot",
            ],
        )
        self.assertEqual(payload["firmware"]["size"], len(self.synthetic_image))

    def test_missing_confirmation_or_non_tty_refuses_without_write(self):
        transport = flash.FakeTransport([BOOTROM], responder=BootromResponder())
        # Non-TTY stdin must refuse even with a valid image/device.
        code, out, err = run_cli(
            ["--firmware", str(self.fw_path)],
            transport=transport,
            stdin_text="",
            is_tty=False,
        )
        self.assertEqual(code, 1)
        self.assertIn("stdin is not a TTY", err)
        self.assertIn("--yes", err)
        self.assertIn("No USB write commands were sent", err)
        self.assertIn(hashlib.sha256(self.synthetic_image).hexdigest(), out)
        self.assertEqual(transport.opened, [])
        self.assertEqual(transport.writes, [])
        self.assertEqual(transport.controls, [])

        # Declining at an interactive prompt must also refuse.
        transport = flash.FakeTransport([BOOTROM], responder=BootromResponder())
        code, out, err = run_cli(
            ["--firmware", str(self.fw_path)],
            transport=transport,
            stdin_text="no\n",
            is_tty=True,
        )
        self.assertEqual(code, 1)
        self.assertIn("Flash aborted", err)
        self.assertEqual(transport.opened, [])
        self.assertEqual(transport.writes, [])

    def test_interactive_yes_and_explicit_yes_flash_success(self):
        for argv, stdin_text, is_tty in (
            (["--firmware", None], "yes\n", True),
            (["--firmware", None, "--yes"], "", False),
        ):
            transport = flash.FakeTransport(
                [BOOTROM], responder=BootromResponder()
            )
            args = [str(self.fw_path) if item is None else item for item in argv]
            code, out, err = run_cli(
                args,
                transport=transport,
                stdin_text=stdin_text,
                is_tty=is_tty,
            )
            self.assertEqual(code, 0, msg=out + err)
            self.assertIn("Flash succeeded; device reboot requested.", out)
            self.assertEqual(len(transport.opened), 1)
            self.assertEqual(transport.writes[0]["endpoint"], flash.ENDPOINT_OUT)
            self.assertEqual(transport.shutdown_count, 1)
            # Original/synthetic input file is untouched.
            self.assertEqual(
                self.fw_path.read_bytes(), self.synthetic_image
            )

    def test_flash_preserves_original_firmware_bytes_and_sha(self):
        with tempfile.TemporaryDirectory() as directory:
            copy_path = Path(directory) / "DC04U_V3.76.copy.bin"
            original = FIRMWARE.read_bytes()
            copy_path.write_bytes(original)
            before = hashlib.sha256(copy_path.read_bytes()).hexdigest()
            transport = flash.FakeTransport(
                [BOOTROM], responder=BootromResponder()
            )
            code, out, err = run_cli(
                [
                    "--firmware",
                    str(copy_path),
                    "--expected-sha256",
                    EXPECTED_ORIGINAL_SHA256,
                    "--yes",
                ],
                transport=transport,
            )
            self.assertEqual(code, 0, msg=out + err)
            after_bytes = copy_path.read_bytes()
            self.assertEqual(after_bytes, original)
            self.assertEqual(hashlib.sha256(after_bytes).hexdigest(), before)
            self.assertEqual(before, EXPECTED_ORIGINAL_SHA256)
            self.assertEqual(transport.writes[-1]["endpoint"], flash.ENDPOINT_OUT)

    def test_normal_mode_reset_success_then_bootrom_flash(self):
        transport = flash.FakeTransport([NORMAL], responder=BootromResponder())

        def control_handler(device, bm, request, value, index, data, timeout):
            self.assertEqual(device, NORMAL)
            self.assertEqual(bm, 0x40)
            self.assertEqual(request, 0x0F)
            self.assertEqual(value, 0)
            self.assertEqual(index, 0)
            self.assertEqual(data, b"")
            self.assertEqual(timeout, 1000)
            transport.devices = [BOOTROM]
            return 0

        transport.control_handler = control_handler
        code, out, err = run_cli(
            ["--firmware", str(self.fw_path), "--yes", "--json"],
            transport=transport,
        )
        self.assertEqual(code, 0, msg=out + err)
        result = json.loads(out)
        self.assertTrue(result["ok"])
        self.assertEqual(result["initial_device"]["mode"], "normal")
        self.assertEqual(result["flashed_device"]["mode"], "bootrom")
        self.assertTrue(result["reset"]["control_transfer_ok"])
        self.assertFalse(result["reset"]["legacy_hid_report_sent"])
        self.assertEqual(
            result["reset"]["control_request"],
            {
                "bmRequestType": "0x40",
                "bRequest": "0x0f",
                "wValue": 0,
                "wIndex": 0,
                "wLength": 0,
            },
        )
        self.assertEqual(transport.opened, [NORMAL, BOOTROM])
        self.assertEqual(len(transport.controls), 1)
        # Handshake occurs only after reset/bootrom enumeration.
        first_write = flash.parse_frames(transport.writes[0]["data"])[0]
        self.assertEqual(first_write.cmd, flash.CMD_HANDSHAKE)
        self.assertEqual(transport.writes[0]["endpoint"], flash.ENDPOINT_OUT)
        self.assertEqual(transport.closed_count, 2)

    def test_normal_mode_reset_failure_is_bounded_and_guidance_is_clear(self):
        transport = flash.FakeTransport([NORMAL], responder=BootromResponder())
        _, clock, sleep = fake_clock_and_sleep()
        code, out, err = run_cli(
            [
                "--firmware",
                str(self.fw_path),
                "--yes",
                "--timeout",
                "0.3",
            ],
            transport=transport,
            clock=clock,
            sleep=sleep,
        )
        self.assertEqual(code, 1)
        self.assertIn("did not enumerate as bootrom 0666:0888", err)
        self.assertIn("within 0.3s", err)
        self.assertIn("inferred/unknown", err)
        self.assertIn("--list", err)
        self.assertIn("No firmware write commands were sent", err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(transport.opened, [NORMAL])
        self.assertEqual(transport.writes, [])
        self.assertEqual(len(transport.controls), 1)
        # Initial list + bounded poll (at t=0, .1, .2, .3).
        list_calls = [call for call in transport.calls if call[0] == "list_devices"]
        self.assertGreaterEqual(len(list_calls), 2)
        self.assertLessEqual(len(list_calls), 6)
        self.assertEqual(transport.shutdown_count, 1)

    def test_normal_mode_reset_ignores_preexisting_bootrom_device(self):
        transport = flash.FakeTransport(
            [BOOTROM, NORMAL], responder=BootromResponder()
        )
        _, clock, sleep = fake_clock_and_sleep()
        code, out, err = run_cli(
            [
                "--device",
                "2:4",
                "--firmware",
                str(self.fw_path),
                "--yes",
                "--timeout",
                "0.2",
            ],
            transport=transport,
            clock=clock,
            sleep=sleep,
        )
        self.assertEqual(code, 1)
        self.assertIn("did not enumerate as bootrom", err)
        self.assertEqual(transport.opened, [NORMAL])
        self.assertEqual(transport.writes, [])
        self.assertEqual(len(transport.controls), 1)

    def test_normal_mode_reset_flashes_only_newly_enumerated_bootrom(self):
        new_bootrom = flash.DeviceInfo(
            2, 5, flash.BOOTROM_VID, flash.BOOTROM_PID
        )
        transport = flash.FakeTransport(
            [BOOTROM, NORMAL], responder=BootromResponder()
        )

        def control_handler(device, bm, request, value, index, data, timeout):
            self.assertEqual(device, NORMAL)
            transport.devices = [BOOTROM, new_bootrom]
            return 0

        transport.control_handler = control_handler
        code, out, err = run_cli(
            [
                "--device",
                "2:4",
                "--firmware",
                str(self.fw_path),
                "--yes",
                "--json",
            ],
            transport=transport,
        )
        self.assertEqual(code, 0, msg=out + err)
        result = json.loads(out)
        self.assertEqual(result["initial_device"]["address"], 4)
        self.assertEqual(result["flashed_device"]["mode"], "bootrom")
        self.assertEqual(result["flashed_device"]["address"], 5)
        self.assertEqual(transport.opened, [NORMAL, new_bootrom])

    def test_normal_mode_reset_reports_actual_poll_seconds(self):
        now, clock, sleep = fake_clock_and_sleep()
        transport = flash.FakeTransport(
            [NORMAL, BOOTROM], responder=BootromResponder()
        )
        list_results = [[NORMAL], [NORMAL], [BOOTROM]]

        def list_devices():
            if list_results:
                return list_results.pop(0)
            return [BOOTROM]

        transport.list_devices = list_devices
        result = flash.execute_flash(
            transport,
            NORMAL,
            flash.load_firmware(self.fw_path),
            flash.build_plan(flash.load_firmware(self.fw_path)),
            clock=clock,
            sleep=sleep,
        )
        self.assertEqual(result["reset"]["poll_seconds"], 0.1)

    def test_normal_mode_with_no_reset_refuses_before_open(self):
        transport = flash.FakeTransport([NORMAL], responder=BootromResponder())
        code, out, err = run_cli(
            [
                "--firmware",
                str(self.fw_path),
                "--yes",
                "--no-reset",
            ],
            transport=transport,
        )
        self.assertEqual(code, 1)
        self.assertIn("--no-reset", err)
        self.assertEqual(transport.opened, [])
        self.assertEqual(transport.controls, [])
        self.assertEqual(transport.writes, [])

    def test_flash_failure_json_and_exit_code(self):
        transport = flash.FakeTransport(
            [BOOTROM], responder=BootromResponder(status=3)
        )
        code, out, err = run_cli(
            ["--firmware", str(self.fw_path), "--yes", "--json"],
            transport=transport,
        )
        self.assertEqual(code, 1)
        payload = json.loads(out)
        self.assertFalse(payload["ok"])
        self.assertIn("status 3", payload["error"])
        self.assertEqual(payload["stage"], "CPU:write-data[1/2]")
        self.assertEqual(payload["chunks_acked"], 0)
        self.assertIsNone(payload["last_ack"])
        self.assertFalse(payload["reboot_sent"])
        self.assertIn("CPU:write-data[1/2]", payload["stage"])
        self.assertIn("Writing CPU", err)

    def test_cleanup_warnings_surface_on_flash_failure_json_and_text(self):
        for json_mode in (True, False):
            transport = flash.FakeTransport(
                [BOOTROM], responder=BootromResponder(status=3)
            )
            transport.cleanup_warnings = [
                "libusb_attach_kernel_driver failed; replug device"
            ]
            argv = ["--firmware", str(self.fw_path), "--yes"]
            if json_mode:
                argv.append("--json")
            code, out, err = run_cli(argv, transport=transport)
            self.assertEqual(code, 1)
            if json_mode:
                payload = json.loads(out)
                self.assertEqual(payload["warnings"], transport.cleanup_warnings)
            else:
                self.assertIn(
                    "Warning: libusb_attach_kernel_driver failed; replug device",
                    err,
                )

    def test_cli_help_missing_args_and_invalid_options_exit_codes(self):
        with mock.patch.object(
            flash.ctypes,
            "CDLL",
            side_effect=AssertionError("help must not load libusb"),
        ), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                flash.main(["--help"])
            self.assertEqual(ctx.exception.code, 0)

        result = subprocess.run(
            [sys.executable, str(TOOL), "--help"],
            capture_output=True,
            text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            check=False,
        )
        self.assertEqual(result.returncode, 0)
        for option in (
            "--list",
            "--device",
            "--firmware",
            "--dry-run",
            "--yes",
            "--expected-sha256",
            "--timeout",
            "--retries",
            "--no-reset",
            "--json",
        ):
            self.assertIn(option, result.stdout)

        for argv in (
            [],
            ["--list", "--firmware", str(self.fw_path)],
            ["--firmware", str(self.fw_path), "--timeout", "0"],
            ["--firmware", str(self.fw_path), "--retries", "9"],
        ):
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(
                io.StringIO()
            ):
                with self.assertRaises(SystemExit) as ctx:
                    flash.main(argv)
            self.assertEqual(ctx.exception.code, 2)

    def test_missing_libusb_library_is_clear_error_without_traceback(self):
        with mock.patch.object(
            flash,
            "find_libusb_library",
            side_effect=flash.LibusbUnavailableError(
                "The system libusb-1.0 shared library could not be found."
            ),
        ):
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = flash.main(["--list"])
        self.assertEqual(code, 1)
        self.assertIn("libusb-1.0", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())

    def test_fake_transport_tests_never_load_or_open_real_usb(self):
        transport = flash.FakeTransport([BOOTROM], responder=BootromResponder())
        with mock.patch.object(
            flash.ctypes,
            "CDLL",
            side_effect=AssertionError("fake tests must not load libusb"),
        ), mock.patch.object(
            flash,
            "LibusbTransport",
            side_effect=AssertionError("fake tests must not construct LibusbTransport"),
        ):
            code, out, err = run_cli(
                ["--firmware", str(self.fw_path), "--yes"],
                transport=transport,
            )
            self.assertEqual(code, 0, msg=out + err)
            code, out, err = run_cli(["--list"], transport=transport)
            self.assertEqual(code, 0, msg=out + err)
        self.assertEqual(transport.writes[0]["endpoint"], flash.ENDPOINT_OUT)

    @classmethod
    def tearDownClass(cls):
        after = hashlib.sha256(FIRMWARE.read_bytes()).hexdigest()
        if after != cls.sha_before:
            raise AssertionError("original firmware changed during tests")
        if after != EXPECTED_ORIGINAL_SHA256:
            raise AssertionError("original firmware digest mismatch")


if __name__ == "__main__":
    unittest.main()

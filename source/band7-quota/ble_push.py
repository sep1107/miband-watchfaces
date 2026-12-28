#!/usr/bin/env python3
"""Direct macOS BLE watchface pusher & time sync for Xiaomi Smart Band 7 (Zepp OS 1.0).

Implements the Huami 2021 chunked protocol (ECDH NIST B-163 + AES-128-ECB session
handshake), Current Time characteristic sync, and Zepp OS DFU watchface transfer
without an Android phone or companion app.

Device credentials (auth_key, mac_address, optional cached macos_ble_uuid) are read
from ~/Library/Application Support/RemoteEinkDashboard/band7-ble.json (mode 0600).
"""

import asyncio
import datetime
import fcntl
import json
import os
import struct
import sys
import time
import zlib
from pathlib import Path

from bleak import BleakClient, BleakScanner
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

DEFAULT_CONFIG = Path.home() / "Library" / "Application Support" / "RemoteEinkDashboard" / "band7-ble.json"
DEFAULT_PACKAGE = Path(__file__).resolve().parent / "dist" / "band7-quota.bin"

UUID_CURRENT_TIME = "00002a2b-0000-1000-8000-00805f9b34fb"
UUID_BATTERY_LEVEL = "00002a19-0000-1000-8000-00805f9b34fb"
UUID_CHUNKED_WRITE = "00000016-0000-3512-2118-0009af100700"
UUID_CHUNKED_READ = "00000017-0000-3512-2118-0009af100700"
UUID_FW_CTRL = "00001531-0000-3512-2118-0009af100700"
UUID_FW_DATA = "00001532-0000-3512-2118-0009af100700"
UUID_SVC_FEE0 = "0000fee0-0000-1000-8000-00805f9b34fb"
UUID_SVC_FEE1 = "0000fee1-0000-1000-8000-00805f9b34fb"
HUAMI_MFG_ID = 0x0157

ENDPOINT_CONNECTION = 0x0015
ENDPOINT_AUTH = 0x0082

RESPONSE = 0x10
SUCCESS = 0x01

CMD_REQ_PARAMS = 0xD0
CMD_SEND_FW_INFO = 0xD2
CMD_START_TRANSFER = 0xD3
REPLY_PROGRESS = 0xD4
CMD_COMPLETE_TRANSFER = 0xD5
CMD_FINALIZE_UPDATE = 0xD6
FW_TYPE_WATCHFACE = 0x08


# --- NIST B-163 ECDH over GF(2^163), matching Huami / Gadgetbridge ECDH_B163 ---

CURVE_DEGREE = 163
ECC_PRV_KEY_SIZE = 24
ECC_PUB_KEY_SIZE = 48
MASK_192 = (1 << 192) - 1


def _words_to_int(words):
    val = 0
    for idx, word in enumerate(words):
        val |= (word & 0xFFFFFFFF) << (32 * idx)
    return val


POLY = _words_to_int([0x000000C9, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000008])
COEFF_B = _words_to_int([0x4A3205FD, 0x512F7874, 0x1481EB10, 0xB8C953CA, 0x0A601907, 0x00000002])
BASE_X = _words_to_int([0xE8343E36, 0xD4994637, 0xA0991168, 0x86A2D57E, 0xF0EBA162, 0x00000003])
BASE_Y = _words_to_int([0x797324F1, 0xB11C5C0C, 0xA2CDD545, 0x71A0094F, 0xD51FBC6C, 0x00000000])
BASE_ORDER = _words_to_int([0xA4234C33, 0x77E70C12, 0x000292FE, 0x00000000, 0x00000000, 0x00000004])
ORDER_DEGREE = BASE_ORDER.bit_length()


def _gf2_mul(x: int, y: int) -> int:
    z = x if (y & 1) else 0
    tmp = x
    for i in range(1, CURVE_DEGREE):
        tmp = (tmp << 1) & MASK_192
        if (tmp >> CURVE_DEGREE) & 1:
            tmp ^= POLY
        if (y >> i) & 1:
            z ^= tmp
    return z


def _gf2_inv(x: int) -> int:
    if x == 0:
        raise ZeroDivisionError("GF(2^163) inverse of zero")
    u, v, g, z = x, POLY, 0, 1
    while u != 1:
        i = u.bit_length() - v.bit_length()
        if i < 0:
            u, v = v, u
            g, z = z, g
            i = -i
        u ^= (v << i) & MASK_192
        z ^= (g << i) & MASK_192
    return z


def _point_double(x: int, y: int):
    if x == 0:
        return 0, 0
    lam = _gf2_mul(_gf2_inv(x), y) ^ x
    ny = _gf2_mul(x, x)
    nx = _gf2_mul(lam, lam)
    lam ^= 1
    nx ^= lam
    ny ^= _gf2_mul(lam, nx)
    return nx, ny


def _point_add(x1: int, y1: int, x2: int, y2: int):
    if x2 == 0 and y2 == 0:
        return x1, y1
    if x1 == 0 and y1 == 0:
        return x2, y2
    if x1 == x2:
        return _point_double(x1, y1) if y1 == y2 else (0, 0)
    a = y1 ^ y2
    b = x1 ^ x2
    c = _gf2_mul(_gf2_inv(b), a)
    d = _gf2_mul(c, c) ^ c ^ b ^ 1
    nx = d
    ny = y1 ^ _gf2_mul(x1 ^ d, c) ^ d
    return nx, ny


def _point_mul(x: int, y: int, exp: int):
    tx, ty = 0, 0
    for i in range(exp.bit_length() - 1, -1, -1):
        tx, ty = _point_double(tx, ty)
        if (exp >> i) & 1:
            tx, ty = _point_add(tx, ty, x, y)
    return tx, ty


def _point_on_curve(x: int, y: int) -> bool:
    if x == 0 and y == 0:
        return False
    x2 = _gf2_mul(x, x)
    return (x2 ^ _gf2_mul(x2, x) ^ COEFF_B ^ _gf2_mul(y, y)) == _gf2_mul(x, y)


def _clamp_priv(priv_bytes: bytes) -> int:
    priv = int.from_bytes(priv_bytes, "little")
    if priv.bit_length() < (CURVE_DEGREE // 2):
        return 0
    return priv & ((1 << (ORDER_DEGREE - 1)) - 1)


def ecdh_generate_keypair():
    while True:
        priv_bytes = os.urandom(ECC_PRV_KEY_SIZE)
        priv = _clamp_priv(priv_bytes)
        if priv != 0:
            px, py = _point_mul(BASE_X, BASE_Y, priv)
            return priv_bytes, px.to_bytes(24, "little") + py.to_bytes(24, "little")


def ecdh_generate_shared(private_ec: bytes, remote_public_ec: bytes) -> bytes:
    if len(remote_public_ec) != ECC_PUB_KEY_SIZE:
        raise RuntimeError("Invalid remote ECDH public key length")
    rx = int.from_bytes(remote_public_ec[:24], "little")
    ry = int.from_bytes(remote_public_ec[24:], "little")
    if not _point_on_curve(rx, ry):
        raise RuntimeError("Remote ECDH public key is not on B-163 curve")
    priv = _clamp_priv(private_ec)
    sx, sy = _point_mul(rx, ry, priv)
    return sx.to_bytes(24, "little") + sy.to_bytes(24, "little")


def aes_ecb_encrypt(key: bytes, data: bytes) -> bytes:
    enc = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return enc.update(data) + enc.finalize()


def aes_ecb_decrypt(key: bytes, data: bytes) -> bytes:
    dec = Cipher(algorithms.AES(key), modes.ECB()).decryptor()
    return dec.update(data) + dec.finalize()


# --- Huami 2021 Chunked Framing ---

class Chunked2021Codec:
    def __init__(self, mtu: int = 23):
        self.mtu = mtu
        self.write_handle = 0
        self.encrypted_seq = 0
        self.session_key = None
        self._cur_handle = None
        self._cur_type = 0
        self._cur_len = 0
        self._buf = bytearray()
        self.last_handle = 0
        self.last_count = 0

    def set_session(self, seq: int, key: bytes):
        self.encrypted_seq = seq & 0xFFFFFFFF
        self.session_key = bytes(key)

    def encode(self, endpoint: int, payload: bytes, encrypt: bool = False):
        if encrypt and not self.session_key:
            raise RuntimeError("Cannot encrypt chunked frame without session key")
        self.write_handle = (self.write_handle + 1) & 0xFF
        raw_len = len(payload)
        data = bytes(payload)

        if encrypt:
            msg_key = bytes(b ^ self.write_handle for b in self.session_key)
            enc_len = raw_len + 8
            rem = enc_len % 16
            if rem:
                enc_len += 16 - rem
            buf = bytearray(enc_len)
            buf[:raw_len] = data
            struct.pack_into("<I", buf, raw_len, self.encrypted_seq)
            self.encrypted_seq = (self.encrypted_seq + 1) & 0xFFFFFFFF
            crc = zlib.crc32(memoryview(buf)[: raw_len + 4]) & 0xFFFFFFFF
            struct.pack_into("<I", buf, raw_len + 4, crc)
            data = aes_ecb_encrypt(msg_key, bytes(buf))

        remaining = len(data)
        offset = 0
        count = 0
        header_size = 11  # extended_flags=True -> 11 bytes on first chunk, 5 on continuation
        chunks = []

        while remaining > 0 or (count == 0 and remaining == 0):
            max_chunk = max(1, self.mtu - 3 - header_size)
            take = min(remaining, max_chunk)
            flags = 0x08 if encrypt else 0x00
            if count == 0:
                flags |= 0x01
            if remaining <= max_chunk:
                flags |= 0x06
            chunk = bytearray(header_size + take)
            chunk[0] = 0x03
            chunk[1] = flags
            chunk[2] = 0x00
            chunk[3] = self.write_handle
            chunk[4] = count & 0xFF
            if count == 0:
                struct.pack_into("<IH", chunk, 5, raw_len, endpoint & 0xFFFF)
            chunk[header_size:] = data[offset : offset + take]
            chunks.append(bytes(chunk))
            offset += take
            remaining -= take
            header_size = 5
            count += 1
            if remaining == 0:
                break
        return chunks

    def decode(self, packet: bytes):
        """Returns (needs_ack, completed_tuple_or_None)."""
        if not packet or packet[0] != 0x03:
            return False, None
        flags = packet[1]
        encrypted = bool(flags & 0x08)
        first = bool(flags & 0x01)
        last = bool(flags & 0x02)
        needs_ack = bool(flags & 0x04)

        idx = 3  # skip 0x03, flags, extended byte
        handle = packet[idx]
        idx += 1
        if self._cur_handle is not None and handle != self._cur_handle:
            return False, None
        self.last_handle = handle
        self.last_count = packet[idx]
        idx += 1

        if first:
            full_len, endpoint = struct.unpack_from("<IH", packet, idx)
            idx += 6
            self._cur_len = full_len
            self._cur_type = endpoint
            self._cur_handle = handle
            self._buf = bytearray()

        self._buf.extend(packet[idx:])
        completed = None
        if last and self._cur_handle is not None:
            raw = bytes(self._buf)
            if encrypted:
                if not self.session_key:
                    self._cur_handle = None
                    return needs_ack, None
                msg_key = bytes(b ^ handle for b in self.session_key)
                raw = aes_ecb_decrypt(msg_key, raw)[: self._cur_len]
            else:
                raw = raw[: self._cur_len]
            completed = (self._cur_type, raw)
            self._cur_handle = None
            self._cur_type = 0
        return needs_ack, completed


def build_current_time_bytes(now: datetime.datetime | None = None) -> bytes:
    if now is None:
        now = datetime.datetime.now().astimezone()
    utc_offset = now.utcoffset()
    offset_sec = int(utc_offset.total_seconds()) if utc_offset is not None else 0
    tz_quarters = max(-48, min(56, offset_sec // 900))
    return struct.pack(
        "<HBBBBBBBBb",
        now.year,
        now.month,
        now.day,
        now.hour,
        now.minute,
        now.second,
        now.isoweekday(),
        0,
        0,
        tz_quarters,
    )


async def find_band(cfg: dict, scan_timeout: float = 10.0):
    prefixes = tuple(p.lower() for p in cfg.get("name_prefixes", []) if p)
    mac_tail = cfg.get("mac_address", "").replace(":", "").lower()[-4:]
    cached_uuid = cfg.get("macos_ble_uuid")

    # On macOS, bluetoothd often keeps ANS (0x1811) / Huami (0xFEE0) peripherals
    # connected at the OS level, suppressing BLE advertisements. Query CoreBluetooth's
    # known and connected peripherals first before falling back to an active scan.
    keepalive = None
    if sys.platform == "darwin":
        try:
            from CoreBluetooth import CBManagerStatePoweredOn, CBUUID
            from Foundation import NSUUID
            from bleak.backends.corebluetooth.CentralManagerDelegate import CentralManagerDelegate
            from bleak.backends.device import BLEDevice

            cm_delegate = CentralManagerDelegate()
            keepalive = cm_delegate
            await asyncio.wait_for(cm_delegate.did_update_state_event.wait(), timeout=5.0)
            cm = cm_delegate.central_manager
            if cm.state() == CBManagerStatePoweredOn:
                if cached_uuid:
                    ns_uuid = NSUUID.alloc().initWithUUIDString_(cached_uuid)
                    if ns_uuid is not None:
                        periphs = cm.retrievePeripheralsWithIdentifiers_([ns_uuid])
                        if periphs:
                            p = periphs[0]
                            return BLEDevice(cached_uuid, str(p.name() or "Xiaomi Smart Band 7"), (p, cm_delegate)), keepalive

                conn = cm.retrieveConnectedPeripheralsWithServices_([
                    CBUUID.UUIDWithString_("FEE0"),
                    CBUUID.UUIDWithString_("FEE1"),
                    CBUUID.UUIDWithString_("1811"),
                ])
                for p in conn or []:
                    pname = str(p.name() or "")
                    plower = pname.lower()
                    if (mac_tail and mac_tail in plower) or any(pref in plower for pref in prefixes) or "smart band 7" in plower:
                        puuid = str(p.identifier().UUIDString())
                        cfg["macos_ble_uuid"] = puuid
                        return BLEDevice(puuid, pname, (p, cm_delegate)), keepalive
        except Exception:
            pass

    if cached_uuid:
        device = await BleakScanner.find_device_by_address(cached_uuid, timeout=5.0)
        if device is not None:
            return device, keepalive

    found = await BleakScanner.discover(timeout=scan_timeout, return_adv=True)
    matches = []
    for _, (dev, adv) in found.items():
        name = (dev.name or adv.local_name or "").strip()
        lname = name.lower()
        suuids = [u.lower() for u in (adv.service_uuids or [])]
        mfg = adv.manufacturer_data or {}
        tail_hit = bool(mac_tail) and (
            mac_tail in lname or any(mac_tail in v.hex().lower() for v in mfg.values())
        )
        name_hit = any(p in lname for p in prefixes) or "smart band 7" in lname
        svc_hit = UUID_SVC_FEE0 in suuids or UUID_SVC_FEE1 in suuids or HUAMI_MFG_ID in mfg
        if tail_hit or name_hit or (svc_hit and "7" in lname):
            matches.append((tail_hit, name_hit, adv.rssi or -999, dev))

    if not matches:
        return None, None
    matches.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    chosen = matches[0][3]
    cfg["macos_ble_uuid"] = chosen.address
    return chosen, keepalive


async def push_watchface(package_path: Path, config_path: Path = DEFAULT_CONFIG, auth_only: bool = False) -> dict:
    if not config_path.is_file():
        raise RuntimeError(f"BLE config missing: {config_path}")
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    auth_hex = cfg.get("auth_key", "").strip().removeprefix("0x")
    if len(auth_hex) != 32:
        raise RuntimeError("Invalid 16-byte auth_key in BLE config")
    auth_key = bytes.fromhex(auth_hex)

    if not auth_only and not package_path.is_file():
        raise RuntimeError(f"Watchface package missing: {package_path}")
    fw_bytes = b"" if auth_only else package_path.read_bytes()

    old_uuid = cfg.get("macos_ble_uuid")
    device, _cm_keepalive = await find_band(cfg)
    if device is None:
        return {"status": "away", "detail": "Band 7 BLE advertisement not found"}
    if cfg.get("macos_ble_uuid") != old_uuid:
        fd = os.open(str(config_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(cfg, handle, ensure_ascii=False, indent=2)
            handle.write("\n")

    t0 = time.monotonic()
    codec = Chunked2021Codec(mtu=23)
    chunk_queue: asyncio.Queue[tuple[int, bytes]] = asyncio.Queue()
    fw_queue: asyncio.Queue[bytes] = asyncio.Queue()

    async with BleakClient(device, timeout=15.0) as client:
        effective_mtu = max(23, int(client.mtu_size or 23))

        def on_chunked_read(_sender, data: bytearray):
            pkt = bytes(data)
            if not pkt or pkt[0] != 0x03:
                return
            needs_ack, completed = codec.decode(pkt)
            if needs_ack:
                ack = bytes([0x04, 0x00, codec.last_handle, 0x01, codec.last_count])
                asyncio.get_running_loop().create_task(
                    client.write_gatt_char(UUID_CHUNKED_READ, ack, response=False)
                )
            if completed is not None:
                chunk_queue.put_nowait(completed)

        async def send_chunked(endpoint: int, payload: bytes, encrypt: bool = False):
            for frame in codec.encode(endpoint, payload, encrypt=encrypt):
                await client.write_gatt_char(UUID_CHUNKED_WRITE, frame, response=False)
                await asyncio.sleep(0.005)

        async def wait_endpoint(target_ep: int, timeout: float = 10.0) -> bytes:
            deadline = time.monotonic() + timeout
            while True:
                rem = deadline - time.monotonic()
                if rem <= 0:
                    raise TimeoutError(f"Timed out waiting for endpoint 0x{target_ep:04x}")
                ep, payload = await asyncio.wait_for(chunk_queue.get(), timeout=rem)
                if ep == target_ep:
                    return payload
                if ep == ENDPOINT_CONNECTION and payload and payload[0] == 0x03:
                    await send_chunked(ENDPOINT_CONNECTION, b"\x04", encrypt=False)

        await client.start_notify(UUID_CHUNKED_READ, on_chunked_read)

        # 1. Huami 2021 ECDH-B163 + AES-128 handshake (send auth frames at MTU 23 per Gadgetbridge)
        priv_ec, pub_ec = ecdh_generate_keypair()
        await send_chunked(ENDPOINT_AUTH, b"\x04\x02\x00\x02" + pub_ec, encrypt=False)
        challenge = await wait_endpoint(ENDPOINT_AUTH, timeout=10.0)
        if len(challenge) < 67 or challenge[:3] != bytes([RESPONSE, 0x04, SUCCESS]):
            raise RuntimeError(f"Unexpected auth step-1 response: {challenge[:8].hex()}")

        remote_random = challenge[3:19]
        remote_pub = challenge[19:67]
        shared_ec = ecdh_generate_shared(priv_ec, remote_pub)
        enc_seq = int.from_bytes(shared_ec[:4], "little")
        session_aes = bytes(shared_ec[8 + i] ^ auth_key[i] for i in range(16))
        codec.set_session(enc_seq, session_aes)

        enc1 = aes_ecb_encrypt(auth_key, remote_random)
        enc2 = aes_ecb_encrypt(session_aes, remote_random)
        await send_chunked(ENDPOINT_AUTH, b"\x05" + enc1 + enc2, encrypt=False)
        auth_res = await wait_endpoint(ENDPOINT_AUTH, timeout=10.0)
        if auth_res[:3] == bytes([RESPONSE, 0x05, 0x25]):
            raise RuntimeError("Band 7 rejected auth_key (status 0x25)")
        if auth_res[:3] != bytes([RESPONSE, 0x05, SUCCESS]):
            raise RuntimeError(f"Unexpected auth step-2 response: {auth_res.hex()}")

        # 2. Switch to negotiated MTU & query Huami connection MTU
        codec.mtu = effective_mtu
        await send_chunked(ENDPOINT_CONNECTION, b"\x01", encrypt=False)
        try:
            mtu_resp = await wait_endpoint(ENDPOINT_CONNECTION, timeout=2.0)
            if len(mtu_resp) >= 3 and mtu_resp[0] == 0x02:
                band_mtu = struct.unpack_from("<H", mtu_resp, 1)[0] + 3
                if band_mtu >= 23:
                    effective_mtu = min(effective_mtu, band_mtu)
                    codec.mtu = effective_mtu
        except TimeoutError:
            pass

        # 3. Sync current wall-clock time
        now = datetime.datetime.now().astimezone()
        await client.write_gatt_char(UUID_CURRENT_TIME, build_current_time_bytes(now), response=True)

        battery = None
        try:
            bat_raw = await client.read_gatt_char(UUID_BATTERY_LEVEL)
            if bat_raw:
                battery = bat_raw[0]
        except Exception:
            pass

        if auth_only:
            return {
                "status": "authenticated",
                "mtu": effective_mtu,
                "battery": battery,
                "synced_time": now.strftime("%Y-%m-%d %H:%M:%S%z"),
                "elapsed_s": round(time.monotonic() - t0, 2),
            }

        # 4. ZeppOS Watchface DFU over 00001531 (control) / 00001532 (data)
        await client.stop_notify(UUID_CHUNKED_READ)

        def on_fw_ctrl(_sender, data: bytearray):
            fw_queue.put_nowait(bytes(data))

        async def wait_fw(expected_cmd: int, timeout: float = 20.0) -> bytes:
            deadline = time.monotonic() + timeout
            while True:
                rem = deadline - time.monotonic()
                if rem <= 0:
                    raise TimeoutError(f"Timed out waiting for DFU response 0x{expected_cmd:02x}")
                pkt = await asyncio.wait_for(fw_queue.get(), timeout=rem)
                if len(pkt) >= 3 and pkt[0] == RESPONSE and pkt[1] == expected_cmd:
                    return pkt

        await client.start_notify(UUID_FW_CTRL, on_fw_ctrl)

        # 4a. Request DFU parameters (0xD0)
        await client.write_gatt_char(UUID_FW_CTRL, bytes([CMD_REQ_PARAMS]), response=True)
        resp_d0 = await wait_fw(CMD_REQ_PARAMS, timeout=10.0)
        if resp_d0[2] != SUCCESS or len(resp_d0) < 6:
            raise RuntimeError(f"DFU parameter request failed: {resp_d0.hex()}")
        chunk_len = struct.unpack_from("<H", resp_d0, 4)[0]
        if chunk_len <= 0:
            raise RuntimeError(f"Invalid DFU chunk length: {chunk_len}")

        # 4b. Send watchface metadata (0xD2, type=0x08 WATCHFACE)
        fw_size = len(fw_bytes)
        fw_crc = zlib.crc32(fw_bytes) & 0xFFFFFFFF
        info_cmd = struct.pack(
            "<BBIIHBB",
            CMD_SEND_FW_INFO,
            FW_TYPE_WATCHFACE,
            fw_size,
            fw_crc,
            chunk_len,
            0x00,
            0xFF,
        )
        await client.write_gatt_char(UUID_FW_CTRL, info_cmd, response=True)
        resp_d2 = await wait_fw(CMD_SEND_FW_INFO, timeout=10.0)
        if resp_d2[2] != SUCCESS:
            raise RuntimeError(f"DFU watchface info rejected (0x{resp_d2[2]:02x}): {resp_d2.hex()}")

        # 4c. Start transfer (0xD3 0x01)
        await client.write_gatt_char(UUID_FW_CTRL, bytes([CMD_START_TRANSFER, 0x01]), response=True)
        resp_d3 = await wait_fw(CMD_START_TRANSFER, timeout=10.0)
        if resp_d3[2] != SUCCESS:
            raise RuntimeError(f"DFU start rejected (0x{resp_d3[2]:02x}): {resp_d3.hex()}")

        # 4d. Stream watchface chunks to 00001532, paced by 0xD4 progress notifications
        pkt_len = max(20, effective_mtu - 3)
        offset = 0
        while offset < fw_size:
            end = min(fw_size, offset + chunk_len)
            block = fw_bytes[offset:end]
            for pos in range(0, len(block), pkt_len):
                await client.write_gatt_char(UUID_FW_DATA, block[pos : pos + pkt_len], response=False)
                await asyncio.sleep(0.004)
            resp_d4 = await wait_fw(REPLY_PROGRESS, timeout=20.0)
            if len(resp_d4) < 6:
                raise RuntimeError(f"Malformed DFU progress notification: {resp_d4.hex()}")
            next_offset = struct.unpack_from("<I", resp_d4, 2)[0]
            if next_offset <= offset and end < fw_size:
                raise RuntimeError(f"DFU progress stalled at {next_offset} (prev {offset})")
            offset = next_offset

        # 4e. Complete (0xD5) & finalize (0xD6)
        await client.write_gatt_char(UUID_FW_CTRL, bytes([CMD_COMPLETE_TRANSFER]), response=True)
        resp_d5 = await wait_fw(CMD_COMPLETE_TRANSFER, timeout=20.0)
        if resp_d5[2] != SUCCESS:
            raise RuntimeError(f"DFU complete failed: {resp_d5.hex()}")

        await client.write_gatt_char(UUID_FW_CTRL, bytes([CMD_FINALIZE_UPDATE]), response=True)
        resp_d6 = await wait_fw(CMD_FINALIZE_UPDATE, timeout=25.0)
        if resp_d6[2] != SUCCESS:
            raise RuntimeError(f"DFU finalize failed: {resp_d6.hex()}")

        return {
            "status": "installed",
            "bytes": fw_size,
            "mtu": effective_mtu,
            "chunk_len": chunk_len,
            "battery": battery,
            "synced_time": now.strftime("%Y-%m-%d %H:%M:%S%z"),
            "elapsed_s": round(time.monotonic() - t0, 2),
        }


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    auth_only = "--auth-only" in args
    positional = [a for a in args if not a.startswith("-")]
    pkg = Path(positional[0]).resolve() if positional else DEFAULT_PACKAGE
    cfg = Path(os.environ.get("BAND7_BLE_CONFIG", str(DEFAULT_CONFIG)))
    lock_path = Path("/tmp/band7-ble-push.lock")
    with lock_path.open("w", encoding="utf-8") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        result = asyncio.run(push_watchface(pkg, cfg, auth_only=auth_only))
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("status") in {"installed", "authenticated", "away"} else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""CRC-16/CCITT-FALSE for FW 5.7 'V' frames (D51): poly 0x1021, init 0xFFFF, no reflection,
no final xor -- identical to binary_frame.hpp crc16_update().  Check value: crc16(b"123456789")
== 0x29B1.  Qt-free (used by the serial reader and the emulator)."""


def _table():
    t = []
    for i in range(256):
        c = i << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) if c & 0x8000 else (c << 1)
        t.append(c & 0xFFFF)
    return t


TABLE = _table()


def crc16(data, crc=0xFFFF):
    for b in data:
        crc = ((crc << 8) & 0xFFFF) ^ TABLE[((crc >> 8) ^ b) & 0xFF]
    return crc

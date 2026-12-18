#ifndef BINARY_FRAME_H
#define BINARY_FRAME_H

#include <Arduino.h>

// Binary 'L' frame format (Phase 3 continuous-scan streaming):
//
//   Byte 0       : 0x4C ('L') magic
//   Bytes 1-2    : uint16 line_number  (big-endian)
//   Bytes 3-4    : uint16 pixels_per_line (big-endian)
//   Bytes 5..    : int32  z[pixels_per_line]   (big-endian)
//   ...          : int32  err[pixels_per_line] (big-endian)
//   Last byte    : 0x0A newline terminator
//
// Total = 5 + 8*pixels_per_line + 1 bytes.
// The pixel data in buf[] is already packed big-endian by writePixel().
inline void emitBinaryFrame(const uint8_t *buf,
                             uint16_t lineNumber,
                             uint16_t pixelsPerLine) {
    // Header
    Serial.write(0x4C);
    Serial.write((uint8_t)((lineNumber    >> 8) & 0xFF));
    Serial.write((uint8_t)( lineNumber          & 0xFF));
    Serial.write((uint8_t)((pixelsPerLine >> 8) & 0xFF));
    Serial.write((uint8_t)( pixelsPerLine        & 0xFF));
    // Payload: z block then err block, already big-endian in buf[2..]
    Serial.write(buf + 2, (size_t)(8 * pixelsPerLine));
    // Terminator
    Serial.write(0x0A);
}

// CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF, no reflection, no final xor), table driven,
// table built at compile time.  ~4 cycles/byte: an 11 KB 512-bin 'V' line costs ~75 us in
// loop(), never in the ISR (audit Q3, D51).
struct Crc16Table {
    uint16_t t[256];
    constexpr Crc16Table() : t() {
        for (int i = 0; i < 256; i++) {
            uint16_t c = (uint16_t)(i << 8);
            for (int k = 0; k < 8; k++) c = (c & 0x8000) ? (uint16_t)((c << 1) ^ 0x1021) : (uint16_t)(c << 1);
            t[i] = c;
        }
    }
};
static constexpr Crc16Table CRC16_TABLE{};

constexpr uint16_t crc16_update(uint16_t crc, const uint8_t *p, size_t n) {
    while (n--) crc = (uint16_t)((crc << 8) ^ CRC16_TABLE.t[((crc >> 8) ^ *p++) & 0xFF]);
    return crc;
}

// Binary 'V' frame (FW 5.7 line frame v2, LFMT 2):
//
//   Byte 0       : 0x56 ('V') magic
//   Bytes 1-2    : uint16 line_number (segment index; same counter as 'L')
//   Bytes 3-4    : uint16 bins (= pixels_per_line)
//   Bytes 5-8    : uint32 tick of the line's first sample (FW tick counter)
//   Bytes 9-10   : uint16 boot_id (random per boot)
//   Bytes 11-12  : uint16 seq (lines completed since RUN; gaps = dropped)
//   Bytes 13-14  : uint16 frame (frames completed since RUN, low 16 bits)
//   Byte 15      : uint8  path_id (SPTH id; 0 = raster)
//   Byte 16      : uint8  flags (bit0 transposed, bit1 v2 sums = final LRPT
//                  pass only, bit2 rotated, bit3 0x08 the offset moved during
//                  the line: slew ticks, or FW 5.8 an immediate jump while
//                  scanning (RAMP 0), bit4 0x10 FW 5.8: an X or Y DAC output
//                  was clamped to the 16-bit range on a scan tick of the line,
//                  bit5 0x20 FW 5.9: the stepper took a step during the line)
//   Bytes 17..   : int32 z[N] | int32 err[N]           (as 'L', big-endian)
//   ...          : int32 sum_adc[N] (signed, offset removed, all ticks)
//                  | int32 sum_log[N] (logTable over valid ticks)
//                  | uint16 n_valid[N] | uint16 n_clip[N] | uint16 n_lost[N]
//   Byte -4      : uint8 status (bit0 torn: a later line overwrote this one
//                  while it was being sent; the CRC still covers the bytes as sent)
//   Bytes -3..-2 : uint16 CRC-16/CCITT-FALSE over every byte from the 'V' magic
//                  through the status byte (D51)
//   Last byte    : 0x0A
//
// Total = 17 + 22*N + 4 bytes.  The caller writes status, CRC and 0x0A after
// the body (the torn check happens after the payload is out).  Returns the CRC
// of the body; the caller folds in the status byte.
// Audit A7: the ISR may refill a buffer while it is being sent (a torn line).  Each
// chunk is copied once, and the CRC and the wire both use that copy, so the CRC
// always matches the bytes actually sent; a torn line arrives CRC-valid with its
// torn status bit set, and a CRC failure means transport damage only.
inline uint16_t crcWriteStable(uint16_t crc, const uint8_t *src, size_t n) {
    uint8_t chunk[256];
    while (n) {
        size_t k = n < sizeof(chunk) ? n : sizeof(chunk);
        memcpy(chunk, src, k);
        crc = crc16_update(crc, chunk, k);
        Serial.write(chunk, k);
        src += k;
        n -= k;
    }
    return crc;
}

inline uint16_t emitLineFrameV2Body(const uint8_t *buf, const uint8_t *ext,
                                uint16_t lineNumber, uint16_t bins,
                                uint32_t tick, uint16_t bootId, uint16_t seq,
                                uint16_t frame, uint8_t pathId, uint8_t flags) {
    uint8_t h[17];
    h[0]  = 0x56;
    h[1]  = (uint8_t)((lineNumber >> 8) & 0xFF);
    h[2]  = (uint8_t)( lineNumber       & 0xFF);
    h[3]  = (uint8_t)((bins >> 8) & 0xFF);
    h[4]  = (uint8_t)( bins       & 0xFF);
    h[5]  = (uint8_t)((tick >> 24) & 0xFF);
    h[6]  = (uint8_t)((tick >> 16) & 0xFF);
    h[7]  = (uint8_t)((tick >>  8) & 0xFF);
    h[8]  = (uint8_t)( tick        & 0xFF);
    h[9]  = (uint8_t)((bootId >> 8) & 0xFF);
    h[10] = (uint8_t)( bootId       & 0xFF);
    h[11] = (uint8_t)((seq >> 8) & 0xFF);
    h[12] = (uint8_t)( seq       & 0xFF);
    h[13] = (uint8_t)((frame >> 8) & 0xFF);
    h[14] = (uint8_t)( frame       & 0xFF);
    h[15] = pathId;
    h[16] = flags;
    uint16_t crc = crc16_update(0xFFFF, h, sizeof(h));
    Serial.write(h, sizeof(h));
    crc = crcWriteStable(crc, buf + 2, (size_t)(8 * bins));
    crc = crcWriteStable(crc, ext, (size_t)(14 * bins));
    return crc;
}

// Binary 'S' frame (Phase 5 push-mode status streaming, STRM command):
//
//   Byte 0    : 0x53 ('S') magic
//   Bytes 1-4 : uint32 time_millis (big-endian)
//   Bytes 5-6 : int16  adc
//   Bytes 7-8 : uint16 dac_z
//   Bytes 9-10: uint16 bias
//   Bytes 11-14: int32 steps
//   Byte 15   : flags (bit0 approaching, bit1 const_current, bit2 scanning)
//   Byte 16   : 0x0A terminator
//
// Total = 17 bytes; at the 500 Hz cap this is ~8.5 KB/s.
inline void emitStatusFrame(uint32_t timeMillis, int16_t adc,
                             uint16_t dacZ, uint16_t bias,
                             int32_t steps, uint8_t flags) {
    uint8_t buf[17];
    buf[0]  = 0x53;
    buf[1]  = (uint8_t)((timeMillis >> 24) & 0xFF);
    buf[2]  = (uint8_t)((timeMillis >> 16) & 0xFF);
    buf[3]  = (uint8_t)((timeMillis >>  8) & 0xFF);
    buf[4]  = (uint8_t)( timeMillis        & 0xFF);
    buf[5]  = (uint8_t)(((uint16_t)adc >> 8) & 0xFF);
    buf[6]  = (uint8_t)( (uint16_t)adc       & 0xFF);
    buf[7]  = (uint8_t)((dacZ >> 8) & 0xFF);
    buf[8]  = (uint8_t)( dacZ       & 0xFF);
    buf[9]  = (uint8_t)((bias >> 8) & 0xFF);
    buf[10] = (uint8_t)( bias       & 0xFF);
    buf[11] = (uint8_t)(((uint32_t)steps >> 24) & 0xFF);
    buf[12] = (uint8_t)(((uint32_t)steps >> 16) & 0xFF);
    buf[13] = (uint8_t)(((uint32_t)steps >>  8) & 0xFF);
    buf[14] = (uint8_t)( (uint32_t)steps        & 0xFF);
    buf[15] = flags;
    buf[16] = 0x0A;
    Serial.write(buf, sizeof(buf));
}

// Binary 'M' frame (Phase 4 lock-in dI/dV measurement point):
//
//   Byte 0   : 0x4D ('M') magic
//   Bytes 1-2: uint16 point_index (big-endian)
//   Bytes 3-6: int32 bias_lsb (big-endian)
//   Bytes 7-10: int32 in_phase (big-endian)
//   Bytes 11-14: int32 quadrature (big-endian)
//   Byte 15  : 0x0A terminator
inline void emitLockInFrame(uint16_t idx,
                             int32_t biasLsb,
                             int32_t inPhase,
                             int32_t quad) {
    Serial.write(0x4D);
    Serial.write((uint8_t)((idx     >> 8) & 0xFF));
    Serial.write((uint8_t)( idx           & 0xFF));
    Serial.write((uint8_t)((biasLsb >> 24) & 0xFF));
    Serial.write((uint8_t)((biasLsb >> 16) & 0xFF));
    Serial.write((uint8_t)((biasLsb >>  8) & 0xFF));
    Serial.write((uint8_t)( biasLsb        & 0xFF));
    Serial.write((uint8_t)((inPhase >> 24) & 0xFF));
    Serial.write((uint8_t)((inPhase >> 16) & 0xFF));
    Serial.write((uint8_t)((inPhase >>  8) & 0xFF));
    Serial.write((uint8_t)( inPhase        & 0xFF));
    Serial.write((uint8_t)((quad    >> 24) & 0xFF));
    Serial.write((uint8_t)((quad    >> 16) & 0xFF));
    Serial.write((uint8_t)((quad    >>  8) & 0xFF));
    Serial.write((uint8_t)( quad           & 0xFF));
    Serial.write(0x0A);
}

#endif // BINARY_FRAME_H

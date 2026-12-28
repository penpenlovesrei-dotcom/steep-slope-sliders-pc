// Words of the European program the port changes: {address, bytes, used}. The disc's own words are not kept here, only
// the first row's check: FNV-1a (32 bits) of all of them, big-endian, in this order; a row of 0 bytes.
//
// It counts 25 steps a second, for a 50 Hz television. The port runs the three releases at 60 Hz, 30 steps a second: these
// give the American program's results. Where it divides by 25, 250 and 1500 with a multiplication and a shift, it divides by
// 30, 300 and 1800 with the same shift: 0x44444445 = 2^35/30 rounded up, 0x0DA740DB = 2^36/300, 0x048D159F = 2^37/1800.
// The time's text needs more than constants: source/game/eu_clock.cpp. Read by it and by versions.py.
{0x00000000, 0, 0x6B7E1C71},
// a missed gate adds a second
{0x06008A60, 2, 0x721E},
// the clock stops before 10 minutes
{0x060098B6, 2, 0x4631},
{0x0600A6B0, 2, 0x4631},
// the voice that tells the time left
{0x0600CAC2, 2, 0xE11E},
{0x0600CC58, 4, 0x44444445},
// 3, 2, 1
{0x060104A0, 2, 0x721D},
{0x060104A2, 2, 0xE177},
{0x060105AC, 4, 0x44444445},
// the ranking's times
{0x0601DCC2, 2, 0xE11E},
{0x0601DD7A, 2, 0x012C},
{0x0601DD7C, 2, 0x0708},
{0x0601DD94, 4, 0x0DA740DB},
{0x0601DD98, 4, 0x048D159F},
{0x0601DD9C, 4, 0x44444445},

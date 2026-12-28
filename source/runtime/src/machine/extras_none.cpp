// Steep Slope Sliders -- a build without what the game has no use for (SATURN_NO_EXTRAS): the NetLink modem, rooms and
// lockstep play, achievements, the agent's socket and the launcher. main.cpp refuses their options, so nothing here is asked for.
#include "achievements.h"
#include "host.h"
#include "modem.h"
#include "online_card.h"
#include "saturn.h"

std::unique_ptr<Modem> g_modem;
Modem::Modem(std::unique_ptr<ModemLine> line) : line_(std::move(line)) {}
uint8_t Modem::read(int, uint64_t) { return 0xFF; }
void Modem::write(int, uint8_t, uint64_t) {}
bool Modem::interrupting(uint64_t) { return false; }
static std::unique_ptr<ModemLine> no_line(std::string& error) { error = "this build has no modem"; return nullptr; }
std::unique_ptr<ModemLine> modem_no_line() { return nullptr; }
std::unique_ptr<ModemLine> modem_tcp_line(const std::string&, std::string& error) { return no_line(error); }
std::unique_ptr<ModemLine> online_modem_line(std::string& error) { return no_line(error); }
std::unique_ptr<ModemLine> online_netband_line(const std::string&, std::string& error) { return no_line(error); }

std::string online_mode() { return {}; }
void online_poll() {}
void online_finish() {}
void online_program_start(const char*) {}
OnlineCard online_card() { return {}; }
void online_again() {}
Session* online_session() { return nullptr; }
void online_sync_hear(const SessionEvent&) {}
void online_sync_vblank(const std::function<void()>&) {}
bool online_sync_playing() { return false; }
uint16_t online_sync_pad(int) { return 0; }
bool online_sync_plugged(int) { return false; }
bool online_sync_again() { return false; }
void online_sync_went_back(uint64_t) {}
void online_sync_finish() {}
OnlineCard online_sync_card() { return {}; }
void online_sync_start() {}

std::string achievements_start(const SH2Achievement*, int n, const char*) { return n ? "this build tests no achievement" : ""; }
void achievements_frame() {}
void achievements_cards_for_tests(void (*)(const char*, const char*)) {}
void agent_poll() {}

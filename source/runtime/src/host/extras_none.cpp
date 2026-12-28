// Steep Slope Sliders -- a build without the launcher and the rooms' cards (SATURN_NO_EXTRAS).
#include "host.h"
#include "online_card.h"

bool host_launch(SaturnConfig&) { return false; }
void online_card_draw(int, float) {}
bool online_card_takes_start(uint16_t) { return false; }

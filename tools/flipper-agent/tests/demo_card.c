#include "mf_desfire.h"

#include <assert.h>
#include <string.h>

#define BYTES(...) ((const uint8_t[]){__VA_ARGS__})
#define EXCHANGE(request, expected)                                   \
    do {                                                              \
        agent_demo_exchange(&card, request, sizeof(request), &reply); \
        assert(reply.size == sizeof(expected));                       \
        assert(memcmp(reply.bytes, expected, sizeof(expected)) == 0); \
    } while(0)

int main(void) {
    AgentDemoCard card = {0};
    AgentDemoReply reply;
    EXCHANGE(BYTES(0x90, 0x6A, 0, 0, 0), BYTES(0x4D, 0x45, 0x44, 0x91, 0));
    EXCHANGE(BYTES(0x6F), BYTES(0x9D));
    EXCHANGE(BYTES(0x5A, 1, 2, 3), BYTES(0xA0));
    EXCHANGE(BYTES(0x90, 0x5A, 0, 0, 3, 0x4D, 0x45, 0x44, 0), BYTES(0x91, 0));
    EXCHANGE(BYTES(0x90, 0x6F, 0, 0, 0), BYTES(1, 0x91, 0));
    EXCHANGE(BYTES(0x90, 0xF5, 0, 0, 1, 1, 0), BYTES(0, 0, 0xFF, 0xEF, 12, 0, 0, 0x91, 0));
    EXCHANGE(
        BYTES(0x90, 0xBD, 0, 0, 7, 1, 0, 0, 0, 0, 0, 0, 0),
        BYTES('F', 'l', 'i', 'p', 'p', 'e', 'r', ' ', 'd', 'e', 'm', 'o', 0x91, 0));
    EXCHANGE(BYTES(0xBD, 1, 8, 0, 0, 2, 0, 0), BYTES(0, 'd', 'e'));
    EXCHANGE(BYTES(0xBD, 1, 8, 0, 0, 5, 0, 0), BYTES(0xBE));
    EXCHANGE(BYTES(0xBD, 1, 0, 1, 0, 0, 0, 0), BYTES(0xBE));
    EXCHANGE(BYTES(0xBD, 2, 0, 0, 0, 0, 0, 0), BYTES(0xF0));
    EXCHANGE(BYTES(0x5A, 0, 0, 0), BYTES(0));
    EXCHANGE(BYTES(0xF5, 1), BYTES(0x9D));

    EXCHANGE(BYTES(0x60), BYTES(0xAF, 4, 1, 1, 1, 0, 0x18, 5));
    EXCHANGE(BYTES(0xAF), BYTES(0xAF, 4, 1, 1, 1, 0, 0x18, 5));
    EXCHANGE(BYTES(0xAF), BYTES(0, 2, 'F', 'Z', 'D', 'E', 'M', 'O', 0, 0, 0, 0, 0, 0, 0));
    EXCHANGE(BYTES(0xAF), BYTES(0x1C));
    EXCHANGE(BYTES(0x90, 0x60, 0, 0, 0), BYTES(4, 1, 1, 1, 0, 0x18, 5, 0x91, 0xAF));
    EXCHANGE(BYTES(0x90, 0xAF, 0, 0, 0), BYTES(4, 1, 1, 1, 0, 0x18, 5, 0x91, 0xAF));
    EXCHANGE(
        BYTES(0x90, 0xAF, 0, 0, 0),
        BYTES(2, 'F', 'Z', 'D', 'E', 'M', 'O', 0, 0, 0, 0, 0, 0, 0, 0x91, 0));
    EXCHANGE(BYTES(0x60), BYTES(0xAF, 4, 1, 1, 1, 0, 0x18, 5));
    EXCHANGE(BYTES(0x90, 0xBD, 0, 0, 7, 1, 0), BYTES(0x91, 0x7E));
    EXCHANGE(BYTES(0xAF), BYTES(0x1C));
    EXCHANGE(BYTES(0x90), BYTES(0x91, 0x7E));
    EXCHANGE(BYTES(0x90, 0x77, 0, 0, 0), BYTES(0x91, 0x1C));
    assert(strcmp(reply.command, "Unknown") == 0);
    return 0;
}

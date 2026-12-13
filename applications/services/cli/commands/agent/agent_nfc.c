#include "agent_nfc.h"
#include "mf_desfire.h"

#include <furi.h>
#include <loader/loader.h>
#include <nfc/nfc_listener.h>
#include <nfc/protocols/iso14443_4a/iso14443_4a_listener.h>

typedef struct {
    const char* command;
    size_t rx_len;
    size_t tx_len;
    uint8_t status;
    bool sent;
} AgentNfcEvent;

struct AgentNfc {
    Loader* loader;
    Nfc* nfc;
    NfcListener* listener;
    BitBuffer* tx;
    AgentDemoCard card;
    FuriMessageQueue* events;
    uint32_t dropped;
};

static void send_text(PipeSide* pipe, const char* message) {
    pipe_send(pipe, message, strlen(message));
}

static NfcCommand on_reader(NfcGenericEvent event, void* context) {
    AgentNfc* demo = context;
    const Iso14443_4aListenerEvent* ev = event.event_data;
    if(ev->type != Iso14443_4aListenerEventTypeReceivedData) {
        demo->card = (AgentDemoCard){0};
        return NfcCommandContinue;
    }

    const BitBuffer* rx = ev->data->buffer;
    AgentDemoReply reply;
    size_t len = bit_buffer_get_size_bytes(rx);
    agent_demo_exchange(&demo->card, bit_buffer_get_data(rx), len, &reply);
    bit_buffer_copy_bytes(demo->tx, reply.bytes, reply.size);
    bool sent = iso14443_4a_listener_send_block(event.instance, demo->tx) == Iso14443_4aErrorNone;
    if(!sent) demo->card = (AgentDemoCard){0};
    AgentNfcEvent summary = {reply.command, len, reply.size, reply.status, sent};
    if(furi_message_queue_put(demo->events, &summary, 0) != FuriStatusOk) {
        __atomic_fetch_add(&demo->dropped, 1, __ATOMIC_RELAXED);
    }
    return NfcCommandContinue;
}

AgentNfc* agent_nfc_alloc(void) {
    return calloc(1, sizeof(AgentNfc));
}

static void release_radio(AgentNfc* demo) {
    nfc_listener_stop(demo->listener);
    nfc_listener_free(demo->listener);
    nfc_free(demo->nfc);
    bit_buffer_free(demo->tx);
    demo->listener = NULL;
    loader_unlock(demo->loader);
    furi_record_close(RECORD_LOADER);
}

void agent_nfc_free(AgentNfc* demo) {
    if(demo->listener) release_radio(demo);
    if(demo->events) furi_message_queue_free(demo->events);
    free(demo);
}

void agent_nfc_start(AgentNfc* demo, PipeSide* pipe) {
    if(demo->listener) {
        send_text(pipe, "{\"error\":\"demo already active\"}\r\n");
        return;
    }
    demo->loader = furi_record_open(RECORD_LOADER);
    if(!loader_lock(demo->loader)) {
        furi_record_close(RECORD_LOADER);
        send_text(pipe, "{\"error\":\"Flipper is busy\"}\r\n");
        return;
    }

    demo->nfc = nfc_alloc();
    Iso14443_4aData* data = iso14443_4a_alloc();
    iso14443_4a_reset(data);
    iso14443_4a_set_uid(data, agent_demo_uid, sizeof(agent_demo_uid));
    iso14443_3a_set_atqa(data->iso14443_3a_data, (const uint8_t[]){0x44, 0x03});
    iso14443_3a_set_sak(data->iso14443_3a_data, 0x20);
    data->ats_data.tl = 3;
    data->ats_data.t0 = 0x45; // 64-byte frames, TC(1) follows.
    data->ats_data.tc_1 = 0x02; // CID supported.
    demo->listener = nfc_listener_alloc(demo->nfc, NfcProtocolIso14443_4a, data);
    iso14443_4a_free(data);

    demo->card = (AgentDemoCard){0};
    demo->tx = bit_buffer_alloc(AGENT_DEMO_MAX_REPLY);
    if(demo->events) {
        furi_message_queue_reset(demo->events);
    } else {
        demo->events = furi_message_queue_alloc(16, sizeof(AgentNfcEvent));
    }
    demo->dropped = 0;
    nfc_listener_start(demo->listener, on_reader, demo);
    send_text(pipe, "{\"active\":true,\"aid\":\"44454D\",\"file\":1}\r\n");
}

void agent_nfc_stop(AgentNfc* demo, PipeSide* pipe) {
    if(!demo->listener) {
        send_text(pipe, "{\"error\":\"demo not active\"}\r\n");
        return;
    }
    release_radio(demo);
    send_text(pipe, "{\"active\":false}\r\n");
}

void agent_nfc_events(AgentNfc* demo, PipeSide* pipe) {
    if(!demo->events) {
        send_text(pipe, "{\"error\":\"demo has not started\"}\r\n");
        return;
    }
    send_text(pipe, "{\"events\":[");
    uint32_t count = furi_message_queue_get_count(demo->events);
    for(uint32_t i = 0; i < count; ++i) {
        AgentNfcEvent item;
        furi_check(furi_message_queue_get(demo->events, &item, 0) == FuriStatusOk);
        char line[144];
        snprintf(
            line,
            sizeof(line),
            "%s{\"command\":\"%s\",\"rx_len\":%u,\"tx_len\":%u,\"status\":%u,\"sent\":%s}",
            i ? "," : "",
            item.command,
            (unsigned)item.rx_len,
            (unsigned)item.tx_len,
            (unsigned)item.status,
            item.sent ? "true" : "false");
        send_text(pipe, line);
    }
    char tail[40];
    snprintf(
        tail,
        sizeof(tail),
        "],\"dropped\":%lu}\r\n",
        (unsigned long)__atomic_exchange_n(&demo->dropped, 0, __ATOMIC_RELAXED));
    send_text(pipe, tail);
}

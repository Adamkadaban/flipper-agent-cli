#include "../cli_main_commands.h"
#include "agent/agent_nfc.h"
#include <power/power_service/power.h>

static void agent_send(PipeSide* pipe, const char* text) {
    pipe_send(pipe, text, strlen(text));
}

static void agent_status(PipeSide* pipe) {
    Power* power = furi_record_open(RECORD_POWER);
    PowerInfo info;
    power_get_info(power, &info);
    furi_record_close(RECORD_POWER);

    char response[160];
    snprintf(
        response,
        sizeof(response),
        "{\"battery_pct\":%u,\"charging\":%s,\"free_heap_bytes\":%lu,\"tick\":%lu}\r\n",
        (unsigned)info.charge,
        info.is_charging ? "true" : "false",
        (unsigned long)memmgr_get_free_heap(),
        (unsigned long)furi_get_tick());
    agent_send(pipe, response);
}

static void execute(PipeSide* pipe, FuriString* args, void* context) {
    UNUSED(context);
    if(!furi_string_empty(args)) {
        agent_send(pipe, "{\"error\":\"agent takes no arguments\"}\r\n");
        return;
    }

    AgentNfc* demo = agent_nfc_alloc();
    agent_send(
        pipe,
        "{\"bridge\":1,\"methods\":[\"status\",\"nfc.emulate.start\",\"nfc.emulate.stop\","
        "\"nfc.apdu.events\",\"exit\"]}\r\n");
    char line[32];
    size_t size = 0;
    bool invalid = false;
    char c;
    while(pipe_receive(pipe, &c, 1) == 1) {
        if(c == '\x03') break;
        if(c != '\n') {
            if(size < sizeof(line) - 1 && c != '\0') {
                line[size++] = c;
            } else {
                invalid = true;
            }
            continue;
        }
        if(size && line[size - 1] == '\r') size--;
        line[size] = '\0';
        if(!invalid && strcmp(line, "\"status\"") == 0) {
            agent_status(pipe);
        } else if(!invalid && strcmp(line, "\"nfc.emulate.start\"") == 0) {
            agent_nfc_start(demo, pipe);
        } else if(!invalid && strcmp(line, "\"nfc.emulate.stop\"") == 0) {
            agent_nfc_stop(demo, pipe);
        } else if(!invalid && strcmp(line, "\"nfc.apdu.events\"") == 0) {
            agent_nfc_events(demo, pipe);
        } else if(!invalid && strcmp(line, "\"exit\"") == 0) {
            agent_send(pipe, "{\"closed\":true}\r\n");
            break;
        } else {
            agent_send(pipe, "{\"error\":\"unknown or malformed method\"}\r\n");
        }
        size = 0;
        invalid = false;
    }
    agent_nfc_free(demo);
}

CLI_COMMAND_INTERFACE(agent, execute, CliCommandFlagParallelSafe, 1536, CLI_APPID);

#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

extern const uint8_t agent_demo_uid[7];

#define AGENT_DEMO_MAX_REPLY 16U

typedef struct {
    bool selected;
    uint8_t version_stage;
    bool version_wrapped;
} AgentDemoCard;

typedef struct {
    const char* command;
    uint8_t status;
    uint8_t bytes[AGENT_DEMO_MAX_REPLY];
    size_t size;
} AgentDemoReply;

void agent_demo_exchange(
    AgentDemoCard* card,
    const uint8_t* request,
    size_t size,
    AgentDemoReply* reply);

#pragma once

#include <toolbox/pipe.h>

typedef struct AgentNfc AgentNfc;

AgentNfc* agent_nfc_alloc(void);
void agent_nfc_free(AgentNfc* demo);
void agent_nfc_start(AgentNfc* demo, PipeSide* pipe);
void agent_nfc_stop(AgentNfc* demo, PipeSide* pipe);
void agent_nfc_events(AgentNfc* demo, PipeSide* pipe);

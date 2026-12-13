#include "mf_desfire.h"

#include <string.h>

const uint8_t agent_demo_uid[7] = {0x02, 'F', 'Z', 'D', 'E', 'M', 'O'};
static const uint8_t aid[] = {0x4D, 0x45, 0x44}; // Demo AID 0x44454D, least significant byte first.
static const uint8_t text[] = "Flipper demo";
static const uint8_t version[] = {0x04, 0x01, 0x01, 0x01, 0x00, 0x18, 0x05};

enum {
    GetVersion = 0x60,
    AdditionalFrame = 0xAF,
    GetApplicationIDs = 0x6A,
    SelectApplication = 0x5A,
    GetFileIDs = 0x6F,
    GetFileSettings = 0xF5,
    ReadData = 0xBD,
};

enum {
    Ok = 0,
    IllegalCommand = 0x1C,
    LengthError = 0x7E,
    PermissionDenied = 0x9D,
    ApplicationNotFound = 0xA0,
    More = 0xAF,
    BoundaryError = 0xBE,
    FileNotFound = 0xF0,
};

static uint32_t le24(const uint8_t* p) {
    return p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16);
}

static uint8_t dispatch(
    AgentDemoCard* card,
    uint8_t ins,
    const uint8_t* args,
    size_t count,
    bool wrapped,
    AgentDemoReply* reply,
    uint8_t* data,
    size_t* length) {
    if(ins != AdditionalFrame) card->version_stage = 0;
    switch(ins) {
    case GetVersion:
        reply->command = "GetVersion";
        if(count) return LengthError;
        memcpy(data, version, sizeof(version));
        *length = sizeof(version);
        card->version_wrapped = wrapped;
        card->version_stage = 1;
        return More;
    case AdditionalFrame:
        reply->command = "AdditionalFrame";
        if(count) return LengthError;
        if(!card->version_stage || wrapped != card->version_wrapped) return IllegalCommand;
        if(card->version_stage == 1) {
            memcpy(data, version, sizeof(version));
            *length = sizeof(version);
            card->version_stage = 2;
            return More;
        }
        memcpy(data, agent_demo_uid, sizeof(agent_demo_uid));
        memset(data + sizeof(agent_demo_uid), 0, 7);
        *length = 14;
        return Ok;
    case GetApplicationIDs:
        reply->command = "GetApplicationIDs";
        if(count) return LengthError;
        if(card->selected) return PermissionDenied;
        memcpy(data, aid, sizeof(aid));
        *length = sizeof(aid);
        return Ok;
    case SelectApplication:
        reply->command = "SelectApplication";
        if(count != sizeof(aid)) return LengthError;
        if(le24(args) != 0 && memcmp(args, aid, sizeof(aid)) != 0) return ApplicationNotFound;
        card->selected = le24(args) != 0;
        return Ok;
    case GetFileIDs:
        reply->command = "GetFileIDs";
        if(count) return LengthError;
        if(!card->selected) return PermissionDenied;
        data[0] = 1;
        *length = 1;
        return Ok;
    case GetFileSettings: {
        reply->command = "GetFileSettings";
        if(count != 1) return LengthError;
        if(!card->selected) return PermissionDenied;
        if(args[0] != 1) return FileNotFound;
        // Standard plaintext file: free read, no write, no key changes.
        const uint8_t settings[] = {0, 0, 0xFF, 0xEF, sizeof(text) - 1, 0, 0};
        memcpy(data, settings, sizeof(settings));
        *length = sizeof(settings);
        return Ok;
    }
    case ReadData: {
        reply->command = "ReadData";
        if(count != 7) return LengthError;
        if(!card->selected) return PermissionDenied;
        if(args[0] != 1) return FileNotFound;
        uint32_t offset = le24(args + 1);
        uint32_t requested = le24(args + 4);
        if(offset > sizeof(text) - 1) return BoundaryError;
        size_t remaining = sizeof(text) - 1 - offset;
        if(requested > remaining) return BoundaryError;
        *length = requested ? requested : remaining;
        memcpy(data, text + offset, *length);
        return Ok;
    }
    default:
        return IllegalCommand;
    }
}

void agent_demo_exchange(
    AgentDemoCard* card,
    const uint8_t* request,
    size_t size,
    AgentDemoReply* reply) {
    bool wrapped = size && request[0] == 0x90;
    size_t length = 0;
    reply->command = "Unknown";
    reply->status = LengthError;
    if(!wrapped && size) {
        reply->status = dispatch(
            card, request[0], request + 1, size - 1, false, reply, reply->bytes + 1, &length);
    } else if(
        wrapped && size >= 5 && request[2] == 0 && request[3] == 0 && request[size - 1] == 0 &&
        (size == 5 || (size > 6 && size - 6 == request[4]))) {
        reply->status = dispatch(
            card,
            request[1],
            request + 5,
            size == 5 ? 0 : size - 6,
            true,
            reply,
            reply->bytes,
            &length);
    }
    if(reply->status != More) card->version_stage = 0;
    if(wrapped) {
        reply->bytes[length++] = 0x91;
        reply->bytes[length++] = reply->status;
    } else {
        reply->bytes[0] = reply->status;
        length++;
    }
    reply->size = length;
}

#include <furi.h>
#include <storage/storage.h>

#define REPLY_DIR   "/ext/apps_data/flipper_agent"
#define TOKEN_CHARS 24

int32_t agent_probe_main(void* args) {
    const char* arg = args;
    if(!arg || strlen(arg) <= TOKEN_CHARS + 1 || arg[TOKEN_CHARS] != ' ') return 1;
    char token[TOKEN_CHARS + 1];
    memcpy(token, arg, TOKEN_CHARS);
    token[TOKEN_CHARS] = '\0';
    if(strspn(token, "0123456789abcdef") != TOKEN_CHARS) return 1;
    const char* method = arg + TOKEN_CHARS + 1;

    char reply[256];
    int size;
    if(strcmp(method, "describe") == 0) {
        size = snprintf(
            reply,
            sizeof(reply),
            "{\"v\":1,\"id\":\"%s\",\"result\":{\"name\":\"Agent Probe\","
            "\"methods\":[\"describe\",\"status\"]}}",
            token);
    } else if(strcmp(method, "status") == 0) {
        size = snprintf(
            reply,
            sizeof(reply),
            "{\"v\":1,\"id\":\"%s\",\"result\":{\"tick\":%lu,\"free_heap_bytes\":%lu}}",
            token,
            (unsigned long)furi_get_tick(),
            (unsigned long)memmgr_get_free_heap());
    } else {
        size = snprintf(
            reply, sizeof(reply), "{\"v\":1,\"id\":\"%s\",\"error\":\"unknown method\"}", token);
    }
    if(size < 0 || (size_t)size >= sizeof(reply)) return 1;

    char path[sizeof(REPLY_DIR) + TOKEN_CHARS + 7];
    snprintf(path, sizeof(path), REPLY_DIR "/%s.json", token);
    Storage* storage = furi_record_open(RECORD_STORAGE);
    File* file = storage_file_alloc(storage);
    bool ok = storage_file_open(file, path, FSAM_WRITE, FSOM_CREATE_NEW);
    if(ok) ok = storage_file_write(file, reply, size) == (size_t)size;
    if(!storage_file_close(file)) ok = false;
    storage_file_free(file);
    furi_record_close(RECORD_STORAGE);
    if(!ok) FURI_LOG_E("AgentProbe", "Failed to write method result");
    return ok ? 0 : 1;
}

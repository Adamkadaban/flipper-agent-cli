// Unleashed's mJS does not expose JSON.stringify. Keep this encoder bounded for the MCU.
let faNodes = 0;
function faObject(pairs) {
    let value = {};
    for (let i = 0; i < pairs.length; i++) {
        value[pairs[i][0]] = pairs[i][1];
    }
    return value;
}
function faQuote(text) {
    if (text.length > 2048) die("result string too large");
    let digits = "0123456789abcdef";
    let out = '"';
    for (let i = 0; i < text.length; i++) {
        let b = text.charCodeAt(i);
        if (b === 34 || b === 92) {
            out += "\\" + text.slice(i, i + 1);
        } else if (b < 32) {
            let hi = b >> 4;
            let lo = b & 15;
            out += "\\u00" + digits.slice(hi, hi + 1) + digits.slice(lo, lo + 1);
        } else {
            out += text.slice(i, i + 1);
        }
        if (out.length > 4096) die("result too large");
    }
    return out + '"';
}
function faEncode(value, depth) {
    faNodes++;
    if (faNodes > 128 || depth > 8) die("result too complex");
    let kind = typeof value;
    if (kind === "string") return faQuote(value);
    if (kind === "number") {
        if ((value | 0) !== value) die("result numbers must be signed 32-bit integers");
        return value.toString();
    }
    if (kind === "boolean") {
        if (value) return "true";
        return "false";
    }
    if (value === null) return "null";
    let out = "";
    if (kind === "array") {
        for (let i = 0; i < value.length; i++) {
            if (i !== 0) out += ",";
            out += faEncode(value[i], depth + 1);
            if (out.length > 4096) die("result too large");
        }
        return "[" + out + "]";
    }
    if (kind !== "object") die("not a JSON result");
    for (let key in value) {
        if (out.length !== 0) out += ",";
        out += faQuote(key) + ":" + faEncode(value[key], depth + 1);
        if (out.length > 4096) die("result too large");
    }
    return "{" + out + "}";
}

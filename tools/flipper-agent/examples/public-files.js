// A synthetic card application with one public file. This fixture uses no NFC hardware.
function main(input) {
    let text = "Flipper demo";
    let selected = false;
    let results = [];
    if (typeof input.steps !== "array") die("expected a steps array");
    for (let i = 0; i < input.steps.length; i++) {
        let step = input.steps[i];
        if (step.op === "select") {
            selected = step.app === "demo";
            results.push({selected: selected});
        } else if (step.op === "read") {
            if (!selected) {
                results.push({error: "no application selected"});
            } else if (step.file !== 1) {
                results.push({error: "no such public file"});
            } else {
                results.push({text: text});
            }
        } else {
            die("expected select or read");
        }
    }
    return results;
}

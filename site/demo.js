// Shows the recorded runs in evidence.json. Without this script the page still has them as a table.
const $ = (id) => document.getElementById(id);

const same = (run) =>
  ["exit", "stdout", "stderr"].every((key) => run.original[key] === run.port[key]);

// The large text: the price the program printed, or "error" when it refused the input.
const headline = (result) => (result.exit === 0 ? JSON.parse(result.stdout)[0].price : "error");

function show(run) {
  $("line").textContent = run.stdin.trim();
  for (const side of ["original", "port"]) {
    const result = run[side];
    $(`${side}-big`).textContent = headline(result);
    $(`${side}-out`).textContent = `${(result.stdout || result.stderr).trim()}\nexit ${result.exit}`;
  }
  const agree = same(run);
  $("live").classList.toggle("differs", !agree);
  const answer = document.createElement("strong");
  answer.textContent = agree ? "Same output." : "Different output.";
  $("verdict").replaceChildren(answer, ` ${run.note}`);
}

function start({ runs }) {
  runs.forEach((run, index) => {
    const label = document.createElement("label");
    const input = document.createElement("input");
    input.type = "radio";
    input.name = "price";
    input.value = run.price;
    input.checked = index === 0;
    input.addEventListener("change", () => show(run));
    const text = document.createElement("span");
    text.textContent = run.price;
    label.append(input, text);
    $("choices").append(label);
  });
  show(runs[0]);
  $("live").hidden = false;
  $("runs").open = false;
}

fetch("evidence.json")
  .then((response) => {
    if (!response.ok) throw new Error(`evidence.json: ${response.status}`);
    return response.json();
  })
  .then(start)
  .catch((error) => console.error("The demo could not load. The table still has every run.", error));

if (navigator.clipboard) {
  for (const button of document.querySelectorAll("[data-copy]")) {
    const text = button.textContent;
    button.hidden = false;
    button.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText($(button.dataset.copy).textContent);
        button.textContent = "Copied";
      } catch {
        button.textContent = "Select the text to copy it";
      }
      setTimeout(() => { button.textContent = text; }, 2000);
    });
  }
}

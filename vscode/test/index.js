// Runs inside a real VS Code window and uses its own debug commands. $PELQUIN_TEST is a JSON file that says what to do:
// { config, file, line, condition, buy: [command, ...words], back, pause, out }. What happened is written to `out`.
const fs = require("fs");
const { spawn } = require("child_process");
const vscode = require("vscode");

exports.run = async function () {
  const plan = JSON.parse(fs.readFileSync(process.env.PELQUIN_TEST, "utf8"));
  const seen = [];
  const report = { messages: [], steps: [] };
  let wake = () => {};
  vscode.debug.registerDebugAdapterTrackerFactory("pelquin", {
    createDebugAdapterTracker: () => ({
      onDidSendMessage: (m) => {
        seen.push(m);
        if (m.type === "event" && m.event === "output") report.messages.push(m.body.output.trim());
        wake();
      },
      onError: (e) => report.messages.push(`adapter error: ${e}`),
    }),
  });
  let from = 0;
  const until = async (what, test, ms = 90000) => {
    const end = Date.now() + ms;
    for (;;) {
      for (; from < seen.length; from++) if (test(seen[from])) return seen[from++];
      if (Date.now() > end) throw new Error(`waited in vain for: ${what}`);
      await new Promise((r) => { wake = r; setTimeout(r, 200); });
    }
  };
  const stopped = () => until("a stop", (m) => m.event === "stopped");
  const session = () => vscode.debug.activeDebugSession;
  const where = async (name) => {
    const { stackFrames } = await session().customRequest("stackTrace", { threadId: 1 });
    const { variables } = await session().customRequest("variables", { variablesReference: 1 });
    // The editor itself must have gone to the line, not only the adapter.
    for (let i = 0; i < 50 && vscode.window.activeTextEditor?.selection.active.line !== stackFrames[0].line - 1; i++) await new Promise((r) => setTimeout(r, 100));
    report.steps.push({ name, at: Date.now() / 1000, line: stackFrames[0].line, shown: vscode.window.activeTextEditor?.selection.active.line + 1, values: Object.fromEntries(variables.map((v) => [v.name, v.value])) });
  };
  const look = () => new Promise((r) => setTimeout(r, plan.pause || 0));  // for somebody who watches
  const press = async (name, command) => { await look(); await vscode.commands.executeCommand(command); await stopped(); await where(name); };
  try {
    report.version = vscode.version;
    const at = new vscode.Location(vscode.Uri.file(plan.file), new vscode.Position(plan.line - 1, 0));
    vscode.debug.addBreakpoints([new vscode.SourceBreakpoint(at, true, plan.condition)]);
    if (!(await vscode.debug.startDebugging(undefined, plan.config))) throw new Error("the session did not start");
    await until("the breakpoint", (m) => m.command === "setBreakpoints" && m.body?.breakpoints?.some((b) => b.verified));
    spawn(plan.buy[0], plan.buy.slice(1), { stdio: "ignore" });
    await stopped();
    await where("stopped");
    await look();
    await session().customRequest("setVariable", { variablesReference: 1, name: "discount", value: "Decimal('0.15')" });
    await press("step over", "workbench.action.debug.stepOver");
    if (plan.back) {
      await press("step back", "workbench.action.debug.stepBack");
      await press("step over again", "workbench.action.debug.stepOver");
    }
    await press("step out", "workbench.action.debug.stepOut");
    await look();
    await vscode.commands.executeCommand("workbench.action.debug.continue");
    await until("the end", (m) => m.event === "terminated");
    await vscode.debug.stopDebugging();
    for (let i = 0; i < 300 && session(); i++) await new Promise((r) => setTimeout(r, 200));
    report.ok = true;
  } catch (e) {
    report.failed = String(e.stack || e);
    await vscode.debug.stopDebugging();
    await new Promise((r) => setTimeout(r, 5000));
  }
  fs.writeFileSync(plan.out, JSON.stringify(report, null, 2));
};
